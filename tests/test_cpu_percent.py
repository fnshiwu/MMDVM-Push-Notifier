import unittest
import builtins
from unittest.mock import patch, mock_open
import importlib.util
import importlib
import sys
import os

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, ROOT)
_p_spec = importlib.util.spec_from_file_location("parser", os.path.join(ROOT, "parser.py"))
_p_mod = importlib.util.module_from_spec(_p_spec)
_p_spec.loader.exec_module(_p_mod)
sys.modules["parser"] = _p_mod
mp = importlib.import_module("mmdvm_push")


class TestCPUPercent(unittest.TestCase):
    def test_initial_double_sample(self):
        seq = [
            "cpu  100 0 100 800 20 0 0 0 0 0 0\n",
            "cpu  120 0 110 840 25 0 0 0 0 0 0\n",
            "cpu  120 0 110 840 25 0 0 0 0 0 0\n",
        ]
        it = iter(seq)

        def fake_readline():
            try:
                return next(it)
            except StopIteration:
                return seq[-1]

        m = mock_open()
        m.return_value.readline.side_effect = fake_readline
        with patch.object(builtins, "open", m):
            mon = mp.MMDVMMonitor()
            val = mon.hw._cpu_from_proc_stat()
            self.assertTrue(float(val) > 0.0)
            v2 = mon.hw._cpu_from_proc_stat()
            self.assertTrue(float(v2) >= 0.0)

    def test_process_cpu_percent(self):
        stat_seq = [
            "cpu  100 0 100 800 20 0 0 0 0 0 0\n",
            "cpu  140 0 120 880 25 0 0 0 0 0 0\n",
        ]
        it_stat = iter(stat_seq)

        def fake_open(path, mode="r", *args, **kwargs):
            class F:
                def __init__(self, txt, lines=False):
                    self._txt = txt
                    self._lines = lines
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def readline(self): 
                    try: 
                        return next(it_stat)
                    except StopIteration:
                        return stat_seq[-1]
                def read(self): return self._txt
            if path.endswith("/proc/stat"):
                return F("", True)
            if path.endswith("/proc/1234/stat"):
                if getattr(fake_open, "count", 0) == 0:
                    fake_open.count = 1
                    # utime=100 (index 13), stime=50 (index 14)
                    fields = ["1234","(python)","R"] + ["0"]*10 + ["100","50"] + ["0"]*30
                    return F(" ".join(fields))
                else:
                    # utime=130, stime=70
                    fields = ["1234","(python)","R"] + ["0"]*10 + ["130","70"] + ["0"]*30
                    return F(" ".join(fields))
            raise FileNotFoundError(path)

        with patch.object(builtins, "open", side_effect=fake_open):
            with patch("os.getpid", return_value=1234), patch("os.cpu_count", return_value=4):
                mon = mp.MMDVMMonitor()
                val = mon.hw._cpu_percent_process(interval=0.01)
                self.assertTrue(0.0 <= float(val) <= 400.0)

    def test_cpu_percent_top_prefers_proc_stat_without_subprocess(self):
        """`top` must not be spawned when /proc/stat yields a valid reading."""
        seq = [
            "cpu  100 0 100 800 20 0 0 0 0 0 0\n",
            "cpu  120 0 110 840 25 0 0 0 0 0 0\n",
        ]
        it = iter(seq)

        def fake_readline():
            try:
                return next(it)
            except StopIteration:
                return seq[-1]

        m = mock_open()
        m.return_value.readline.side_effect = fake_readline
        with patch.object(builtins, "open", m):
            with patch("subprocess.run") as fake_run:
                mon = mp.MMDVMMonitor()
                val = mon.hw._cpu_percent_top()
                self.assertTrue(float(val) > 0.0)
                fake_run.assert_not_called()

    def test_fully_idle_0_percent_is_not_treated_as_read_failure(self):
        """A real 0.0% reading must be cached, not fall through to spawning `top`.

        An idle Pi is the common case; the old `not in ("0.0", "0")` check sent
        every idle sample to `top -bn1`, defeating the no-subprocess optimization.
        """
        seq = [
            "cpu  100 0 100 800 20 0 0 0 0 0 0\n",
            "cpu  100 0 100 810 20 0 0 0 0 0 0\n",  # all delta is idle -> 0.0%
            "cpu  100 0 100 810 20 0 0 0 0 0 0\n",
        ]
        it = iter(seq)

        def fake_readline():
            try:
                return next(it)
            except StopIteration:
                return seq[-1]

        m = mock_open()
        m.return_value.readline.side_effect = fake_readline
        with patch.object(builtins, "open", m):
            with patch("subprocess.run") as fake_run:
                mon = mp.MMDVMMonitor()
                val = mon.hw._cpu_percent_top()
                self.assertEqual(float(val), 0.0)
                fake_run.assert_not_called()

    def test_unreadable_proc_stat_falls_back_to_top(self):
        """Only a genuine read failure (None) should trigger the `top` fallback."""
        with patch.object(builtins, "open", side_effect=OSError("no proc")):
            with patch("subprocess.run") as fake_run:
                fake_run.return_value.stdout = "Cpu(s): 98.0%id, 2.0%us\n"
                mon = mp.MMDVMMonitor()
                val = mon.hw._cpu_percent_top()
                self.assertEqual(float(val), 2.0)
                fake_run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
