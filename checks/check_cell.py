#!/usr/bin/env python3
"""Compare one cell's trace with what its pixels actually do.

Usage:
    python checks/check_cell.py <session> [file_id] [cell]     # default: first recording, cell 1

For the chosen cell (the number shown in the viewer) this prints the raw ROI
signal before and at the trace's peak, next to the dF/F0 value saved in the
trace CSV, and saves ``<file>_cell<N>_check.png`` in the results folder with
the raw (unprocessed) ROI trace, the saved dF/F0 trace and image crops from a
baseline frame and from the peak frame, with the ROI outlined.

Run the analysis first (it writes the trace CSV).
"""
import csv
import sys
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.dyes import load_session_recording      # noqa: E402
from calcium.protocol import build_epochs            # noqa: E402
from calcium.segmentation import load_or_segment     # noqa: E402
from calcium.sessionstore import session_from_argv        # noqa: E402


def read_csv_trace(path, cell):
    with open(path) as f:
        r = csv.reader(f)
        hdr = next(r)
        rows = list(r)
    name = f"cell_{cell:03d}"
    if name not in hdr:
        sys.exit(f"{path.name} has no column {name}")
    j = hdr.index(name)
    return np.array([float(row[j]) for row in rows])


def main(argv):
    cfg, fid = session_from_argv(argv)
    cell = int(argv[3]) if len(argv) > 3 else 1

    stacks, seg_img, _wf, t_s = load_session_recording(cfg, fid)
    t_min = t_s / 60.0
    labels, _proj = load_or_segment(cfg, seg_img, fid)
    if not 1 <= cell <= int(labels.max()):
        sys.exit(f"cell must be 1..{int(labels.max())}")
    roi = labels == cell
    eps = build_epochs(cfg.protocol[fid], t_min[-1], cfg.default_dc,
                       cfg.off_labels)

    csv_trace = read_csv_trace(cfg.out_dir / f"{fid}_traces.csv", cell)
    if len(csv_trace) != len(t_s):
        sys.exit(f"CSV has {len(csv_trace)} frames but the recording has "
                 f"{len(t_s)}: re-run the analysis for this session.")

    # raw ROI signal (ratio of the two channels for Fura-2)
    sig = [s[:, roi].mean(axis=1) for s in stacks]
    raw = sig[0] / np.maximum(sig[1], 1.0) if len(sig) == 2 else sig[0]

    first_on = eps[0][0] if eps else t_min[-1]
    base = t_min < first_on
    base[:3] = False
    if base.sum() < 3:
        base[:] = False
        base[3:8] = True
    f0 = float(np.median(raw[base]))
    k = int(np.argmax(csv_trace))
    raw_dff_at_peak = raw[k] / f0 - 1.0

    bg_px = ~(labels > 0)
    bg = float(np.median(seg_img[base][:, bg_px])) if bg_px.any() else np.nan
    img_base = np.median(seg_img[base], axis=0)

    print(f"session {cfg.name}, file {fid}, cell {cell}")
    print(f"ROI: {int(roi.sum())} px")
    print(f"peak of the saved trace: frame {k}, t = {t_min[k]:.2f} min, "
          f"dF/F0 = {csv_trace[k]:.2f}")
    print(f"raw ROI signal: baseline median {f0:.1f}, at that frame "
          f"{raw[k]:.1f}  ->  raw change {raw_dff_at_peak:+.2f} (x F0)")
    print(f"background (pixels outside ROIs, baseline): {bg:.1f}"
          f"   ROI baseline minus background: {f0 - bg:.1f}")
    print(f"raw max / min of the ROI trace: {raw.max():.1f} / {raw.min():.1f}")

    # ---- figure ----
    cy, cx = np.array(np.nonzero(roi)).mean(axis=1).astype(int)
    h = 30
    y0, y1 = max(cy - h, 0), min(cy + h, labels.shape[0])
    x0, x1 = max(cx - h, 0), min(cx + h, labels.shape[1])
    sample = seg_img[:: max(1, len(seg_img) // 30)]
    gmin, gmax = np.percentile(sample, 1), np.percentile(sample, 99.5)

    fig = plt.figure(figsize=(11, 8))
    gs = fig.add_gridspec(3, 2, height_ratios=[1, 1, 2.2], hspace=0.45)
    axr = fig.add_subplot(gs[0, :])
    axd = fig.add_subplot(gs[1, :], sharex=axr)
    axr.plot(t_min, raw, color="k", lw=1)
    axr.set_ylabel("raw ROI signal")
    axd.plot(t_min, csv_trace, color="C3", lw=1)
    axd.axhline(0, color="0.6", lw=0.5, ls="--")
    axd.set_ylabel("saved dF/F0")
    axd.set_xlabel("Time (min)")
    for ax in (axr, axd):
        for (s, e, *_r, lab) in eps:
            ax.axvspan(s, e, color="orange", alpha=0.15, lw=0)
        ax.axvline(t_min[k], color="C0", lw=0.8, ls=":")
    axr.set_title(f"file {fid}, cell {cell}: raw signal vs saved trace "
                  f"(dotted line = frame {k})", fontsize=10)

    # contrast fitted to this cell, the same for both columns so a change shows
    roi_hi = float(np.percentile(seg_img[k][roi], 99))
    cell_lo = 0.9 * min(bg if np.isfinite(bg) else f0, f0)
    cell_hi = 1.2 * max(roi_hi, f0)

    for col, (title, img) in enumerate([("baseline (median of pre-LIFU frames)",
                                         img_base),
                                        (f"peak frame {k}", seg_img[k])]):
        sub = gs[2, col].subgridspec(2, 1, hspace=0.25)
        for row, (scale, lo, hi) in enumerate([
                ("viewer contrast", gmin, gmax),
                ("contrast fitted to this cell", cell_lo, cell_hi)]):
            ax = fig.add_subplot(sub[row])
            crop = img[y0:y1, x0:x1]
            ax.imshow(crop, cmap="gray", vmin=lo, vmax=hi)
            ax.contour((labels[y0:y1, x0:x1] == cell).astype(float),
                       levels=[0.5], colors="yellow", linewidths=0.8)
            ax.set_xticks([]); ax.set_yticks([])
            ax.set_title(f"{title} - {scale}", fontsize=8)
    out = cfg.out_dir / f"{fid}_cell{cell}_check.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(f"\nfigure saved: {out}")


if __name__ == "__main__":
    main(sys.argv)
