"""Regression tests: non-blocking boot, sensor N/A."""
import threading
import unittest

import mmdvm_push
from alerts import AlertManager
from config import ConfigManager
from notifier import PushService


class BootTest(unittest.TestCase):
    def test_tailing_starts_while_network_check_blocks(self):
        release, tailing = threading.Event(), threading.Event()
        mon = mmdvm_push.MMDVMMonitor()
        orig_get = ConfigManager.__dict__["get_config"]
        orig_has = PushService.__dict__["has_channel"]
        ConfigManager.get_config = classmethod(lambda c, p: {"boot_push_enabled": True})
        PushService.has_channel = classmethod(lambda c, conf: True)
        mon.check_network = lambda: release.wait(10)
        mon._wait_for_clock_sync = lambda conf: None
        mon._send_boot_notice = lambda conf, ok: None
        mon.get_latest_log = lambda conf: "x.log"

        def tail(*a):
            tailing.set()
            mmdvm_push.RUNNING = False

        mon._tail_log = tail
        mmdvm_push.RUNNING = True
        runner = threading.Thread(target=mon.run, daemon=True)
        try:
            runner.start()
            self.assertTrue(tailing.wait(3))
        finally:
            release.set()
            runner.join(5)
            mmdvm_push.RUNNING = True
            ConfigManager.get_config = orig_get
            PushService.has_channel = orig_has


class SensorTest(unittest.TestCase):
    def test_na_reading_does_not_rearm(self):
        readings = iter([("70", 70.0), ("N/A", -1.0), ("70", 70.0)])

        class Hardware:
            def get_current_temp(self, conf):
                return next(readings)

        alerts = AlertManager(Hardware())
        fired = [bool(alerts.check_temp_alert({"temp_threshold": 65})) for _ in range(3)]
        self.assertEqual(fired, [True, False, False])
