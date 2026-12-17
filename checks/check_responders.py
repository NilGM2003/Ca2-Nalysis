#!/usr/bin/env python3
"""List the cells whose peak dF/F0 exceeds the threshold and show which ones the
analysis counts as responders.

Usage:
    python checks/check_responders.py <session> [file_id]      # default: the first recording

For every epoch it prints the cells whose peak dF/F0 is above their threshold
and, next to it, how much the *raw* ROI signal really rose compared with the
``resp_pre_s`` before the epoch started and for how many frames dF/F0 was
above the threshold. The rules are the analysis's own
(``metrics.responder_tests``, run on what ``pipeline.analyze_file`` computed):
the raw signal must rise by at least ``resp_dff``, dF/F0 stay above the
threshold for ``resp_min_frames`` frames and rise by the threshold within
``resp_rise_s`` seconds; the others are listed as REJECTED. Also writes
``<file>_responder_check.csv`` to the results folder.
"""
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.metrics import responder_tests, t_to_frame   # noqa: E402
from calcium.pipeline import analyze_file            # noqa: E402
from calcium.sessionstore import session_from_argv   # noqa: E402


def main(argv):
    cfg, fid = session_from_argv(argv)
    res = analyze_file(cfg, fid)
    t_s, thr, n = res.t_s, res.threshold, res.ncells

    print(f"session {cfg.name}, file {fid}: {n} cells, baseline "
          f"{cfg.baseline_method if cfg.detrend else 'static (no detrend)'}")
    print(f"responder threshold = max({cfg.resp_k:g} x baseline SD, "
          f"{cfg.resp_dff:g})")
    if not n:
        sys.exit("no cells")
    print(f"thresholds in use: min {thr.min():.3f}, median "
          f"{np.median(thr):.3f}, max {thr.max():.3f}")
    print(f"'raw rise' = highest raw value in the epoch vs the median of the "
          f"{cfg.resp_pre_s:g} s before it\n")

    rows, n_resp, n_bad = [], 0, 0
    for (s, e, _dose, _dc, lab), w in zip(res.eps, res.win_ends):
        i0 = t_to_frame(t_s, s * 60)
        i1 = max(t_to_frame(t_s, w * 60), i0 + 1)
        t = responder_tests(res.c_dff, res.raw, t_s, s * 60, i0, i1, thr,
                            cfg.resp_dff, cfg.resp_min_frames, cfg.resp_pre_s,
                            cfg.resp_rise_s)
        frames_above = (res.c_dff[:, i0:i1] > thr[:, None]).sum(axis=1)
        print(f"{lab}   {s:.2f}-{e:.2f} min (analysed to {w:.2f} min)")
        print(f"  {'cell':>4} {'peak dF/F0':>10} {'thr':>6} {'raw rise':>9} "
              f"{'frames>thr':>10}  verdict")
        above = np.flatnonzero(t["peak"] > thr)
        for c in above:
            if res.valid_until_s[c] < w * 60:
                verdict = "LOST CELL (left out by the cell check)"
            elif t["responder"][c]:
                verdict = "counted"
                n_resp += 1
            else:
                why = []
                if not t["confirmed"][c]:
                    why.append("no raw rise (baseline artifact)")
                if not t["sustained"][c]:
                    why.append(f"< {cfg.resp_min_frames} consecutive frames")
                if not t["fast"][c]:
                    why.append(f"slow rise (only {t['rise'][c]:.2f} within "
                               f"{cfg.resp_rise_s:g} s: drift)")
                verdict = "REJECTED: " + ", ".join(why)
                n_bad += 1
            peak, raw_rise = float(t["peak"][c]), float(t["raw_rise"][c])
            print(f"  {c + 1:>4} {peak:>10.2f} {thr[c]:>6.2f} "
                  f"{raw_rise:>+9.2f} {int(frames_above[c]):>10}  {verdict}")
            rows.append([lab, c + 1, round(peak, 3), round(float(thr[c]), 3),
                         round(raw_rise, 3), int(frames_above[c]), verdict])
        if not len(above):
            print("  (no responders)")
        print()

    print(f"{n_resp} responder call(s) counted, {n_bad} rejected "
          f"(lost cells are listed separately).")
    out = cfg.out_dir / f"{fid}_responder_check.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["epoch", "cell", "peak_dff", "threshold", "raw_rise",
                    "frames_above_thr", "verdict"])
        w.writerows(rows)
    print(f"table saved: {out}")


if __name__ == "__main__":
    main(sys.argv)
