#!/bin/bash
# Shared helpers sourced by install.sh and update.sh | 安装与更新脚本公共函数
# Callers set INSTALL_DIR, SERVICE and SUDO_D before using them.

RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; NC=$'\033[0m'
ok()   { echo "${GRN}✓${NC} $*"; }
warn() { echo "${YLW}⚠${NC} $*"; }
err()  { echo "${RED}✗${NC} $*"; }

REQ_FILES="mmdvm_push.py parser.py filters.py notify_fmt.py identity.py hardware.py notifier.py config.py alerts.py nav_link.py lib.sh push_admin.php mmdvm_push.service"

# Restore read-only root on EVERY exit path (including early failures such as
# a missing file or a Python syntax error), not only on the success path.
# 任何退出路径都恢复只读根分区（含中途失败），避免把 Pi-Star 留在 rw 状态。
restore_root_ro() {
    trap - EXIT
    for cmd_path in /usr/local/sbin/rpi-ro /usr/local/bin/rpi-ro /usr/bin/rpi-ro; do
        if [ -x "$cmd_path" ]; then
            "$cmd_path"
            return 0
        fi
    done
    if [ "$ROOT_RW_BY_US" -eq 1 ]; then
        mount -o remount,ro / 2>/dev/null || \
            warn "无法恢复根分区只读，请手动执行: mount -o remount,ro /"
    fi
}
# Remount / read-write and guarantee it is restored on every exit path
# 切换根分区读写，任何退出路径都恢复
root_rw_begin() {
    ROOT_RW_BY_US=0
    if mount -o remount,rw / 2>/dev/null; then
        ROOT_RW_BY_US=1
    fi
    for cmd_path in /usr/local/sbin/rpi-rw /usr/local/bin/rpi-rw /usr/bin/rpi-rw; do
        [ -x "$cmd_path" ] && { "$cmd_path"; break; }
    done
    trap restore_root_ro EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
}

# Create the service account and add the log-reading groups. www-data is
# deliberately NOT added: the daemon never needs the web server's group.
# 创建服务用户并加入读日志所需的组；故意不加 www-data（最小权限）。
ensure_service_user() {
    if ! id -u mmdvm-push >/dev/null 2>&1; then
        useradd -r -s /usr/sbin/nologin -U mmdvm-push || { err "创建服务用户失败"; return 1; }
        ok "已创建服务用户 mmdvm-push"
    fi
    for grp in pi-star adm; do
        if getent group "$grp" >/dev/null 2>&1; then
            if usermod -a -G "$grp" mmdvm-push; then
                ok "服务用户已加入 $grp 组"
            else
                warn "加入 $grp 组失败（可能导致读不到日志）"
            fi
        fi
    done
}

# Prints the missing files; non-zero when any | 输出缺失文件
missing_files() {
    local f missing=""
    for f in $REQ_FILES; do
        [ -f "$f" ] || missing="$missing $f"
    done
    echo "$missing"
    [ -z "$missing" ]
}

