<h1 align="center">MMDVM-Push-Notifier　<small><a href="#cn">中文</a> | <a href="#en">English</a></small></h1>

<p align="center">
  A high-performance notification system for Pi-Star / MMDVM<br>
  专为 Pi-Star / MMDVM 设计的高性能通联与系统状态推送工具
</p>

<p align="center">
  <a href="https://gitee.com/fnshiwu/MMDVM-Push-Notifier"><img src="https://gitee.com/fnshiwu/MMDVM-Push-Notifier/badge/star.svg" alt="gitee star"></a>
  <a href="https://github.com/fnshiwu/MMDVM-Push-Notifier"><img src="https://img.shields.io/github/stars/fnshiwu/MMDVM-Push-Notifier?style=flat-square" alt="github star"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9--3.13-blue.svg?style=flat-square" alt="python"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg?style=flat-square" alt="license"></a>
</p>

---

<a id="cn"></a>
# 🇨🇳 中文

面向 Pi-Star 的长期稳定运行场景设计，已在 **Pi-Star 4.3.7（Debian 12 Bookworm）** 实机验证，并向下兼容 **Pi-Star 4.2.x（Bullseye）**。

## 📌 项目简介

**MMDVM-Push-Notifier** 是一个专为 **Pi-Star 数字语音热点** 设计的实时推送通知工具。它通过解析 `MMDVMHost` 运行日志，自动识别 **语音 / 数据通联事件**，并将结构化信息推送至多个平台。

**支持平台：**
* 📢 Telegram
* 📢 微信（PushPlus）
* 📢 飞书（Lark Webhook）

## ✨ 功能特性

### 🔔 通联推送
* 语音 / 数据通联自动识别
* 呼号、群组、时长、误码率、丢包率、RSSI 解析
* DMR Slot 1 / Slot 2 自动识别
* 多模式识别：DMR / D-Star / YSF / P25 / NXDN / M17 / POCSAG
* 最短通联时长过滤

### 🌍 呼号与地区解析
* 本地解析 `nextionUsers.csv`（无需外部 API）
* 姓名 + 地区显示（如可用）
* 国家 Emoji + 中文名称映射
* mmap + LRU Cache，高性能低占用

### 🧰 系统状态推送
* 系统启动上线通知
* IP / CPU / 内存 / 温度信息
* 硬件高温告警（可配置）

### 🧹 智能过滤
* 呼号白名单 (`focus_list`) / 黑名单 (`ignore_list`)
* 免打扰时段 (`quiet mode`)
* 重复推送抑制

### 🌐 Web 管理界面
* Pi-Star Dashboard 原生集成
* 无需手动编辑 JSON / 配置热加载即时生效
* 内置健康面板：版本、系统、日志目录/文件可读性、解析器自检、CPU/内存、日志尾部

### 🔄 在线更新
* 一键更新脚本 `update.sh`（自动备份旧版本、保留用户配置、语法检查失败自动回滚）

## 🧱 系统要求

| 项目 | 要求 |
| --- | --- |
| 系统 | Pi-Star 4.2.x (Bullseye) / 4.3.x (Bookworm) |
| Python | 3.9 - 3.13（无需 pip 安装任何第三方包） |
| PHP | 7.4 - 8.4（仅 Web 面板需要，Pi-Star 自带） |
| 服务 | 运行中的 `mmdvmhost.service` |
| 日志 | `/var/log/pi-star/MMDVM-YYYY-MM-DD.log`（可配置，自动探测） |

## 📁 项目结构

