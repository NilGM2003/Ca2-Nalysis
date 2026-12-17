"""Tests for the duty cycle x PRF bar figure (dcprf.py)."""
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np                                    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium import dcprf                             # noqa: E402
from calcium.figstyle import combo_colors, family_color   # noqa: E402


def cell(file, dc, dose, responder, peak=1.0, auc=10.0, ttp_s=120.0):
    return dict(file=file, dc=dc, dose=dose, responder=responder,
                peak_dff=peak, auc=auc,
                onset_lat_s=5.0 if responder else np.nan,
                t_to_peak_s=ttp_s if responder else np.nan)


def records():
    recs = []
    # DC20, PRF1: 3 cells, 2 responders (files 1,2); PRF10: 2 cells, none respond
    recs += [cell("1", 20, 1, True, 1.0, 10, 60), cell("2", 20, 1, True, 3.0, 30, 180),
             cell("1", 20, 1, False)]
    recs += [cell("1", 20, 10, False), cell("2", 20, 10, False)]
    # DC40, PRF1: one responder
    recs += [cell("1", 40, 1, True, 2.0, 20, 300)]
    return recs


class Stats(unittest.TestCase):
    def test_grouping_and_recruitment(self):
        st = dcprf.dc_prf_stats(records())
        self.assertEqual(sorted(st), [20, 40])
        c = st[20][1]
        self.assertEqual((c["n_cells"], c["n_responders"], c["n_files"]), (3, 2, 2))
        self.assertAlmostEqual(c["recruitment_pct"], 200 / 3)
        self.assertEqual(st[20][10]["n_responders"], 0)
        self.assertEqual(st[20][10]["recruitment_pct"], 0.0)

    def test_values_are_responders_only_and_time_is_in_minutes(self):
        c = dcprf.dc_prf_stats(records())[20][1]
        self.assertEqual(list(c["peak"]), [1.0, 3.0])
        self.assertEqual(list(c["auc"]), [10.0, 30.0])
        self.assertEqual(list(c["ttp_min"]), [1.0, 3.0])       # 60 s, 180 s

    def test_empty(self):
        self.assertEqual(dcprf.dc_prf_stats([]), {})

    def test_rows(self):
        rows = dcprf.dc_prf_rows(dcprf.dc_prf_stats(records()))
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertEqual(set(r), set(dcprf.CSV_COLUMNS))
        first = rows[0]
        self.assertEqual((first["dc"], first["dose"], first["n_responders"]), (20, 1, 2))
        self.assertAlmostEqual(first["mean_peak_dff"], 2.0)
        none = rows[1]                                         # DC20, PRF10: no responders
        self.assertEqual((none["mean_peak_dff"], none["sem_auc"]), ("", ""))


