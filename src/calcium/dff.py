"""dF/F0 computation with photobleach detrending."""
from __future__ import annotations

import numpy as np
from scipy.ndimage import percentile_filter


# How F0 is obtained when the stimulation epochs are known (LIFU sessions);
# the session's ``baseline_method`` setting picks one:
#   "epoch"   one baseline per epoch = median of the raw signal in the
#             BASELINE_WINDOW_S just before that epoch starts. It only looks
#             backwards, never into an epoch, so a cell that dims or
#             disappears later cannot create a fake response earlier.
#   "rolling" the rolling low-percentile filter below (uses the session's
#             detrend_sec / detrend_pct); it looks at frames before AND after
#             every frame.

BASELINE_METHODS = ("rolling", "epoch")
BASELINE_WINDOW_S = 40.0     # default of the session's ``baseline_window_s``


def epoch_baseline(traces, t_s, epochs_s, window_s=BASELINE_WINDOW_S):
    """Step-function F0(t): one baseline per stimulation epoch.

    ``epochs_s`` is a list of ``(start_s, end_s)``. The baseline of an epoch
    is the median of the ``window_s`` before its start, cut off at the end of
    the previous epoch (the gap between two stimulations can be short), and
    it applies from the beginning of that window until the next epoch's
    window begins, so each epoch's pre-stimulation period is ~0 by
    construction. Frames before the first window use the first baseline.
    Epochs that follow the previous one directly (no gap) keep its baseline.
    Accepts a 1D trace ``[T]`` or a 2D stack ``[n_cells, T]``.
    """
    x = np.atleast_2d(np.asarray(traces, dtype=float))
    T = x.shape[1]
    starts, bases = [], []
    prev_end = -np.inf
    for k, (s, e) in enumerate(epochs_s):
        lo = max(s - window_s, prev_end)
        idx = np.flatnonzero((t_s >= lo) & (t_s < s))
        idx = idx[idx >= 3]                 # skip the first 3 settling frames
        if len(idx) >= 3:
            starts.append(-np.inf if not starts else lo)
            bases.append(np.median(x[:, idx], axis=1))
        elif k == 0:                        # first epoch right at the start
            idx = np.arange(3, min(T, 11))
            starts.append(-np.inf)
            bases.append(np.median(x[:, idx], axis=1))
        prev_end = e
    which = np.searchsorted(np.asarray(starts), t_s, side="right") - 1
    f0 = np.stack(bases, axis=1)[:, which]
    return f0[0] if np.ndim(traces) == 1 else f0


def display_dff(traces, t_s, epochs_s, window_s=BASELINE_WINDOW_S):
    """Continuous dF/F0 for figures and the trace CSV under the epoch method.

    The per-epoch F0 is a step function: it resets at each epoch's baseline
    window, so plotted traces would jump back to 0 there. For display, one
    F0 per cell (the first epoch's baseline) is used for the whole
    recording; the metrics keep the per-epoch baseline.
    """
    x = np.asarray(traces, dtype=float)
    f0 = epoch_baseline(x, t_s, epochs_s, window_s)
    f0 = f0[..., :1]
    return (x - f0) / np.maximum(f0, 1e-6)


def baseline_f0(traces, win, pct=20):
    """Slowly varying F0(t) via a rolling low-percentile filter.

    Tracks photobleach decay but stays below calcium transients. Accepts a 1D
    trace ``[T]`` or a 2D stack ``[n_cells, T]`` (filtered along time only).
    """
    win = max(5, win | 1)  # force odd, >= 5
    if traces.ndim == 1:
        return percentile_filter(traces, pct, size=win, mode="nearest")
    return percentile_filter(traces, pct, size=(1, win), mode="nearest")


def uses_epoch_baseline(detrend, epochs_s, method) -> bool:
    """True when :func:`compute_dff` takes one baseline per epoch."""
    if method not in BASELINE_METHODS:
        raise ValueError(f"baseline method must be one of {BASELINE_METHODS}, "
                         f"got {method!r}")
    return bool(detrend) and epochs_s is not None and method == "epoch"


def compute_dff(traces, t_s, base_mask, detrend=True, detrend_sec=200.0, pct=20,
                epochs_s=None, method="rolling", window_s=BASELINE_WINDOW_S):
    """dF/F0 for a 1D trace or 2D ``[n_cells, T]`` stack.

    With ``detrend`` the baseline is a time-varying F0(t) (follows bleaching /
    drift): per stimulation epoch (median of the ``window_s`` before each one)
    if ``epochs_s`` is given and ``method == "epoch"``, otherwise a rolling
    percentile. Without ``detrend`` it is the static mean over ``base_mask``
    (the pre-stim window).
    """
    win = int(round(detrend_sec / np.median(np.diff(t_s))))
    if uses_epoch_baseline(detrend, epochs_s, method):
        f0 = epoch_baseline(traces, t_s, epochs_s, window_s)
    elif detrend:
        f0 = baseline_f0(traces, win, pct)
    elif traces.ndim == 1:
        f0 = np.full_like(traces, traces[base_mask].mean())
    else:
        f0 = np.broadcast_to(traces[:, base_mask].mean(axis=1, keepdims=True),
                             traces.shape)
    return (traces - f0) / np.maximum(f0, 1e-6)
