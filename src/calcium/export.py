"""Export per-cell ΔF/F0 traces to CSV (time + stimulation + one column/cell)."""
from __future__ import annotations

import csv

import numpy as np

from .metrics import t_to_frame


def stim_columns(t_s, eps):
    """Per-frame stimulation state from the ON epochs.

    Returns ``(label, dose, dc)`` arrays of length T. Frames outside any
    epoch are labelled "OFF" with dose/dc = 0.
    """
    T = len(t_s)
    label = np.array(["OFF"] * T, dtype=object)
    dose = np.zeros(T)
    dc = np.zeros(T, int)
    for (s, e, v, d, lab) in eps:
        i0 = t_to_frame(t_s, s * 60)
        i1 = max(t_to_frame(t_s, e * 60), i0 + 1)
        label[i0:i1] = lab
        dose[i0:i1] = v
        dc[i0:i1] = d
    return label, dose, dc


def write_cell_traces(path, fid, t_s, c_dff, eps):
    """Wide CSV: frame, time_s, time_min, stim_label, dose, dc, cell_001..N.

    Cell columns hold the (detrended) ΔF/F0 value for each ROI at each frame,
    plus a ``cell_mean`` column (mean across cells).
    """
    ncells, T = c_dff.shape if c_dff.ndim == 2 else (0, len(t_s))
    label, dose, dc = stim_columns(t_s, eps)
    cell_cols = [f"cell_{i + 1:03d}" for i in range(ncells)]
    header = (["frame", "time_s", "time_min", "stim_label", "dose", "dc"]
              + cell_cols + ["cell_mean"])
    mean = c_dff.mean(axis=0) if ncells else np.zeros(T)

    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for k in range(T):
            row = [k, round(float(t_s[k]), 3), round(float(t_s[k] / 60), 4),
                   label[k], round(float(dose[k]), 2), int(dc[k])]
            row += [round(float(c_dff[i, k]), 5) for i in range(ncells)]
            row.append(round(float(mean[k]), 5))
            w.writerow(row)


RESPONDER_COLUMNS = ["cell", "label", "t_start_min", "responder", "peak_dff",
                     "auc", "onset_lat_s", "t_to_peak_s", "n_activations",
                     "auc_global", "auc_activations"]


def write_responders(path, cell_rows):
    """One row per cell and epoch: was the cell a responder, and its metrics.

    Cells left out of an epoch (they lost their fluorescence) have no row
    for it. The viewer's Responders / Non-responders buttons read this file.
    ``auc_global`` is the AUC of the whole window; ``auc_activations`` lists
    the AUC of each activation of a responder, separated by ``;``.
    """
    def r(x, nd):
        return "" if x is None or not np.isfinite(x) else round(float(x), nd)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(RESPONDER_COLUMNS)
        for c in cell_rows:
            w.writerow([c["cell"], c["label"], round(c["t_start_min"], 3),
                        int(bool(c["responder"])), r(c["peak_dff"], 4),
                        r(c["auc"], 3), r(c["onset_lat_s"], 2),
                        r(c["t_to_peak_s"], 2),
                        int(c.get("n_activations", 0)),
                        r(c.get("auc_global", np.nan), 3),
                        ";".join(f"{a:.3f}" for a in
                                 c.get("auc_activations", []))])


def load_responders(path):
    """``{cell: [labels of the epochs it responded to]}`` for every cell with
    a row in :func:`write_responders` output; None if the file is missing."""
    try:
        with open(path) as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return None
    out: dict[int, list[str]] = {}
    for row in rows:
        hits = out.setdefault(int(row["cell"]), [])
        if row["responder"] == "1":
            hits.append(row["label"])
    return out
