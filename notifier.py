"""Push notification service | 推送通知服务

Design notes / 设计要点
-----------------------
* Every channel has a hard time budget, so one broken endpoint can never pin a
  worker thread for minutes. 每个渠道都有总时间预算，避免线程被长期占用。
* The submit queue is bounded; when it is full the notification is dropped and
  counted instead of growing memory without limit. 队列有上限，满了就丢弃并计数。
* TLS downgrade only happens on certificate errors, is logged and counted, and
  is disabled for channels that carry the credential inside the URL.
  TLS 降级仅在证书错误时发生、有日志与计数，且对凭据在 URL 中的渠道禁用。
* Failures are recorded as ``PUSH_FAILED`` log lines so the web panel can show
  them without any IPC. 失败写 PUSH_FAILED 日志行，面板可直接统计。
"""
import html
import json
import re
import ssl
import time
import base64
import hmac
import hashlib
import logging
import threading
import collections
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Optional, Tuple

# Import constants from config module | 从 config 模块导入常量
try:
    from config import PUSH_RETRY, PUSH_MAX_QUEUE, PUSH_TIME_BUDGET
except ImportError:
    # Fallback if config module not available | 如果 config 模块不可用则使用默认值
    PUSH_RETRY = 2
    PUSH_MAX_QUEUE = 16
    PUSH_TIME_BUDGET = 25.0

REQUEST_TIMEOUT = 10  # Seconds per HTTP request | 单次请求超时
PUSH_MAX_AGE = 300    # Queued longer than this = stale, not sent | 排队超时即丢弃
SHUTDOWN_DRAIN = 8    # Seconds to keep starting queued pushes on stop | 停服务时的发送窗口
USER_AGENT = "MMDVM-Push-Notifier"
# Trusted HTTP endpoints whose Date header gives real time on a clock-skewed Pi.
# 时钟错乱时可从这些端点的 Date 头取到真实时间。
TIME_SOURCES = ("https://open.feishu.cn", "https://www.baidu.com")
CLOCK_SKEW_LIMIT = 3600  # Beyond one hour Feishu returns 19021 | 超过 1 小时飞书返回 19021
# Reject clearly-broken wall-clock timestamps on a cold-booted, RTC-less Pi:
# anything before 2020-01-01 cannot be real. Future drift is caught by Feishu's
# own ±1h window (code 19021) and then retried with the server's Date header.
# 冷启动无 RTC 时墙钟可能是 1970，直接拿去做签名会被飞书拒绝；这里只拦下
# 明显非法的过去时间，未来偏差交给飞书 19021 分支再走服务器时间重签。
MIN_PLAUSIBLE_TS = 1577836800  # 2020-01-01T00:00:00Z


def _safe_url(url: str) -> str:
    """Strip credentials from a URL before logging | 记录日志前抹掉凭据

    Telegram keeps the bot token in the path (``/bot<id>:<secret>/``), Feishu keeps
    the hook id in the last segment. Both are credentials, both end up in logs.
    Telegram 的 token 在路径里，飞书的 hook id 在最后一段，都会进日志。
    """
    try:
        parts = urllib.parse.urlsplit(url)
        path = parts.path
        host = parts.netloc.lower()

        if host.endswith("telegram.org"):
            match = re.match(r"^(/bot)([^/]+)(.*)$", path)
            if match:
                path = f"{match.group(1)}***{match.group(3)}"
        elif "/hook/" in path:
            # Mask the whole segment after /hook/ regardless of a trailing
            # slash or extra path segments; rpartition('/') would leave the
            # credential intact when the URL ends with '/'.
            # 无论后面是否带斜杠或额外路径，都遮掉 /hook/ 后的整段；
            # rpartition('/') 在结尾斜杠时会把凭据原样留下。
            path = re.sub(r"(/hook/)[^/?#]*", r"\1***", path)

        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    except Exception:
        return "url"


# TLS contexts are expensive to build (loading the system CA store), so build
# each once and reuse. The insecure context never verifies, so it does not need
# the CA bundle at all — an unverified context without check_hostname is lighter.
# TLS 上下文创建成本高（要加载系统 CA 证书），各构建一次复用；不校验的上下文
# 根本不需要 CA 库，用不加载证书的方式构建更轻量。
_VERIFIED_CTX = None
_INSECURE_CTX = None


