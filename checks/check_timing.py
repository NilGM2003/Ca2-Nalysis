#!/usr/bin/env python3
"""Print the time axis the analysis uses for one recording.

Usage:
    python checks/check_timing.py <session> [file_id]      # default: the first recording

Shows the first/last frame time, the frame interval (mean, min, max, and how
many intervals are irregular) and where each protocol epoch falls in frames,
so the app's time axis can be compared with what AQUACOSMOS reports.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.dyes import load_session_recording      # noqa: E402
from calcium.fg.units import fmt_clock            # noqa: E402
from calcium.protocol import build_epochs            # noqa: E402
from calcium.sessionstore import session_from_argv        # noqa: E402


def main(argv):
    cfg, fid = session_from_argv(argv)

    _stacks, _seg, _wf, t_s = load_session_recording(cfg, fid)
    t_s = np.asarray(t_s, float)
    T = len(t_s)
    dt = np.diff(t_s)
    med = float(np.median(dt))
    odd = int(np.sum(np.abs(dt - med) > 0.05 * med))

    print(f"session {cfg.name}, file {fid}: {T} frames")
    print(f"first frame  t = {t_s[0]:.3f} s   (the axis starts here)")
    print(f"last frame   t = {t_s[-1]:.3f} s = {fmt_clock(t_s[-1])} min:s")
    print(f"interval     mean {dt.mean():.4f} s, median {med:.4f} s, "
          f"min {dt.min():.4f} s, max {dt.max():.4f} s")
    print(f"irregular intervals (>5% from the median): {odd} of {len(dt)}")
    print(f"for comparison: {T - 1} intervals of 5.0 s = {fmt_clock((T - 1) * 5.0)}, "
          f"of 5.1 s = {fmt_clock((T - 1) * 5.1)}")

    eps = build_epochs(cfg.protocol[fid], t_s[-1] / 60.0, cfg.default_dc,
                       cfg.off_labels)
    print("\nprotocol epochs (app clock):")
    for (s, e, _dose, _dc, lab) in eps:
        i0 = int(np.searchsorted(t_s, s * 60))
        i1 = int(np.searchsorted(t_s, e * 60))
        print(f"  {lab:<18} {fmt_clock(s * 60)} -> {fmt_clock(e * 60)}   "
              f"frames {i0} -> {i1}")


if __name__ == "__main__":
    main(sys.argv)
