import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from config import DEFAULTS

ROOT = Path(__file__).resolve().parents[1]


class DefaultsContract(unittest.TestCase):
    def test_export_cli(self):
        out = subprocess.check_output([sys.executable, "-B", str(ROOT / "config.py"), "--print-default", "en"])
        self.assertEqual(json.loads(out), dict(DEFAULTS, ui_lang="en"))

    def test_panel_form_fallbacks_match(self):
        panel = (ROOT / "push_admin.php").read_text(encoding="utf-8")
        for field, key in (("min_duration", "min_duration"), ("temp_th", "temp_threshold"),
                           ("temp_int", "temp_interval"), ("dedup_window", "dedup_window")):
            found = re.findall(r"\$_POST\['%s'\] \?\? ([0-9.]+)" % field, panel)
            found += re.findall(r"\$config\['%s'\] \?\? ([0-9.]+)" % key, panel)
            self.assertTrue(found, key)
            for value in found:
                self.assertEqual(float(value), float(DEFAULTS[key]), key)


if __name__ == "__main__":
    unittest.main()
