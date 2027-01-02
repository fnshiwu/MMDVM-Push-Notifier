#!/bin/bash
# MMDVM-Push-Notifier updater
# Pulls the latest code (config is preserved), refreshes service + sudoers, restarts.
# 一键更新：拉取最新代码、保留配置、刷新服务与权限、重启并输出健康状态
set -o pipefail

INSTALL_DIR="/home/pi-star/MMDVM-Push-Notifier"
# 更新源沿用安装时的 origin（GitHub 版走 GitHub、Gitee 版走 Gitee，互不混用）；
# 不预设任何平台默认源，仅在显式设置 MMDVM_PUSH_REMOTE 时才覆盖。
# Update source keeps the origin used at install time (GitHub installs stay on
# GitHub, Gitee installs stay on Gitee); no platform default is assumed, only
# an explicit MMDVM_PUSH_REMOTE override changes it.
BRANCH="${MMDVM_PUSH_BRANCH:-main}"
BACKUP_ROOT="/home/pi-star"
BACKUP_KEEP=2
BACKUP_DIR="${MMDVM_PUSH_BACKUP_DIR:-}"  # set only when code is about to change
CONFIG_FILE="/etc/mmdvm_push.json"
SUDO_D="/etc/sudoers.d/mmdvm-push-web"
SERVICE="mmdvm_push.service"
# shellcheck source=lib.sh
. "$(cd "$(dirname "$0")" && pwd)/lib.sh" || { echo "缺少 lib.sh"; exit 1; }

echo "--- MMDVM-Push-Notifier 更新流程开始 ---"

if [ "$EUID" -ne 0 ]; then
    err "请使用 sudo 运行: sudo bash update.sh"
    exit 1
fi

# =========================
# 1) Read-write root | 切换读写
# =========================
root_rw_begin

cd "$INSTALL_DIR" || { err "无法进入 $INSTALL_DIR"; exit 1; }

# Root must own the tree before git runs here as root (old installs: mmdvm-push)
# 以 root 运行 git 之前先收回属主（旧版本属主为服务账号）
chown -R root:root "$INSTALL_DIR" && chmod -R go-w "$INSTALL_DIR" || { err "无法修正安装目录属主"; exit 1; }

