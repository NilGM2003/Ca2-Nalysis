"""Tests for the intensity figure (intensity.py)."""
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np                                    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium import intensity                         # noqa: E402
from calcium.figstyle import combo_colors             # noqa: E402


def cell(file, volt, dc, prf, responder, peak=1.0, auc=10.0, ttp_s=120.0):
    return dict(file=file, dose=volt, volt=volt, dc=dc, prf=prf,
                responder=responder, peak_dff=peak, auc=auc,
                onset_lat_s=5.0 if responder else np.nan,
                t_to_peak_s=ttp_s if responder else np.nan)


def records():
    return [
        # DC20 / 100 Hz at 2 V: 2 cells, 1 responder; at 4 V: 2 responders
        cell("1", 2.0, 20, 100.0, True, 1.0, 10, 60), cell("1", 2.0, 20, 100.0, False),
        cell("1", 4.0, 20, 100.0, True, 2.0, 20, 120),
        cell("2", 4.0, 20, 100.0, True, 4.0, 40, 240),
        # DC5 / 10 Hz at 4 V: no responders
        cell("2", 4.0, 5, 10.0, False),
        # no voltage in the label: left out
        cell("3", np.nan, 20, 100.0, True),
    ]


class Stats(unittest.TestCase):
    def test_grouping_by_series_and_voltage(self):
        st = intensity.intensity_stats(records())
        self.assertEqual(list(st), [(5, 10.0), (20, 100.0)])
        self.assertEqual(list(st[(20, 100.0)]), [2.0, 4.0])
        c2 = st[(20, 100.0)][2.0]
        self.assertEqual((c2["n_cells"], c2["n_responders"]), (2, 1))
        self.assertAlmostEqual(c2["recruitment_pct"], 50.0)
        c4 = st[(20, 100.0)][4.0]
        self.assertEqual(c4["n_files"], 2)
        np.testing.assert_allclose(c4["peak"], [2.0, 4.0])
        np.testing.assert_allclose(c4["ttp_min"], [2.0, 4.0])
        self.assertEqual(st[(5, 10.0)][4.0]["n_responders"], 0)

    def test_labels_without_prf_form_one_series_per_dc(self):
        st = intensity.intensity_stats([cell("1", 1.0, 40, np.nan, True),
                                        cell("1", 4.0, 40, np.nan, False)])
        self.assertEqual(list(st), [(40, None)])
        self.assertEqual(list(st[(40, None)]), [1.0, 4.0])

    def test_rows(self):
        rows = intensity.intensity_rows(intensity.intensity_stats(records()))
        self.assertEqual(len(rows), 3)
        self.assertEqual(set(rows[0]), set(intensity.CSV_COLUMNS))
        r = [r for r in rows if r["dc"] == 20 and r["volt"] == 4.0][0]
        self.assertEqual((r["mean_peak_dff"], r["n_responders"]), (3.0, 2))
        none = [r for r in rows if r["dc"] == 5][0]
        self.assertEqual(none["mean_peak_dff"], "")       # no responders

    def test_empty(self):
        self.assertEqual(intensity.intensity_stats([]), {})


class Drawing(unittest.TestCase):
    def test_colour_is_the_combination_colour(self):
        st = intensity.intensity_stats(records())
        combos = combo_colors({(5, 10.0), (20, 100.0), (20, 10.0)})
        styles = intensity._series_styles(st, combos, [5, 20])
        self.assertEqual(styles[(20, 100.0)]["color"], combos[(20, 100.0)])
        self.assertNotEqual(styles[(5, 10.0)]["color"],
                            styles[(20, 100.0)]["color"])
        self.assertNotEqual(styles[(5, 10.0)]["marker"],
                            styles[(20, 100.0)]["marker"])

    def test_figure_and_separate_panels_are_written(self):
        st = intensity.intensity_stats(records())
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "panels.png"
            intensity.plot_intensity(out, st)
            self.assertGreater(out.stat().st_size, 5000)
            paths = intensity.plot_intensity_separate(tmp, st, suffix="_x")
            self.assertEqual([p.name for p in paths],
                             ["intensity_recruitment_x.png",
                              "intensity_peak_x.png", "intensity_auc_x.png",
                              "intensity_latency_x.png"])
            self.assertTrue(all(p.exists() for p in paths))

    def test_single_voltage_and_no_responders(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = intensity.intensity_stats([cell("1", 3.0, 20, 10.0, True)])
            intensity.plot_intensity(Path(tmp) / "a.png", one)
            none = intensity.intensity_stats([cell("1", 3.0, 20, 10.0, False),
                                              cell("1", 5.0, 20, 10.0, False)])
            intensity.plot_intensity(Path(tmp) / "b.png", none)
            self.assertTrue((Path(tmp) / "a.png").exists())
            self.assertTrue((Path(tmp) / "b.png").exists())


class PerCombination(unittest.TestCase):
    def test_suffix(self):
        self.assertEqual(intensity.combo_suffix(20, 100.0), "_20DC_100Hz")
        self.assertEqual(intensity.combo_suffix(40, None), "_40DC")

    def test_one_set_per_combination(self):
        st = intensity.intensity_stats(records())
        with tempfile.TemporaryDirectory() as tmp:
            paths = intensity.plot_intensity_per_combo(tmp, st, suffix="_x")
            names = {p.name for p in paths}
            self.assertEqual(len(paths), 2 * 5)          # 2 combos x (1 + 4)
            for tag in ("_5DC_10Hz_x", "_20DC_100Hz_x"):
                self.assertIn(f"intensity_panels{tag}.png", names)
                for kind in ("recruitment", "peak", "auc", "latency"):
                    self.assertIn(f"intensity_{kind}{tag}.png", names)
            self.assertTrue(all(p.exists() for p in paths))
            only = intensity.plot_intensity_per_combo(tmp, st, single=False)
            self.assertEqual(len(only), 2)

if __name__ == "__main__":
    unittest.main()
