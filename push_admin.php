<?php
/**
 * MMDVM-Push-Notifier - Pi-Star Web Admin
 * Compatible with Pi-Star 4.2.x (Bullseye) and 4.3.x (Bookworm, PHP 8.2+)
 * 兼容 Pi-Star 4.2.x / 4.3.x，PHP 8.1 - 8.4 无弃用告警
 */

// Only /admin/ is password protected by Pi-Star; refuse any other URL.
// Pi-Star 只对 /admin/ 做密码保护，其他地址一律拒绝。
if (strpos((string)($_SERVER['SCRIPT_NAME'] ?? ''), '/admin/') !== 0) {
    http_response_code(403);
    exit('403 Forbidden: use /admin/push_admin.php');
}

// =========================
// Session hardening | 会话加固
// =========================
if (session_status() === PHP_SESSION_NONE) {
    ini_set('session.cookie_httponly', '1');
    ini_set('session.cookie_samesite', 'Lax');
    if (!empty($_SERVER['HTTPS']) && strtolower((string)$_SERVER['HTTPS']) !== 'off') {
        ini_set('session.cookie_secure', '1');
    }
    session_start();
}

header('X-Content-Type-Options: nosniff');
header('X-Frame-Options: SAMEORIGIN');
header('Referrer-Policy: same-origin');
header("Content-Security-Policy: default-src 'self'; img-src 'self' data:; "
       . "style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'");

$configFile    = '/etc/mmdvm_push.json';
$serviceName   = 'mmdvm_push.service';
$serviceUser   = 'mmdvm-push';
$scriptPath    = '/home/pi-star/MMDVM-Push-Notifier/mmdvm_push.py';
$updateScript  = '/home/pi-star/MMDVM-Push-Notifier/update.sh';
$selfUrl       = '/admin/' . basename(__FILE__);

/**
 * Run sudo without ever waiting for a password. The web server has no TTY, so a
 * plain `sudo` produces "a terminal is required to read the password" and hangs
 * or leaks a confusing message into the panel. -n turns that into a clean failure.
 * Web 服务器没有终端，裸 sudo 只会报「需要终端读取密码」；-n 让它明确失败。
 */
function sudo_cmd(string $args): string
{
    return 'sudo -n ' . $args;
}

// =========================
// Language detection | 语言检测
// =========================
$accept = $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? '';
$detected_lang = (stripos($accept, 'zh') !== false) ? 'cn' : 'en';