```text
MMDVM-Push-Notifier/
├── mmdvm_push.py        # 核心服务入口，日志轮询/推送/健康输出
├── alerts.py            # 告警管理和触发
├── parser.py            # 日志解析（多模式、呼号、时长、时隙、RSSI 等）
├── identity.py          # 呼号检索与缓存（呼号、姓名、地区等）
├── hardware.py          # 系统资源与温度报警（IP、内存，CPU等）
├── notifier.py          # 推送服务及重试逻辑（微信、TG、飞书等）
├── config.py            # 配置加载与校验（检验现有配置）
├── nav_link.py          # 仪表盘导航链接注入/移除
├── lib.sh               # 安装与更新脚本公共函数
├── filters.py           # 过滤策略（白/黑名单、静音时段、重复抑制等）
├── notify_fmt.py        # 推送文案格式化（中英文/i18n）
├── push_admin.php       # Web 管理面板（含健康状态只读面板）
├── install.sh           # 安装脚本（版本检测、权限组、语法检查、最小权限）
├── update.sh            # 更新脚本（备份/回滚、权限修复、健康输出）
├── uninstall.sh         # 卸载脚本（多路径清理、sudoers.d 规则清理）
├── diagnose.sh          # 诊断脚本（权限/日志/解析/网络/推送逐层检查）
├── mmdvm_push.service   # systemd 服务（systemd 252+、自动重启、资源限制）
└── tests/               # 单元测试（parser/config/filters/notify_fmt/notifier/alerts/identity/service）
```

## 🚀 安装方法

按你选择的平台安装；**更新源会沿用安装时的 `origin`**，GitHub 版从 GitHub 更新、Gitee 版从 Gitee 更新，两者互不混用。

**Gitee 版（国内推荐）**

```bash
rpi-rw
cd /home/pi-star
git clone https://gitee.com/fnshiwu/MMDVM-Push-Notifier.git
cd MMDVM-Push-Notifier
sudo bash install.sh
```

**GitHub 版**

```bash
rpi-rw
cd /home/pi-star
git clone https://github.com/fnshiwu/MMDVM-Push-Notifier.git
cd MMDVM-Push-Notifier
sudo bash install.sh
```

安装脚本会：检测 Pi-Star/Debian 版本 → 创建 `mmdvm-push` 服务用户并加入 `pi-star`/`adm` 组 → 校验 Python 语法 → 部署 Web 面板 → 写入 sudoers → 启动服务并输出健康状态。

## 🧪 测试与诊断

```bash
# 1) 推送测试（会真实发送一条消息，以服务用户身份运行）
sudo -u mmdvm-push python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --test

# 2) 健康检查（纯 JSON，适合脚本/面板调用）
sudo -u mmdvm-push python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --health

# 3) 解析器自检
sudo python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --selftest

# 4) 用真实日志行验证解析（排查「日志格式变了」最有效）
sudo python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --parse "$(grep -a 'end of' /var/log/pi-star/MMDVM-$(date -u +%F).log | tail -1)"

# 5) 一键诊断
cd /home/pi-star/MMDVM-Push-Notifier && sudo bash diagnose.sh

# 6) 单元测试（无第三方依赖）
cd /home/pi-star/MMDVM-Push-Notifier && python3 -m unittest discover -s tests -t . -v
```

`diagnose.sh` 会自动检查：服务状态、进程身份、**日志目录/日志文件对服务用户是否可读**、配置 JSON、解析器、网络、推送通道、sudoers。

## 🩺 常见问题

### 服务在跑，但一条推送都收不到
按顺序排查（`diagnose.sh` 已覆盖前三项）：

1. **服务用户读不到日志**（最常见）
   ```bash
   sudo -u mmdvm-push test -r /var/log/pi-star && echo readable || echo NOT-readable
   # 修复：
   sudo usermod -a -G pi-star mmdvm-push && sudo systemctl restart mmdvm_push
   ```
2. **日志路径/文件名不同**：查看面板「当前跟踪日志」一行；若不是你的日志文件，在面板「高级：日志目录」里填写正确目录（或 `log_dir` 留空让其自动探测）。
3. **日志格式变了**：运行 `--parse "<最后一条通联行>"`，无输出说明解析器未匹配，请把该行贴到 Issue。
4. **通道被拒**：面板点「发送测试」，失败会显示平台返回的错误摘要（Token 失效、Chat ID 错误、机器人未入群等）。
5. `sudo journalctl -u mmdvm_push -n 50 --no-pager`

### 面板打不开 / 报 500
* 确认 `php -v` 正常；访问 `http://<ip>/admin/push_admin.php`
* 若提示保存失败：系统处于只读模式，先 `rpi-rw` 或使用面板按钮（会自动申请读写）
* 导航链接未出现属于正常现象（新版 Pi-Star 的 `admin/index.php` 结构变化时会跳过注入），直接访问上面的地址即可

