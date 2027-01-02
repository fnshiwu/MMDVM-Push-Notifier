#!/bin/bash
# MMDVM-Push-Notifier installer
# Target: Pi-Star 4.2.x (Bullseye) / 4.3.x (Bookworm) - MMDVMHost
# 安装脚本：自动识别 Pi-Star / Debian 版本，配置最小权限、systemd、Web 管理页
set -o pipefail

if [ "$EUID" -ne 0 ]; then
    echo "请使用 sudo 运行此脚本: sudo bash install.sh"
    exit 1
fi

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
INSTALL_DIR="/home/pi-star/MMDVM-Push-Notifier"
SERVICE="mmdvm_push.service"
SUDO_D="/etc/sudoers.d/mmdvm-push-web"
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh" || { echo "缺少 lib.sh"; exit 1; }

# =========================
# Version detection | 版本检测
# =========================
PISTAR_VER="unknown"
if [ -f /etc/pistar-release ]; then
    PISTAR_VER=$(sed -nE 's/^[[:space:]]*Version[[:space:]]*=[[:space:]]*"?([0-9][^"[:space:]]*).*/\1/p' /etc/pistar-release 2>/dev/null | head -1)
    [ -n "$PISTAR_VER" ] || PISTAR_VER="unknown"
fi
DEBIAN_VER=$(cat /etc/debian_version 2>/dev/null || echo "unknown")
PY_VER=$(python3 --version 2>&1 || echo "python3 missing")
PHP_VER=$(php -r 'echo PHP_VERSION;' 2>/dev/null || echo "php missing")

echo "=========================================="
echo " MMDVM-Push-Notifier Installer"
echo " Pi-Star : $PISTAR_VER"
echo " Debian  : $DEBIAN_VER"
echo " Python  : $PY_VER"
echo " PHP     : $PHP_VER"
echo "=========================================="

# =========================
# 1) Read-write root | 切换根分区读写
# =========================
echo "1. 申请磁盘写入权限..."
root_rw_begin
mount -o remount,size=32M /run 2>/dev/null

