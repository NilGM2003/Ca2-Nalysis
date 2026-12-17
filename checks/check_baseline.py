#!/usr/bin/env python3
"""Compare the dF/F0 baseline methods on one session.

Usage:
    python checks/check_baseline.py <session> [n_examples]      # default: 8

Runs the per-file analysis three times, changing only how F0 is obtained:

  rolling   the session's rolling low percentile (detrend_sec / detrend_pct),
            looking back and ahead of every frame
  epoch     median of the baseline_window_s before each stimulation, held
            through the epoch (looks only backwards)
  anchored  PROTOTYPE, not in the pipeline: a single exponential
            (bleaching / slow drift) fitted per cell through the same
            pre-stimulation windows only, so a response can never raise its
            own baseline; uses the rolling method's lost-cell margin

Everything else (segmentation, responder rule, lost-cell exclusion) is the
session's. Writes to <out_dir>/baseline_check/:

  baseline_summary.csv / .png   recruitment, peak, AUC, time to peak per
                                duty cycle x PRF x voltage, method side by side
  baseline_paired.csv / .png    the same cell in the same epoch under each
                                method (peak and AUC against the epoch method)
  baseline_traces.png           raw signal + each method's F0 for the strongest
                                responses, to see where F0 follows a response
"""
import csv
import dataclasses
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium import pipeline                          # noqa: E402
from calcium.figstyle import (PANELS, STYLE, combo_colors,  # noqa: E402
                              combo_label, mean_sem)
from calcium.intensity import intensity_rows, intensity_stats  # noqa: E402
from calcium.levels import combo_of                  # noqa: E402
from calcium.sessionstore import session_from_argv   # noqa: E402

METHODS = ("rolling", "epoch", "anchored")
METHOD_COLORS = {"rolling": "#D55E00", "epoch": "#0072B2",
                 "anchored": "#009E73"}             # Okabe-Ito, colour-blind safe

_orig_compute_dff = pipeline.compute_dff
_orig_load = pipeline.load_session_recording

STATE = dict(mode=None, fid=None)
RECORDINGS = {}       # fid -> loaded recording (read the TIFs once)
CURVES = {}           # (mode, fid) -> (traces, f0)


# ------------------------------------------------------------ anchored F0
def anchored_f0(traces, t_s, epochs_s, window_s):
    """Per-cell exponential through the pre-stimulation windows only."""
    x = np.atleast_2d(np.asarray(traces, float))
    times, values = [], []
    prev_end = -np.inf
    for s, e in epochs_s:
        lo = max(s - window_s, prev_end)
        idx = np.flatnonzero((t_s >= lo) & (t_s < s))
        idx = idx[idx >= 3]                        # skip settling frames
        if len(idx) >= 3:
            times.append(t_s[idx].mean())
            values.append(np.median(x[:, idx], axis=1))
        prev_end = e
    if not values:                                 # nothing to anchor on
        f0 = np.repeat(np.median(x[:, 3:11], axis=1)[:, None], x.shape[1], 1)
    elif len(values) == 1:
        f0 = np.repeat(values[0][:, None], x.shape[1], 1)
    else:
        logv = np.log(np.maximum(np.array(values), 1e-6))   # [anchors, cells]
        slope, icpt = np.polyfit(np.array(times), logv, 1)
        f0 = np.exp(icpt[:, None] + slope[:, None] * t_s[None, :])
    return f0[0] if np.ndim(traces) == 1 else f0


# ------------------------------------------------- hooks into the pipeline
def _compute_dff(traces, t_s, base_mask, detrend=True, detrend_sec=200.0,
                 pct=20, epochs_s=None, method="rolling", window_s=40.0):
    if STATE["mode"] == "anchored" and epochs_s:
        f0 = anchored_f0(traces, t_s, epochs_s, window_s)
        dff = (traces - f0) / np.maximum(f0, 1e-6)
    else:
        dff = _orig_compute_dff(traces, t_s, base_mask, detrend, detrend_sec,
                                pct, epochs_s, method=method,
                                window_s=window_s)
        f0 = traces / np.maximum(1.0 + dff, 1e-6)
    if np.ndim(traces) == 2:
        CURVES[(STATE["mode"], STATE["fid"])] = (np.asarray(traces), f0)
    return dff


def _load(cfg, fid):
    if fid not in RECORDINGS:
        RECORDINGS[fid] = _orig_load(cfg, fid)
    return RECORDINGS[fid]


pipeline.compute_dff = _compute_dff
pipeline.load_session_recording = _load


# ------------------------------------------------------------------ running
def run(cfg):
    out = {}
    for mode in METHODS:
        STATE["mode"] = mode
        mcfg = dataclasses.replace(
            cfg, baseline_method="rolling" if mode == "anchored" else mode)
        rows, eps = [], {}
        for fid in pipeline.recorded_file_ids(cfg):
            STATE["fid"] = fid
            res = pipeline.analyze_file(mcfg, fid)
            rows += res.cell_rows
            eps[fid] = (res.t_min, res.eps)
        out[mode] = rows
        n = sum(r["responder"] for r in rows)
        print(f"{mode:9s} {len(rows):5d} cell-epochs, {n:4d} responders")
    return out, eps