### 面板显示「最近推送失败 N 次」
服务每次投递失败都会在运行日志里写一行 `PUSH_FAILED`，面板统计的是最近 64 KB 日志里的失败条数。
```bash
grep -a PUSH_FAILED /var/log/pi-star/mmdvm_push.log | tail -5
```
常见原因：Token 失效、Chat ID 填的是用户名而不是数字 ID、飞书机器人被移出群。失败后去重记录会被释放，同一通联的后续日志行还会再试一次。

### 日志里出现 TLS / certificate 相关错误
飞书、Telegram、PushPlus 三个渠道**均禁止 TLS 降级**，所以这类错误会直接失败而不是悄悄降级。
```bash
sudo apt install --reinstall ca-certificates    # 修复 CA 证书库后重启服务
sudo systemctl restart mmdvm_push
```
需要说明的是：这是有意的取舍 —— 与其在不校验证书的连接上把 bot token 送出去，不如明确失败并告诉你来修证书。

### 温度在阈值附近反复推送
v3.6.1 起高温告警带迟滞：越过阈值只报一次，回落到「阈值 − `temp_hysteresis`（默认 3.0）」以下才重新触发。可在 `/etc/mmdvm_push.json` 里调 `temp_hysteresis`。

### 更新后仍无推送
```bash
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash update.sh          # 会自动备份、检查语法、失败回滚
sudo bash diagnose.sh
```

## 🌐 Web 管理界面

* **访问地址 / Access:** `http://pi-star.local/admin/push_admin.php`
* **配置文件 / Configuration:** `/etc/mmdvm_push.json`
* *提示：配置修改后自动生效，无需重启服务。*

## 🔄 在线更新

⚠️ **请勿重复运行 `install.sh` 进行升级！** 使用 `update.sh`（会备份旧版本并保留配置）。

```bash
rpi-rw
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash update.sh
```

## 🛑 卸载

```bash
rpi-rw
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash uninstall.sh
```

## 🧠 设计说明

* mmap + regex based log parsing（单条正则 + 模式识别，优先性能）
* ThreadPool + semaphore controlled concurrency
* Hot-reload configuration design
* 日志轮转/截断/inode 变化检测，跨天自动切换
* 去重按 `(呼号, 目标)` 记录，A-B-A 交替不会再重复推送；投递失败会释放该记录
* 推送队列有上限（`PUSH_MAX_QUEUE=16`）＋ 单渠道总耗时预算（`PUSH_TIME_BUDGET=25s`），网络长时间中断只丢新通知，不拖垮进程
* 只读根文件系统友好：运行期只读配置，写入失败自动降级到 `/tmp`
* Deep integration with Pi-Star filesystem and permission model

## 📡 作者 | Author

* Callsign: **BA4SMQ**
* QTH: Jiangsu Funing, China



<a id="en"></a>
# 🇬🇧 English

Designed for long-term, unattended operation on Pi-Star systems. Validated on **Pi-Star 4.3.7 (Debian 12 Bookworm)** and still compatible with **Pi-Star 4.2.x (Bullseye)**.

## 📌 Project Overview

**MMDVM-Push-Notifier** is a real-time notification system designed specifically for **Pi-Star based MMDVM hotspots**. It monitors `MMDVMHost` logs and sends structured notifications for **voice and data transmissions**.

**Supported Platforms:**
* 📢 Telegram
* 📢 WeChat (PushPlus)
* 📢 Feishu (Lark Webhook)

## ✨ Features

### 🔔 QSO Notifications
* Automatic detection of voice and data transmissions
* Callsign, talkgroup, duration, BER, packet loss, RSSI parsing
* Automatic DMR Slot 1 / Slot 2 detection
* Multi-mode parsing: DMR / D-Star / YSF / P25 / NXDN / M17 / POCSAG
* Minimum transmission duration filter

### 🌍 Callsign & Location Lookup
* Local `nextionUsers.csv` lookup — no external API
* Name and location display when available
* Country emoji with Chinese localization
* High performance via mmap + LRU cache

