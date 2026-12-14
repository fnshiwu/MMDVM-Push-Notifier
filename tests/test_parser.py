import os
import importlib.util
import unittest

ROOT = os.path.dirname(os.path.dirname(__file__))
PARSER_PATH = os.path.join(ROOT, "parser.py")
spec = importlib.util.spec_from_file_location("local_parser", PARSER_PATH)
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)


class TestParserLegacy(unittest.TestCase):
    """Formats produced by older MMDVMHost builds | 旧版 MMDVMHost 格式"""

    def test_valid_voice_line(self):
        line = "end of voice transmission from BA4SMQ to TG 46004, 3.2 seconds, 0% packet loss, BER: 0.1%"
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['call'], "BA4SMQ")
        self.assertTrue(e['is_voice'])
        self.assertAlmostEqual(e['dur'], 3.2, places=1)

    def test_valid_data_line(self):
        line = "end of data transmission from N0CALL to PRIVATE 1234, 1.0 seconds, BER: 2.0%"
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertFalse(e['is_voice'])
        self.assertEqual(e['ber'], "2.0")

    def test_invalid_line(self):
        self.assertIsNone(parser.parse_line("random noise line"))


class TestParserPiStar43(unittest.TestCase):
    """Formats produced by MMDVMHost on Pi-Star 4.3.x | Pi-Star 4.3.x 上的新格式"""

    def test_dmr_rf_voice_with_rssi(self):
        line = ("M: 2026-05-01 12:00:10.000 DMR Slot 2, received RF end of voice transmission "
                "from BA4SMQ to TG 46001, 3.4 seconds, 0% packet loss, BER: 0.1%, RSSI: -45 dBm")
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['call'], "BA4SMQ")
        self.assertEqual(e['target'], "TG 46001")
        self.assertEqual(e['mode'], "DMR")
        self.assertEqual(e['slot'], " (Slot 2)")
        self.assertEqual(e['rssi'], "-45")
        self.assertEqual(e['ber'], "0.1")
        self.assertTrue(e['is_voice'])

    def test_dmr_network_voice(self):
        line = ("DMR Slot 1, received network end of voice transmission from N0CALL to TG 91, "
                "10.0 seconds, 2% packet loss, BER: 0.0%")
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['mode'], "DMR")
        self.assertEqual(e['slot'], " (Slot 1)")
        self.assertEqual(e['loss'], "2")

    def test_dstar_line(self):
        line = ("D-Star, received RF end of voice transmission from BA4SMQ to CQCQCQ, "
                "4.0 seconds, BER: 0.0%")
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['mode'], "D-Star")
        self.assertEqual(e['target'], "CQCQCQ")
        self.assertEqual(e['slot'], "")

    def test_dstar_network_with_equipment_suffix(self):
        """D-Star network lines append a device suffix after the callsign
        (e.g. "BG4KEV  /QSO1"); the base callsign stays clean and the equipment
        is surfaced separately in the 'equip' field.
        D-Star 网络行会在呼号后追加设备型号后缀（BG4KEV  /QSO1）；呼号保持干净，
        设备型号单独存入 equip 字段。"""
        cases = [
            # (line, expected_call, expected_equip)
            ("M: 2026-12-14 13:49:08.984 D-Star, received network end of transmission "
             "from BH7MYN  /705  to CQCQCQ  , 0.6 seconds, 9% packet loss, BER: 0.0%",
             "BH7MYN", "705"),
            ("M: 2026-12-14 13:52:21.671 D-Star, received network end of transmission "
             "from BG4KEV  /QSO1 to CQCQCQ  , 15.0 seconds, 0% packet loss, BER: 1.1%",
             "BG4KEV", "QSO1"),
            # Empty equipment field (slash followed by spaces only) -> no equip
            ("M: 2026-12-14 13:51:15.202 D-Star, received network end of transmission "
             "from BG4IGX  /     to CQCQCQ  , 0.4 seconds, 0% packet loss, BER: 0.0%",
             "BG4IGX", ""),
        ]
        for line, expected_call, expected_equip in cases:
            e = parser.parse_line(line)
            self.assertIsNotNone(e, line)
            self.assertEqual(e['call'], expected_call, line)
            self.assertEqual(e['equip'], expected_equip, line)
            self.assertEqual(e['mode'], "D-Star")
            self.assertEqual(e['target'], "CQCQCQ")
            self.assertEqual(e['slot'], "")
            # D-Star "end of transmission" (no "voice") is still voice
            self.assertTrue(e['is_voice'])

    def test_non_dstar_has_no_equip(self):
        """DMR/YSF lines must not carry an equipment field | DMR/YSF 行不应有设备字段"""
        line = ("DMR Slot 2, received RF end of voice transmission from BA4SMQ to TG 46001, "
                "3.4 seconds, 0% packet loss, BER: 0.1%")
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['equip'], "")

    def test_ysf_line(self):
        line = "YSF, received RF end of voice transmission from BG5XXX to ALL, 2.5 seconds, BER: 1.5%"
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['mode'], "YSF")

    def test_p25_line(self):
        line = "P25, received RF end of voice transmission from N0CALL to 10100, 2.0 seconds, BER: 0.0%"
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['mode'], "P25")
        self.assertEqual(e['ber'], "0.0")

    def test_nxdn_line(self):
        line = "NXDN, received RF end of voice transmission from JA1XXX to 65000, 1.2 seconds, BER: 0.0%"
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['mode'], "NXDN")

    def test_no_duration_is_ignored(self):
        self.assertIsNone(parser.parse_line("DMR Slot 2, received RF voice header from BA4SMQ to TG 1"))

    def test_out_of_range_duration(self):
        line = "end of voice transmission from BA4SMQ to TG 1, 99999.0 seconds"
        self.assertIsNone(parser.parse_line(line))

    def test_missing_ber_falls_back_to_zero(self):
        """No BER field must yield a string, never None | 无 BER 字段必须兜底为字符串"""
        line = ("end of voice transmission from BA4SMQ to TG 46001, "
                "3.4 seconds, 0% packet loss")
        e = parser.parse_line(line)
        self.assertIsNotNone(e)
        self.assertEqual(e['ber'], "0.0")
        self.assertIsInstance(e['ber'], str)

    def test_missing_loss_and_ber(self):
        e = parser.parse_line("end of data transmission from N0CALL to PRIVATE 12, 2 seconds")
        self.assertIsNotNone(e)
        self.assertEqual(e['loss'], "0")
        self.assertEqual(e['ber'], "0.0")
        self.assertEqual(e['rssi'], "")

    def test_ber_keeps_original_precision(self):
        e = parser.parse_line(
            "end of voice transmission from BA4SMQ to TG 1, 3.0 seconds, BER: 1.50%")
        self.assertEqual(e['ber'], "1.5")

    def test_rssi_float_is_truncated(self):
        e = parser.parse_line(
            "DMR Slot 1, received RF end of voice transmission from BA4SMQ to TG 1, "
            "3.0 seconds, BER: 0.0%, RSSI: -45.6 dBm")
        self.assertEqual(e['rssi'], "-45")


if __name__ == '__main__':
    unittest.main()