def _kept(cfg, rows):
    return [r for r in rows if r["file"] not in cfg.dose_exclude_files
            and r["dose"] not in cfg.dose_exclude_dose]


# ------------------------------------------------------------------ summary
def summary(cfg, by_mode, folder):
    stats = {m: intensity_stats(_kept(cfg, rows)) for m, rows in by_mode.items()}
    table = []
    for m in METHODS:
        for r in intensity_rows(stats[m]):
            table.append(dict(method=m, **r))
    cols = list(table[0])
    with open(folder / "baseline_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(table)

    groups = sorted({(dc, prf, v) for m in METHODS
                     for (dc, prf), by_v in stats[m].items() for v in by_v},
                    key=lambda g: (g[0], -1 if g[1] is None else g[1], g[2]))
    width = 0.27
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(4, 1, figsize=(max(10, 1.25 * len(groups)), 17))
        for ax, (kind, letter, ylabel, key) in zip(axes, PANELS):
            for j, m in enumerate(METHODS):
                for gi, (dc, prf, v) in enumerate(groups):
                    c = stats[m].get((dc, prf), {}).get(v)
                    if c is None:
                        continue
                    x = gi + (j - 1) * width
                    if kind == "recruitment":
                        h, s = c["recruitment_pct"], 0
                        ax.text(x, h + 1, f"{c['n_responders']}", ha="center",
                                va="bottom", fontsize=9)
                    else:
                        if not len(c[key]):
                            continue
                        h, s = mean_sem(c[key])
                    ax.bar(x, h, width, color=METHOD_COLORS[m],
                           edgecolor="black", linewidth=0.8,
                           label=m if gi == 0 else None)
                    if s:
                        ax.errorbar(x, h, yerr=s, fmt="none", ecolor="black",
                                    capsize=3, elinewidth=1.2)
            ax.set_xticks(range(len(groups)))
            ax.set_xticklabels([f"{combo_label(dc, prf)}\n{v:g} V"
                                for dc, prf, v in groups], fontsize=11)
            ax.set_ylabel(ylabel)
            ax.text(-0.06, 1.05, letter, transform=ax.transAxes, fontsize=24)
        axes[0].legend(title="Baseline", ncol=3, frameon=False,
                       loc="lower center", bbox_to_anchor=(0.5, 1.05))
        fig.tight_layout()
        fig.savefig(folder / "baseline_summary.png")
        plt.close(fig)
    return table


# ------------------------------------------------------------------- paired
def paired(cfg, by_mode, folder):
    """The same cell in the same epoch under every method."""
    def keyed(rows):
        return {(r["file"], r["cell"], r["t_start_min"]): r
                for r in _kept(cfg, rows)}
    k = {m: keyed(rows) for m, rows in by_mode.items()}
    common = sorted(set.intersection(*(set(d) for d in k.values())))
    rows = []
    for key in common:
        r0 = k["epoch"][key]
        row = dict(file=key[0], cell=key[1], label=r0["label"], dc=r0["dc"],
                   prf=combo_of(r0)[1], volt=r0["volt"])
        for m in METHODS:
            row[f"peak_{m}"] = round(k[m][key]["peak_dff"], 4)
            row[f"auc_{m}"] = round(k[m][key]["auc"], 3)
            row[f"resp_{m}"] = int(k[m][key]["responder"])
        rows.append(row)
    with open(folder / "baseline_paired.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    any_resp = [r for r in rows if any(r[f"resp_{m}"] for m in METHODS)]
    colors = combo_colors({(r["dc"], r["prf"]) for r in rows})
    lines = []
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(2, 2, figsize=(13, 12))
        for row_i, (metric, lab) in enumerate(
                (("peak", r"Peak $\Delta F/F_0$"),
                 ("auc", r"AUC ($\Delta F/F_0 \cdot \mathrm{s}$)"))):
            for col_i, m in enumerate(("rolling", "anchored")):
                ax = axes[row_i, col_i]
                xe = np.array([r[f"{metric}_epoch"] for r in any_resp])
                ym = np.array([r[f"{metric}_{m}"] for r in any_resp])
                both = np.array([r["resp_epoch"] and r[f"resp_{m}"]
                                 for r in any_resp], bool)
                col = [colors[(r["dc"], r["prf"])] for r in any_resp]
                ax.scatter(xe[both], ym[both], c=[col[i] for i in np.flatnonzero(both)],
                           s=34, edgecolor="black", linewidth=0.6,
                           label="responder in both")
                ax.scatter(xe[~both], ym[~both], facecolor="white",
                           edgecolor=[col[i] for i in np.flatnonzero(~both)],
                           s=34, linewidth=1.2, label="responder in one")
                hi = max(xe.max(), ym.max()) * 1.05 if len(xe) else 1
                lo = min(0, xe.min(), ym.min()) if len(xe) else 0
                ax.plot([lo, hi], [lo, hi], color="0.5", ls="--", lw=1)
                ax.set_xlim(lo, hi)
                ax.set_ylim(lo, hi)
                ax.set_aspect("equal")
                ax.set_xlabel(f"{lab}, epoch baseline")
                ax.set_ylabel(f"{lab}, {m} baseline")
                pos = (xe > 0) & both
                ratio = float(np.median(ym[pos] / xe[pos])) if pos.any() else np.nan
                ax.set_title(f"{m} / epoch: median ratio {ratio:.2f}", fontsize=14)
                lines.append(f"{metric:4s} {m:8s}/epoch median ratio "
                             f"{ratio:.2f} (n={int(pos.sum())})")
        axes[0, 0].legend(frameon=False, loc="upper left", fontsize=11)
        fig.tight_layout()
        fig.savefig(folder / "baseline_paired.png")
        plt.close(fig)

    agree = {m: sum(r["resp_epoch"] == r[f"resp_{m}"] for r in rows)
             for m in ("rolling", "anchored")}
    for m in ("rolling", "anchored"):
        only_m = sum(r[f"resp_{m}"] and not r["resp_epoch"] for r in rows)
        only_e = sum(r["resp_epoch"] and not r[f"resp_{m}"] for r in rows)
        lines.append(f"responder calls {m:8s} vs epoch: agree {agree[m]}/"
                     f"{len(rows)}, only {m} {only_m}, only epoch {only_e}")
    return rows, lines


# ------------------------------------------------------------------- traces
def traces(cfg, rows, eps, folder, n, stim):
    """Raw signal and each method's F0 for the strongest responses."""
    best = sorted((r for r in rows if any(r[f"resp_{m}"] for m in METHODS)),
                  key=lambda r: -max(r[f"peak_{m}"] for m in METHODS))
    picked, seen = [], set()
    for r in best:                                    # one panel per cell
        if (r["file"], r["cell"]) not in seen:
            seen.add((r["file"], r["cell"]))
            picked.append(r)
        if len(picked) == n:
            break
    if not picked:
        return
    ncol = 2
    nrow = int(np.ceil(len(picked) / ncol))
    with plt.rc_context({**STYLE, "font.size": 12, "axes.labelsize": 13,
                         "xtick.labelsize": 11, "ytick.labelsize": 11}):
        fig, axes = plt.subplots(nrow, ncol, figsize=(16, 3.6 * nrow),
                                 squeeze=False)
        for ax, r in zip(axes.ravel(), picked):
            fid, c = r["file"], r["cell"]
            t_min, file_eps = eps[fid]
            raw = CURVES[("epoch", fid)][0][c - 1]      # cells count from 1
            for (s, e, _d, _dc, lab) in file_eps:
                ax.axvspan(s, e, color=stim.get(lab, "0.85"), alpha=0.18, lw=0)
            ax.plot(t_min, raw, color="black", lw=1.2, label="raw signal")
            for m in METHODS:
                ax.plot(t_min, CURVES[(m, fid)][1][c - 1], color=METHOD_COLORS[m],
                        lw=2, label=f"F0 {m}")
            peaks = ", ".join(f"{m} {r[f'peak_{m}']:.2f}" for m in METHODS)
            ax.set_title(f"File {fid}, cell {c}: peak in {r['label']}: {peaks}",
                         fontsize=11, loc="left")
            ax.set_xlim(t_min[0], t_min[-1])
            ax.set_xlabel("Time (min)")
            ax.set_ylabel("Raw signal" + (" (340/380)"
                                          if cfg.dye == "fura2" else ""))
        for ax in axes.ravel()[len(picked):]:
            ax.axis("off")
        handles, labels = axes[0, 0].get_legend_handles_labels()
        fig.legend(handles, labels, ncol=4, frameon=False, loc="upper center",
                   bbox_to_anchor=(0.5, 1.0))
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        fig.savefig(folder / "baseline_traces.png")
        plt.close(fig)


def main(argv):
    cfg = session_from_argv(argv, with_file=False)
    n = int(argv[2]) if len(argv) > 2 else 8
    folder = Path(cfg.out_dir) / "baseline_check"
    folder.mkdir(parents=True, exist_ok=True)
    print(f"{cfg.name}: {cfg.dye}, rolling window {cfg.detrend_sec:g} s at "
          f"p{cfg.detrend_pct}, epoch window {cfg.baseline_window_s:g} s")
    by_mode, eps = run(cfg)
    summary(cfg, by_mode, folder)
    rows, lines = paired(cfg, by_mode, folder)
    traces(cfg, rows, eps, folder, n, pipeline.stim_colors(cfg))
    print("\n".join(lines))
    print(f"-> {folder}")


if __name__ == "__main__":
    main(sys.argv)