// All bilingual UI text | 全部界面双语文案
$i18n = [
    'cn' => [
        'nav_dash' => '仪表盘', 'nav_admin' => '管理', 'nav_power' => '电源', 'nav_push' => '推送设置',
        'srv_ctrl' => '服务控制', 'status' => '状态', 'run' => '运行中', 'stop' => '已停止',
        'btn_start' => '启动', 'btn_stop' => '停止', 'btn_res' => '重启', 'btn_test' => '发送测试',
        'btn_save' => '保存设置', 'btn_update' => '检查更新', 'conf' => '推送功能设置',
        'my_call' => '我的呼号', 'min_dur' => '最小推送时长 (秒)', 'qm_en' => '开启静音时段',
        'qm_range' => '静音时间范围',
        'boot_set' => '启动通知', 'temp_set' => '高温预警', 'en_boot' => '设备启动提醒',
        'en_temp' => '高温预警', 'th_temp' => '预警阈值', 'int_temp' => '预警间隔 (分)',
        'tg_set' => 'Telegram 设置', 'wx_set' => '微信 (PushPlus) 设置', 'fs_set' => '飞书 (Feishu) 设置',
        'en' => '启用推送', 'ign_list' => '忽略列表 (黑名单)', 'foc_list' => '关注列表 (白名单)',
        'list_hint' => '仅呼号，使用"；"或逗号分隔',
        'err_csrf' => '❌ CSRF 校验失败，请刷新页面重试',
        'err_config' => '❌ 配置文件无法解析，未做任何修改。请先修正 ',
        'saved' => '✅ 设置已保存！',
        'err_save' => '❌ 保存失败：输入含无效字符，或磁盘只读/权限不足',
        'updating' => '🚀 更新已在后台进行，约 1 分钟后刷新本页查看版本',
        'issued' => '✅ 已执行 systemctl %s',
        'test_ok' => '✅ 测试推送已发送',
        'err_sudo' => '❌ 测试失败：Web 面板缺少免密 sudo 规则，请在 Pi-Star 上执行 sudo bash update.sh 刷新 sudoers 后重试。',
        'err_test' => '❌ 测试失败：',
        'see_log' => '请查看 /var/log/pi-star/mmdvm_push.log',
        'yes' => '是',
        'no' => '否',
        'saved_leave_blank_to_keep' => '已保存，留空表示不修改',
        'not_set' => '未设置',
        'k4' => 'English',
        'config_json_is_invalid_pleas' => '配置文件 JSON 解析失败，请检查语法',
        'environment_health' => '运行环境 / 健康状态',
        'notifier_version' => '推送程序版本',
        'pi_star_version' => 'Pi-Star 版本',
        'os' => '系统版本',
        'service_user' => '服务运行用户',
        'mmdvm_log_dir' => 'MMDVM 日志目录',
        'log_dir_readable' => '日志目录可读',
        'current_log' => '当前跟踪日志',
        'log_file_readable' => '日志文件可读',
        'app_log_writable' => '应用日志可写',
        'parser_self_test' => '解析器自检',
        'recent_push_failures' => '最近推送失败',
        'none' => '无',
        'time_s' => ' 次',
        'config_exists' => '配置文件存在',
        'admin_ip' => '管理IP',
        'cpu_system_process' => 'CPU（整机 / 进程）',
        'memory' => '内存占用',
        'time' => '时间',
        'dedup_window_sec' => '重复抑制窗口 (秒)',
        'advanced_log_directory' => '高级：日志目录',
        'empty_auto_detect_recommende' => '留空 = 自动探测（推荐）',
        'security' => '安全',
        'wipe_stored_tokens_secrets_a' => '清空已保存的 Token / Secret / Webhook（保存后生效）',
        'recent_log_last_40_lines' => '最近运行日志（最后 40 行）',
        'collected_as_www_data_may_be' => '（以 www-data 视角采集，仅供参考）',
    ],
    'en' => [
        'nav_dash' => 'Dashboard', 'nav_admin' => 'Admin', 'nav_power' => 'Power', 'nav_push' => 'Push Settings',
        'srv_ctrl' => 'Service Control', 'status' => 'Status', 'run' => 'RUNNING', 'stop' => 'STOPPED',
        'btn_start' => 'Start', 'btn_stop' => 'Stop', 'btn_res' => 'Restart', 'btn_test' => 'Send Test',
        'btn_save' => 'SAVE SETTINGS', 'btn_update' => 'Update Now', 'conf' => 'Push Notifier Settings',
        'my_call' => 'My Callsign', 'min_dur' => 'Min Duration (sec)', 'qm_en' => 'Quiet Mode',
        'qm_range' => 'Quiet Time Range (HH:mm)',
        'boot_set' => 'Boot Notice', 'temp_set' => 'Temp Alert', 'en_boot' => 'Enable Boot Push',
        'en_temp' => 'Enable Temp Alert', 'th_temp' => 'Threshold', 'int_temp' => 'Interval (min)',
        'tg_set' => 'Telegram Settings', 'wx_set' => 'WeChat (PushPlus) Settings', 'fs_set' => 'Feishu Settings',
        'en' => 'Enable', 'ign_list' => 'Ignore List', 'foc_list' => 'Focus List',
        'list_hint' => 'Callsigns only; separated by ";" or comma',
        'err_csrf' => '❌ CSRF validation failed, please reload.',
        'err_config' => '❌ Config file cannot be parsed, nothing changed. Fix ',
        'saved' => '✅ Settings Saved!',
        'err_save' => '❌ Save failed: invalid characters, read-only filesystem or permission denied.',
        'updating' => '🚀 Update started in background, refresh in about a minute.',
        'issued' => '✅ systemctl %s issued',
        'test_ok' => '✅ Test notification sent',
        'err_sudo' => '❌ Test failed: the web panel is missing its NOPASSWD sudo rule. Run `sudo bash update.sh` on the Pi-Star to refresh sudoers, then retry.',
        'err_test' => '❌ Test failed: ',
        'see_log' => 'see /var/log/pi-star/mmdvm_push.log',
        'yes' => 'Yes',
        'no' => 'No',
        'saved_leave_blank_to_keep' => 'Saved; leave blank to keep',
        'not_set' => 'Not set',
        'k4' => '中文',
        'config_json_is_invalid_pleas' => 'Config JSON is invalid, please check the syntax',
        'environment_health' => 'Environment / Health',
        'notifier_version' => 'Notifier Version',
        'pi_star_version' => 'Pi-Star Version',
        'os' => 'OS',
        'service_user' => 'Service User',
        'mmdvm_log_dir' => 'MMDVM Log Dir',
        'log_dir_readable' => 'Log Dir Readable',
        'current_log' => 'Current Log',
        'log_file_readable' => 'Log File Readable',
        'app_log_writable' => 'App Log Writable',
        'parser_self_test' => 'Parser Self-test',
        'recent_push_failures' => 'Recent Push Failures',
        'none' => 'None',
        'time_s' => ' time(s)',
        'config_exists' => 'Config Exists',
        'admin_ip' => 'Admin IP',
        'cpu_system_process' => 'CPU (System / Process)',
        'memory' => 'Memory',
        'time' => 'Time',
        'dedup_window_sec' => 'Dedup Window (sec)',
        'advanced_log_directory' => 'Advanced: Log Directory',
        'empty_auto_detect_recommende' => 'Empty = auto detect (recommended)',
        'security' => 'Security',
        'wipe_stored_tokens_secrets_a' => 'Wipe stored tokens, secrets and webhook on save',
        'recent_log_last_40_lines' => 'Recent log (last 40 lines)',
        'collected_as_www_data_may_be' => ' (collected as www-data, may be inaccurate)',
    ]
];

// =========================
// Environment detection | 环境检测
// =========================
$pistar_version = 'unknown';
if (is_readable('/etc/pistar-release')) {
    $release = (string)@file_get_contents('/etc/pistar-release');
    // Pi-Star writes INI-style "Version = 4.3.7" (spaces around '=').
    if (preg_match('/^\s*Version\s*=\s*"?([0-9][^\s"]*)/mi', $release, $m)) {
        $pistar_version = $m[1];
    }
}

