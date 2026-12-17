"""Manual stimulation: settings -> one checked block, settings file."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.fg import manual                       # noqa: E402
from calcium.fg.afg1022 import SimulatedAFG         # noqa: E402
from calcium.fg.runner import FINISHED, Runner      # noqa: E402
from calcium.fg.sonication import Limits            # noqa: E402


class Block(unittest.TestCase):
    def test_valid_settings_give_one_block_from_zero(self):
        b, errors, _ = manual.manual_block(
            {"vpp": "3", "prf_hz": "10", "dc_pct": "20", "duration_s": "5",
             "carrier_khz": "1500", "load": "50"}, Limits())
        self.assertEqual(errors, [])
        self.assertEqual((b.on_s, b.off_s), (0.0, 5.0))
        self.assertEqual(b.label, "manual 3V 10Hz@20DC")
        self.assertEqual(b.protocol.cycles_per_burst, 30000)
        self.assertEqual(b.protocol.channels, [1])

    def test_typos_and_limits_block_it(self):
        ok = dict(manual.DEFAULTS)
        b, errors, _ = manual.manual_block({**ok, "vpp": "3V"}, Limits())
        self.assertIsNone(b)
        self.assertIn("Amplitude", errors[0])
        b, errors, _ = manual.manual_block({**ok, "vpp": "50"}, Limits())
        self.assertIsNone(b)
        self.assertIn("outside the allowed range", errors[0])
        b, errors, _ = manual.manual_block({**ok, "duration_s": "0,5"},
                                           Limits())
        self.assertIsNotNone(b)          # decimal comma accepted

    def test_runner_switches_on_at_once_and_off_after_duration(self):
        b, _, _ = manual.manual_block({**manual.DEFAULTS, "duration_s": "2"},
                                      Limits())
        drv = SimulatedAFG()
        drv.connect()
        r = Runner(drv, [b], clock=lambda: 0.0)
        r.start(now=100.0)
        r.poll(now=100.0)
        self.assertEqual(drv.state["OUTPUT1:STATE"], "ON")
        r.poll(now=102.0)
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        self.assertEqual(drv.state["OUTPUT2:STATE"], "OFF")
        self.assertEqual(r.state, FINISHED)
        self.assertEqual(r.end_reason, "completed")


class Settings(unittest.TestCase):
    def test_round_trip_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fg" / "manual.json"
            self.assertEqual(manual.load_settings(path), manual.DEFAULTS)
            manual.save_settings(path, {**manual.DEFAULTS, "vpp": "4.5"})
            self.assertEqual(manual.load_settings(path)["vpp"], "4.5")
            path.write_text("not json")
            self.assertEqual(manual.load_settings(path), manual.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
