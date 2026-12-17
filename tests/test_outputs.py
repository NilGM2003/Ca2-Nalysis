"""Tests for the list of results a session can produce (outputs.py)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.outputs import (DEFAULT_KEYS, OUTPUTS, all_keys,    # noqa: E402
                             applicable_keys, default_keys, specs_for,
                             wanted)


def cfg(experiment_type, outputs=None):
    return SimpleNamespace(experiment_type=experiment_type, outputs=outputs)


class Registry(unittest.TestCase):
    def test_keys_are_unique(self):
        keys = [k for s in OUTPUTS for k in s.keys()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_formats_are_png_or_csv(self):
        for s in OUTPUTS:
            self.assertTrue(s.formats and set(s.formats) <= {"png", "csv"}, s.name)
            self.assertTrue(set(s.experiments) <= {"lifu", "chemical"}, s.name)

    def test_types_have_different_outputs(self):
        lifu, chem = applicable_keys("lifu"), applicable_keys("chemical")
        self.assertIn("dc_prf.png", lifu)
        self.assertNotIn("dc_prf.png", chem)
        self.assertIn("condition_summary.csv", chem)
        self.assertNotIn("condition_summary.csv", lifu)
        for common in ("cells.png", "celltraces.png", "cell_health.csv",
                       "traces.csv", "metrics.csv"):
            self.assertIn(common, lifu & chem)
        self.assertEqual(lifu | chem, all_keys())

    def test_specs_for_keeps_order_and_groups_together(self):
        groups = [s.group for s in specs_for("lifu")]
        seen = []
        for g in groups:                       # each group appears in one block
            if not seen or seen[-1] != g:
                seen.append(g)
        self.assertEqual(len(seen), len(set(seen)))


class Wanted(unittest.TestCase):
    def test_none_means_the_default_set(self):
        for k in ("dc_prf.png", "dc_prf.csv", "dc_prf_single.png",
                  "celltraces.png", "traces.csv", "cell_health.csv"):
            self.assertTrue(wanted(cfg("lifu"), k), k)
        for k in ("cells.png", "metrics.csv", "condition_summary.csv"):
            self.assertFalse(wanted(cfg("lifu"), k), k)
        self.assertTrue(wanted(cfg("chemical"), "condition_summary.csv"))
        self.assertTrue(wanted(cfg("chemical"), "traces.csv"))
        self.assertFalse(wanted(cfg("chemical"), "dc_prf.png"))
        self.assertFalse(wanted(cfg("chemical"), "metrics.csv"))

    def test_default_keys_are_valid_and_split_by_type(self):
        self.assertTrue(DEFAULT_KEYS <= all_keys())
        self.assertEqual(default_keys("lifu"),
                         {"dc_prf.png", "dc_prf.csv", "dc_prf_single.png",
                          "intensity.png", "intensity.csv",
                          "intensity_single.png", "intensity_combo.png",
                          "intensity_combo_single.png",
                          "dc_prf_act.png", "dc_prf_act_single.png",
                          "intensity_act.png", "intensity_act_single.png",
                          "intensity_combo_act.png",
                          "intensity_combo_act_single.png",
                          "dc_prf_dist.png", "dc_prf_dist.csv",
                          "dc_prf_dist_single.png",
                          "intensity_combo_dist.png",
                          "intensity_combo_dist.csv",
                          "intensity_combo_dist_single.png",
                          "celltraces.png", "traces.csv", "cell_health.csv",
                          "responders.csv"})
        self.assertEqual(default_keys("chemical"),
                         {"celltraces.png", "traces.csv", "cell_health.csv",
                          "responders.csv", "condition_summary.csv"})

    def test_everything_is_still_available_when_chosen(self):
        c = cfg("lifu", applicable_keys("lifu"))
        self.assertTrue(wanted(c, "cells.png"))
        self.assertTrue(wanted(c, "metrics.csv"))

    def test_explicit_selection(self):
        c = cfg("lifu", {"traces.csv", "dc_prf.png"})
        self.assertTrue(wanted(c, "traces.csv"))
        self.assertTrue(wanted(c, "dc_prf.png"))
        self.assertFalse(wanted(c, "dc_prf.csv"))
        self.assertFalse(wanted(c, "cells.png"))

    def test_selection_never_enables_the_wrong_type(self):
        c = cfg("chemical", {"dc_prf.png", "condition_summary.csv"})
        self.assertFalse(wanted(c, "dc_prf.png"))
        self.assertTrue(wanted(c, "condition_summary.csv"))


if __name__ == "__main__":
    unittest.main()
