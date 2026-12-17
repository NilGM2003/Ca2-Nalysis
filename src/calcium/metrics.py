"""Per-epoch and per-cell response metrics."""
from __future__ import annotations

import numpy as np
from scipy.integrate import trapezoid

from .protocol import parse_params

# Defaults of the session settings ``resp_min_frames`` / ``resp_pre_s``:
# a cell counts as a responder in an epoch only if, besides its peak dF/F0
# exceeding the threshold, ...
MIN_FRAMES_ABOVE = 3   # ... dF/F0 stays above the threshold for this many consecutive frames
PRE_ONSET_S = 60.0     # ... and the raw signal rises by at least ``resp_dff`` over its
                       # median in this many seconds before the epoch starts


def fast_rise(x, t_s, i0, i1, rise_s):
    """Per row of ``x`` (``[n, T]``): the largest rise reached within
    ``rise_s`` seconds by a frame of ``[i0, i1)``, i.e. the max over those
    frames ``i`` of ``x[i] - min(x[j])`` with ``t[i] - rise_s <= t[j] <= t[i]``.
    The span may start before ``i0`` (the rise from the pre-stimulation
    level counts); the first 3 settling frames are never used."""
    best = np.full(x.shape[0], -np.inf)
    lo = min(3, i0)
    for i in range(i0, i1):
        j0 = max(int(np.searchsorted(t_s, t_s[i] - rise_s - 1e-9)), lo)
        if j0 <= i:
            best = np.maximum(best, x[:, i] - x[:, j0:i + 1].min(axis=1))
    return best


def t_to_frame(t_s, sec):
    return int(np.searchsorted(t_s, sec))


def _sustained(above, k):
    """Per row of the boolean array ``above``: does it have ``k`` consecutive
    True values, and where does the first such run start?"""
    n, T = above.shape
    if T < k:
        return above.all(axis=1) & (T > 0), np.zeros(n, dtype=int)
    runs = np.lib.stride_tricks.sliding_window_view(above, k, axis=1).all(axis=-1)
    return runs.any(axis=1), runs.argmax(axis=1)


def _first_crossing(seg, thr, t_seg, onset_s):
    """Latency (s from ``onset_s``) of the first frame of ``seg`` above ``thr``.

    ``seg`` is 1D ``[T]``; returns ``np.nan`` if the trace never crosses ``thr``.
    """
    above = seg > thr
    if not above.any():
        return np.nan
    return float(t_seg[above.argmax()] - onset_s)


def responder_threshold(resp_k, base_sd, resp_dff):
    """dF/F0 a cell must exceed: ``max(resp_k * baseline SD, resp_dff)``."""
    return np.maximum(resp_k * np.asarray(base_sd), resp_dff)


def responder_tests(dff, raw, t_s, onset_s, i0, i1, thr, resp_dff,
                    min_frames=MIN_FRAMES_ABOVE, pre_s=PRE_ONSET_S,
                    rise_s=None):
    """The responder rules for every cell (rows of ``dff`` / ``raw``) in the
    analysis window ``[i0, i1)`` of an epoch that starts at ``onset_s``.

    Returns a dict of per-cell arrays: ``peak``; ``sustained`` (and
    ``run_start``, the window frame it starts at): above ``thr`` for
    ``min_frames`` consecutive frames, not a one- or two-frame spike;
    ``raw_rise`` / ``confirmed``: the raw signal itself rose (dF/F0 alone can
    be a baseline artifact, e.g. from a cell that dims or disappears);
    ``rise`` / ``fast``: it climbed by the threshold within ``rise_s`` (not a
    slow drift); and ``responder``: all of them. A test that does not apply
    (no ``raw``, ``rise_s`` 0) counts as passed, its value ``inf``.
    """
    n = dff.shape[0]
    seg = dff[:, i0:i1]
    peak = seg.max(axis=1)
    sustained, run_start = _sustained(seg > thr[:, None], min_frames)
    raw_rise = np.full(n, np.inf)
    if raw is not None and i0 >= 3:
        pre = np.flatnonzero((t_s >= onset_s - pre_s) & (t_s < onset_s))
        if len(pre) < 3:
            pre = np.arange(max(0, i0 - 8), i0)
        pre_med = np.median(raw[:, pre], axis=1)
        raw_rise = (raw[:, i0:i1].max(axis=1)
                    / np.maximum(pre_med, 1e-6) - 1.0)
    rise = fast_rise(dff, t_s, i0, i1, rise_s) if rise_s else np.full(n, np.inf)
    confirmed, fast = raw_rise >= resp_dff, rise >= thr
    return dict(peak=peak, sustained=sustained, run_start=run_start,
                raw_rise=raw_rise, confirmed=confirmed, rise=rise, fast=fast,
                responder=(peak > thr) & sustained & confirmed & fast)


