"""Tests for the protocol block table's conversions (no window needed).

    uv run python -m unittest tests.test_gui_blocks -v
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from calcium.gui import blocks as B                  # noqa: E402
from calcium.gui import model                        # noqa: E402

TYPICAL = "2, 2V 10Hz@20DC\n6, STOP\n7.59, END\n8, 6V 10Hz@20DC\n9, STOP"


def round_trip(text, off=("STOP",)):
    bl, until = B.text_to_blocks(text, off)
    return B.blocks_to_text(bl, until, off[0])


class RoundTrip(unittest.TestCase):
    def test_typical_session(self):
        bl, until = B.text_to_blocks(TYPICAL)
        self.assertEqual(until, "7.59")
        self.assertEqual(bl, [B.Block("2", "6", "2V 10Hz@20DC"),
                              B.Block("8", "9", "6V 10Hz@20DC")])
        self.assertEqual(round_trip(TYPICAL), TYPICAL)

    def test_back_to_back_and_open_end(self):
        text = "2, 1V\n4, 2V\n6, STOP\n8, 3V"
        bl, _ = B.text_to_blocks(text)
        self.assertEqual([(b.start, b.stop) for b in bl],
                         [("2", "4"), ("4", "6"), ("8", "")])
        self.assertEqual(round_trip(text), text)

    def test_odd_labels_and_chemical(self):
        for text in ("1, 10Hz@DC40\n3, STOP", "1, 0.6V\n2.30, STOP",
                     "1, Yoda 1\n5, ISO", "1, sham\n2, STOP\n3, END"):
            self.assertEqual(round_trip(text), text)

    def test_other_off_label(self):
        text = "2, ISO\n5, WASH"
        self.assertEqual(round_trip(text, ("WASH",)), text)

    def test_stored_sessions_round_trip(self):
        files = sorted((ROOT / "sessions").glob("*.json"))
        if not files:
            self.skipTest("no session files")
        for f in files:
            d = json.loads(f.read_text())
            off = tuple(model._items(d.get("off_labels", "STOP"))
                        if isinstance(d.get("off_labels"), str)
                        else d.get("off_labels") or ["STOP"])
            for fid, ev in d.get("protocol", {}).items():
                text = model.protocol_to_text(ev)
                with self.subTest(file=f.name, fid=fid):
                    self.assertEqual(
                        model.parse_protocol_text(round_trip(text, off)),
                        model.parse_protocol_text(text))

    def test_overlap_surfaces_as_protocol_error(self):
        text = B.blocks_to_text([B.Block("2", "6", "1V"),
                                 B.Block("4", "8", "2V")])
        with self.assertRaises(ValueError):
            model.parse_protocol_text(text)
        self.assertIn((1, "start"), B.check_blocks(
            [B.Block("2", "6", "1V"), B.Block("4", "8", "2V")]))

    def test_colon_times(self):
        self.assertEqual(B.blocks_to_text([B.Block("1:30", "2:00", "1V")]),
                         "1.30, 1V\n2.00, STOP")


class Fields(unittest.TestCase):
    def test_lifu(self):
        self.assertEqual(B.lifu_fields("6V 10Hz@20DC"),
                         {"v": "6", "prf": "10", "dc": "20"})
        self.assertEqual(B.lifu_fields("1V 10Hz@DC20"),
                         {"v": "1", "prf": "10", "dc": "20"})
        self.assertEqual(B.lifu_fields("10Hz@DC40"),
                         {"v": "", "prf": "10", "dc": "40"})
        self.assertEqual(B.lifu_fields("4.5V"), {"v": "4.5", "prf": "", "dc": ""})
        self.assertIsNone(B.lifu_fields("sham"))
        self.assertIsNone(B.lifu_fields("6V sham"))
        self.assertEqual(B.lifu_label("6", "10", "20"), "6V 10Hz@20DC")
        self.assertEqual(B.lifu_label("", "100", "5"), "100Hz@5DC")
        self.assertEqual(B.lifu_label("4.5"), "4.5V")

    def test_chemical(self):
        self.assertEqual(B.chem_fields("Yoda1@10uM"),
                         {"name": "Yoda1", "conc": "10uM"})
        self.assertEqual(B.chem_label("Yoda1", ""), "Yoda1")
        self.assertEqual(B.label_of({"name": "ISO", "conc": "1uM"},
                                    "chemical"), "ISO@1uM")
        self.assertEqual(B.fields_of("sham", "lifu"), {"label": "sham"})


class Checks(unittest.TestCase):
    def test_bad_cells(self):
        bad = B.check_blocks([B.Block("x", "", "1V"), B.Block("5", "4", "2V")],
                             until="3.75")
        self.assertEqual(bad, {(0, "start"), (1, "stop"), (-1, "until")})
        self.assertEqual(B.check_blocks([B.Block("2", "6", "1V")], "7.59"),
                         set())

    def test_control(self):
        self.assertTrue(B.is_control(B.Block("8", "9", "x"), "7.59"))
        self.assertFalse(B.is_control(B.Block("2", "6", "x"), "7.59"))
        self.assertFalse(B.is_control(B.Block("8", "9", "x"), ""))


class Series(unittest.TestCase):
    def test_spread(self):
        self.assertEqual(B.spread_values("2,3,4,5"), ["2", "3", "4", "5"])
        self.assertEqual(B.spread_values("2-6:2"), ["2", "4", "6"])
        self.assertEqual(B.spread_values("2-4"), ["2", "3", "4"])
        self.assertEqual(B.spread_values("2,3 x2"), ["2", "2", "3", "3"])
        self.assertEqual(B.spread_values("1,2", 5), ["1", "2", "1", "2", "1"])
        self.assertEqual(B.spread_values("ISO, Yoda1"), ["ISO", "Yoda1"])
        self.assertEqual(B.spread_values("0.5-1.5:0.5"), ["0.5", "1", "1.5"])
        with self.assertRaises(ValueError):
            B.spread_values(" ")

    def test_series(self):
        bl = B.series("2", 30, "2", 3, ["1V", "2V", "3V"])
        self.assertEqual([(b.start, b.stop, b.label) for b in bl],
                         [("2", "2.30", "1V"), ("4", "4.30", "2V"),
                          ("6", "6.30", "3V")])
        with self.assertRaises(ValueError):
            B.series("2", 180, "2", 3, "1V")

    def test_next_block(self):
        nb = B.next_block([B.Block("2", "6", "2V")])
        self.assertEqual((nb.start, nb.stop, nb.label), ("7", "11", "2V"))
        nb = B.next_block([B.Block("2", "3", "a"), B.Block("5", "6", "b")])
        self.assertEqual((nb.start, nb.stop), ("8", "9"))
        self.assertEqual(B.fmt_minutes(2.5), "2.30")


if __name__ == "__main__":
    unittest.main()
