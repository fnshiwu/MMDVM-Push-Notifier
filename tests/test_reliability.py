"""Regression tests: tail boundaries, channel isolation, retry, parse misses."""
import io
import os
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error

import mmdvm_push
import notifier
from notifier import PushService

LINE = ("M: 2026-12-23 00:00:01.000 DMR Slot 2, received RF end of voice transmission "
        "from BA4SMQ to TG 46001, 5.0 seconds, 0% packet loss, BER: 0.1%\n")


def wait_for(cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class TailTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mon = mmdvm_push.MMDVMMonitor()
        self.got = []
        self.mon.process_line = self.got.append
        self.mon._maybe_temp_alert = lambda conf: None
        mmdvm_push.RUNNING = True
        self.thread = None

    def tearDown(self):
        mmdvm_push.RUNNING = False
        if self.thread:
            self.thread.join(5)
        mmdvm_push.RUNNING = True
        self.tmp.cleanup()

    def path(self, name, text=""):
        p = os.path.join(self.tmp.name, name)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(text)
        return p

    def start(self, *args):
        self.thread = threading.Thread(target=self.mon._tail_log, args=args, daemon=True)
        self.thread.start()
        time.sleep(0.4)

    def test_half_written_line_is_delivered_once_and_whole(self):
        log = self.path("MMDVM-2026-12-23.log", "old\n")
        self.start(log)
        self.path("MMDVM-2026-12-23.log", LINE[:-20])
        time.sleep(1.2)
        self.assertEqual(self.got, [])
        self.path("MMDVM-2026-12-23.log", LINE[-20:])
        self.assertTrue(wait_for(lambda: self.got))
        self.assertEqual(self.got, [LINE])

    def test_new_day_log_is_read_from_the_start(self):
        old = self.path("MMDVM-2026-12-22.log", "old\n")
        new = self.path("MMDVM-2026-12-23.log", LINE)
        self.assertTrue(self.mon._is_next_day_log(old, new))
        self.assertFalse(self.mon._is_next_day_log(new, old))
        self.assertFalse(self.mon._is_next_day_log(None, new))
        self.start(new, True)
        self.assertTrue(wait_for(lambda: self.got))


class ChannelTest(unittest.TestCase):
    cfg = {"push_fs_enabled": True, "fs_webhook": "https://x/hook/a",
           "push_wx_enabled": True, "wx_token": "t" * 12}

    def setUp(self):
        self.orig = {k: PushService.__dict__[k] for k in ("_push_feishu", "_push_wechat")}
        self.release = threading.Event()

    def tearDown(self):
        self.release.set()
        for k, v in self.orig.items():
            setattr(PushService, k, v)

    def test_slow_channel_does_not_delay_the_others(self):
        sent = []

        def slow(cls, *a):
            self.release.wait(10)
            return False

        def fast(cls, config, title, body):
            sent.append(title)
            return True

        PushService._push_feishu = classmethod(slow)
        PushService._push_wechat = classmethod(fast)
        futures = [PushService.send(self.cfg, str(i), "b") for i in range(5)]
        self.assertTrue(wait_for(lambda: len(sent) == 5, 3))
        self.assertEqual(sent, ["0", "1", "2", "3", "4"])
        with self.assertLogs(notifier.__name__, "ERROR") as logs:
            self.release.set()
            self.assertTrue(all(f.result(5) for f in futures))
        self.assertIn("PUSH_FAILED channel=feishu", "\n".join(logs.output))


class RetryTest(unittest.TestCase):
    def test_429_is_retryable(self):
        def boom(*a, **k):
            raise urllib.error.HTTPError("u", 429, "slow down", {}, io.BytesIO(b""))
        orig = notifier.urllib.request.urlopen
        notifier.urllib.request.urlopen = boom
        try:
            self.assertEqual(PushService._attempt("https://x", b"", False, None)[0], "error")
        finally:
            notifier.urllib.request.urlopen = orig


class ParseMissTest(unittest.TestCase):
    def test_unrecognised_end_line_is_reported(self):
        mon = mmdvm_push.MMDVMMonitor()
        with self.assertLogs("mmdvm_push", "WARNING") as logs:
            mon.process_line("M: x DMR end of voice transmission from ??? somewhere")
        self.assertIn("UNPARSED", logs.output[0])


class AuditTest(unittest.TestCase):
    def test_stale_queued_push_is_not_sent(self):
        ran = []
        old = time.monotonic() - notifier.PUSH_MAX_AGE - 1
        self.assertFalse(PushService._run_channel(lambda: ran.append(1) or True, old))
        self.assertEqual(ran, [])

    def test_failed_temp_alert_rearms(self):
        mon = mmdvm_push.MMDVMMonitor()
        mon.alerts._armed = False
        future = notifier.Future()
        future.set_result(False)
        mon._on_temp_push_done(future)
        self.assertTrue(mon.alerts.armed)

    def test_pushplus_never_downgrades_tls(self):
        seen = []
        orig = PushService.__dict__["_http_post"]
        PushService._http_post = classmethod(lambda cls, *a, **k: seen.append(k) or (False, ""))
        try:
            PushService._push_wechat({"wx_token": "x" * 12}, "t", "b")
        finally:
            PushService._http_post = orig
        self.assertIs(seen[0]["allow_insecure"], False)


class PanelExposureTest(unittest.TestCase):
    def read(self, name):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, name), encoding="utf-8") as fh:
            return fh.read()

    def test_no_link_outside_admin_and_panel_refuses_other_urls(self):
        self.assertNotIn('"$root/push_admin.php"', self.read("install.sh"))
        self.assertIn("rm -f \"$link\"", self.read("update.sh"))
        self.assertIn("'/admin/') !== 0", self.read("push_admin.php"))