$debian_version = 'unknown';
if (is_readable('/etc/debian_version')) {
    $debian_version = trim((string)@file_get_contents('/etc/debian_version'));
}
$debian_major = (int)explode('.', $debian_version)[0];
$os_label = 'Debian ' . $debian_version;
if ($debian_major === 12) {
    $os_label .= ' (Bookworm)';
} elseif ($debian_major === 13) {
    $os_label .= ' (Trixie)';
} elseif ($debian_major === 11) {
    $os_label .= ' (Bullseye)';
}

$python_version = trim((string)@shell_exec('python3 --version 2>/dev/null'));
$php_version    = PHP_VERSION;

// =========================
// Disk read/write control | 磁盘读写控制
// =========================
function root_mount_is_ro(): bool
{
    $opts = trim((string)@shell_exec('findmnt -no OPTIONS / 2>/dev/null'));
    if ($opts === '') {
        // Fallback: parse /proc/mounts | 兜底：解析 /proc/mounts
        $mounts = @file('/proc/mounts', FILE_IGNORE_NEW_LINES);
        if (is_array($mounts)) {
            foreach ($mounts as $line) {
                $parts = preg_split('/\s+/', $line);
                if (isset($parts[1]) && $parts[1] === '/' && isset($parts[3])) {
                    $opts = $parts[3];
                    break;
                }
            }
        }
    }
    if ($opts === '') {
        return false;
    }
    return in_array('ro', explode(',', $opts), true);
}

function set_disk(string $mode): void
{
    foreach (["/usr/local/sbin/rpi-$mode", "/usr/local/bin/rpi-$mode", "/usr/bin/rpi-$mode"] as $path) {
        if (file_exists($path)) {
            @shell_exec(sudo_cmd(escapeshellarg($path)) . ' 2>/dev/null');
            break;
        }
    }
    // Use an absolute path: on usrmerged Bookworm `mount` resolves to
    // /usr/bin/mount, which does not match the /bin/mount sudoers entry.
    @shell_exec(sudo_cmd("/bin/mount -o remount,$mode /") . ' 2>/dev/null');
}

/**
 * Switch the root filesystem to read-write. Returns true when we actually had to
 * change it, so the caller can restore the previous state instead of blindly
 * leaving the card writable (or flipping an admin's manual mount).
 * 只在需要时切 rw，并返回是否由我们改动，便于恢复原状态。
 */
function disk_begin(): bool
{
    if (root_mount_is_ro()) {
        set_disk('rw');
        return true;
    }
    return false;
}

function disk_end(bool $changed): void
{
    if ($changed) {
        set_disk('ro');
    }
}

// Clean quotes/spaces out of tokens | 清洗 Token 首尾符号
function clean_input_token($val): string
{
    return trim((string)$val, " \t\n\r\0\x0B\"'");
}

/** Last $n characters, multibyte-safe when possible | 取末尾 n 个字符 */
function short_text(string $s, int $n): string
{
    return function_exists('mb_substr') ? mb_substr($s, -$n) : substr($s, -$n);
}

/** Empty input keeps the stored secret | 留空表示不修改已保存的值 */
function keep_or_replace(string $new, string $old): string
{
    $new = clean_input_token($new);
    return $new === '' ? $old : $new;
}

/** Never write an empty file when encoding fails | 编码失败绝不写空文件 */
function write_config(string $path, array $data): bool
{
    $json = json_encode($data, 448);
    return $json !== false && @file_put_contents($path, $json, LOCK_EX) !== false;
}

// =========================
// Config bootstrap | 配置初始化
// =========================
if (!file_exists($configFile)) {
    $changed = disk_begin();
    // Defaults live in config.py only; on failure the service uses the same ones in memory.
    // 默认值只在 config.py 维护；导出失败时服务端会用同一份内存默认值。
    $defaults = json_decode((string)@shell_exec('python3 ' . escapeshellarg(dirname($scriptPath) . '/config.py')
        . ' --print-default ' . ($detected_lang === 'en' ? 'en' : 'cn') . ' 2>/dev/null'), true);
    if (is_array($defaults)) {
        write_config($configFile, $defaults);
    }
    @chgrp($configFile, 'www-data');
    @chmod($configFile, 0664);
    disk_end($changed);
}

$configRaw = @file_get_contents($configFile);
$config = json_decode((string)$configRaw, true);
$configError = false;
if (!is_array($config)) {
    $configError = $configRaw === false || trim($configRaw) !== '';
    $config = [];
}
// A broken file is never rewritten: that would erase every token.
// 配置解析失败时绝不回写，否则所有 Token 都会丢失。
if (!$configError && empty($config['ui_lang'])) {
    $changed = disk_begin();
    $config['ui_lang'] = $detected_lang;
    write_config($configFile, $config);
    disk_end($changed);
}

$csrfToken = $_SESSION['csrf_token'] ?? bin2hex(random_bytes(32));
$_SESSION['csrf_token'] = $csrfToken;