# =========================
# 2) Backup helpers | 备份函数
# =========================
# Called only right before code is replaced, so a failed fetch leaves nothing
# behind. An identical backup of the same commit is reused.
# 仅在即将覆盖代码时备份（拉取失败不产生备份）；同一版本内容相同则复用。
backup_code() {
    local sha="$1" dir f same
    for dir in "$BACKUP_ROOT"/mmdvm-push-backup-*-"$sha"; do
        [ -d "$dir" ] || continue
        same=1
        for f in ./*.py ./*.sh ./*.php ./*.service; do
            [ -f "$f" ] || continue
            cmp -s "$f" "$dir/${f#./}" || { same=0; break; }
        done
        if [ "$same" -eq 1 ]; then
            BACKUP_DIR="$dir"
            ok "沿用已有备份 $BACKUP_DIR"
            return 0
        fi
    done
    BACKUP_DIR="$BACKUP_ROOT/mmdvm-push-backup-$(date +%Y%m%d-%H%M%S)-$sha"
    mkdir -p "$BACKUP_DIR" || { err "无法创建备份目录 $BACKUP_DIR"; exit 1; }
    if cp -f ./*.py ./*.sh ./*.php ./*.service "$BACKUP_DIR"/ 2>/dev/null; then
        ok "旧版本已备份到 $BACKUP_DIR"
    else
        warn "部分文件备份失败，继续（git 回滚仍可用）"
    fi
}

# Keep the newest BACKUP_KEEP (names sort by timestamp) | 只保留最近几份
prune_backups() {
    local dirs=() i
    for i in "$BACKUP_ROOT"/mmdvm-push-backup-[0-9]*; do
        [ -d "$i" ] && dirs+=("$i")
    done
    for ((i = 0; i < ${#dirs[@]} - BACKUP_KEEP; i++)); do
        rm -rf -- "${dirs[$i]}"
    done
}

# =========================
# 3) Git sync | 同步代码
# =========================
PREV_SHA=""
IS_GIT=0
if [ -d .git ]; then
    IS_GIT=1
    git config --global --add safe.directory "$INSTALL_DIR" 2>/dev/null
    PREV_SHA="${MMDVM_PUSH_PREV_SHA:-$(git rev-parse HEAD 2>/dev/null)}"
    # Keep each install on its own update source: never rewrite GitHub to Gitee
    # or vice versa, and never assume a default platform when origin is missing.
    # 各自沿用安装时的更新源，不把 GitHub 与 Gitee 混用；无 origin 时不擅自
    # 指定任何平台，仅显式设置 MMDVM_PUSH_REMOTE 时才覆盖。
    CUR_ORIGIN=$(git config --get remote.origin.url 2>/dev/null || true)
    if [ -n "$MMDVM_PUSH_REMOTE" ]; then
        if [ -z "$CUR_ORIGIN" ]; then
            git remote add origin "$MMDVM_PUSH_REMOTE" 2>/dev/null || warn "无法添加 origin，将继续使用现有远端"
        elif [ "$CUR_ORIGIN" != "$MMDVM_PUSH_REMOTE" ]; then
            git remote set-url origin "$MMDVM_PUSH_REMOTE" 2>/dev/null || warn "覆盖更新源失败，将继续使用原地址"
        fi
    elif [ -z "$CUR_ORIGIN" ]; then
        err "仓库没有设置 origin 更新源，请重新 git clone 或显式设置 MMDVM_PUSH_REMOTE"
        exit 1
    else
        ok "更新源沿用安装时的 origin（不切换 GitHub/Gitee）"
    fi
    DIRTY=""
    git config core.fileMode false 2>/dev/null  # chmod +x is not a local change
    if [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ]; then
        DIRTY=1
    fi
    echo "正在拉取 origin/$BRANCH ..."
    if ! git fetch origin --prune 2>/dev/null; then
        err "git 拉取失败（请检查网络 / DNS / 代理），旧代码保持不动"
        exit 1
    fi
    # Optional: when a trusted public key is installed, only signed commits are accepted
    # 可选：放置受信公钥后，只接受签名通过的提交
    SIGNERS="/etc/mmdvm_push_signers.asc"
    if [ -f "$SIGNERS" ]; then
        GPG_TMP=$(mktemp -d)
        if GNUPGHOME="$GPG_TMP" gpg --batch --quiet --import "$SIGNERS" \
            && GNUPGHOME="$GPG_TMP" git verify-commit "origin/$BRANCH"; then
            rm -rf "$GPG_TMP"
            ok "签名校验通过"
        else
            rm -rf "$GPG_TMP"
            err "origin/$BRANCH 签名校验失败，拒绝更新"
            exit 1
        fi
    fi
    if [ -n "$DIRTY" ] || [ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$BRANCH")" ]; then
        backup_code "$(git rev-parse --short=7 HEAD)"
        [ -n "$DIRTY" ] && warn "工作区有本地改动，将被 git reset 丢弃（备份在 $BACKUP_DIR）"
    else
        ok "已是最新版本，无需备份"
    fi
    if git reset --hard "origin/$BRANCH" 2>/dev/null; then
        ok "已同步到 $(git rev-parse --short HEAD)（原版本 ${PREV_SHA:0:7}）"
    else
        err "git 同步失败，旧代码保持不动"
        exit 1
    fi
    # Continue with the new updater so its fixes apply now | 用新版脚本继续执行
    if [ -z "${MMDVM_PUSH_REEXEC:-}" ] && ! git diff --quiet "$PREV_SHA" HEAD -- update.sh lib.sh; then
        MMDVM_PUSH_REEXEC=1 MMDVM_PUSH_PREV_SHA="$PREV_SHA" MMDVM_PUSH_BACKUP_DIR="$BACKUP_DIR" exec bash "$INSTALL_DIR/update.sh"
    fi
else
    warn "当前目录不是 git 仓库，跳过代码同步（仅刷新权限与服务）"
fi

# =========================
# Rollback helpers | 回滚
# =========================
ROLLED_BACK=0
restore_from_backup() {
    [ -n "$BACKUP_DIR" ] || { warn "本次未改动代码，无需从备份恢复"; return; }
    cp -f "$BACKUP_DIR"/*.py "$INSTALL_DIR"/ 2>/dev/null
    cp -f "$BACKUP_DIR"/*.sh "$INSTALL_DIR"/ 2>/dev/null
    cp -f "$BACKUP_DIR"/*.php "$INSTALL_DIR"/ 2>/dev/null
    cp -f "$BACKUP_DIR"/*.service "$INSTALL_DIR"/ 2>/dev/null
    warn "已从 $BACKUP_DIR 恢复文件"
}

# Roll back the whole tree, not just the *.py files: a half-new/half-old checkout
# is worse than the old version. git reset also keeps .git consistent so the next
# update does not silently restore the broken commit.
# 整体回滚而不是只回滚 *.py：半新半旧比旧版更糟，git reset 还能让下次更新不再次被带回坏版本。
rollback() {
    [ "$ROLLED_BACK" -eq 1 ] && return
    ROLLED_BACK=1
    err "$1"
    if [ "$IS_GIT" -eq 1 ] && [ -n "$PREV_SHA" ]; then
        if git reset --hard "$PREV_SHA" >/dev/null 2>&1; then
            ok "已回滚到 ${PREV_SHA:0:7}（git reset --hard）"
        else
            warn "git 回滚失败，改用备份文件"
            restore_from_backup
        fi
    else
        restore_from_backup
    fi
    systemctl restart "$SERVICE" >/dev/null 2>&1
}

# =========================
# 4) Integrity + syntax | 完整性与语法检查
# =========================
remove_legacy_links
if ! MISSING=$(missing_files); then
    rollback "缺少必要文件:$MISSING"
    exit 1
fi
if ! check_python_syntax; then
    rollback "Python 语法错误"
    exit 1
fi
ok "代码完整且语法正常"

# =========================
# 5) User / groups / ownership | 用户、组、属主
# =========================
ensure_service_user || exit 1

if chown -R root:root "$INSTALL_DIR" && chmod -R go-w "$INSTALL_DIR"; then
    ok "安装目录属主已修正"
else
    warn "安装目录属主修正失败"
fi

# =========================
# 6) Service unit | 服务单元
# =========================
if install -m 644 "$INSTALL_DIR/mmdvm_push.service" "/etc/systemd/system/$SERVICE"; then
    mount -o remount,size=32M /run 2>/dev/null
    systemctl daemon-reload || warn "daemon-reload 失败"
    ok "systemd 单元已刷新"
else
    rollback "systemd 单元安装失败"
    exit 1
fi

# =========================
# 7) Config permissions | 配置权限
# =========================
if [ -f "$CONFIG_FILE" ]; then
    fix_config_permissions "$CONFIG_FILE"
    ok "配置权限已修正 (664)"
else
    warn "配置文件不存在，将写入默认值"
    if write_default_config "$CONFIG_FILE"; then
        fix_config_permissions "$CONFIG_FILE"
    else
        warn "写入默认配置失败，服务将使用内置默认值"
    fi
fi

# =========================
# 7.5) App log ownership | 运行日志属主（目录属 root 也能写）
# =========================
if [ -d /var/log/pi-star ]; then
    touch /var/log/pi-star/mmdvm_push.log 2>/dev/null
    chown mmdvm-push:mmdvm-push /var/log/pi-star/mmdvm_push.log 2>/dev/null
    chmod 664 /var/log/pi-star/mmdvm_push.log 2>/dev/null
    if sudo -u mmdvm-push test -w /var/log/pi-star/mmdvm_push.log 2>/dev/null; then
        ok "服务用户可写运行日志"
    else
        warn "服务用户仍无法写 /var/log/pi-star/mmdvm_push.log，运行日志可能落到 /tmp"
    fi
fi

# =========================
# 8) sudoers refresh | 刷新 sudoers
# =========================
write_sudoers

chmod +x "$INSTALL_DIR"/*.sh 2>/dev/null

# =========================
# 8.6) Time synchronisation | 系统时间同步
# =========================
enable_ntp

# =========================
# 9) Restart + status | 重启并检查
# =========================
echo "正在重启服务..."
systemctl restart "$SERVICE"
sleep 2

ACTUAL_VER=$(python3 "$INSTALL_DIR/mmdvm_push.py" --version 2>/dev/null || echo "unknown")
if systemctl is-active --quiet "$SERVICE"; then
    ok "服务运行中 ($ACTUAL_VER)"
    prune_backups  # only after a good update | 更新成功后才清理旧备份
else
    err "服务未运行，最近 20 行日志："
    journalctl -u "$SERVICE" -n 20 --no-pager 2>/dev/null
    [ -f /var/log/pi-star/mmdvm_push.log ] && tail -20 /var/log/pi-star/mmdvm_push.log
fi

# =========================
# 10) Health | 健康状态
# =========================
HEALTH=$(sudo -u mmdvm-push python3 "$INSTALL_DIR/mmdvm_push.py" --health 2>/dev/null)
[ -n "$HEALTH" ] && echo "健康状态: $HEALTH"
echo "--- 更新完成 ($ACTUAL_VER) ---"

# Root filesystem is restored to read-only by the EXIT trap above | 由 EXIT trap 统一恢复只读
exit 0
