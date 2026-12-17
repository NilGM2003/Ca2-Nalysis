"""Tests for protocol label parsing (protocol.py)."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.protocol import (analysis_end, build_epochs,  # noqa: E402
                              ignored_epochs, is_end, parse_dose,
                              parse_params, split_dc)


class DutyCycle(unittest.TestCase):
    def test_every_spelling_gives_the_duty_cycle(self):
        for lab in ("6V 10Hz@DC40", "6V 10Hz@40DC", "6V 10Hz40DC",
                    "6V 10Hz DC40", "6V 10Hz 40% DC", "6V 10Hz@40%DC",
                    "6V 10Hz dc 40", "6V 10Hz DC=40%"):
            with self.subTest(lab=lab):
                self.assertEqual(split_dc(lab), ("6V 10Hz", 40))
                self.assertEqual(parse_params(lab, 20), (6.0, 10.0, 40))
                self.assertEqual(parse_dose(lab, 20), (6.0, 40))

    def test_no_duty_cycle_uses_the_default(self):
        self.assertEqual(split_dc("4.5V"), ("4.5V", None))
        self.assertEqual(parse_dose("4.5V", 20), (4.5, 20))
        v, prf, dc = parse_params("4V 100Hz", 5)
        self.assertEqual((v, prf, dc), (4.0, 100.0, 5))

    def test_only_a_duty_cycle_and_fractions(self):
        self.assertEqual(parse_dose("8V@DC60"), (8.0, 60))
        self.assertEqual(parse_dose("100Hz@DC20"), (100.0, 20))
        self.assertEqual(split_dc("2V 1kHz@DC12.5"), ("2V 1kHz", 12.5))

    def test_chemical_labels_are_untouched(self):
        for lab in ("Yoda1@10uM", "DCPIB@10uM", "ISO"):
            with self.subTest(lab=lab):
                self.assertEqual(split_dc(lab), (lab, None))
        self.assertEqual(parse_dose("Yoda1@10uM", 40), (10.0, 40))
        self.assertTrue(math.isnan(parse_dose("DCPIB", 40)[0]))

    def test_epochs_carry_four_duty_cycles(self):
        ev = [(1, "1V 10Hz@DC5"), (2, "STOP"), (3, "1V 10Hz@20DC"),
              (4, "STOP"), (5, "1V 10Hz40DC"), (6, "STOP"),
              (7, "1V 10Hz 60%DC"), (8, "STOP")]
        eps = build_epochs(ev, 10, default_dc=20)
        self.assertEqual([e[3] for e in eps], [5, 20, 40, 60])


class AnalysisEnd(unittest.TestCase):
    """An END event: nothing after it is analysed."""
    events = [(2, "6V 10Hz@DC40"), (4, "END"), (6, "2V 10Hz@DC20"),
              (8, "STOP")]

    def test_only_epochs_before_end_are_analysed(self):
        eps = build_epochs(self.events, 20, 20)
        self.assertEqual(eps, [(2.0, 4.0, 6.0, 40, "6V 10Hz@DC40")])
        self.assertEqual(analysis_end(self.events), 4.0)

    def test_ignored_epochs_are_the_ones_after_end(self):
        ign = ignored_epochs(self.events, 20, 20)
        self.assertEqual(ign, [(6.0, 8.0, 2.0, 20, "2V 10Hz@DC20")])
        self.assertEqual(ignored_epochs(self.events[:2], 20, 20), [])

    def test_end_cuts_a_running_epoch_and_is_mmss_and_case_free(self):
        ev = [(2, "4V"), (3.30, "end"), (5, "STOP")]
        self.assertEqual(build_epochs(ev, 20, 20), [(2.0, 3.5, 4.0, 20, "4V")])
        self.assertTrue(is_end(" End "))
        self.assertFalse(is_end("ENDO 4V"))

    def test_no_end_changes_nothing(self):
        ev = [(2, "4V"), (4, "STOP"), (6, "5V")]
        self.assertIsNone(analysis_end(ev))
        self.assertEqual(len(build_epochs(ev, 10, 20)), 2)

    def test_end_before_everything_leaves_nothing(self):
        self.assertEqual(build_epochs([(0, "END"), (2, "4V")], 10, 20), [])


class NotAnalysedFigure(unittest.TestCase):
    def test_trace_figures_with_a_not_analysed_part_are_written(self):
        import tempfile
        import matplotlib
        matplotlib.use("Agg")
        import numpy as np
        from calcium import plotting
        ev = AnalysisEnd.events
        t = np.linspace(0, 10, 200)
        dff = np.random.default_rng(0).normal(0, 0.05, (3, len(t)))
        kw = dict(end_min=analysis_end(ev),
                  ignored_eps=ignored_epochs(ev, 10, 20))
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "t.png", Path(tmp) / "c.png"
            plotting.plot_celltraces(a, "1", t, dff, build_epochs(ev, 10, 20),
                                     3, **kw)
            plotting.plot_cells(b, "1", np.ones((8, 8)),
                                np.eye(8, dtype=int), dff, t,
                                build_epochs(ev, 10, 20), 3, **kw)
            self.assertTrue(a.exists() and b.exists())


if __name__ == "__main__":
    unittest.main()