// =========================
// POST handlers | 表单处理
// =========================
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = (string)($_POST['action'] ?? '');
    $valid_csrf = isset($_POST['csrf_token'])
        && hash_equals((string)($_SESSION['csrf_token'] ?? ''), (string)$_POST['csrf_token']);

    $current_ui_lang = $_SESSION['pistar_push_lang'] ?? ($config['ui_lang'] ?? 'cn');
    $t = $i18n[$current_ui_lang === 'cn' ? 'cn' : 'en'];
    $msg = null;

    if (!$valid_csrf) {
        $msg = $t['err_csrf'];
        $action = '';
    }

    if ($configError && in_array($action, ['save', 'set_lang'], true)) {
        $msg = $t['err_config'] . $configFile;
        $action = '';
    }

    if ($action === 'set_lang') {
        $lang_in = (($_POST['lang'] ?? '') === 'en') ? 'en' : 'cn';
        $config['ui_lang'] = $lang_in;
        $_SESSION['pistar_push_lang'] = $lang_in;
        $changed = disk_begin();
        write_config($configFile, $config);
        disk_end($changed);
        header('Location: ' . $selfUrl);
        exit;

    } elseif ($action === 'save') {
        $wipe = isset($_POST['wipe_secrets']);

        // Preserve keys the form does not know about (e.g. temp_hysteresis)
        // 保留表单未覆盖的配置项（如 temp_hysteresis），避免保存时被丢掉
        $newConfig = is_array($config) ? $config : [];
        $newConfig['my_callsign']        = strtoupper(trim((string)($_POST['callsign'] ?? '')));
        $newConfig['min_duration']       = floatval($_POST['min_duration'] ?? 5.0);
        $newConfig['quiet_mode']         = [
            "enabled" => isset($_POST['qm_en']),
            "start"   => preg_match('/^([01]\d|2[0-3]):[0-5]\d$/', (string)($_POST['qm_start'] ?? '')) ? $_POST['qm_start'] : '23:00',
            "end"     => preg_match('/^([01]\d|2[0-3]):[0-5]\d$/', (string)($_POST['qm_end'] ?? '')) ? $_POST['qm_end'] : '07:00',
        ];
        $newConfig['boot_push_enabled']  = isset($_POST['boot_en']);
        $newConfig['temp_alert_enabled'] = isset($_POST['temp_en']);
        $newConfig['temp_threshold']     = floatval($_POST['temp_th'] ?? 65.0);
        $newConfig['temp_interval']      = max(1, intval($_POST['temp_int'] ?? 30));
        $newConfig['temp_unit']          = (($_POST['temp_unit'] ?? 'C') === 'F') ? 'F' : 'C';
        $newConfig['push_tg_enabled']    = isset($_POST['tg_en']);
        $newConfig['tg_token']           = $wipe ? '' : keep_or_replace((string)($_POST['tg_token'] ?? ''), (string)($config['tg_token'] ?? ''));
        $newConfig['tg_chat_id']         = clean_input_token($_POST['tg_chat_id'] ?? '');
        $newConfig['push_wx_enabled']    = isset($_POST['wx_en']);
        $newConfig['wx_token']           = $wipe ? '' : keep_or_replace((string)($_POST['wx_token'] ?? ''), (string)($config['wx_token'] ?? ''));
        $newConfig['push_fs_enabled']    = isset($_POST['fs_en']);
        $newConfig['fs_webhook']         = $wipe ? '' : keep_or_replace((string)($_POST['fs_webhook'] ?? ''), (string)($config['fs_webhook'] ?? ''));
        $newConfig['fs_secret']          = $wipe ? '' : keep_or_replace((string)($_POST['fs_secret'] ?? ''), (string)($config['fs_secret'] ?? ''));
        $newConfig['ignore_list']        = trim((string)($_POST['ignore_list'] ?? ''));
        $newConfig['focus_list']         = trim((string)($_POST['focus_list'] ?? ''));
        $newConfig['log_dir']            = trim((string)($_POST['log_dir'] ?? ''));
        $newConfig['dedup_window']       = floatval($_POST['dedup_window'] ?? 3);
        $newConfig['ui_lang']            = $current_ui_lang;

        $changed = disk_begin();
        $saved = write_config($configFile, $newConfig);
        disk_end($changed);

        if ($saved) {
            $config = $newConfig;
            $msg = $t['saved'];
        } else {
            $msg = $t['err_save'];
        }

    } elseif ($action === 'update') {
        $updateLog = (string)tempnam(sys_get_temp_dir(), 'mmdvm_push_update_');
        @exec(sudo_cmd(escapeshellarg($updateScript)) . ' > ' . escapeshellarg($updateLog) . ' 2>&1 &');
        $msg = $t['updating'];

    } elseif (in_array($action, ['start', 'stop', 'restart'], true)) {
        @shell_exec(sudo_cmd('systemctl ' . $action . ' ' . escapeshellarg($serviceName)) . ' 2>&1');
        usleep(700000);
        $msg = sprintf($t['issued'], $action);

    } elseif ($action === 'test') {
        // Run as the service user so the result reflects the service's own view.
        // Never fall back to root/www-data: that hides the daemon's real failures.
        // 必须以服务用户运行；回退到 root/www-data 会掩盖守护进程真实的权限/网络问题。
        $out = [];
        $res = 1;
        @exec(sudo_cmd('-u ' . escapeshellarg($serviceUser) . ' /usr/bin/python3 '
              . escapeshellarg($scriptPath) . ' --test') . ' 2>&1', $out, $res);
        $joined = implode("\n", $out);
        $sudoProblem = preg_match('/\bsudo\s*:/i', $joined) === 1;
        $ok = !$sudoProblem && $res === 0 && strpos($joined, 'Success') !== false;
        if ($ok) {
            $msg = $t['test_ok'];
        } elseif ($sudoProblem) {
            // A missing/stale sudoers rule is an operator issue, not a push failure.
            // 缺少或过期的 sudoers 规则属于部署问题，不是推送通道故障。
            $msg = $t['err_sudo'];
        } else {
            $tail = trim(short_text($joined, 300));
            $tail = trim((string)preg_replace('/^\s*sudo:.*$/mi', '', $tail));
            $msg = $t['err_test'] . ($tail !== '' ? $tail : $t['see_log']);
        }
    }

    if ($msg !== null) {
        $_SESSION['alert_msg'] = $msg;
    }
    header('Location: ' . $selfUrl);
    exit;
}

