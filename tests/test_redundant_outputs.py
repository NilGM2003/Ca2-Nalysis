"""A single duty cycle x PRF combination: no figures that repeat each other."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import numpy as np                                    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.outputs import DEFAULT_KEYS              # noqa: E402
from calcium.pipeline import _lifu_outputs, redundant_outputs   # noqa: E402


def cfg(out_dir=None, outputs=None):
    return SimpleNamespace(
        experiment_type="lifu", outputs=outputs, out_dir=out_dir,
        dose_exclude_files=set(), dose_exclude_dose=set(), dose_unit="V",
        dose_label="LIFUS amplitude (V)")


def cells(*stims):
    """Two responders per ``(volt, prf, dc)``."""
    return [dict(file="1", dose=v if np.isfinite(v) else p, volt=v, prf=p,
                 dc=dc, responder=True, peak_dff=1.0 + k, auc=10.0,
                 t_to_peak_s=60.0, n_activations=1, auc_global=10.0,
                 auc_activations=[10.0])
            for v, p, dc in stims for k in range(2)]


ONE = cells((3.0, 10.0, 20), (4.0, 10.0, 20))
TWO = cells((3.0, 10.0, 20), (4.0, 100.0, 20))
NO_VOLT = cells((np.nan, 10.0, 20))


class Redundant(unittest.TestCase):
    def test_only_with_one_combination_that_states_voltages(self):
        skip = redundant_outputs(cfg(), ONE)
        self.assertIn("dc_prf_single.png", skip)
        self.assertIn("intensity.png", skip)
        self.assertNotIn("intensity.csv", skip)
        self.assertFalse(any(k.startswith("intensity_combo") for k in skip))
        self.assertEqual(redundant_outputs(cfg(), TWO), set())
        self.assertEqual(redundant_outputs(cfg(), NO_VOLT), set())
        self.assertEqual(redundant_outputs(cfg(), []), set())

    def test_kept_when_the_figure_that_shows_it_is_not_chosen(self):
        self.assertEqual(redundant_outputs(
            cfg(outputs={"dc_prf.png", "intensity.png"}), ONE), set())

    def test_files_written(self):
        def names(recs):
            with tempfile.TemporaryDirectory() as tmp:
                _lifu_outputs(cfg(Path(tmp), set(DEFAULT_KEYS)), recs)
                return {p.name for p in Path(tmp).iterdir()}
        one = names(ONE)
        self.assertEqual(len([n for n in one if n.endswith(".png")]), 16)
        self.assertFalse(any(n.startswith("dc_prf") for n in one))
        self.assertIn("intensity_panels.csv", one)
        self.assertIn("intensity_panels_20DC_10Hz.png", one)
        two = names(TWO)
        self.assertIn("intensity_panels.png", two)
        self.assertIn("dc_prf_panels_3V.png", two)
        self.assertIn("dc_prf_panels.png", names(NO_VOLT))


if __name__ == "__main__":
    unittest.main()
