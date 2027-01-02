# Hardware metrics module | 硬件指标模块
#
# Reads system metrics: CPU, memory, temperature
# 读取系统指标：CPU、内存、温度

import os
import time
import subprocess
import logging
import re
from typing import Tuple, Dict, Optional

# Constants for performance tuning | 性能调优常量
CPU_CACHE_TIMEOUT = 3.0  # CPU cache timeout in seconds | CPU 缓存超时（秒）
TEMP_MIN_CELSIUS = -50.0  # Minimum temperature in Celsius | 最低温度（摄氏度）
TEMP_MAX_CELSIUS = 150.0  # Maximum temperature in Celsius | 最高温度（摄氏度）
SUBPROCESS_TIMEOUT = 5  # Subprocess timeout in seconds | 子进程超时（秒）


class Hardware:
    """System hardware metrics reader | 系统硬件指标读取器"""

    def __init__(self):
        self._cpu_prev_total = None
        self._cpu_prev_idle = None
        self._last_cpu_read = 0.0  # CPU cache timestamp | CPU 缓存时间戳
        self._cached_cpu = "0"     # CPU cached value | CPU 缓存值

    def _remember_cpu(self, value: str, now: float) -> str:
        self._last_cpu_read = now
        self._cached_cpu = value
        return value

    def _cpu_percent_top(self) -> str:
        """Get system CPU usage | 获取系统 CPU 占用率

        Reads /proc/stat first: it is lighter and faster than spawning ``top``
        (whose batch mode still waits a full sampling interval). ``top`` is kept
        only as a fallback for non-Linux or a missing /proc.
        优先读 /proc/stat（更轻、无子进程）；top 仅作非 Linux 或缺 /proc 时的兜底。
        """
        # Return cached value if within timeout | 如果在超时时间内则返回缓存值
        now = time.time()
        if now - self._last_cpu_read < CPU_CACHE_TIMEOUT:
            return self._cached_cpu

        # Primary: /proc/stat (no subprocess) | 首选：/proc/stat
        # None means "unreadable"; "0.0" is a legitimate fully-idle reading and
        # must NOT fall through to spawning `top` (idle is the common case here).
        # None 表示读不到；"0.0" 是合法的完全空闲读数，不能因此去 spawn top。
        # _cpu_from_proc_stat already swallows its own exceptions and returns
        # None on failure, so no outer try/except is needed here.
        # _cpu_from_proc_stat 内部已吞异常并在失败时返回 None，此处无需再包 try/except。
        result_str = self._cpu_from_proc_stat()
        if result_str is not None:
            return self._remember_cpu(result_str, now)

        # Fallback: top | 兜底：top
        try:
            result = subprocess.run(
                ["top", "-bn1"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=SUBPROCESS_TIMEOUT,
                check=False
            )
            out = result.stdout
            if out:
                # Search for Cpu(s) line | 搜索 Cpu(s) 行
                for line in out.splitlines():
                    if 'Cpu(s)' in line or 'cpu(s)' in line.lower() or line.strip().upper().startswith('CPU:'):
                        out = line
                        break
                m = re.search(r'(\d+(?:\.\d+)?)\s*%?\s*id', out, re.IGNORECASE)
                if m:
                    idle = float(m.group(1))
                    busy = max(0.0, min(100.0, 100.0 - idle))
                    return self._remember_cpu(f"{busy:.1f}", now)
                comps = {}
                for key in ("us", "sy", "ni", "wa", "hi", "si", "st"):
                    m2 = re.search(r'(\d+(?:\.\d+)?)\s*' + key, out)
                    if m2:
                        comps[key] = float(m2.group(1))
                if comps:
                    busy = sum(comps.values())
                    return self._remember_cpu(f"{busy:.1f}", now)
        except subprocess.TimeoutExpired:
            logging.getLogger(__name__).debug("top command timeout")
        except Exception as e:
            logging.getLogger(__name__).debug(f"top command failed: {e}")

        return self._cached_cpu if self._cached_cpu else "0"

    def _parse_proc_stat_line(self, parts: list) -> Tuple[int, int]:
        """Parse /proc/stat line and return (total, idle) | 解析 /proc/stat 行返回 (总计, 空闲)"""
        if not parts or parts[0] != "cpu":
            return 0, 0
        # user nice system idle iowait irq softirq steal (guest is already in user)
        nums = [int(x) for x in parts[1:]] + [0] * 8
        return sum(nums[:8]), nums[3]

    def _cpu_from_proc_stat(self) -> Optional[str]:
        """Get CPU from /proc/stat; None when unreadable | 从 /proc/stat 获取 CPU，读不到返回 None

        A legitimate fully-idle sample returns "0.0" (not None), so callers can
        distinguish "0% busy" from "could not read".
        完全空闲的合法采样返回 "0.0"（而非 None），调用方借此区分 0% 与读不到。
        """
        try:
            with open("/proc/stat", "r") as f:
                parts = f.readline().split()
            total, idle_all = self._parse_proc_stat_line(parts)
            if total == 0:
                return None

            prev_total = self._cpu_prev_total
            prev_idle = self._cpu_prev_idle

            if prev_total is None or prev_idle is None:
                # First call: sleep and measure again | 首次调用：休眠后再次测量
                time.sleep(0.1)
                with open("/proc/stat", "r") as f2:
                    parts2 = f2.readline().split()
                total2, idle_all2 = self._parse_proc_stat_line(parts2)
                if total2 == 0:
                    return None

                totald_i = total2 - total
                idled_i = idle_all2 - idle_all
                self._cpu_prev_total = total2
                self._cpu_prev_idle = idle_all2
                pct_i = 0.0 if totald_i <= 0 else (totald_i - idled_i) * 100.0 / totald_i
                pct_i = max(0.0, min(100.0, pct_i))
                return f"{pct_i:.1f}"

            # Use cached previous values | 使用缓存的先前值
            self._cpu_prev_total = total
            self._cpu_prev_idle = idle_all
            totald = total - prev_total
            idled = idle_all - prev_idle
            pct = 0.0 if totald <= 0 else (totald - idled) * 100.0 / totald
            pct = max(0.0, min(100.0, pct))
            return f"{pct:.1f}"
        except Exception as e:
            logging.getLogger(__name__).debug(f"/proc/stat read failed: {e}")
            return None

    def _mem_percent_proc(self) -> str:
        """Get memory usage from /proc/meminfo | 从 /proc/meminfo 获取内存占用率"""
        mt = ma = None
        try:
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        mt = float(line.split()[1])
                    elif line.startswith("MemAvailable:"):
                        ma = float(line.split()[1])
                    if mt is not None and ma is not None:
                        break
            if mt and ma is not None and mt > 0:  # Check mt > 0
                used = (mt - ma) / mt * 100.0
                return f"{used:.1f}%"
        except Exception as e:
            logging.getLogger(__name__).debug(f"/proc/meminfo read failed: {e}")
        return "0%"

    @staticmethod
    def _read_proc_sample(pid: int) -> Optional[Tuple[int, int]]:
        """(total jiffies, this process's utime+stime) or None | 单次采样"""
        with open("/proc/stat", "r") as f:
            parts = f.readline().split()
        if not parts or parts[0] != "cpu":
            return None
        total = sum(int(x) for x in parts[1:])
        with open(f"/proc/{pid}/stat", "r") as f2:
            fields = f2.read().split()
        if len(fields) < 17:
            return None
        return total, int(fields[13]) + int(fields[14])

    def _cpu_percent_process(self, interval: float = 1.0) -> str:
        """Process CPU usage from /proc/stat and /proc/<pid>/stat | 进程 CPU 占用率

        Blocks for ``interval`` seconds between the two samples.
        """
        try:
            pid = os.getpid()
            first = self._read_proc_sample(pid)
            if first is None:
                return "0"
            if interval > 0:
                time.sleep(interval)
            second = self._read_proc_sample(pid)
            if second is None:
                return "0"

            delta_total = second[0] - first[0]
            cpus = os.cpu_count() or 1
            pct = 0.0 if delta_total <= 0 else ((second[1] - first[1]) * 100.0 / delta_total) * cpus
            return f"{max(0.0, min(100.0 * cpus, pct)):.1f}"
        except Exception as e:
            logging.getLogger(__name__).debug(f"Process CPU read failed: {e}")
            return "0"

    def get_sys_info(self) -> Tuple[str, str, str]:
        """Get system information: IP, CPU, memory | 获取系统信息：IP、CPU、内存"""
        try:
            result = subprocess.run(
                ["hostname", "-I"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=SUBPROCESS_TIMEOUT,
                check=False
            )
            # Check array before accessing | 访问前检查数组
            ip_parts = result.stdout.split()
            ip = ip_parts[0] if ip_parts else "Unknown"
        except subprocess.TimeoutExpired:
            logging.getLogger(__name__).debug("hostname command timeout")
            ip = "Unknown"
        except Exception:
            ip = "Unknown"
            
        cpu = self._cpu_percent_top()
        mem = self._mem_percent_proc()
        return ip, cpu, mem

    def get_current_temp(self, conf: Dict) -> Tuple[str, float]:
        """Get current system temperature | 获取当前系统温度"""
        try:
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                temp_c = float(f.read().strip()) / 1000.0

            # Validate temperature is within reasonable bounds | 验证温度在合理范围内
            if temp_c < TEMP_MIN_CELSIUS or temp_c > TEMP_MAX_CELSIUS:
                logging.getLogger(__name__).warning(f"Temperature out of range: {temp_c}°C")
                return "ERROR", -2.0

            unit = str(conf.get("temp_unit", "C")).upper()
            val = (temp_c * 9/5) + 32 if unit == "F" else temp_c
            return f"{val:.1f}°{unit}", val

        except FileNotFoundError:
            # Sensor not available (expected on some systems) | 传感器不可用（某些系统上预期）
            return "N/A", -1.0
        except (ValueError, OSError) as e:
            # Sensor read error (unexpected) | 传感器读取错误（意外）
            logging.getLogger(__name__).error(f"Temperature sensor error: {e}")
            return "ERROR", -2.0