def activations(seg, thr, min_frames):
    """Separate activations in one cell's dF/F0 ``seg`` (1D): ``[(a, b)]``.

    An activation starts at the first of ``min_frames`` consecutive frames
    above ``thr`` and lasts until the trace falls back to ``thr / 2`` or less
    (``b`` exclusive; the end of ``seg`` if it never does). The next one can
    only start after that, so a noisy plateau that hovers around ``thr`` is
    one activation, not many.
    """
    seg = np.asarray(seg, float)
    n = len(seg)
    above = seg > thr
    out, i = [], 0
    while i + min_frames <= n:
        if above[i:i + min_frames].all():
            j = i + min_frames
            while j < n and seg[j] > thr / 2:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _rise_start(x, a, lo, level):
    """Index where the rise into an activation starting at ``a`` begins: the
    last frame at or before ``a`` whose value is ``<= level``, not before
    ``lo``."""
    k = a
    while k > lo and x[k] > level:
        k -= 1
    return k


def _activation_aucs(x, t_s, i0, i1, i_auc, seg, acts, thr, post_s):
    """AUC of each activation on its own (``x``: the cell's whole dF/F0
    trace; ``seg`` = ``x[i0:i1]``, the window that ``acts`` index).

    Each runs from the start of its rise (where it was last at ``thr / 2``)
    to ``post_s`` seconds after its peak, but never into the next
    activation's rise, so no part of the trace is counted twice. The last
    one may run past the window up to ``i_auc`` (as the first activation's
    AUC does). With ``post_s`` 0 each runs up to the next activation's rise,
    the last one to the window's end.
    """
    starts = [_rise_start(x, i0 + a, i0, thr / 2) for a, _b in acts]
    out = []
    for k, (a, b) in enumerate(acts):
        pk = i0 + a + int(np.argmax(seg[a:b]))
        stop = (starts[k + 1] if k + 1 < len(acts)
                else (i_auc if post_s else i1))
        hi = stop
        if post_s:
            hi = min(t_to_frame(t_s, t_s[pk] + post_s + 1e-9), stop)
        hi = max(hi, pk + 1)
        lo = starts[k]
        out.append(float(trapezoid(np.maximum(x[lo:hi], 0), t_s[lo:hi])))
    return out


def analysis_windows(eps, post_s=0.0, guard_s=0.0, t_end_min=np.inf):
    """End (min) of each epoch's analysis window.

    The window runs from the epoch start to ``post_s`` seconds after its end,
    so cells that respond late (or keep rising after the stimulation stops)
    are measured. It never runs past ``guard_s`` seconds before the next
    epoch starts (the next epoch's baseline window, which belongs to that
    epoch), nor past the epoch end itself or the end of the recording.
    """
    ends = []
    for k, (s, e, *_r) in enumerate(eps):
        end = e + post_s / 60.0
        if k + 1 < len(eps):
            end = min(end, max(e, eps[k + 1][0] - guard_s / 60.0))
        ends.append(min(end, max(e, t_end_min)))
    return ends