if (isset($_SESSION['alert_msg'])) {
    $alertMsg = $_SESSION['alert_msg'];
    unset($_SESSION['alert_msg']);
}

function format_list_for_web($data): string
{
    if (is_array($data)) {
        return implode("; ", $data);
    }
    return (string)$data;
}

function h($s): string
{
    return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
}

function badge(bool $ok, string $yes, string $no): string
{
    $color = $ok ? '#0a0' : '#c00';
    return '<b style="color:' . $color . '">' . h($ok ? $yes : $no) . '</b>';
}

/** Mask a secret for display | 密钥掩码显示 */
function mask_secret(string $value): string
{
    if ($value === '') {
        return '';
    }
    $len = strlen($value);
    if ($len <= 6) {
        return str_repeat('•', $len);
    }
    return str_repeat('•', 6) . substr($value, -4);
}

$current_lang = $_SESSION['pistar_push_lang'] ?? ($config['ui_lang'] ?? 'cn');
$is_cn = ($current_lang !== 'en');
$lang = $i18n[$is_cn ? 'cn' : 'en'];
$yes = $lang['yes'];
$no  = $lang['no'];

// =========================
// Service status | 服务状态
// =========================
$svc_state = trim((string)@shell_exec(sudo_cmd('systemctl is-active ' . escapeshellarg($serviceName)) . ' 2>/dev/null'));
$svc_enabled = trim((string)@shell_exec(sudo_cmd('systemctl is-enabled ' . escapeshellarg($serviceName)) . ' 2>/dev/null'));
$is_running = ($svc_state === 'active');
$svc_state = ($svc_state !== '') ? $svc_state : 'unknown';

// =========================
// Health check | 健康检查
// =========================
// Run as the service user: as www-data every os.access() check would describe
// the web server's permissions, not the daemon's, and show false red lights.
// 以服务用户身份采集：以 www-data 身份跑，所有 os.access 判断反映的是 Web 服务器
// 的权限而不是守护进程的，会显示假红灯。
$healthAsService = true;
$healthRaw = (string)@shell_exec(sudo_cmd('-u ' . escapeshellarg($serviceUser) . ' /usr/bin/python3 '
                                 . escapeshellarg($scriptPath) . ' --health') . ' 2>/dev/null');
if (trim($healthRaw) === '') {
    $healthAsService = false;
    $healthRaw = (string)@shell_exec('python3 ' . escapeshellarg($scriptPath) . ' --health 2>/dev/null');
}

$health = null;
if (trim($healthRaw) !== '') {
    $start = strpos($healthRaw, '{');
    $end = strrpos($healthRaw, '}');
    if ($start !== false && $end !== false && $end > $start) {
        $health = json_decode(substr($healthRaw, $start, $end - $start + 1), true);
    }
}
if (!is_array($health)) {
    // No output at all: only keys whose template default would be wrong.
    // 完全无输出时只补模板默认值会出错的几项。
    $health = [
        "log_dir" => "/var/log/pi-star",
        "mmdvm_log_readable" => is_readable('/var/log/pi-star'),
        "config_exists" => file_exists($configFile),
    ];
}
$version = (string)($health['version'] ?? 'unknown');

// Tail of notifier log for quick diagnosis | 快速诊断用的日志尾部
// Path comes from --health because the service may fall back to /tmp
$appLogFile = (string)($health['app_log_file'] ?? '');
if ($appLogFile === '') {
    $appLogDir  = rtrim((string)($health['app_log_dir'] ?? ''), "/\\");
    $appLogFile = ($appLogDir !== '' ? $appLogDir : '/var/log/pi-star') . '/mmdvm_push.log';
}
$logTail = '';
if (is_readable($appLogFile)) {
    $lines = @file($appLogFile, FILE_IGNORE_NEW_LINES);
    if (is_array($lines)) {
        $logTail = implode("\n", array_slice($lines, -40));
    }
}

$failCount = (int)($health['push_failures_recent'] ?? 0);
$failLast  = trim((string)($health['push_failure_last'] ?? ''));
$hostname = gethostname() ?: 'unknown';