### 🧰 System Status Notifications
* Boot / online notification
* IP, CPU, memory and temperature reporting
* Configurable high temperature alerts

### 🧹 Smart Filtering
* Callsign whitelist (`focus_list`) / blacklist (`ignore_list`)
* Quiet mode
* Configurable duplicate suppression

### 🌐 Web Admin Panel
* Native Pi-Star dashboard integration
* No manual JSON editing, hot-reload support
* Built-in health panel: version, system, log directory/file readability, parser self-test, CPU/memory, log tail

### 🔄 Online Update
* One-command `update.sh` (automatic backup, preserves user config, auto-rollback on syntax check failure)

## 🧱 Requirements

| Item | Requirement |
| --- | --- |
| OS | Pi-Star 4.2.x (Bullseye) / 4.3.x (Bookworm) |
| Python | 3.9 - 3.13 (no third-party pip packages) |
| PHP | 7.4 - 8.4 (Web panel only, bundled with Pi-Star) |
| Service | Running `mmdvmhost.service` |
| Log | `/var/log/pi-star/MMDVM-YYYY-MM-DD.log` (configurable, auto-detected) |

## 📁 Project Structure

```text
MMDVM-Push-Notifier/
├── mmdvm_push.py        # core service: log tailing / push / health output
├── alerts.py            # alert management and triggering
├── parser.py            # log parsing (multi-mode, callsign, duration, slot, RSSI...)
├── identity.py          # callsign lookup and cache (callsign, name, location...)
├── hardware.py          # system resources and temperature alerts (IP, memory, CPU...)
├── notifier.py          # push service and retry logic (Telegram, PushPlus, Feishu...)
├── config.py            # configuration loading and validation
├── nav_link.py          # inject/remove the dashboard menu link
├── lib.sh               # helpers shared by installer and updater
├── filters.py           # filtering policies (whitelist/blacklist, quiet hours, dedup...)
├── notify_fmt.py        # push message formatting (i18n)
├── push_admin.php       # Web admin panel (with read-only health view)
├── install.sh           # installer (version detection, groups, syntax check, least privilege)
├── update.sh            # updater (backup/rollback, permission fix, health output)
├── uninstall.sh         # uninstaller (multi-path cleanup, sudoers.d cleanup)
├── diagnose.sh          # diagnostic (permissions / logs / parsing / network / push)
├── mmdvm_push.service   # systemd unit (systemd 252+, auto-restart, resource limits)
└── tests/               # unit tests (parser/config/filters/notify_fmt/notifier/alerts/identity/service)
```

## 🚀 Installation

Choose the platform you want to install from; **the updater keeps the `origin` used at install time**, so GitHub installs update from GitHub and Gitee installs update from Gitee — the two are never mixed.

**Gitee (recommended in mainland China)**

```bash
rpi-rw
cd /home/pi-star
git clone https://gitee.com/fnshiwu/MMDVM-Push-Notifier.git
cd MMDVM-Push-Notifier
sudo bash install.sh
```

**GitHub**

```bash
rpi-rw
cd /home/pi-star
git clone https://github.com/fnshiwu/MMDVM-Push-Notifier.git
cd MMDVM-Push-Notifier
sudo bash install.sh
```

The installer detects the Pi-Star/Debian version → creates the `mmdvm-push` service user and adds it to the `pi-star`/`adm` groups → validates Python syntax → deploys the Web panel → writes sudoers → starts the service and prints health status.

## 🧪 Testing & Diagnostics

```bash
# 1) Push test (sends a real message as the service user)
sudo -u mmdvm-push python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --test

# 2) Health check (pure JSON, suitable for scripts/panels)
sudo -u mmdvm-push python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --health

# 3) Parser self-test
sudo python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --selftest

# 4) Verify parsing with a real log line (best way to debug "log format changed")
sudo python3 /home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py --parse "$(grep -a 'end of' /var/log/pi-star/MMDVM-$(date -u +%F).log | tail -1)"

# 5) One-click diagnostics
cd /home/pi-star/MMDVM-Push-Notifier && sudo bash diagnose.sh

# 6) Unit tests (no third-party dependencies)
cd /home/pi-star/MMDVM-Push-Notifier && python3 -m unittest discover -s tests -t . -v
```

