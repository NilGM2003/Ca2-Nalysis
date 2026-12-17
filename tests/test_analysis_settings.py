"""Tests for the analysis settings that live in the session (baseline method,
responder rule) and the settings.json written with the results.

    uv run python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.config import SessionConfig              # noqa: E402
from calcium.dff import (compute_dff, display_dff,         # noqa: E402
                         uses_epoch_baseline)
from calcium.gui import model                         # noqa: E402
from calcium.metrics import (activations, analysis_windows,  # noqa: E402
                             epoch_metrics, fast_rise)
from calcium.pipeline import run_settings, write_run_settings   # noqa: E402


def lifu_cfg(tmp, **over):
    kw = dict(name="s1", data_dir=Path(tmp) / "data", out_dir=Path(tmp) / "out",
              file_ids=["1"], protocol={"1": [(2, "4V"), (4, "STOP")]})
    kw.update(over)
    return SessionConfig(**kw)


class Config(unittest.TestCase):
    def test_defaults_keep_the_previous_behaviour(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = lifu_cfg(tmp)
        self.assertEqual((c.baseline_method, c.baseline_window_s,
                          c.resp_min_frames, c.resp_pre_s, c.resp_rise_s),
                         ("rolling", 40.0, 3, 60.0, 60.0))

    def test_roundtrip_and_old_json_without_the_new_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = lifu_cfg(tmp, baseline_method="epoch", baseline_window_s=30,
                         resp_min_frames=5, resp_pre_s=45, resp_post_s=90,
                         resp_rise_s=30, auc_post_peak_s=45)
            self.assertEqual(SessionConfig.from_dict(c.to_dict()), c)
            old = lifu_cfg(tmp).to_dict()
            for k in ("baseline_method", "baseline_window_s",
                      "resp_min_frames", "resp_pre_s", "resp_post_s",
                      "resp_rise_s", "auc_post_peak_s"):
                old.pop(k)
            self.assertEqual(SessionConfig.from_dict(old).baseline_method,
                             "rolling")

    def test_unknown_baseline_method_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                lifu_cfg(tmp, baseline_method="median")


class Baseline(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(200) * 2.0                # 2 s frames
        rng = np.random.default_rng(1)
        self.x = 100 + rng.normal(0, 1, (3, 200)) - 0.05 * self.t
        self.mask = self.t < 60
        self.eps = [(100.0, 160.0), (240.0, 300.0)]

    def test_method_changes_the_result(self):
        roll = compute_dff(self.x, self.t, self.mask, True, 100, 20,
                           self.eps, method="rolling")
        ep = compute_dff(self.x, self.t, self.mask, True, 100, 20,
                         self.eps, method="epoch")
        ep_short = compute_dff(self.x, self.t, self.mask, True, 100, 20,
                               self.eps, method="epoch", window_s=10)
        self.assertFalse(np.allclose(roll, ep))
        self.assertFalse(np.allclose(ep, ep_short))

    def test_display_trace_has_no_step_at_the_epoch_baselines(self):
        # a cell that stays up after the first epoch: the per-epoch F0
        # re-zeroes it before the second epoch, the display trace does not
        x = np.full(200, 100.0)
        x[self.t >= 100] = 150.0
        ep = compute_dff(x, self.t, self.mask, True, 100, 20, self.eps,
                         method="epoch")
        disp = display_dff(x, self.t, self.eps)
        self.assertAlmostEqual(ep[-1], 0.0)          # re-zeroed
        self.assertAlmostEqual(disp[-1], 0.5)        # still 50 % above
        self.assertAlmostEqual(disp[0], 0.0)
        self.assertEqual(display_dff(self.x, self.t, self.eps).shape,
                         self.x.shape)

    def test_epoch_only_when_detrending_with_known_epochs(self):
        self.assertTrue(uses_epoch_baseline(True, self.eps, "epoch"))
        self.assertFalse(uses_epoch_baseline(False, self.eps, "epoch"))
        self.assertFalse(uses_epoch_baseline(True, None, "epoch"))
        self.assertFalse(uses_epoch_baseline(True, self.eps, "rolling"))
        with self.assertRaises(ValueError):
            uses_epoch_baseline(True, self.eps, "bogus")


class AnalysisWindow(unittest.TestCase):
    eps = [(2.0, 6.0, 1, 20, "a"), (7.0, 11.0, 4, 20, "b"),
           (13.0, 17.0, 4, 20, "c")]

    def test_windows(self):
        self.assertEqual(analysis_windows(self.eps), [6.0, 11.0, 17.0])
        # 60 s after; the last one stops at the end of the recording
        self.assertEqual(analysis_windows(self.eps, 60, 0, 17.5),
                         [7.0, 12.0, 17.5])
        # never into the next epoch's 40 s baseline window
        w = analysis_windows(self.eps, 120, 40, 30)
        self.assertAlmostEqual(w[0], 7 - 40 / 60)
        self.assertAlmostEqual(w[1], 13 - 40 / 60)
        self.assertEqual(w[2], 19.0)
        # a gap shorter than the baseline window: no extension, not shorter
        self.assertEqual(analysis_windows([(1, 2), (2.2, 3)], 60, 40), [2, 4])

    def test_late_response_is_measured(self):
        t = np.arange(0, 600, 2.0)
        x = np.zeros((1, len(t)))
        x[0, (t >= 250) & (t < 280)] = 1.0       # after the 120-240 s epoch
        eps = [(2.0, 4.0, 4.0, 20, "4V")]
        args = ("1", eps, t, x[0], x, np.array([0.01]), 1, 0.1, 3.0)
        _, cells = epoch_metrics(*args)
        self.assertFalse(cells[0]["responder"])
        _, cells = epoch_metrics(*args, post_s=60)
        self.assertTrue(cells[0]["responder"])
        self.assertAlmostEqual(cells[0]["t_to_peak_s"], 130.0)
        self.assertEqual((cells[0]["cell"], cells[0]["label"]), (1, "4V"))

    def test_window_stops_at_the_protocol_end(self):
        # the late response at 250-280 s lies after END (4.10 = 250 s)
        t = np.arange(0, 600, 2.0)
        x = np.zeros((1, len(t)))
        x[0, (t >= 250) & (t < 280)] = 1.0
        eps = [(2.0, 4.0, 4.0, 20, "4V")]
        args = ("1", eps, t, x[0], x, np.array([0.01]), 1, 0.1, 3.0)
        rows, cells = epoch_metrics(*args, post_s=60, stop_min=250 / 60)
        self.assertFalse(cells[0]["responder"])
        self.assertAlmostEqual(rows[0]["t_window_end_min"], round(250 / 60, 2))


class ResponderRule(unittest.TestCase):
    def test_min_frames_is_a_setting(self):
        t = np.arange(100) * 1.0
        c = np.zeros((1, 100))
        c[0, 50:54] = 1.0                            # 4 frames above threshold
        raw = 100 * (1 + c)
        args = ("1", [(45 / 60, 70 / 60, 4.0, 40, "4V")], t, c[0], c,
                np.array([0.01]), 1, 0.1, 3.0)
        n = lambda **kw: epoch_metrics(*args, raw=raw, **kw)[0][0]["n_responders"]
        self.assertEqual(n(min_frames=3), 1)
        self.assertEqual(n(min_frames=5), 0)

    def _two_cells(self):
        # 5 s frames; stimulation 120-360 s, analysed to 420 s
        t = np.arange(0, 600, 5.0)
        drift = np.clip((t - 120) / 300 * 0.2, 0, None)    # 0.2 over 5 min
        fast = np.where((t >= 380) & (t < 400), 0.5, 0.0)   # late transient
        c = np.vstack([drift, fast])
        raw = 100 * (1 + c)
        args = ("1", [(2.0, 6.0, 2.0, 20, "2V")], t, c.mean(0), c,
                np.array([0.01, 0.01]), 2, 0.1, 3.0)
        return lambda **kw: epoch_metrics(*args, raw=raw, post_s=60, **kw)[1]

    def test_slow_drift_is_not_a_response(self):
        cells = self._two_cells()(rise_s=60)
        self.assertEqual([c["responder"] for c in cells], [False, True])
        self.assertAlmostEqual(cells[1]["t_to_peak_s"], 260.0)

    def test_rise_check_off(self):
        cells = self._two_cells()()                   # default: off
        self.assertEqual([c["responder"] for c in cells], [True, True])
        self.assertAlmostEqual(cells[0]["t_to_peak_s"], 295.0)
        cells = self._two_cells()(rise_s=0)
        self.assertTrue(cells[0]["responder"])

    def test_activations_need_a_return_to_half_the_threshold(self):
        seg = np.array([0, .3, .3, .3, .08, .3, .3, .3, .0, .0, .3, .3, .3, .2])
        # dips to 0.08 (> 0.05): still the first one; 0.0 ends it
        self.assertEqual(activations(seg, 0.1, 3), [(1, 8), (10, 14)])
        self.assertEqual(activations(seg[:3], 0.1, 3), [])

    def _first_then_bigger(self, plateau=False):
        # 5 s frames; stimulation 120-360 s, analysed to 420 s
        t = np.arange(0, 600, 5.0)
        x = np.zeros(len(t))
        x[(t >= 150) & (t < 170)] = 0.5               # first: 4 frames
        x[(t >= 300) & (t < 330)] = 2.0               # second, bigger
        if plateau:
            x[t >= 380] = 3.0                         # stays high (dying)
        c = x[None]
        args = ("1", [(2.0, 6.0, 2.0, 20, "2V")], t, x, c,
                np.array([0.01]), 1, 0.1, 3.0)
        return lambda **kw: epoch_metrics(*args, raw=100 * (1 + c),
                                          post_s=60, **kw)

    def test_peak_and_time_to_peak_are_the_first_activation(self):
        rows, cells = self._first_then_bigger()(auc_post_s=60)
        c = cells[0]
        self.assertTrue(c["responder"])
        self.assertEqual(c["n_activations"], 2)
        self.assertAlmostEqual(c["onset_lat_s"], 30.0)
        self.assertAlmostEqual(c["t_to_peak_s"], 30.0)
        self.assertAlmostEqual(c["peak_dff"], 0.5)
        self.assertEqual(rows[0]["mean_responder_n_activations"], 2.0)

    def test_auc_spans_the_rise_to_a_fixed_time_after_the_peak(self):
        run = self._first_then_bigger()
        # rise from 145 s (0) to 150 s, plateau to 165 s, peak at 150 s;
        # 60 s after the peak = 210 s, so the second activation is outside
        auc = run(auc_post_s=60)[1][0]["auc"]
        self.assertAlmostEqual(auc, 0.5 * 5 / 2 + 0.5 * 15 + 0.5 * 5 / 2)
        # a cell that stays high afterwards gets the same AUC
        self.assertAlmostEqual(self._first_then_bigger(True)(
            auc_post_s=60)[1][0]["auc"], auc)
        # 0: the whole window, as before (includes the second activation)
        self.assertGreater(run(auc_post_s=0)[1][0]["auc"], 60)

    def test_single_activation_and_global_auc(self):
        c = self._first_then_bigger()(auc_post_s=60)[1][0]
        # first: 10 (as above); second: rise 295-300 s, 2.0 to 325 s, 0 at
        # 330 s: 5 + 50 + 5
        self.assertEqual(len(c["auc_activations"]), 2)
        self.assertAlmostEqual(c["auc_activations"][0], 10.0)
        self.assertAlmostEqual(c["auc_activations"][1], 60.0)
        # global: the whole window, both activations
        self.assertAlmostEqual(c["auc_global"], 70.0)
        # a cell that goes up and stays up (from 380 s): a third activation
        # of its own; the first two and their AUCs do not change
        d = self._first_then_bigger(True)(auc_post_s=60)[1][0]
        self.assertEqual(d["n_activations"], 3)
        self.assertEqual(d["auc_activations"][:2], c["auc_activations"])
        self.assertGreater(d["auc_global"], 70.0)

    def test_summary_pools_single_activation_aucs(self):
        from calcium.figstyle import summarize_cells, summary_values
        cells = [dict(file="1", responder=True, t_to_peak_s=30.0,
                      peak_dff=1.0, auc=5.0, n_activations=2,
                      auc_global=12.0, auc_activations=[4.0, 6.0]),
                 dict(file="1", responder=True, t_to_peak_s=30.0,
                      peak_dff=1.0, auc=5.0, n_activations=1,
                      auc_global=8.0, auc_activations=[2.0]),
                 dict(file="1", responder=False, t_to_peak_s=np.nan,
                      peak_dff=0.0, auc=1.0, n_activations=0,
                      auc_global=1.0, auc_activations=[])]
        v = summary_values(summarize_cells(cells))
        self.assertEqual(v["n_activations_total"], 3)
        self.assertEqual(v["mean_auc_single"], 4.0)
        self.assertEqual(v["mean_auc_global"], 10.0)
        self.assertEqual(v["mean_n_activations"], 1.5)

    def test_fast_rise_counts_from_before_the_onset(self):
        t = np.arange(0, 100, 5.0)
        x = np.zeros((1, 20))
        x[0, 10:] = 0.3                            # step at frame 10 (50 s)
        self.assertAlmostEqual(fast_rise(x, t, 10, 20, 30)[0], 0.3)
        x = np.linspace(0, 0.95, 20)[None]         # 0.05 per frame
        self.assertAlmostEqual(fast_rise(x, t, 10, 20, 30)[0], 0.3)


class Form(unittest.TestCase):
    def test_new_settings_go_through_the_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "data").mkdir()
            f = model.default_form()
            f.update(name="s1", data_dir=str(Path(tmp) / "data"),
                     file_ids=["1"], protocols={"1": "2, 4V\n4, STOP"},
                     baseline_method="epoch", baseline_window_s="30",
                     resp_min_frames="5", resp_pre_s="45",
                     resp_post_s="90", resp_rise_s="30",
                     auc_post_peak_s="45")
            cfg = model.build_config(f, Path(tmp) / "ws")
            self.assertEqual((cfg.baseline_method, cfg.baseline_window_s,
                              cfg.resp_min_frames, cfg.resp_pre_s,
                              cfg.resp_post_s, cfg.resp_rise_s,
                              cfg.auc_post_peak_s),
                             ("epoch", 30.0, 5, 45.0, 90.0, 30.0, 45.0))
            self.assertEqual(model.build_config(model.form_from_config(cfg),
                                                Path(tmp) / "ws"), cfg)
            f.update(baseline_method="bogus", resp_min_frames="0",
                     resp_post_s="-1", resp_rise_s="-5",
                     auc_post_peak_s="-1")
            with self.assertRaises(model.FormError) as e:
                model.build_config(f, Path(tmp) / "ws")
            self.assertEqual(len(e.exception.problems), 5)


class SettingsFile(unittest.TestCase):
    def test_written_with_session_constants_and_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = lifu_cfg(tmp, baseline_method="epoch")
            cfg.out_dir.mkdir()
            path = write_run_settings(cfg)
            d = json.loads(path.read_text())
            self.assertEqual(path.name, "settings.json")
            self.assertEqual(d["session"]["baseline_method"], "epoch")
            self.assertIn("health.DROP_FRAC", d["constants"])
            self.assertIn("dc_prf.png", d["outputs_chosen"])
            self.assertNotIn("cells.png", d["outputs_chosen"])
            self.assertTrue(d["code_version"])
            self.assertEqual(run_settings(cfg)["session"], d["session"])


if __name__ == "__main__":
    unittest.main()