class Drawing(unittest.TestCase):
    def test_figure_and_separate_panels_are_written(self):
        stats = dcprf.dc_prf_stats(records())
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "panels.png"
            dcprf.plot_dc_prf(out, stats)
            self.assertGreater(out.stat().st_size, 5000)
            paths = dcprf.plot_dc_prf_separate(tmp, stats, suffix="_x")
            self.assertEqual([p.name for p in paths],
                             ["dc_prf_recruitment_x.png", "dc_prf_peak_x.png",
                              "dc_prf_auc_x.png", "dc_prf_latency_x.png"])
            self.assertTrue(all(p.exists() for p in paths))

    def test_single_group_single_level_and_no_responders(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = dcprf.dc_prf_stats([cell("1", 40, 5, True), cell("1", 40, 5, False)])
            dcprf.plot_dc_prf(Path(tmp) / "a.png", one, dose_unit="V",
                              legend_title="Amplitude")
            none = dcprf.dc_prf_stats([cell("1", 20, 1, False), cell("1", 40, 1, False)])
            dcprf.plot_dc_prf(Path(tmp) / "b.png", none)
            self.assertTrue((Path(tmp) / "a.png").exists())
            self.assertTrue((Path(tmp) / "b.png").exists())



class SharedLevels(unittest.TestCase):
    """Figures of one session (one per voltage) share positions and colours."""

    def test_given_levels_fix_the_colour_of_each_prf(self):
        only_10 = dcprf.dc_prf_stats([cell("1", 20, 10, True)])
        look = dcprf._Look(only_10, "Hz", dc_order=[5, 20], levels=[10, 100])
        full = dcprf._Look(dcprf.dc_prf_stats(
            [cell("1", 20, 10, True), cell("1", 20, 100, True)]), "Hz")
        self.assertEqual(look.levels, [10, 100])
        self.assertEqual(look.color(20, 10), full.color(20, 10))

    def test_combination_colours_win_and_fill_the_legend(self):
        st = dcprf.dc_prf_stats(records())
        combos = combo_colors({(20, 1), (20, 10), (40, 1)})
        look = dcprf._Look(st, "Hz", combos=combos)
        self.assertEqual(look.color(40, 1), combos[(40, 1)])
        self.assertNotEqual(look.color(20, 1), look.color(40, 1))
        self.assertEqual(look.legend_labels,
                         ["20% DC, 1 Hz", "20% DC, 10 Hz", "40% DC, 1 Hz"])

    def test_figure_with_absent_group_and_level_is_written(self):
        stats = dcprf.dc_prf_stats([cell("1", 20, 10, True)])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "v.png"
            combos = combo_colors({(5, 10), (20, 10)})
            dcprf.plot_dc_prf(out, stats, dc_order=[5, 20], levels=[10, 100],
                              combos=combos)
            paths = dcprf.plot_dc_prf_separate(tmp, stats, dc_order=[5, 20],
                                               levels=[10, 100], combos=combos)
            self.assertTrue(out.exists() and all(p.exists() for p in paths))


class NoPrfLabels(unittest.TestCase):
    def test_bars_without_a_prf_get_shades_of_their_dc_family(self):
        # labels like "4V": bars keyed by voltage, combos by (dc, None)
        stats = {40: {1.0: None, 4.0: None}}
        look = dcprf._Look(stats, "V", combos=combo_colors({(40, None)}))
        self.assertEqual(look.legend_labels, ["40% DC, 1 V", "40% DC, 4 V"])
        self.assertNotEqual(look.color(40, 1.0), look.color(40, 4.0))
        self.assertEqual(look.color(40, 4.0), family_color(40, 1.0))


class ComboColours(unittest.TestCase):
    """A family per duty cycle, a shade per PRF, fixed by value."""

    def test_same_colour_whatever_else_the_session_has(self):
        alone = combo_colors({(20, 100.0)})[(20, 100.0)]
        many = combo_colors({(d, p) for d in (5, 20, 40)
                             for p in (1.0, 10.0, 100.0, 1000.0)})
        self.assertEqual(alone, many[(20, 100.0)])
        self.assertEqual(len(set(many.values())), 12)      # all distinct

    def test_prf_shade_darkens_and_dcs_differ(self):
        from calcium.figstyle import dc_family
        lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
        cols = combo_colors({(20, p) for p in (1.0, 10.0, 100.0, 1000.0)})
        shades = [lum(cols[(20, p)]) for p in (1.0, 10.0, 100.0, 1000.0)]
        self.assertEqual(shades, sorted(shades, reverse=True))
        self.assertEqual({dc_family(d) for d in (5, 20, 40)},
                         {"teal", "purple", "orange"})
        self.assertNotEqual(dc_family(60, [60, 80]), dc_family(80, [60, 80]))
        self.assertNotIn(dc_family(60, [60]), {"teal", "purple", "orange"})

    def test_four_duty_cycles_get_four_families_and_bars(self):
        from calcium.figstyle import dc_family
        dcs = [5, 20, 40, 60]
        self.assertEqual(len({dc_family(d, dcs) for d in dcs}), 4)
        recs = [cell("1", d, p, True) for d in dcs for p in (10, 100)]
        stats = dcprf.dc_prf_stats(recs)
        self.assertEqual(sorted(stats), dcs)
        combos = combo_colors({(d, float(p)) for d in dcs for p in (10, 100)})
        self.assertEqual(len(set(combos.values())), 8)
        look = dcprf._Look(stats, "Hz", combos=combos)
        self.assertEqual(len(look.legend_labels), 8)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "four.png"
            dcprf.plot_dc_prf(out, stats, combos=combos)
            self.assertTrue(out.exists())

if __name__ == "__main__":
    unittest.main()