def _verified_context():
    """Default verifying TLS context | 默认校验证书的上下文"""
    global _VERIFIED_CTX
    if _VERIFIED_CTX is None:
        _VERIFIED_CTX = ssl.create_default_context()
    return _VERIFIED_CTX


def _insecure_context():
    """Fallback context without verification | 不校验证书的降级上下文"""
    global _INSECURE_CTX
    if _INSECURE_CTX is None:
        _INSECURE_CTX = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        _INSECURE_CTX.check_hostname = False
        _INSECURE_CTX.verify_mode = ssl.CERT_NONE
    return _INSECURE_CTX


def html_to_lark_md(text: str) -> str:
    """Convert our ``<b>`` markup into Feishu lark_md | 转换飞书 lark_md

    Tag replacement runs on the *escaped* string, then entities are decoded, so a
    user-supplied ``<b>`` (stored as ``&lt;b&gt;``) stays literal text.
    先在转义后的字符串上换标签，再解实体，用户输入的 <b> 仍保持普通文本。
    """
    return html.unescape(text.replace("<b>", "**").replace("</b>", "**"))


class PushService:
    """Multi-platform push notification service | 多平台推送通知服务"""
    _executors: Dict[str, ThreadPoolExecutor] = {}
    _executor_lock = threading.Lock()  # guards _executors and _pending
    _pending: Dict[str, int] = {}      # per channel: in-flight + queued | 各渠道排队数
    _stop_deadline: Optional[float] = None
    _tls_lock = threading.Lock()
    _insecure_uses = 0     # How many times we downgraded TLS | TLS 降级次数
    _stats_lock = threading.Lock()
    _stats = {"ok": 0, "failed": 0, "dropped": 0, "skipped": 0, "tls_downgraded": 0}
    _recent_failures = collections.deque(maxlen=10)
    # Last HTTP Date seen from any endpoint | 最近一次响应里的服务器时间
    # Used to recover from an unsynchronised system clock on cold boot (Feishu 19021).
    _date_lock = threading.Lock()
    _last_server_date: Optional[str] = None

    # ---------- executor ----------
    @classmethod
    def _submit(cls, channel: str, fn) -> Optional[Future]:
        """Queue on the channel's own single worker: isolated and in order.

        每个渠道独立的单线程队列：互不阻塞且保持顺序。队列满返回 None。
        """
        with cls._executor_lock:
            if cls._pending.get(channel, 0) >= PUSH_MAX_QUEUE:
                return None
            executor = cls._executors.get(channel)
            if executor is None:
                executor = cls._executors[channel] = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="push-" + channel)
            try:
                future = executor.submit(fn)
            except RuntimeError:
                return None
            cls._pending[channel] = cls._pending.get(channel, 0) + 1

        def done(_):
            with cls._executor_lock:
                cls._pending[channel] -= 1

        future.add_done_callback(done)
        return future

    # ---------- stats ----------
    @classmethod
    def _count(cls, key: str, delta: int = 1):
        with cls._stats_lock:
            cls._stats[key] = cls._stats.get(key, 0) + delta

    @classmethod
    def stats(cls) -> Dict[str, Any]:
        """Snapshot of counters since process start | 进程启动以来的计数快照"""
        with cls._stats_lock:
            data = dict(cls._stats)
            data["pending"] = sum(cls._pending.values())
            data["recent_failures"] = list(cls._recent_failures)
            data["tls_downgraded"] = cls._insecure_uses
        return data

    # ---------- helpers ----------
    @staticmethod
    def get_fs_sign(secret: str, timestamp: str) -> str:
        """Generate Feishu webhook signature | 生成飞书 Webhook 签名"""
        string_to_sign = f"{timestamp}\n{secret}"
        hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
        return base64.b64encode(hmac_code).decode("utf-8")

    @classmethod
    def _attempt(cls, url: str, data: Optional[bytes], is_json: bool, ctx) -> Tuple[str, str]:
        """Single POST. Returns (state, body) where state is ok/http4xx/tls/error."""
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("User-Agent", USER_AGENT)
        if is_json:
            req.add_header("Content-Type", "application/json; charset=utf-8")
        log = logging.getLogger(__name__)
        safe_url = _safe_url(url)
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT, context=ctx) as resp:
                # Remember the server's Date header: on a cold boot the Pi has no
                # RTC and its clock can be hours off. Signed webhooks then reject
                # the timestamp; the header lets us retry with the real time.
                # 记住服务器 Date 头：冷启动无 RTC 时本机时钟可能差几小时，
                # 签名型 Webhook 会拒绝时间戳；据此可用服务器时间重试。
                date_hdr = resp.headers.get("Date") if hasattr(resp, "headers") else None
                if date_hdr:
                    with cls._date_lock:
                        cls._last_server_date = date_hdr
                return "ok", resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", errors="replace")[:200]
            except Exception:
                pass
            # 429 = rate limited: worth retrying | 限流应退避重试
            if 400 <= e.code < 500 and e.code != 429:
                return "http4xx", detail
            log.warning("HTTP %s for %s %s", e.code, safe_url, detail)
            return "error", detail
        except ssl.SSLCertVerificationError as e:
            return "tls", str(e)
        except ssl.SSLError as e:
            log.warning("TLS handshake error for %s: %s", safe_url, e)
            return "error", str(e)
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            # urllib wraps OSError (and therefore SSLError) into URLError, so the
            # certificate failure usually arrives here instead of in the ssl branch.
            # urllib 会把 SSLError 包进 URLError，证书错误多数情况下从这里出来。
            if isinstance(reason, ssl.SSLCertVerificationError):
                return "tls", str(reason)
            if isinstance(reason, ssl.SSLError):
                log.warning("TLS handshake error for %s: %s", safe_url, reason)
                return "error", str(reason)
            log.warning(
                "URL error for %s: %s", safe_url, reason)
            return "error", str(reason)
        except Exception as e:
            log.warning("Request error for %s: %s", safe_url, e)
            return "error", str(e)

    @classmethod
    def _http_post(cls, url: str, data: Optional[bytes] = None, is_json: bool = False,
                   retries: int = PUSH_RETRY, allow_insecure: bool = True) -> Tuple[bool, str]:
        """POST with bounded retries + policy-controlled TLS fallback.

        Returns (transport_ok, body). Total wall time is capped by PUSH_TIME_BUDGET,
        so a dead endpoint cannot hold a worker for minutes.
        返回 (传输成功, 响应体)；总耗时受 PUSH_TIME_BUDGET 限制。
        """
        log = logging.getLogger(__name__)
        deadline = time.monotonic() + PUSH_TIME_BUDGET
        safe_url = _safe_url(url)

        try:
            verified = _verified_context()
        except Exception as e:  # pragma: no cover - depends on host CA store
            log.error("Cannot build a verified TLS context (%s); every request for %s "
                      "will use UNVERIFIED TLS until the CA bundle is fixed",
                      e, safe_url)
            verified = None

        for attempt in range(retries + 1):
            if time.monotonic() >= deadline:
                log.warning("Time budget %.0fs exhausted for %s", PUSH_TIME_BUDGET, safe_url)
                break

            if verified is not None:
                state, body = cls._attempt(url, data, is_json, verified)
            else:
                # No CA store at all: stay explicit rather than silently insecure.
                # 系统没有可用 CA 库时明确降级，并记录日志。
                state, body = "tls", "no verified context"

            if state == "ok":
                return True, body
            if state == "http4xx":
                log.error("HTTP 4xx for %s: %s", safe_url, body)
                return False, body

            if state == "tls":
                if not allow_insecure:
                    log.error(
                        "TLS verification failed for %s and the insecure fallback is disabled "
                        "for this channel (it carries a credential) — dropped",
                        safe_url)
                    return False, ""
                if time.monotonic() >= deadline:
                    log.warning("Time budget reached before the insecure retry for %s",
                                safe_url)
                    break
                with cls._tls_lock:
                    cls._insecure_uses += 1
                    uses = cls._insecure_uses
                log.warning(
                    "Certificate verification failed for %s, retrying with verification "
                    "DISABLED (downgrades so far: %s)", safe_url, uses)
                state, body = cls._attempt(url, data, is_json, _insecure_context())
                if state == "ok":
                    return True, body
                if state == "http4xx":
                    return False, body

            if attempt < retries:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(2 ** attempt, remaining))

        log.error("All attempts failed for %s", safe_url)
        return False, ""

    @staticmethod
    def _json_field(text: str, *keys, default=None):
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return default
        if not isinstance(data, dict):
            return default
        for key in keys:
            if key in data:
                return data[key]
        return default

    @staticmethod
    def _clock_skew_message(synced: Optional[bool] = None) -> str:
        """Actionable hint for Feishu 19021, split by actual clock state.

        19021 covers two distinct failures: a bad signature secret and a
        timestamp outside the ±1h window. The hint must reflect which one we
        actually observed, otherwise it sends users to enable NTP when their
        clock is fine and the real problem is a changed signing secret.
        19021 有两种成因：签名密钥错误、时间戳超窗口。提示必须按实测情况区分，
        否则时钟正常时还误导用户去开 NTP，掩盖了真正改动的签名密钥。
        """
        if synced is True:
            return ("飞书签名校验失败（sign match fail）：本机时钟正常，"
                    "请核对飞书机器人的签名密钥与 Webhook 地址是否与配置一致"
                    "（重建机器人后两者都会变，需重新复制填入）。")
        if synced is False:
            return ("系统时钟与网络时间相差超过 1 小时（本机无 RTC，冷启动未校时），"
                    "飞书签名被拒；请启用 NTP 校时。已尝试用服务器时间重签。")
        # Unknown: give both possibilities, do not assert either.
        return ("飞书签名被拒（19021）：可能原因有两个 —— ①签名密钥/Webhook 不匹配"
                "（重建机器人后会变，请核对配置）；②系统时钟偏差超过 1 小时（请启用 NTP）。")

    @classmethod
    def _probe_server_timestamp(cls) -> Optional[str]:
        """Fetch epoch seconds from a trusted endpoint's HTTP Date header.

        Unlike ``_server_timestamp()`` this reaches out proactively, so the
        clock state can be judged even when the failing webhook itself returned
        no Date header. Bounded: two sources, short timeout, verified TLS.
        主动取可信端点的 Date 头，即使失败的 webhook 没带 Date 也能判断时钟状态。
        """
        for url in TIME_SOURCES:
            try:
                req = urllib.request.Request(url, method="HEAD")
                req.add_header("User-Agent", USER_AGENT)
                with urllib.request.urlopen(req, timeout=5, context=_verified_context()) as resp:
                    header = resp.headers.get("Date") if hasattr(resp, "headers") else None
                if not header:
                    continue
                parsed = parsedate_to_datetime(header)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return str(int(parsed.timestamp()))
            except Exception:
                continue
        return None

    @staticmethod
    def _clock_state(local_ts: Optional[str], server_ts: Optional[str]) -> Optional[bool]:
        """True if clock is in sync, False if skewed, None if indeterminate.

        ``True``/``False`` must be actual booleans so callers can distinguish a
        measured result from "could not measure" (which must not trigger a
        confident hint). 返回真正的布尔值，无法测量时返回 None。
        """
        if not local_ts or not server_ts:
            return None
        try:
            return abs(int(server_ts) - int(local_ts)) <= CLOCK_SKEW_LIMIT
        except (TypeError, ValueError):
            return None

    @classmethod
    def _server_timestamp(cls) -> Optional[str]:
        """Epoch seconds parsed from the last HTTP Date header | 从响应头解析服务器秒级时间"""
        with cls._date_lock:
            header = cls._last_server_date
        if not header:
            return None
        try:
            parsed = parsedate_to_datetime(header)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return str(int(parsed.timestamp()))
        except (TypeError, ValueError, OverflowError):
            return None

    # ---------- platform push ----------
    @staticmethod
    def _local_timestamp(now: Optional[float] = None) -> Optional[str]:
        """Return a sane epoch-seconds string for Feishu signing.

        On a cold-booted Pi without an RTC the wall clock can read 1970 until
        NTP corrects it; signing with that timestamp guarantees a 19021 and
        wastes a retry round-trip. Return None for such a broken clock so the
        caller can go straight to server time. A future-skewed clock is left to
        the 19021 retry path, which re-signs with the server's Date header.
        冷启动无 RTC 时墙钟可能读到 1970；直接用于签名必然 19021 并浪费往返。
        对这种坏时钟返回 None，让调用方直接用服务器时间。未来偏差交给 19021
        分支用服务器 Date 头重签兜底。
        """
        ts = int(now if now is not None else time.time())
        # Only a lower bound is checked here: a real "now" is always >= 2020.
        # A future-skewed clock is intentionally NOT rejected — Feishu flags it
        # with 19021 and the caller re-signs using the server's Date header.
        # 这里只检查下界：合法的"现在"必然 >= 2020。未来偏差故意不在此拦截，
        # 由飞书 19021 分支用服务器 Date 头重签兜底。
        if ts < MIN_PLAUSIBLE_TS:
            return None
        return str(ts)

    @classmethod
    def _push_feishu(cls, config: Dict, type_label: str, body_text: str, is_voice: bool) -> bool:
        log = logging.getLogger(__name__)
        try:
            template = "blue" if is_voice else ("orange" if "上线" in type_label else "green")
            base_payload = {
                "msg_type": "interactive",
                "card": {
                    "header": {"title": {"tag": "plain_text", "content": type_label},
                               "template": template},
                    "elements": [{"tag": "div",
                                  "text": {"tag": "lark_md", "content": html_to_lark_md(body_text)}}]
                }
            }
            secret = config.get("fs_secret")

            def sign_and_send(ts: Optional[str]) -> Tuple[bool, str]:
                payload = dict(base_payload)
                if secret and ts:
                    payload["timestamp"] = ts
                    payload["sign"] = cls.get_fs_sign(secret, ts)
                return cls._http_post(config["fs_webhook"],
                                      data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                      is_json=True, allow_insecure=False)

            # The hook id inside the URL is a credential: no unverified TLS for it.
            # hook id 在 URL 里，属于凭据，禁止降级到不校验的 TLS。
            local_ts = cls._local_timestamp()
            if local_ts is None and secret:
                # Wall clock is clearly broken (no RTC, NTP not yet applied): a signed
                # attempt is doomed, so go straight for the server time and skip a
                # wasted round-trip. Without a secret there is nothing to sign anyway.
                # 墙钟明显非法，签名尝试注定失败，直接取服务器时间重签，省一次往返。
                log.warning("Local clock implausible (no RTC / NTP pending); "
                            "using server time for signed Feishu push")
                server_ts = cls._server_timestamp() or cls._probe_server_timestamp()
                if not server_ts:
                    log.error("Feishu push skipped: local clock broken and no "
                              "server time available (enable NTP to fix the clock)")
                    return False

                ok2, body2 = sign_and_send(server_ts)
                if ok2 and cls._json_field(body2, "code", "StatusCode") in (0, "0"):
                    log.info("Feishu push delivered using server time; "
                             "enable NTP to avoid future mismatches")
                    return True
                # We signed with a trustworthy server timestamp and still failed,
                # so the clock is no longer the cause: report the real reason
                # (bad secret / webhook, or transport) instead of claiming no
                # server time was available.
                # 已用可信服务器时间签名仍失败，时钟不再是原因：报出真实原因
                # （密钥/Webhook 不符或传输失败），不要误报成"没有服务器时间"。
                if ok2:
                    # A trustworthy server timestamp still got rejected: for a
                    # signed webhook that almost always means a 19021 from a
                    # changed secret; surface the real code so other business
                    # errors (rate limit, etc.) stay visible too.
                    # 可信服务器时间仍被拒：签名型 webhook 几乎都是密钥变动导致的 19021；
                    # 透传真实业务码，限流等其它错误也能看清。
                    log.error("Feishu rejected push even with server time "
                              "(local clock broken): if code 19021, the signing "
                              "secret does not match — re-check the bot secret "
                              "and webhook. Response: %s", body2[:200])
                else:
                    # Transport failure: _http_post already logged the concrete
                    # cause ("All attempts failed for <url>"); body2 is empty
                    # here, so just mark the outcome without repeating it.
                    # 传输失败：_http_post 已记录具体原因，此处 body2 为空，
                    # 只标记结果、不重复打印空信息。
                    log.error("Feishu push failed with server time "
                              "(local clock broken): transport error (see prior "
                              "log line for the cause)")
                return False

            ok, body = sign_and_send(local_ts)
            if not ok:
                return False
            code = cls._json_field(body, "code", "StatusCode")
            if code in (0, "0"):
                return True

            # Feishu 19021 = sign mismatch OR timestamp outside ±1h. On a cold
            # boot with no RTC the local clock is the likely culprit, so retry
            # once using the server's Date header instead of blaming the secret.
            # 19021 = 签名不符或时间戳偏差超 1 小时。冷启动无 RTC 时多为本机时钟问题，
            # 用服务器 Date 头重签一次，不要直接归咎于密钥填错。
            if str(code) == "19021" or "timestamp is not within one hour" in body:
                local_ts = local_ts or str(int(time.time()))
                # Prefer the Date header we already saw; probe a trusted source
                # when the failing webhook did not return one.
                # 优先用已捕获的 Date 头；失败 webhook 没带时主动探测可信源。
                server_ts = cls._server_timestamp() or cls._probe_server_timestamp()
                synced = cls._clock_state(local_ts, server_ts)
                log.error("Feishu rejected push: code 19021. %s",
                          cls._clock_skew_message(synced))
                if secret and server_ts and server_ts != local_ts:
                    log.info("Retrying Feishu push with server timestamp %s (local %s)",
                             server_ts, local_ts)
                    ok2, body2 = sign_and_send(server_ts)
                    if ok2 and cls._json_field(body2, "code", "StatusCode") in (0, "0"):
                        log.info("Feishu push delivered using server time; "
                                 "enable NTP to avoid future mismatches")
                        return True
                    # The retry used the correct server time and still failed:
                    # that is a signature/secret problem, not a clock problem.
                    log.error("Feishu rejected push even with server time — "
                              "check the signing secret: %s", body2[:200])
                return False

            log.error("Feishu rejected push: %s", body[:200])
            return False
        except Exception as e:
            log.error("Feishu push failed: %s", e)
            return False

    @classmethod
    def _push_wechat(cls, config: Dict, type_label: str, body_text: str) -> bool:
        try:
            br = "<br>"
            html_content = (f"<b>{html.escape(type_label)}</b>{br}{br}"
                            f"{br.join(body_text.splitlines())}")
            payload = {"token": config["wx_token"], "title": type_label,
                       "content": html_content, "template": "html"}
            ok, body = cls._http_post("https://www.pushplus.plus/send",
                                      data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                      is_json=True, allow_insecure=False)
            if not ok:
                return False
            code = cls._json_field(body, "code")
            if code == 200:
                return True
            logging.getLogger(__name__).error("PushPlus rejected push: %s", body[:200])
            return False
        except Exception as e:
            logging.getLogger(__name__).error("WeChat push failed: %s", e)
            return False

    @classmethod
    def _push_telegram(cls, config: Dict, type_label: str, body_text: str) -> bool:
        try:
            text = f"<b>{html.escape(type_label)}</b>\n\n{body_text}"
            url = f"https://api.telegram.org/bot{config['tg_token']}/sendMessage"
            data = urllib.parse.urlencode({
                "chat_id": config["tg_chat_id"],
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            }).encode("utf-8")
            # The bot token is part of the URL: never fall back to unverified TLS.
            # bot token 在 URL 里，禁止降级到不校验的 TLS。
            ok, body = cls._http_post(url, data=data, allow_insecure=False)
            if not ok:
                return False
            if cls._json_field(body, "ok") is True:
                return True
            logging.getLogger(__name__).error("Telegram rejected push: %s", body[:200])
            return False
        except Exception as e:
            logging.getLogger(__name__).error("Telegram push failed: %s", e)
            return False

    # ---------- orchestration ----------
    @staticmethod
    def has_channel(config: Dict) -> bool:
        """True when at least one channel is enabled AND configured | 是否至少有一个可用通道"""
        return bool(
            (config.get("push_fs_enabled") and config.get("fs_webhook")) or
            (config.get("push_wx_enabled") and config.get("wx_token")) or
            (config.get("push_tg_enabled") and config.get("tg_token") and config.get("tg_chat_id"))
        )

    @classmethod
    def _channels(cls, config: Dict, type_label: str, body_text: str, is_voice: bool):
        """Enabled channels as name -> callable | 已启用渠道"""
        tasks = {}
        if config.get("push_fs_enabled") and config.get("fs_webhook"):
            tasks["feishu"] = lambda: cls._push_feishu(config, type_label, body_text, is_voice)
        if config.get("push_wx_enabled") and config.get("wx_token"):
            tasks["pushplus"] = lambda: cls._push_wechat(config, type_label, body_text)
        if config.get("push_tg_enabled") and config.get("tg_token") and config.get("tg_chat_id"):
            tasks["telegram"] = lambda: cls._push_telegram(config, type_label, body_text)
        return tasks

    @classmethod
    def _report(cls, results: Dict[str, bool], type_label: str) -> bool:
        """Count one notification; log every failed channel | 统计并记录每个失败渠道"""
        success = any(results.values())
        cls._count("ok" if success else "failed")
        failed = ",".join(k for k, v in results.items() if not v)
        if failed:
            # Stable marker so the admin panel can count failures from the log.
            # 固定标记，部分失败也记录，便于面板统计漏推。
            logging.getLogger(__name__).error(
                "PUSH_FAILED channel=%s title=%s", failed, type_label)
            with cls._stats_lock:
                cls._recent_failures.append({
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "channel": failed,
                    "title": type_label,
                })
        return success

    @classmethod
    def _run_channel(cls, task, queued_at: Optional[float] = None) -> bool:
        if queued_at is not None:
            now = time.monotonic()
            if now - queued_at > PUSH_MAX_AGE or (
                    cls._stop_deadline is not None and now > cls._stop_deadline):
                logging.getLogger(__name__).warning("Stale or stopping: queued push not sent")
                return False
        try:
            return bool(task())
        except Exception as e:
            logging.getLogger(__name__).error("Push task crashed: %s", e)
            return False

    @classmethod
    def _do_push_logic(cls, config: Dict, type_label: str, body_text: str, is_voice: bool) -> bool:
        """Synchronous delivery (boot notice, --test) | 同步发送"""
        tasks = cls._channels(config, type_label, body_text, is_voice)
        if not tasks:
            logging.getLogger(__name__).warning(
                "No push channel enabled/configured, notification dropped")
            cls._count("skipped")
            return False
        return cls._report({k: cls._run_channel(t) for k, t in tasks.items()}, type_label)

    @classmethod
    def send(cls, config: Dict, type_label: str, body_text: str,
             is_voice: bool = True, async_mode: bool = True):
        """Queue (or run) a notification.

        Returns a ``Future`` in async mode (True if any channel delivered; None when
        no channel could queue it), or a bool in sync mode.
        异步模式返回 Future（全部渠道拒收时为 None），同步模式返回 bool。
        """
        log = logging.getLogger(__name__)

        if not cls.has_channel(config):
            log.warning("No push channel enabled/configured, notification dropped")
            cls._count("skipped")
            return None if async_mode else False

        if not async_mode:
            return cls._do_push_logic(config, type_label, body_text, is_voice)

        queued, results = {}, {}
        for name, task in cls._channels(config, type_label, body_text, is_voice).items():
            future = cls._submit(
                name, lambda t=task, at=time.monotonic(): cls._run_channel(t, at))
            if future is None:
                log.warning("Push queue full or closed for %s, dropping: %s", name, type_label)
                results[name] = False
            else:
                queued[name] = future
        if not queued:
            cls._count("dropped")
            return None

        overall: Future = Future()
        lock = threading.Lock()
        remaining = [len(queued)]

        def collect(name, future):
            with lock:
                results[name] = bool(not future.cancelled() and future.result())
                remaining[0] -= 1
                last = remaining[0] == 0
            if last:
                overall.set_result(cls._report(results, type_label))

        for name, future in queued.items():
            future.add_done_callback(lambda f, n=name: collect(n, f))
        return overall

    @classmethod
    def shutdown(cls):
        """Gracefully shutdown executors and wait for pending tasks | 优雅关闭并等待任务"""
        with cls._executor_lock:
            executors, cls._executors = list(cls._executors.values()), {}
        cls._stop_deadline = time.monotonic() + SHUTDOWN_DRAIN
        for executor in executors:
            executor.shutdown(wait=True)
        cls._stop_deadline = None
        if executors:
            logging.getLogger(__name__).info("Push executors stopped (stats: %s)", cls.stats())