class UpdateSourceTest(unittest.TestCase):
    """GitHub installs update from GitHub, Gitee installs from Gitee."""

    def setUp(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "update.sh"), encoding="utf-8") as fh:
            self.script = fh.read()
        start = self.script.index("    CUR_ORIGIN=")
        end = self.script.index('    if [ -n "$(git status --porcelain', start)
        self.snippet = self.script[start:end]

    def run_origin(self, initial=None, override=None):
        with tempfile.TemporaryDirectory() as d:
            subprocess.check_call(["git", "init", "-q"], cwd=d)
            if initial:
                subprocess.check_call(["git", "remote", "add", "origin", initial], cwd=d)
            env = dict(os.environ)
            env.pop("MMDVM_PUSH_REMOTE", None)
            if override:
                env["MMDVM_PUSH_REMOTE"] = override
            bash = (
                'ok() { :; }; warn() { :; }; err() { echo "$@" >&2; }; '
                + self.snippet
                + '\ngit config --get remote.origin.url\n'
            )
            p = subprocess.run(["bash", "-c", bash], cwd=d, env=env,
                               text=True, capture_output=True)
            return p.returncode, p.stdout, p.stderr

    def result_origin(self, initial=None, override=None):
        _, out, _ = self.run_origin(initial, override)
        lines = [l for l in out.strip().splitlines() if l]
        return lines[-1] if lines else ""

    def test_no_platform_url_hardcoded_in_updater(self):
        self.assertNotIn("github.com", self.script)
        self.assertNotIn("gitee.com", self.script)
        self.assertNotIn("已把更新源从 GitHub 切换到 Gitee", self.script)

    def test_fetch_only_origin(self):
        self.assertIn("git fetch origin --prune", self.script)
        self.assertNotIn("git fetch --all", self.script)

    def test_github_install_stays_on_github(self):
        url = "https://github.com/fnshiwu/MMDVM-Push-Notifier.git"
        self.assertEqual(self.result_origin(url), url)

    def test_gitee_install_stays_on_gitee(self):
        url = "https://gitee.com/fnshiwu/MMDVM-Push-Notifier.git"
        self.assertEqual(self.result_origin(url), url)

    def test_missing_origin_is_not_assumed(self):
        code, _, err = self.run_origin()
        self.assertNotEqual(code, 0)
        self.assertIn("origin", err)
        self.assertEqual(self.result_origin(), "")

    def test_explicit_remote_override_wins(self):
        gh = "https://github.com/fnshiwu/MMDVM-Push-Notifier.git"
        gt = "https://gitee.com/fnshiwu/MMDVM-Push-Notifier.git"
        self.assertEqual(self.result_origin(gh, override=gt), gt)
        self.assertEqual(self.result_origin(gt, override=gh), gh)

    def test_docs_and_unit_list_both_platforms(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        with open(os.path.join(root, "mmdvm_push.service"), encoding="utf-8") as fh:
            unit = fh.read()
        for url in ("https://github.com/fnshiwu/MMDVM-Push-Notifier",
                    "https://gitee.com/fnshiwu/MMDVM-Push-Notifier"):
            self.assertIn(url, unit)
            self.assertGreaterEqual(readme.count("git clone " + url + ".git"), 2)
        self.assertIn('alt="gitee star"', readme)
        self.assertIn('alt="github star"', readme)
