"""Cells that lose their fluorescence (dye leak, cell death, detachment, ...).

A cell whose signal drops in one step to a fraction of its pre-stimulation
level and never comes back is not responding to anything: it is gone. The
rolling-percentile baseline of ``dff.py`` then falls to the post-loss level up
to half a window *before* the step, which shows up as a large fake rise in
dF/F0 just before the cell disappears. Such cells are flagged here and left
out of the statistics for every epoch that ends after the trace becomes
unreliable.
"""
from __future__ import annotations

import csv

import numpy as np
from scipy import sparse
from scipy.ndimage import median_filter

DROP_FRAC = 0.5    # signal falls below this fraction of its pre-stim level ...
STEP_FRAC = 0.6    # ... in a step: level just after < this x level just before
MIN_FRAMES = 5     # ... and stays low until the end (at least this many frames)
LOW_FRAC = 0.9     # share of the remaining frames that must be low


def roi_means(stack, labels, ncells):
    """Mean of ``stack`` ``[T,H,W]`` inside each ROI 1..ncells -> ``[ncells,T]``."""
    lab = labels.ravel()
    idx = np.flatnonzero((lab > 0) & (lab <= ncells))
    counts = np.bincount(lab[idx], minlength=ncells + 1)[1:]
    w = sparse.csr_matrix(
        (1.0 / np.maximum(counts[lab[idx] - 1], 1), (lab[idx] - 1, idx)),
        shape=(ncells, lab.size))
    flat = np.asarray(stack, dtype=np.float32).reshape(len(stack), -1).T
    return np.asarray(w @ flat)


def find_lost_cells(signal, base_mask):
    """First frame at which each cell lost its fluorescence (-1 = never).

    ``signal`` is the raw ROI intensity ``[n_cells, T]`` (channels summed for
    ratiometric dyes, so a calcium-dependent change of one channel does not
    count), ``base_mask`` the pre-stimulation frames.
    """
    signal = np.atleast_2d(np.asarray(signal, dtype=float))
    n, T = signal.shape
    lost = np.full(n, -1, dtype=int)
    if T < 2 * MIN_FRAMES:
        return lost
    ref = np.median(signal[:, base_mask], axis=1)
    sm = median_filter(signal, size=(1, 3), mode="nearest")
    for i in range(n):
        if not ref[i] > 0:
            continue
        low = sm[i] < DROP_FRAC * ref[i]
        for k in np.flatnonzero(low):
            if k < 1 or T - k < MIN_FRAMES:
                continue
            if low[k:].mean() < LOW_FRAC:
                continue
            pre = np.median(sm[i, max(0, k - 8):k])
            post = np.median(sm[i, k:k + MIN_FRAMES])
            if post < STEP_FRAC * pre:
                lost[i] = k
                break
    return lost


def baseline_margin_s(t_s, detrend, detrend_sec):
    """How long before a loss the rolling baseline can already be corrupted
    (half its window; nothing when detrending is off)."""
    if not detrend:
        return 0.0
    dt = float(np.median(np.diff(t_s)))
    win = max(5, int(round(detrend_sec / dt)) | 1)
    return (win // 2) * dt


def valid_until_s(t_s, lost_frame, margin_s):
    """Per cell: time (s) up to which its dF/F0 can be trusted (inf = always)."""
    out = np.full(len(lost_frame), np.inf)
    for i, k in enumerate(lost_frame):
        if k >= 0:
            out[i] = t_s[k] - margin_s
    return out


def write_cell_health(path, t_s, lost_frame, valid_until):
    """CSV with one row per lost cell (header only if none was lost)."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell", "lost_frame", "lost_min", "valid_until_min"])
        for i, k in enumerate(lost_frame):
            if k >= 0:
                w.writerow([i + 1, int(k), round(float(t_s[k]) / 60, 3),
                            round(float(valid_until[i]) / 60, 3)])


def load_cell_health(path, column="lost_min"):
    """``{cell: minute}`` from :func:`write_cell_health` output ({} if none):
    the loss time, or with ``column="valid_until_min"`` the time up to which
    the cell's dF/F0 was trusted."""
    try:
        with open(path) as f:
            return {int(r["cell"]): float(r[column])
                    for r in csv.DictReader(f)}
    except (OSError, KeyError, ValueError):
        return {}


def describe_losses(lost_min, valid_min, eps, win_ends, end_min=None):
    """When each lost cell was lost, and which stimulations it was left out of.

    ``lost_min`` / ``valid_min`` are ``{cell: minute}`` (see
    :func:`load_cell_health`), ``eps`` the analysed epochs ``(start, end, dose,
    dc, label)`` and ``win_ends`` their analysis window ends (minutes, as in
    ``metrics.epoch_metrics``, which leaves a cell out of an epoch whose window
    ends after its valid-until time). Returns ``{cell: {"lost_min", "when",
    "left_out": [labels]}}``; ``when`` is e.g. ``"during 5V"``,
    ``"after 5V (response window)"`` or ``"after END"``.
    """
    out = {}
    for c, t in sorted(lost_min.items()):
        if end_min is not None and t >= end_min:
            when = "after END"
        elif eps and t < eps[0][0]:
            when = "before the first stimulation"
        else:
            when = "between stimulations"
            for (s, e, *_r, lab), w in zip(eps, win_ends):
                if s <= t < e:
                    when = f"during {lab}"
                    break
                if e <= t < w:
                    when = f"after {lab} (response window)"
                    break
        valid = valid_min.get(c, t)
        left = [lab for (_s, _e, *_r, lab), w in zip(eps, win_ends)
                if valid < w - 1e-9]
        out[c] = dict(lost_min=t, when=when, left_out=left)
    return out


def loss_note(info):
    """Short text for one cell of :func:`describe_losses`."""
    left = info["left_out"]
    if not left:
        tail = "used in every stimulation"
    elif len(left) == 1:
        tail = f"left out of {left[0]}"
    else:
        tail = f"left out of {len(left)} stimulations ({left[0]} on)"
    return f"lost {info['lost_min']:.1f} min, {info['when']}: {tail}"


def _cells(cs):
    return ("cell " if len(cs) == 1 else "cells ") + ", ".join(map(str, cs))


def loss_summary(infos):
    """One line on a recording's lost cells (``describe_losses`` output)."""
    if not infos:
        return "no cell lost its fluorescence"
    out = [c for c, i in infos.items() if i["left_out"]]
    kept = [c for c, i in infos.items() if not i["left_out"]]
    parts = []
    if out:
        labs = list(dict.fromkeys(lab for c in out
                                  for lab in infos[c]["left_out"]))
        parts.append(f"{len(out)} left out of the statistics "
                     f"({_cells(out)}; {', '.join(labs)})")
    if kept:
        parts.append(f"{len(kept)} lost after the analysed windows, so used "
                     f"({_cells(kept)})")
    return f"{len(infos)} lost: " + "; ".join(parts)