def epoch_metrics(fid, eps, t_s, wf_dff, c_dff, c_base_sd, ncells,
                  resp_dff, resp_k, wf_base_sd=0.0, valid_until_s=None,
                  raw=None, min_frames=MIN_FRAMES_ABOVE, pre_s=PRE_ONSET_S,
                  post_s=0.0, guard_s=0.0, stop_min=None, rise_s=None,
                  auc_post_s=None):
    """Compute whole-field + per-cell responder metrics for each epoch.

    Latency metrics are measured in seconds from stimulation onset (the epoch
    start time): *onset latency* is when the trace first crosses the responder
    threshold; *time-to-peak* is when it reaches its maximum. Per-cell latencies
    are reported only for responders.

    Returns ``(epoch_rows, cell_rows)`` where ``epoch_rows`` is one dict per
    epoch (for the metrics CSV) and ``cell_rows`` is one dict per cell-epoch
    (pooled for the dose-response).

    ``raw`` (``[n_cells, T]`` raw ROI signal) lets a response be confirmed
    against the raw signal: it must rise by ``resp_dff`` over its median in
    the ``pre_s`` seconds before the epoch. ``min_frames`` is how many
    consecutive frames dF/F0 must stay above the threshold. With ``rise_s``
    (seconds; ``None`` or 0 = off), dF/F0 must also rise by at least the
    threshold within ``rise_s`` (see :func:`fast_rise`): a calcium response
    rises in seconds, while slow baseline drift creeps over the threshold in
    minutes and would peak at the end of the window.

    ``valid_until_s`` (per cell, seconds; see ``health.py``) leaves a cell out
    of every epoch whose analysis window ends after the time its trace stops
    being reliable.

    A responder's peak, time to peak and AUC describe its *first*
    activation (see :func:`activations`; the one that sets the onset), and
    ``n_activations`` counts its separate activations in the window. With
    ``auc_post_s`` (seconds; ``None`` or 0 = the whole window, the old
    behaviour) the AUC runs from the start of that activation's rise to
    ``auc_post_s`` after its peak, the same span for every cell, so it does
    not grow with later activations or with a cell that stays high. That
    span may run past the window, up to where the next epoch's window could
    start (or END / the end of the recording). Non-responders keep the peak
    and AUC of the whole window.

    Every cell row also has ``auc_global``, the AUC of the whole window (all
    activations), and responders ``auc_activations``, the AUC of each
    activation on its own (see :func:`_activation_aucs`), so a cell that
    fires twice gives two single-activation AUCs.

    Every metric is measured over the epoch's analysis window: the epoch plus
    up to ``post_s`` seconds after it, stopping ``guard_s`` seconds before the
    next epoch (see :func:`analysis_windows`) and never past ``stop_min``
    (the protocol's ``END``, if any).
    """
    epoch_rows, cell_rows = [], []
    t_end_min = float(t_s[-1]) / 60.0 if len(t_s) else np.inf
    if stop_min is not None:
        t_end_min = min(t_end_min, stop_min)
    win_ends = analysis_windows(eps, post_s, guard_s, t_end_min)
    # how far an activation's AUC may run: as if the window had no limit
    auc_ends = analysis_windows(eps, np.inf, guard_s, t_end_min)
    for (s, e, dose, dc, lab), w, w_auc in zip(eps, win_ends, auc_ends):
        volt, prf, _ = parse_params(lab, dc)
        i0 = t_to_frame(t_s, s * 60)
        i1 = max(t_to_frame(t_s, w * 60), i0 + 1)
        seg = wf_dff[i0:i1]
        t_seg = t_s[i0:i1]
        onset_s = s * 60.0

        # whole-field latency: onset (threshold crossing) + time-to-peak
        wf_thr = max(resp_k * wf_base_sd, resp_dff)
        wf_onset_s = _first_crossing(seg, wf_thr, t_seg, onset_s)
        wf_peak_s = float(t_seg[seg.argmax()] - onset_s)

        # cells whose trace is unreliable by the end of this epoch (they lost
        # their fluorescence) are left out of it
        if ncells and valid_until_s is not None:
            ok = np.asarray(valid_until_s) >= w * 60.0
        else:
            ok = np.ones(ncells, bool)
        n_ok = int(ok.sum())

        if n_ok:
            c_seg = c_dff[ok, i0:i1]
            c_auc = trapezoid(np.maximum(c_seg, 0), t_seg, axis=1)
            c_auc_glob = c_auc.copy()          # global: the whole window
            thr = responder_threshold(resp_k, c_base_sd[ok], resp_dff)
            tests = responder_tests(
                c_dff[ok], None if raw is None else raw[ok], t_s, onset_s,
                i0, i1, thr, resp_dff, min_frames, pre_s, rise_s)
            c_peak, responders = tests["peak"], tests["responder"]
            # per-cell latencies (frames -> seconds from onset); the onset is
            # the start of the first sustained run above the threshold
            onset_lat = t_seg[tests["run_start"]] - onset_s
            peak_lat = t_seg[c_seg.argmax(axis=1)] - onset_s
            n_act = np.zeros(n_ok, int)
            act_aucs = [[] for _ in range(n_ok)]
            i_auc = max(t_to_frame(t_s, w_auc * 60), i1)
            rows_ok = np.flatnonzero(ok)
            for j in np.flatnonzero(responders):
                acts = activations(c_seg[j], thr[j], min_frames)
                if not acts:                     # cannot happen: sustained
                    continue
                n_act[j] = len(acts)
                a, b = acts[0]
                p = a + int(np.argmax(c_seg[j, a:b]))
                c_peak[j] = c_seg[j, p]
                peak_lat[j] = t_seg[p] - onset_s
                x = c_dff[rows_ok[j]]
                if auc_post_s:
                    lo = _rise_start(x, i0 + a, i0, thr[j] / 2)
                    hi = min(t_to_frame(t_s, t_s[i0 + p] + auc_post_s + 1e-9),
                             i_auc)
                    hi = max(hi, i0 + p + 1)
                    c_auc[j] = trapezoid(np.maximum(x[lo:hi], 0), t_s[lo:hi])
                act_aucs[j] = _activation_aucs(x, t_s, i0, i1, i_auc,
                                               c_seg[j], acts, thr[j],
                                               auc_post_s)
        else:
            c_peak = c_auc = c_auc_glob = np.array([])
            act_aucs = []
            responders = np.array([], bool)
            onset_lat = peak_lat = np.array([])
            n_act = np.array([], int)

        r_onset = onset_lat[responders]
        r_peak = peak_lat[responders]
        epoch_rows.append(dict(
            file=fid, label=lab, dose=dose, dc=dc,
            volt=round(volt, 3) if np.isfinite(volt) else "",
            prf=round(prf, 3) if np.isfinite(prf) else "",
            t_start_min=round(s, 2), t_end_min=round(e, 2),
            dur_min=round(e - s, 2), t_window_end_min=round(w, 2),
            n_cells=n_ok,
            wf_peak_dff=round(float(seg.max()), 4),
            wf_mean_dff=round(float(seg.mean()), 4),
            wf_auc=round(float(trapezoid(np.maximum(seg, 0), t_seg)), 3),
            wf_onset_lat_s=round(wf_onset_s, 2) if np.isfinite(wf_onset_s) else "",
            wf_t_to_peak_s=round(wf_peak_s, 2),
            n_responders=int(responders.sum()),
            frac_responding=round(float(responders.mean()) if n_ok else 0.0, 3),
            mean_responder_peak_dff=round(
                float(c_peak[responders].mean()) if responders.any() else 0.0, 4),
            mean_responder_onset_lat_s=round(float(r_onset.mean()), 2)
                if responders.any() else "",
            mean_responder_t_to_peak_s=round(float(r_peak.mean()), 2)
                if responders.any() else "",
            mean_responder_n_activations=round(
                float(n_act[responders].mean()), 2) if responders.any() else "",
        ))
        cells = np.flatnonzero(ok) + 1          # 1-based ROI numbers
        for cn, cp, ca, rb, ol, pl, na, cg, aa in zip(
                cells, c_peak, c_auc, responders, onset_lat, peak_lat, n_act,
                c_auc_glob, act_aucs):
            cell_rows.append(dict(
                file=fid, cell=int(cn), label=lab, t_start_min=s,
                dose=dose, dc=dc, volt=volt, prf=prf,
                peak_dff=float(cp), auc=float(ca),
                responder=bool(rb),
                onset_lat_s=float(ol) if rb else np.nan,
                t_to_peak_s=float(pl) if rb else np.nan,
                n_activations=int(na), auc_global=float(cg),
                auc_activations=[float(v) for v in aa]))
    return epoch_rows, cell_rows
