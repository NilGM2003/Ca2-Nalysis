"""Tests for the viewer's image capture (no window needed)."""
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np                                    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.viewer import (COLORMAPS, capture_name,  # noqa: E402
                            label_positions, render_frame_png)
from calcium.export import load_responders, write_responders   # noqa: E402
from calcium.plotting import stim_text                # noqa: E402


class Capture(unittest.TestCase):
    def test_name_has_frame_time_and_colormap(self):
        self.assertEqual(capture_name("3", 170, 14.45, "green"),
                         "3_frame0170_14m27s_green.png")

    def test_png_is_written_with_and_without_cells(self):
        frame = np.random.default_rng(0).random((60, 80))
        labels = np.zeros((60, 80), int)
        labels[10:20, 10:20] = 1
        labels[30:45, 40:60] = 2
        with tempfile.TemporaryDirectory() as tmp:
            for name, cmap in COLORMAPS:
                p = render_frame_png(Path(tmp) / "sub" / f"{name}.png", frame,
                                     labels, {1, 2}, cmap, (0.0, 1.0),
                                     {1: "red"}, caption="t = 1 min")
                self.assertGreater(p.stat().st_size, 1000)
            plain = render_frame_png(Path(tmp) / "plain.png", frame, labels,
                                     set(), "gray", (0.0, 1.0))
            from PIL import Image
            with Image.open(plain) as im:      # 3x the pixel size, same aspect
                self.assertEqual(im.size, (240, 180))


class Luts(unittest.TestCase):
    def test_dc_colours_ice_and_fire_are_offered(self):
        from calcium.viewer import LUT_LABELS
        names = [n for n, _ in COLORMAPS]
        for n in ("gray", "ice", "fire", "teal", "purple", "orange"):
            self.assertIn(n, names)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(LUT_LABELS["purple"], "purple (20% DC)")


class Labels(unittest.TestCase):
    def test_numbers_sit_outside_their_roi_inside_the_image(self):
        labels = np.zeros((100, 120), int)
        labels[40:60, 50:70] = 1
        labels[10:25, 90:110] = 2
        labels[70:95, 5:30] = 3
        pos = label_positions(labels)
        self.assertEqual(set(pos), {1, 2, 3})
        for c, ((x, y), (ex, ey)) in pos.items():
            self.assertTrue(0 <= x < 120 and 0 <= y < 100)
            self.assertEqual(labels[int(round(y)), int(round(x))], 0)
            # the leader starts at the ROI's edge
            self.assertTrue(abs(labels[int(round(ey)), int(round(ex))] - c) == 0
                            or labels[int(round(ey)), int(round(ex))] == 0)

    def test_neighbours_get_different_spots(self):
        labels = np.zeros((80, 80), int)
        labels[30:40, 30:40] = 1
        labels[30:40, 42:52] = 2
        (p1, _), (p2, _) = label_positions(labels)[1], label_positions(labels)[2]
        self.assertGreater(np.hypot(p1[0] - p2[0], p1[1] - p2[1]), 3)


class StimText(unittest.TestCase):
    def test_two_lines(self):
        self.assertEqual(stim_text("4V 10Hz@DC20", 20), ("4 V", "10 Hz, 20% DC"))
        self.assertEqual(stim_text("100Hz@DC20", 20), ("100 Hz", "20% DC"))
        self.assertEqual(stim_text("Yoda1@10uM", 40), ("Yoda1", "10 µM"))
        self.assertEqual(stim_text("ISO", 40), ("ISO", ""))


class Responders(unittest.TestCase):
    def test_roundtrip(self):
        rows = [dict(cell=1, label="1V", t_start_min=2.0, responder=False,
                     peak_dff=0.1, auc=1.0, onset_lat_s=np.nan,
                     t_to_peak_s=np.nan),
                dict(cell=1, label="4V", t_start_min=8.0, responder=True,
                     peak_dff=1.5, auc=40.0, onset_lat_s=12.0,
                     t_to_peak_s=60.0),
                dict(cell=2, label="1V", t_start_min=2.0, responder=False,
                     peak_dff=0.0, auc=0.0, onset_lat_s=np.nan,
                     t_to_peak_s=np.nan)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "1_responders.csv"
            write_responders(p, rows)
            self.assertEqual(load_responders(p), {1: ["4V"], 2: []})
            self.assertIsNone(load_responders(Path(tmp) / "missing.csv"))


if __name__ == "__main__":
    unittest.main()