$qm = (isset($config['quiet_mode']) && is_array($config['quiet_mode'])) ? $config['quiet_mode'] : [];
$qmEnabled = !empty($qm['enabled']);
$qmStart = (string)($qm['start'] ?? '23:00');
$qmEnd = (string)($qm['end'] ?? '07:00');

$failLastShort = short_text($failLast, 120);
$tgSet   = (string)($config['tg_token'] ?? '') !== '';
$wxSet   = (string)($config['wx_token'] ?? '') !== '';
$fsSet   = (string)($config['fs_secret'] ?? '') !== '';
$secretPh = $lang['saved_leave_blank_to_keep'];
$emptyPh  = $lang['not_set'];
$healthNote = $healthAsService ? '' : ($lang['collected_as_www_data_may_be']);
?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" lang="<?php echo $is_cn ? 'zh-CN' : 'en'; ?>">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <link rel="stylesheet" type="text/css" href="css/pistar-css.php" />
    <title>Push Notifier <?php echo h($version); ?></title>
    <style type="text/css">
        textarea { width: 95%; height: 55px; font-family: monospace; font-size: 12px; }
        input[type="text"], input[type="password"] { width: 95%; height: 22px; }
        input[type="number"], input[type="time"] { height: 22px; }
        select { height: 24px; vertical-align: middle; }
        .time-box { width: 80px !important; }
        .num-box { width: 70px !important; }
        .btn-test { background: #b55; color: #fff; font-weight: bold; border: 1px solid #000; cursor: pointer; }
        .btn-update { background: #444; color: #fff; border: 1px solid #000; cursor: pointer; padding: 2px 10px; margin-left: 15px; }
        table.settings td:first-child { font-weight: bold; text-align: left !important; padding-left: 10px; width: 38%; }
        table.settings td:last-child { text-align: left !important; padding-left: 10px; word-break: break-all; }
        .version-info { font-size: 11px; color: #ccc; text-align: right; padding-right: 10px; }
        .logbox { background: #111; color: #9f9; font-family: monospace; font-size: 11px; padding: 8px;
                  white-space: pre-wrap; max-height: 260px; overflow: auto; border: 1px solid #444; }
        .alertbox { background: #ffffc0; color: #000; padding: 5px; text-align: center; border: 1px solid #666; }
        .langbtn { background: none; border: 0; color: #ff0; cursor: pointer; padding: 0;
                   font: inherit; text-decoration: underline; }
        .hint { font-size: 11px; color: #888; }
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <div style="font-size: 8px; text-align: left; padding-left: 8px; float: left;">Hostname: <?php echo h($hostname); ?></div>
        <h1>Pi-Star Push Notifier (<?php echo h($version); ?>)</h1>
        <div style="text-align: right; padding-right: 10px; color: #fff;">
            <a href="/" style="color: #fff;"><?php echo h($lang['nav_dash']); ?></a> |
            <a href="/admin/" style="color: #fff;"><?php echo h($lang['nav_admin']); ?></a> |
            <a href="/admin/power.php" style="color: #fff;"><?php echo h($lang['nav_power']); ?></a> |
            <a href="<?php echo h($selfUrl); ?>" style="color: #fff; font-weight: bold;"><?php echo h($lang['nav_push']); ?></a> |
            <form method="post" style="display:inline; margin:0;">
                <input type="hidden" name="csrf_token" value="<?php echo h($csrfToken); ?>" />
                <input type="hidden" name="action" value="set_lang" />
                <input type="hidden" name="lang" value="<?php echo $is_cn ? 'en' : 'cn'; ?>" />
                <button type="submit" class="langbtn">[<?php echo h($lang['k4']); ?>]</button>
            </form>
        </div>
        <div class="version-info">Pi-Star <?php echo h($pistar_version); ?> | <?php echo h($os_label); ?></div>
    </div>
    <div class="contentwide">
        <?php if (isset($alertMsg)): ?>
            <div class="alertbox"><b><?php echo h($alertMsg); ?></b></div>
        <?php endif; ?>
        <?php if (!empty($configError)): ?>
            <div class="alertbox"><b>⚠️ <?php echo h($lang['config_json_is_invalid_pleas']); ?></b></div>
        <?php endif; ?>

        <form method="post">
        <input type="hidden" name="csrf_token" value="<?php echo h($csrfToken); ?>" />
        <table class="settings">
            <thead><tr><th colspan="2"><?php echo h($lang['srv_ctrl']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['status']); ?>:</td><td>
                <b style="color:<?php echo $is_running ? '#0a0' : '#c00'; ?>"><?php echo h($is_running ? $lang['run'] : $lang['stop']); ?></b>
                <span style="color:#888; font-size:11px;">(<?php echo h($svc_state); ?><?php echo $svc_enabled !== '' ? ' / ' . h($svc_enabled) : ''; ?>)</span>
                <button type="submit" name="action" value="update" class="btn-update"><?php echo h($lang['btn_update']); ?></button>
            </td></tr>
            <tr><td>Action:</td><td>
                <button type="submit" name="action" value="start"><?php echo h($lang['btn_start']); ?></button>
                <button type="submit" name="action" value="stop"><?php echo h($lang['btn_stop']); ?></button>
                <button type="submit" name="action" value="restart"><?php echo h($lang['btn_res']); ?></button>
            </td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['environment_health']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['notifier_version']); ?>:</td><td><?php echo h($version); ?></td></tr>
            <tr><td><?php echo h($lang['pi_star_version']); ?>:</td><td><?php echo h($pistar_version); ?></td></tr>
            <tr><td><?php echo h($lang['os']); ?>:</td><td><?php echo h($os_label); ?></td></tr>
            <tr><td>Python / PHP:</td><td><?php echo h($python_version !== '' ? $python_version : 'unknown'); ?> / <?php echo h($php_version); ?></td></tr>
            <tr><td><?php echo h($lang['service_user']); ?>:</td><td>
                <?php echo h($health['service_user'] ?? ''); ?>
                <?php if ($healthNote !== ''): ?><span class="hint"><?php echo h($healthNote); ?></span><?php endif; ?>
            </td></tr>
            <tr><td><?php echo h($lang['mmdvm_log_dir']); ?>:</td><td><?php echo h($health['log_dir'] ?? $health['mmdvm_log_dir'] ?? ''); ?></td></tr>
            <tr><td><?php echo h($lang['log_dir_readable']); ?>:</td><td><?php echo badge((bool)($health['mmdvm_log_readable'] ?? $health['mmdvm_log_exists'] ?? false), $yes, $no); ?></td></tr>
            <tr><td><?php echo h($lang['current_log']); ?>:</td><td><?php echo h($health['current_log'] ?? ''); ?></td></tr>
            <tr><td><?php echo h($lang['log_file_readable']); ?>:</td><td><?php echo badge((bool)($health['current_log_readable'] ?? false), $yes, $no); ?></td></tr>
            <tr><td><?php echo h($lang['app_log_writable']); ?>:</td><td><?php echo badge((bool)($health['app_log_writable'] ?? false), $yes, $no); ?></td></tr>
            <tr><td><?php echo h($lang['parser_self_test']); ?>:</td><td><?php echo badge((bool)($health['parser_selftest'] ?? false), $yes, $no); ?></td></tr>
            <tr><td><?php echo h($lang['recent_push_failures']); ?>:</td><td>
                <?php
                if ($failCount === 0) {
                    echo badge(true, $lang['none'], '');
                } else {
                    echo badge(false, '', $failCount . ($lang['time_s']));
                }
                ?>
                <?php if ($failLastShort !== ''): ?>
                    <div class="hint" style="font-family:monospace;"><?php echo h($failLastShort); ?></div>
                <?php endif; ?>
            </td></tr>
            <tr><td><?php echo h($lang['config_exists']); ?>:</td><td><?php echo badge((bool)($health['config_exists'] ?? false), $yes, $no); ?></td></tr>
            <tr><td><?php echo h($lang['admin_ip']); ?>:</td><td><?php echo h($health['ip'] ?? ''); ?></td></tr>
            <tr><td><?php echo h($lang['cpu_system_process']); ?>:</td><td><?php echo h($health['cpu_system'] ?? ''); ?> / <?php echo h($health['cpu_process'] ?? ''); ?></td></tr>
            <tr><td><?php echo h($lang['memory']); ?>:</td><td><?php echo h($health['mem'] ?? ''); ?> (RSS <?php echo h($health['mem_rss_kb'] ?? '0'); ?> KB)</td></tr>
            <tr><td><?php echo h($lang['time']); ?>:</td><td><?php echo h($health['time'] ?? date('c')); ?></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['conf']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['my_call']); ?>:</td><td><input type="text" name="callsign" value="<?php echo h($config['my_callsign'] ?? ''); ?>" /></td></tr>
            <tr><td><?php echo h($lang['min_dur']); ?>:</td><td><input type="number" step="0.1" name="min_duration" class="num-box" value="<?php echo h($config['min_duration'] ?? 5.0); ?>" /></td></tr>
            <tr><td><?php echo h($lang['dedup_window_sec']); ?>:</td><td><input type="number" step="0.5" name="dedup_window" class="num-box" value="<?php echo h($config['dedup_window'] ?? 3); ?>" /></td></tr>
            <tr><td><?php echo h($lang['qm_en']); ?>:</td><td><input type="checkbox" name="qm_en" <?php echo $qmEnabled ? 'checked' : ''; ?> /></td></tr>
            <tr><td><?php echo h($lang['qm_range']); ?>:</td><td>
                <input type="time" name="qm_start" class="time-box" value="<?php echo h($qmStart); ?>" /> -
                <input type="time" name="qm_end" class="time-box" value="<?php echo h($qmEnd); ?>" />
            </td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['boot_set']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['en_boot']); ?>:</td><td><input type="checkbox" name="boot_en" <?php echo ($config['boot_push_enabled'] ?? true) ? 'checked' : ''; ?> /></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['temp_set']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['en_temp']); ?>:</td><td><input type="checkbox" name="temp_en" <?php echo ($config['temp_alert_enabled'] ?? true) ? 'checked' : ''; ?> /></td></tr>
            <tr><td><?php echo h($lang['th_temp']); ?>:</td><td>
                <input type="number" step="0.1" name="temp_th" class="num-box" value="<?php echo h($config['temp_threshold'] ?? 65.0); ?>" />
                <select name="temp_unit">
                    <option value="C" <?php echo (($config['temp_unit'] ?? 'C') === 'C') ? 'selected' : ''; ?>>°C</option>
                    <option value="F" <?php echo (($config['temp_unit'] ?? 'C') === 'F') ? 'selected' : ''; ?>>°F</option>
                </select>
            </td></tr>
            <tr><td><?php echo h($lang['int_temp']); ?>:</td><td><input type="number" name="temp_int" class="num-box" value="<?php echo h($config['temp_interval'] ?? 30); ?>" /></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['tg_set']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['en']); ?>:</td><td><input type="checkbox" name="tg_en" <?php echo (!empty($config['push_tg_enabled'])) ? 'checked' : ''; ?> /></td></tr>
            <tr><td>Token:</td><td>
                <input type="password" name="tg_token" value="" autocomplete="new-password"
                       placeholder="<?php echo h($tgSet ? $secretPh : $emptyPh); ?>" />
                <?php if ($tgSet): ?><div class="hint"><?php echo h(mask_secret((string)$config['tg_token'])); ?></div><?php endif; ?>
            </td></tr>
            <tr><td>Chat ID:</td><td><input type="text" name="tg_chat_id" value="<?php echo h($config['tg_chat_id'] ?? ''); ?>" /></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['wx_set']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['en']); ?>:</td><td><input type="checkbox" name="wx_en" <?php echo (!empty($config['push_wx_enabled'])) ? 'checked' : ''; ?> /></td></tr>
            <tr><td>Token:</td><td>
                <input type="password" name="wx_token" value="" autocomplete="new-password"
                       placeholder="<?php echo h($wxSet ? $secretPh : $emptyPh); ?>" />
                <?php if ($wxSet): ?><div class="hint"><?php echo h(mask_secret((string)$config['wx_token'])); ?></div><?php endif; ?>
            </td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['fs_set']); ?></th></tr></thead>
            <tr><td><?php echo h($lang['en']); ?>:</td><td><input type="checkbox" name="fs_en" <?php echo (!empty($config['push_fs_enabled'])) ? 'checked' : ''; ?> /></td></tr>
            <tr><td>Webhook:</td><td><input type="password" name="fs_webhook" value="" autocomplete="new-password"
                       placeholder="<?php echo h(!empty($config['fs_webhook']) ? $secretPh : $emptyPh); ?>" />
                <?php if (!empty($config['fs_webhook'])): ?><div class="hint"><?php echo h(mask_secret((string)$config['fs_webhook'])); ?></div><?php endif; ?></td></tr>
            <tr><td>Secret:</td><td>
                <input type="password" name="fs_secret" value="" autocomplete="new-password"
                       placeholder="<?php echo h($fsSet ? $secretPh : $emptyPh); ?>" />
                <?php if ($fsSet): ?><div class="hint"><?php echo h(mask_secret((string)$config['fs_secret'])); ?></div><?php endif; ?>
            </td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['ign_list']); ?></th></tr></thead>
            <tr><td colspan="2" align="center"><textarea name="ignore_list" placeholder="<?php echo h($lang['list_hint']); ?>"><?php echo h(format_list_for_web($config['ignore_list'] ?? '')); ?></textarea></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['foc_list']); ?></th></tr></thead>
            <tr><td colspan="2" align="center"><textarea name="focus_list" placeholder="<?php echo h($lang['list_hint']); ?>"><?php echo h(format_list_for_web($config['focus_list'] ?? '')); ?></textarea></td></tr>

            <thead><tr><th colspan="2"><?php echo h($lang['advanced_log_directory']); ?></th></tr></thead>
            <tr><td>log_dir:</td><td>
                <input type="text" name="log_dir" value="<?php echo h($config['log_dir'] ?? ''); ?>" placeholder="/var/log/pi-star" />
                <div class="hint" style="margin-top:3px;">
                    <?php echo h($lang['empty_auto_detect_recommende']); ?>
                </div>
            </td></tr>
            <tr><td><?php echo h($lang['security']); ?>:</td><td>
                <label><input type="checkbox" name="wipe_secrets" />
                <?php echo h($lang['wipe_stored_tokens_secrets_a']); ?></label>
            </td></tr>

            <tr><td colspan="2" style="text-align: center !important; padding: 25px 0;">
                <button type="submit" name="action" value="save" style="width:140px; height:34px; font-weight:bold;"><?php echo h($lang['btn_save']); ?></button>
                <button type="submit" name="action" value="test" class="btn-test" style="width:140px; height:34px; margin-left: 30px;"><?php echo h($lang['btn_test']); ?></button>
            </td></tr>
        </table>
        </form>

        <?php if ($logTail !== ''): ?>
        <details style="margin-top:10px;">
            <summary style="cursor:pointer;"><?php echo h($lang['recent_log_last_40_lines']); ?></summary>
            <div class="logbox"><?php echo h($logTail); ?></div>
        </details>
        <?php endif; ?>
    </div>
    <div class="footer">Pi-Star Dashboard | MMDVM-Push-Notifier <?php echo h($version); ?> | Mod by BA4SMQ</div>
</div>
</body>
</html>