`diagnose.sh` checks: service status, process identity, **log directory/file readability for the service user**, configuration JSON, parser, network, push channels, sudoers.

## 🩺 Troubleshooting

### Service is running but no pushes arrive
Check in order (the first three are covered by `diagnose.sh`):

1. **Service user cannot read logs** (most common)
   ```bash
   sudo -u mmdvm-push test -r /var/log/pi-star && echo readable || echo NOT-readable
   # Fix:
   sudo usermod -a -G pi-star mmdvm-push && sudo systemctl restart mmdvm_push
   ```
2. **Different log path/filename**: check the "currently tailing" line in the panel; if it is not your log, set the correct directory in "Advanced: log directory" (or leave `log_dir` empty for auto-detection).
3. **Log format changed**: run `--parse "<last QSO line>"`; no output means the parser did not match — please post that line in an Issue.
4. **Channel rejected**: click "Send test" in the panel; failures show the platform's error summary (bad token, wrong chat id, bot removed from group, etc.).
5. `sudo journalctl -u mmdvm_push -n 50 --no-pager`

### Panel won't open / HTTP 500
* Confirm `php -v` works; visit `http://<ip>/admin/push_admin.php`
* If saving fails: the filesystem is read-only — run `rpi-rw` first or use the panel button (it requests read/write automatically)
* A missing nav link is expected on some Pi-Star versions where `admin/index.php` layout changed (injection is skipped) — open the address above directly

### Panel shows "Recent push failures: N"
Every failed delivery writes a `PUSH_FAILED` line to the runtime log; the panel counts entries in the last 64 KB.
```bash
grep -a PUSH_FAILED /var/log/pi-star/mmdvm_push.log | tail -5
```
Common causes: expired token, chat id is a username instead of the numeric id, Feishu bot removed from the group. After a failure the dedup entry is released, so subsequent lines for the same QSO are retried.

### TLS / certificate errors in the log
Feishu, Telegram and PushPlus **never** downgrade TLS, so certificate errors fail explicitly.
```bash
sudo apt install --reinstall ca-certificates    # repair CA store, then restart
sudo systemctl restart mmdvm_push
```
This is a deliberate trade-off: better to fail loudly than send a bot token over an unverified connection.

### Temperature alerts fire repeatedly near the threshold
Since v3.6.1, high-temperature alerts have hysteresis: it fires once when crossing the threshold and re-arms only after dropping below `threshold − temp_hysteresis` (default 3.0). Tune `temp_hysteresis` in `/etc/mmdvm_push.json`.

### Still no pushes after an update
```bash
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash update.sh          # backs up, checks syntax, rolls back on failure
sudo bash diagnose.sh
```

## 🌐 Web Interface

* **Access:** `http://pi-star.local/admin/push_admin.php`
* **Configuration:** `/etc/mmdvm_push.json`
* *Tip: configuration changes take effect automatically; no service restart needed.*

## 🔄 Updating

⚠️ **Do not run `install.sh` again to upgrade!** Use `update.sh` (it backs up the old version and preserves configuration).

```bash
rpi-rw
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash update.sh
```

## 🛑 Uninstall

```bash
rpi-rw
cd /home/pi-star/MMDVM-Push-Notifier
sudo bash uninstall.sh
```

## 🧠 Design Notes

* mmap + regex based log parsing (single regex + mode detection, performance first)
* ThreadPool + semaphore controlled concurrency
* Hot-reload configuration design
* Log rotation / truncation / inode change detection, automatic rollover across days
* Deduplication keyed by `(callsign, target)` so A-B-A alternation does not re-notify; failed delivery releases the entry
* Bounded push queue (`PUSH_MAX_QUEUE=16`) + per-channel time budget (`PUSH_TIME_BUDGET=25s`): long outages drop new notifications instead of crashing the process
* Read-only root filesystem friendly: runtime reads config only, writes fall back to `/tmp`
* Deep integration with the Pi-Star filesystem and permission model

## 📡 Author

* Callsign: **BA4SMQ**
* QTH: Jiangsu Funing, China

---


