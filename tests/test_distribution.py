"""Distribution figures: violin + box + cells, their CSV rows, their group
in the Results tab."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np                                            # noqa: E402
import matplotlib                                             # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt                               # noqa: E402

from calcium.figstyle import (DIST_PANELS, distribution_values,  # noqa: E402
                              draw_violin, summarize_cells)
from calcium.dcprf import dc_prf_dist_rows, dc_prf_stats      # noqa: E402
from calcium.gui.model import group_result_files              # noqa: E402


def _cell(peak, file="1", dc=20, dose=10.0, resp=True):
    return dict(file=file, dc=dc, dose=dose, responder=resp,
                t_to_peak_s=30.0 if resp else np.nan, peak_dff=peak,
                auc=peak * 10, n_activations=1 if resp else 0,
                auc_global=peak * 12, auc_activations=[peak * 10] if resp else [])


class Values(unittest.TestCase):
    def test_known_numbers(self):
        v = distribution_values([1, 2, 3, 4, 5])
        self.assertEqual((v["n"], v["median"], v["q1"], v["q3"]),
                         (5, 3.0, 2.0, 4.0))
        self.assertAlmostEqual(v["sd"], np.std([1, 2, 3, 4, 5], ddof=1),
                               places=4)
        self.assertEqual((v["min"], v["max"]), (1.0, 5.0))

    def test_empty_and_single(self):
        self.assertEqual(distribution_values([])["n"], 0)
        self.assertEqual(distribution_values([])["median"], "")
        one = distribution_values([2.0])
        self.assertEqual((one["n"], one["sd"], one["median"]), (1, 0.0, 2.0))

    def test_rows_one_per_group_and_metric(self):
        cells = [_cell(p) for p in (0.5, 1.0, 1.5)] + [_cell(0.8, dose=100.0)]
        rows = dc_prf_dist_rows(dc_prf_stats(cells))
        self.assertEqual(len(rows), 2 * len(DIST_PANELS))
        peak = next(r for r in rows if r["dose"] == 10.0
                    and r["metric"] == "peak")
        self.assertEqual((peak["n"], peak["median"]), (3, 1.0))


class Violin(unittest.TestCase):
    def _draw(self, peaks):
        c = summarize_cells([_cell(p) for p in peaks]
                            + [_cell(0.0, resp=False)])
        fig, ax = plt.subplots()
        top = draw_violin(ax, 0, c, "peak", "peak", "C0",
                          np.random.default_rng(0))
        n_violins = len(ax.collections) - 1            # minus the dots
        plt.close(fig)
        return top, n_violins

    def test_violin_only_with_enough_values(self):
        self.assertEqual(self._draw([]), (0.0, -1))     # nothing drawn
        for peaks in ([1.0], [1.0, 2.0], [1.0, 2.0, 3.0, 4.0],
                      [1.0] * 6):
            top, n = self._draw(peaks)
            self.assertEqual(n, 0, peaks)
            self.assertGreaterEqual(top, max(peaks))
        top, n = self._draw([0.5, 1.0, 1.5, 2.0, 4.0])
        self.assertEqual(n, 1)
        self.assertGreaterEqual(top, 4.0)


class ResultsGroups(unittest.TestCase):
    def test_distribution_files_join_their_groups(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("intensity_dist_peak_20DC_10Hz.png",
                         "intensity_distribution_20DC_10Hz.png",
                         "intensity_panels_20DC_10Hz.png",
                         "dc_prf_distribution_4V.png",
                         "dc_prf_dist_auc_single_4V.png",
                         "dc_prf_panels_4V.png"):
                (Path(d) / name).write_bytes(b"")
            groups = dict(group_result_files(d, []))
        self.assertEqual([p.name for p in groups["Intensity: 20% DC, 10 Hz"]],
                         ["intensity_panels_20DC_10Hz.png",
                          "intensity_distribution_20DC_10Hz.png",
                          "intensity_dist_peak_20DC_10Hz.png"])
        self.assertEqual([p.name for p in groups["Duty cycle × PRF: 4 V"]],
                         ["dc_prf_panels_4V.png",
                          "dc_prf_distribution_4V.png",
                          "dc_prf_dist_auc_single_4V.png"])


if __name__ == "__main__":
    unittest.main()