# =========================
# 2) Directories, user, groups | 目录、服务用户、权限组
# =========================
echo "2. 创建目录与服务用户..."
mkdir -p "$INSTALL_DIR"
# If installing from another checkout, copy the files over | 支持从其他目录安装
if [ "$SCRIPT_DIR" != "$INSTALL_DIR" ]; then
    cp -f "$SCRIPT_DIR"/*.py "$SCRIPT_DIR"/*.sh "$SCRIPT_DIR"/*.php "$SCRIPT_DIR"/*.service "$INSTALL_DIR"/ 2>/dev/null
    [ -d "$SCRIPT_DIR/tests" ] && cp -rf "$SCRIPT_DIR/tests" "$INSTALL_DIR"/ 2>/dev/null
fi
cd "$INSTALL_DIR" || { err "无法进入 $INSTALL_DIR"; exit 1; }

ensure_service_user || exit 1

# 代码归 root：update.sh 以 root 执行，服务账号不得改写
chown -R root:root "$INSTALL_DIR" || warn "安装目录属主修正失败"
chmod -R 755 "$INSTALL_DIR" || warn "安装目录权限修正失败"

# =========================
# 3) Required files | 必要文件检查
# =========================
echo "3. 检查必要文件..."
if ! MISSING=$(missing_files); then
    err "缺少必要文件:$MISSING"
    exit 1
fi
ok "文件完整"

# =========================
# 4) Python syntax check | 语法检查（提前暴露问题）
# =========================
echo "4. 检查 Python 语法..."
check_python_syntax || exit 1
ok "Python 语法正常"

# =========================
# 5) Config | 配置文件
# =========================
echo "5. 初始化配置文件..."
CONFIG_FILE="/etc/mmdvm_push.json"
if [ ! -f "$CONFIG_FILE" ]; then
    write_default_config "$CONFIG_FILE" || { err "写入默认配置失败"; exit 1; }
    ok "已创建默认配置"
else
    ok "保留现有配置"
fi
fix_config_permissions "$CONFIG_FILE"

# =========================
# 6) Log directories | 日志目录权限
# =========================
echo "6. 检查日志目录权限..."
if [ -d /var/log/pi-star ]; then
    chmod 755 /var/log/pi-star 2>/dev/null
    # Pre-create the app log with the service owner: the directory itself stays
    # root-owned (0755) on Pi-Star, but the file must be writable by mmdvm-push.
    touch /var/log/pi-star/mmdvm_push.log 2>/dev/null
    chown mmdvm-push:mmdvm-push /var/log/pi-star/mmdvm_push.log 2>/dev/null
    chmod 664 /var/log/pi-star/mmdvm_push.log 2>/dev/null
    if sudo -u mmdvm-push test -r /var/log/pi-star 2>/dev/null; then
        ok "服务用户可读 /var/log/pi-star"
    else
        warn "服务用户无法读取 /var/log/pi-star，已尝试加入 pi-star 组，如仍失败请检查目录权限"
    fi
    LATEST_LOG=$(ls -t /var/log/pi-star/MMDVM-*.log 2>/dev/null | head -1)
    if [ -n "$LATEST_LOG" ]; then
        ok "发现 MMDVM 日志: $LATEST_LOG"
    else
        warn "暂未发现 MMDVM-*.log（MMDVMHost 尚未写入或日志路径不同）"
    fi
else
    warn "/var/log/pi-star 不存在，请确认 MMDVMHost 已安装"
fi

# =========================
# 7) Web admin | 部署 Web 管理页
# =========================
echo "7. 部署 Web 管理页面..."
WEB_ROOTS=""
for root in /var/www/dashboard /var/www/html /var/www; do
    [ -d "$root" ] && WEB_ROOTS="$WEB_ROOTS $root"
done
if [ -z "$WEB_ROOTS" ]; then
    warn "未找到 Web 根目录，跳过 Web 部署"
else
    for root in $WEB_ROOTS; do
        mkdir -p "$root/admin" 2>/dev/null
        ln -sf "$INSTALL_DIR/push_admin.php" "$root/admin/push_admin.php"
        ok "已链接 $root/admin/push_admin.php"
    done
fi
remove_legacy_links
chmod 644 "$INSTALL_DIR/push_admin.php"

# Add a menu entry without breaking the dashboard | 谨慎注入导航链接
# Pi-Star 4.3.x: admin/index.php may be a 12-byte `../index.php` stub, while the
# real menu lives in the dashboard root index.php. Different builds put the menu
# in different files, so handle every candidate. Never insert an `echo` into a
# PHP comment block: a docblock line mentioning configure.php looks like a valid
# anchor but the generated link would never be rendered.
# Pi-Star 4.3.x：真正的菜单可能在任一候选文件中；必须跳过 PHP 注释里的伪锚点，
# 否则注入的 echo 永远不执行，页面上依然看不到按钮。
ADMIN_INDEXES=""
for candidate in /var/www/dashboard/index.php /var/www/html/index.php /var/www/index.php /var/www/dashboard/admin/index.php; do
    [ -f "$candidate" ] && ADMIN_INDEXES="$ADMIN_INDEXES $candidate"
done
if [ -n "$ADMIN_INDEXES" ]; then
    for idx in $ADMIN_INDEXES; do
        cp "$idx" "$idx.bak_pushnav" 2>/dev/null
    done
    python3 -B "$INSTALL_DIR/nav_link.py" inject $ADMIN_INDEXES
    for idx in $ADMIN_INDEXES; do
        chown www-data:www-data "$idx" 2>/dev/null
        chmod 664 "$idx" 2>/dev/null
    done
else
    warn "未找到可注入导航的 index.php，请手动添加链接"
fi

# =========================
# 8) sudoers | Web 端免密控制
# =========================
echo "8. 配置 Web 端 sudoers..."
write_sudoers

# =========================
# 8.5) Time synchronisation | 系统时间同步
# =========================
echo "8.5. 配置系统时间同步（NTP）..."
enable_ntp

# =========================
# 9) systemd | 服务安装
# =========================
echo "9. 安装 systemd 服务..."
if ! install -m 644 "$INSTALL_DIR/mmdvm_push.service" /etc/systemd/system/mmdvm_push.service; then
    err "systemd 单元安装失败"
    exit 1
fi
systemctl daemon-reload || warn "daemon-reload 失败"
systemctl enable mmdvm_push.service >/dev/null 2>&1
systemctl restart mmdvm_push.service
sleep 2

if systemctl is-active --quiet mmdvm_push.service; then
    ok "服务已启动"
else
    err "服务启动失败，最近日志如下："
    journalctl -u mmdvm_push.service -n 20 --no-pager 2>/dev/null || true
    echo "也可查看: /var/log/pi-star/mmdvm_push.log"
fi

chmod +x "$INSTALL_DIR/update.sh" "$INSTALL_DIR/uninstall.sh" "$INSTALL_DIR/diagnose.sh" 2>/dev/null

# =========================
# 10) Summary | 安装汇总
# =========================
ACTUAL_VER=$(python3 "$INSTALL_DIR/mmdvm_push.py" --version 2>/dev/null || echo "unknown")
IPADDR=$(hostname -I 2>/dev/null | awk '{print $1}')

echo "--------------------------------------------------------"
echo "✅ 安装完成 ($ACTUAL_VER)"
echo "--------------------------------------------------------"
echo "🌐 Web 管理:  http://$IPADDR/admin/push_admin.php"
echo "⚙️  配置文件:  $CONFIG_FILE"
echo "📂 运行日志:  /var/log/pi-star/mmdvm_push.log"
echo "🧪 测试推送:  sudo python3 $INSTALL_DIR/mmdvm_push.py --test"
echo "🩺 健康检查:  sudo python3 $INSTALL_DIR/mmdvm_push.py --health"
echo "🔍 一键诊断:  cd $INSTALL_DIR && sudo bash diagnose.sh"
echo "--------------------------------------------------------"

HEALTH=$(python3 "$INSTALL_DIR/mmdvm_push.py" --health 2>/dev/null)
[ -n "$HEALTH" ] && echo "健康状态: $HEALTH"

# Root filesystem is restored to read-only by the EXIT trap above | 由 EXIT trap 统一恢复只读
exit 0
