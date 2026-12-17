"""Tests for the lost-cell report (health.describe_losses and friends)."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.health import (describe_losses, load_cell_health,  # noqa: E402
                            loss_note, loss_summary, write_cell_health)

# two analysed stimulations, 2-6 and 10-12 min, windows to 7 and 13 min; END 14
EPS = [(2.0, 6.0, 2.0, 20, "2V"), (10.0, 12.0, 5.0, 20, "5V")]
ENDS = [7.0, 13.0]


class Describe(unittest.TestCase):
    def setUp(self):
        lost = {1: 1.0, 2: 3.0, 3: 6.5, 4: 8.0, 5: 11.0, 6: 15.0}
        self.info = describe_losses(lost, dict(lost), EPS, ENDS, end_min=14.0)

    def test_when(self):
        when = {c: i["when"] for c, i in self.info.items()}
        self.assertEqual(when, {1: "before the first stimulation",
                                2: "during 2V",
                                3: "after 2V (response window)",
                                4: "between stimulations",
                                5: "during 5V",
                                6: "after END"})

    def test_left_out_where_the_window_ends_after_the_loss(self):
        left = {c: i["left_out"] for c, i in self.info.items()}
        self.assertEqual(left, {1: ["2V", "5V"], 2: ["2V", "5V"],
                                3: ["2V", "5V"], 4: ["5V"], 5: ["5V"], 6: []})

    def test_rolling_baseline_margin_uses_valid_until(self):
        # lost at 8 min, but the rolling baseline is unreliable from 6.5 min
        info = describe_losses({1: 8.0}, {1: 6.5}, EPS, ENDS)
        self.assertEqual(info[1]["left_out"], ["2V", "5V"])

    def test_texts(self):
        self.assertEqual(loss_note(self.info[6]),
                         "lost 15.0 min, after END: used in every stimulation")
        self.assertEqual(loss_note(self.info[5]),
                         "lost 11.0 min, during 5V: left out of 5V")
        self.assertIn("left out of 2 stimulations", loss_note(self.info[1]))
        s = loss_summary(self.info)
        self.assertTrue(s.startswith("6 lost: 5 left out of the statistics "
                                     "(cells 1, 2, 3, 4, 5; 2V, 5V)"), s)
        self.assertTrue(s.endswith("so used (cell 6)"), s)
        self.assertEqual(loss_summary({}), "no cell lost its fluorescence")

    def test_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "1_cell_health.csv"
            t = np.arange(10) * 60.0
            write_cell_health(p, t, np.array([-1, 4]), np.array([np.inf, 210.0]))
            self.assertEqual(load_cell_health(p), {2: 4.0})
            self.assertEqual(load_cell_health(p, "valid_until_min"), {2: 3.5})


if __name__ == "__main__":
    unittest.main()
