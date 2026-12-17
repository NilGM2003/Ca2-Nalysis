"""Session protocol -> sonication blocks (fg/schedule.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.fg.schedule import (build_schedule, check_experiment,   # noqa: E402
                                 to_mmss)
from calcium.fg.sonication import Limits                # noqa: E402
from calcium.protocol import mmss                       # noqa: E402

# Experiment 1 of session 20261204
EXP1 = [(2, "3V 10Hz@20DC"), (6, "STOP"), (8, "3.5V 10Hz@20DC"), (12, "STOP"),
        (14, "4V 10Hz@20DC"), (18, "STOP"), (20, "6V 10Hz@20DC"), (24, "STOP")]


class Schedule(unittest.TestCase):
    def test_session_protocol_becomes_blocks(self):
        blocks, errors, warnings = build_schedule(EXP1, 1.5e6)
        self.assertEqual((errors, warnings), ([], []))
        self.assertEqual([(b.on_s, b.off_s) for b in blocks],
                         [(120, 360), (480, 720), (840, 1080), (1200, 1440)])
        p = blocks[1].protocol
        self.assertEqual((p.amplitude_vpp, p.prf_hz, p.duty_cycle_pct,
                          p.freq_hz, p.duration_s, p.load),
                         (3.5, 10.0, 20.0, 1.5e6, 240.0, "50"))
        self.assertEqual(p.cycles_per_burst, 30000)

    def test_mmss_times_and_back_to_back_blocks(self):
        blocks, errors, warnings = build_schedule(
            [(0.30, "1V 100Hz@5DC"), (1.15, "2V 100Hz@5DC"), (2, "STOP")], 1.5e6)
        self.assertFalse(errors)
        self.assertEqual([(b.on_s, b.off_s) for b in blocks],
                         [(30, 75), (75, 120)])
        self.assertTrue(any("may switch on" in w for w in warnings))

    def test_end_is_not_a_switching_event(self):
        """END only cuts the analysis: a control after it is still delivered."""
        blocks, errors, _ = build_schedule(
            [(2, "3V 10Hz@20DC"), (4, "STOP"), (5, "END"),
             (6, "6V 10Hz@20DC"), (8, "STOP")], 1.5e6)
        self.assertFalse(errors)
        self.assertEqual([b.label for b in blocks],
                         ["3V 10Hz@20DC", "6V 10Hz@20DC"])

    def test_last_stimulation_needs_a_stop(self):
        _, errors, _ = build_schedule([(2, "3V 10Hz@20DC")], 1.5e6)
        self.assertTrue(any("add a STOP" in e for e in errors))

    def test_label_must_state_voltage_and_prf(self):
        _, errors, _ = build_schedule([(2, "100Hz@DC20"), (4, "STOP"),
                                       (5, "4.5V"), (6, "STOP")], 1.5e6)
        self.assertEqual(len(errors), 2)
        self.assertIn("voltage", errors[0])
        self.assertIn("PRF", errors[1])

    def test_default_duty_cycle_is_used_with_a_warning(self):
        blocks, errors, warnings = build_schedule(
            [(2, "3V 10Hz"), (4, "STOP")], 1.5e6, default_dc=40)
        self.assertFalse(errors)
        self.assertEqual(blocks[0].protocol.duty_cycle_pct, 40)
        self.assertTrue(any("duty cycle" in w for w in warnings))

    def test_limits_and_experiment_type_are_checked(self):
        # 15 min block: above the 600 s duration limit
        _, errors, _ = check_experiment(
            [(1, "3V 10Hz@20DC"), (16, "STOP")], 1.5e6, "50", 40, {"STOP"},
            Limits())
        self.assertTrue(any("Duration" in e for e in errors))
        _, errors, _ = check_experiment(
            [(1, "11V 10Hz@20DC"), (2, "STOP")], 1.5e6, "50", 40, {"STOP"},
            Limits())
        self.assertTrue(any("Amplitude" in e for e in errors))
        _, errors, _ = check_experiment(EXP1, 1.5e6, "50", 40, {"STOP"},
                                        Limits(), "chemical")
        self.assertTrue(errors)
        _, errors, _ = check_experiment(EXP1, 1.5e6, "50", 40, {"STOP"},
                                        Limits())
        self.assertEqual(errors, [])

    def test_no_stimulation_is_an_error(self):
        _, errors, _ = build_schedule([(2, "STOP")], 1.5e6)
        self.assertTrue(errors)


class MmSs(unittest.TestCase):
    def test_to_mmss_roundtrips_through_the_analysis_parser(self):
        self.assertEqual(to_mmss(550), 9.10)
        self.assertEqual(to_mmss(120.4), 2)
        self.assertEqual(to_mmss(59.6), 1)
        for s in range(0, 3600, 7):
            self.assertAlmostEqual(mmss(to_mmss(s)) * 60, s, places=6)


if __name__ == "__main__":
    unittest.main()