# Syntax-check every *.py in the current directory | 语法检查
check_python_syntax() {
    local f out
    for f in ./*.py; do
        if ! out=$(python3 -m py_compile "$f" 2>&1); then
            echo "$out"
            err "$f 语法错误"
            return 1
        fi
    done
    rm -rf ./__pycache__
}

# Old versions linked the panel outside /admin/, where no password applies
# 旧版本在 /admin/ 之外建过链接，那里没有密码保护
remove_legacy_links() {
    local link
    for link in /var/www/dashboard/push_admin.php /var/www/html/push_admin.php /var/www/push_admin.php; do
        [ -L "$link" ] && rm -f "$link"
    done
}

# Create a default config from config.py when none exists | 无配置时写入默认值
write_default_config() {
    local content
    content=$(python3 "$INSTALL_DIR/config.py" --print-default cn) || return 1
    echo "$content" > "$1"
}

fix_config_permissions() {
    chown mmdvm-push:www-data "$1" 2>/dev/null || chown mmdvm-push:mmdvm-push "$1"
    chmod 664 "$1"
}

# NOTE: the python3 rules are scoped to (mmdvm-push) and to an explicit argument,
# so the web server can read the service's own view of the world without gaining
# a blanket "run this script as root" right.
# 注意：python3 规则限定为以 mmdvm-push 身份、且必须带明确参数，Web 端因此能拿到
# 服务自身的视角，却不会获得“以 root 任意运行该脚本”的权限。
write_sudoers() {
    cat > "$SUDO_D" <<EOF
# MMDVM-Push-Notifier - web admin privileges (Pi-Star 4.2.x - 4.3.x)
www-data ALL=(root) NOPASSWD: /bin/systemctl start $SERVICE, /bin/systemctl stop $SERVICE, /bin/systemctl restart $SERVICE, /bin/systemctl status $SERVICE, /bin/systemctl is-active $SERVICE, /bin/systemctl is-enabled $SERVICE
www-data ALL=(root) NOPASSWD: /usr/bin/systemctl start $SERVICE, /usr/bin/systemctl stop $SERVICE, /usr/bin/systemctl restart $SERVICE, /usr/bin/systemctl status $SERVICE, /usr/bin/systemctl is-active $SERVICE, /usr/bin/systemctl is-enabled $SERVICE
www-data ALL=(root) NOPASSWD: /usr/local/sbin/rpi-rw, /usr/local/sbin/rpi-ro, /usr/local/bin/rpi-rw, /usr/local/bin/rpi-ro, /usr/bin/rpi-rw, /usr/bin/rpi-ro
www-data ALL=(root) NOPASSWD: /bin/mount -o remount\,rw /, /bin/mount -o remount\,ro /, /usr/bin/mount -o remount\,rw /, /usr/bin/mount -o remount\,ro /
www-data ALL=(mmdvm-push) NOPASSWD: /usr/bin/python3 $INSTALL_DIR/mmdvm_push.py --health
www-data ALL=(mmdvm-push) NOPASSWD: /usr/bin/python3 $INSTALL_DIR/mmdvm_push.py --test
www-data ALL=(root) NOPASSWD: $INSTALL_DIR/update.sh
EOF
    chmod 440 "$SUDO_D"
    if visudo -cf "$SUDO_D" >/dev/null 2>&1; then
        ok "sudoers 校验通过"
    else
        err "sudoers 校验失败，已移除该文件"
        rm -f "$SUDO_D"
    fi
}

# Signed webhooks (Feishu) reject a timestamp more than one hour away from the
# server clock. Pi-Star has no RTC, so without NTP a cold boot starts with a
# stale date and startup pushes fail with code 19021.
# 签名型 Webhook（飞书）会拒绝与服务器时间差超过一小时的时间戳。Pi-Star 无 RTC，
# 不开 NTP 时冷启动日期是旧的，启动推送会以 19021 失败。
enable_ntp() {
    if command -v timedatectl >/dev/null 2>&1; then
        if timedatectl set-ntp true 2>/dev/null; then
            ok "已启用 systemd 时间同步（timedatectl set-ntp true）"
        else
            warn "timedatectl set-ntp true 失败，尝试直接启用 systemd-timesyncd"
        fi
    fi
    if [ -d /run/systemd/system ]; then
        # systemd-timesyncd is a static unit: enable + start is safe and idempotent.
        # 静态单元，enable + start 幂等，可重复执行。
        if systemctl enable --now systemd-timesyncd.service >/dev/null 2>&1; then
            ok "systemd-timesyncd 已启用并启动"
        else
            warn "systemd-timesyncd 未能启动（系统可能使用 chrony/ntpsec，或该机未装时间同步服务）"
        fi
    fi
    if command -v timedatectl >/dev/null 2>&1; then
        SYNC_STATE=$(timedatectl show -p SystemClockSynchronized --value 2>/dev/null || echo "unknown")
        case "$SYNC_STATE" in
            yes) ok "系统时钟已同步" ;;
            *)   warn "系统时钟尚未同步（通常是刚启动、NTP 仍在校正）；服务会等待约 60 秒并用服务器时间重签" ;;
        esac
    fi
}
