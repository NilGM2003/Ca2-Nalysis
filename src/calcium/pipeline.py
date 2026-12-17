"""Session-level orchestration: per-file analysis -> figures + CSVs."""
from __future__ import annotations

import csv
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .config import SessionConfig
from . import dff as _dff
from .dff import compute_dff
from .levels import combo_of, dc_prf_levels, prf_of, volt_levels
from .dyes import load_session_recording, session_paths
from .metrics import (analysis_windows, epoch_metrics,
                      responder_threshold)
from .outputs import applicable_keys, wanted
from .protocol import analysis_end, build_epochs, ignored_epochs, is_end
from .segmentation import load_or_segment, roi_signal_traces
from . import plotting
from . import dcprf as _dcprf
from . import intensity as _intensity
from .figstyle import (ACT_PANELS, DIST_PANELS, combo_colors, draw_violin,
                       label_colors)
from .export import write_cell_traces, write_responders
from .health import (baseline_margin_s, find_lost_cells, roi_means,
                     valid_until_s, write_cell_health)


@dataclass
class FileResult:
    fid: str
    t_s: np.ndarray
    t_min: np.ndarray
    eps: list
    wf_dff: np.ndarray
    c_dff: np.ndarray
    labels: np.ndarray
    proj: np.ndarray
    ncells: int
    epoch_rows: list
    cell_rows: list
    lost_frame: np.ndarray = None      # first frame a cell lost its signal (-1: never)
    valid_until_s: np.ndarray = None   # per cell: time its dF/F0 can be trusted until
    plot_dff: np.ndarray = None        # dF/F0 for figures/CSV (continuous)
    end_min: float = None              # protocol's END (nothing analysed after)
    ignored_eps: list = None           # epochs after END (figures only)
    # what decided the responders (checks/check_responders.py)
    raw: np.ndarray = None             # raw ROI signal (the ratio for Fura-2)
    threshold: np.ndarray = None       # per cell: dF/F0 to exceed
    win_ends: list = None              # end (min) of each analysis window


_DC_PRF_PANEL_KEYS = ("dc_prf.png", "dc_prf.csv", "dc_prf_single.png",
                      "dc_prf_act.png", "dc_prf_act_single.png",
                      "dc_prf_dist.png", "dc_prf_dist.csv",
                      "dc_prf_dist_single.png")
_INTENSITY_KEYS = ("intensity.png", "intensity.csv", "intensity_single.png",
                   "intensity_combo.png", "intensity_combo_single.png",
                   "intensity_act.png", "intensity_act_single.png",
                   "intensity_combo_act.png", "intensity_combo_act_single.png",
                   "intensity_combo_dist.png", "intensity_combo_dist.csv",
                   "intensity_combo_dist_single.png")


# With a single duty cycle x PRF combination these show nothing that the
# figure / CSV on the right does not show already (bars side by side against
# the voltage), so they are skipped when that one is made.
_COVERED_BY = {
    "dc_prf.png": "intensity_combo.png",
    "dc_prf_single.png": "intensity_combo_single.png",
    "dc_prf_act.png": "intensity_combo_act.png",
    "dc_prf_act_single.png": "intensity_combo_act_single.png",
    "dc_prf_dist.png": "intensity_combo_dist.png",
    "dc_prf_dist_single.png": "intensity_combo_dist_single.png",
    "dc_prf.csv": "intensity.csv",
    "dc_prf_dist.csv": "intensity_combo_dist.csv",
    "intensity.png": "intensity_combo.png",
    "intensity_single.png": "intensity_combo_single.png",
    "intensity_act.png": "intensity_combo_act.png",
    "intensity_act_single.png": "intensity_combo_act_single.png",
}


def redundant_outputs(cfg: SessionConfig, recs: list) -> set[str]:
    """The chosen outputs to skip (see :data:`_COVERED_BY`): none unless the
    cells ``recs`` all share one combination and all state a voltage."""
    if (len({combo_of(r) for r in recs}) != 1
            or not all(np.isfinite(r["volt"]) for r in recs)):
        return set()
    return {k for k, by in _COVERED_BY.items()
            if wanted(cfg, k) and wanted(cfg, by)}


def _baseline_mask(t_min, first_on):
    """Pre-stim window (before first epoch), skipping 3 settling frames."""
    mask = t_min < first_on
    mask[:3] = False
    if mask.sum() < 3:                      # fallback for very early first stim
        mask = np.zeros_like(mask)
        mask[3:8] = True
    return mask


def epoch_windows_s(cfg: SessionConfig, eps):
    """``(start_s, end_s)`` of each epoch for the per-epoch baseline (LIFU
    sessions only; chemical sessions keep the rolling baseline)."""
    if cfg.experiment_type != "lifu":
        return None
    return [(s * 60.0, e * 60.0) for (s, e, *_rest) in eps]


def analysis_window_ends(cfg: SessionConfig, eps, t_s, end_min=None):
    """End (minutes) of each epoch's analysis window, as
    :func:`analyze_file` measures it (see ``metrics.analysis_windows``)."""
    per_epoch = _dff.uses_epoch_baseline(cfg.detrend, epoch_windows_s(cfg, eps),
                                         cfg.baseline_method)
    t_end = float(t_s[-1]) / 60.0
    if end_min is not None:
        t_end = min(t_end, end_min)
    return analysis_windows(eps, cfg.resp_post_s,
                            cfg.baseline_window_s if per_epoch else 0.0, t_end)


def analyze_file(cfg: SessionConfig, fid: str) -> FileResult:
    # stacks: what ROI traces come from ((F340, F380) for Fura-2, else (frames,))
    # seg_img: stack used for segmentation; wf: whole-field trace
    stacks, seg_img, wf, t_s = load_session_recording(cfg, fid)
    t_min = t_s / 60.0
    eps = build_epochs(cfg.protocol[fid], t_min[-1], cfg.default_dc,
                       cfg.off_labels)
    end_min = analysis_end(cfg.protocol[fid])
    ignored = ignored_epochs(cfg.protocol[fid], t_min[-1], cfg.default_dc,
                             cfg.off_labels)
    if not eps:
        events = ", ".join(f"{t:g} -> {lab}" for t, lab in cfg.protocol[fid])
        cut = (f", cropped by 'Truncate' at {cfg.truncate_min[fid]:g} min"
               if fid in cfg.truncate_min else "")
        end = (f" Nothing after its END (at {end_min:g} min) is analysed."
               if end_min is not None else "")
        raise ValueError(
            f"file {fid}: none of its protocol events starts inside the "
            f"recording. The recording lasts {t_min[-1]:.2f} min "
            f"({len(t_min)} frames{cut}); its protocol is [{events}] "
            f"(times are mm.ss, so 4.5 means 4 min 50 s) and the 'off' "
            f"labels are {sorted(cfg.off_labels)}.{end} Fix the protocol "
            f"times for this file, the Truncate setting, or the off labels.")
    base_mask = _baseline_mask(t_min, eps[0][0])

    epochs_s = epoch_windows_s(cfg, eps)
    bkw = dict(method=cfg.baseline_method, window_s=cfg.baseline_window_s)
    wf_dff = compute_dff(wf, t_s, base_mask, cfg.detrend,
                         cfg.detrend_sec, cfg.detrend_pct, epochs_s, **bkw)
    wf_base_sd = float(wf_dff[base_mask].std())

    labels, proj = load_or_segment(cfg, seg_img, fid)
    traces = roi_signal_traces(stacks, labels)
    ncells = traces.shape[0]
    c_dff = compute_dff(traces, t_s, base_mask, cfg.detrend,
                        cfg.detrend_sec, cfg.detrend_pct, epochs_s, **bkw)
    c_base_sd = c_dff[:, base_mask].std(axis=1) if ncells else np.array([])

    # Cells that abruptly lose their fluorescence (dye leak, death, detachment)
    # corrupt the rolling baseline up to half a window before the loss, which
    # looks like a big response; keep them out of the epochs that are affected.
    if ncells:
        raw = sum(roi_means(st, labels, ncells) for st in stacks)
        lost_frame = find_lost_cells(raw, base_mask)
    else:
        lost_frame = np.full(0, -1, dtype=int)
    # a rolling baseline is corrupted up to half a window before a loss; the
    # per-epoch baseline never looks ahead, so there is nothing to subtract
    per_epoch = _dff.uses_epoch_baseline(cfg.detrend, epochs_s,
                                         cfg.baseline_method)
    valid_until = valid_until_s(
        t_s, lost_frame,
        0.0 if per_epoch
        else baseline_margin_s(t_s, cfg.detrend, cfg.detrend_sec))

    # the per-epoch F0 steps at every epoch: plot with one F0 per cell instead
    plot_dff = (_dff.display_dff(traces, t_s, epochs_s, cfg.baseline_window_s)
                if per_epoch and ncells else c_dff)

    epoch_rows, cell_rows = epoch_metrics(
        fid, eps, t_s, wf_dff, c_dff, c_base_sd, ncells,
        cfg.resp_dff, cfg.resp_k, wf_base_sd, valid_until_s=valid_until,
        raw=traces, min_frames=cfg.resp_min_frames, pre_s=cfg.resp_pre_s,
        post_s=cfg.resp_post_s,
        guard_s=cfg.baseline_window_s if per_epoch else 0.0,
        stop_min=end_min, rise_s=cfg.resp_rise_s,
        auc_post_s=cfg.auc_post_peak_s)

    return FileResult(fid, t_s, t_min, eps, wf_dff, c_dff, labels, proj,
                      ncells, epoch_rows, cell_rows, lost_frame, valid_until,
                      plot_dff, end_min, ignored, traces,
                      responder_threshold(cfg.resp_k, c_base_sd, cfg.resp_dff),
                      analysis_window_ends(cfg, eps, t_s, end_min))


def _write_csv(path: Path, cols, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows([{k: r[k] for k in cols} for r in rows])


# --------------------------------------------------------------------------
# LIFU: summary figures pooled across files
# --------------------------------------------------------------------------
def _lifu_outputs(cfg: SessionConfig, cell_records: list) -> int:
    """Write the LIFU summary figures/CSVs the session asked for.

    Cells are pooled across files after the session's exclusions
    (``dose_exclude_files`` / ``dose_exclude_dose``; the file suffix
    ``_noF<id>...`` records excluded files). Returns the number of
    duty cycle x PRF groups.
    """
    excl = sorted(cfg.dose_exclude_files)
    sfx = "" if not excl else "_no" + "".join("F" + f for f in excl)
    kept = [r for r in cell_records
            if r["file"] not in cfg.dose_exclude_files
            and r["dose"] not in cfg.dose_exclude_dose]
    # session-wide groups and PRFs: every figure uses the same positions and
    # the same colour per PRF
    dc_all, prf_all = dc_prf_levels(kept)
    n_groups = len({(r["dc"], prf_of(r)) for r in kept})
    # one colour per duty cycle x PRF combination, shared by every figure
    combos = combo_colors({combo_of(r) for r in kept})

    skip = redundant_outputs(cfg, kept)
    if skip:
        print("note: one duty cycle x PRF combination, so the figures that "
              "would repeat its intensity figures are skipped: "
              + ", ".join(sorted(skip)))

    def make(*keys):
        return any(wanted(cfg, k) and k not in skip for k in keys)

    # ---- duty cycle x PRF: panels A-D (dcprf.py) ----
    # Bars keyed by the label's PRF, one set of files per voltage when the
    # labels state more than one; one four-panel figure and/or one file per
    # panel, plus a CSV of the bars.
    if make(*_DC_PRF_PANEL_KEYS):
        volts = volt_levels(kept)
        has_prf = any(prf is not None for _dc, prf in combos)
        is_prf = has_prf or "prf" in str(cfg.dose_label).lower()
        pkw = dict(dose_unit="Hz" if is_prf else cfg.dose_unit,
                   legend_title="PRF" if is_prf else cfg.dose_label,
                   dc_order=dc_all, levels=prf_all, combos=combos)
        for v in (volts if len(volts) > 1 else [None]):
            vsfx = "" if v is None else f"_{v:g}V"
            recs = [dict(r, dose=prf_of(r)) for r in kept
                    if v is None or r.get("volt") == v]
            stats = _dcprf.dc_prf_stats(recs)
            if not stats:
                continue
            if make("dc_prf.png"):
                _dcprf.plot_dc_prf(cfg.out_dir / f"dc_prf_panels{vsfx}{sfx}.png",
                                   stats, **pkw)
            if make("dc_prf.csv"):
                _write_csv(cfg.out_dir / f"dc_prf_panels{vsfx}{sfx}.csv",
                           _dcprf.CSV_COLUMNS, _dcprf.dc_prf_rows(stats))
            if make("dc_prf_single.png"):
                _dcprf.plot_dc_prf_separate(cfg.out_dir, stats,
                                            suffix=f"{vsfx}{sfx}", **pkw)
            # activations: AUC per activation, global AUC, how many
            if make("dc_prf_act.png"):
                _dcprf.plot_dc_prf(
                    cfg.out_dir / f"dc_prf_activations{vsfx}{sfx}.png",
                    stats, panels=ACT_PANELS, **pkw)
            if make("dc_prf_act_single.png"):
                _dcprf.plot_dc_prf_separate(cfg.out_dir, stats,
                                            suffix=f"{vsfx}{sfx}",
                                            panels=ACT_PANELS, **pkw)
            # distribution: violin + box + cells for every per-cell metric
            if make("dc_prf_dist.png"):
                _dcprf.plot_dc_prf(
                    cfg.out_dir / f"dc_prf_distribution{vsfx}{sfx}.png",
                    stats, panels=DIST_PANELS, draw=draw_violin, **pkw)
            if make("dc_prf_dist.csv"):
                _write_csv(cfg.out_dir / f"dc_prf_distribution{vsfx}{sfx}.csv",
                           _dcprf.DIST_CSV_COLUMNS,
                           _dcprf.dc_prf_dist_rows(stats))
            if make("dc_prf_dist_single.png"):
                _dcprf.plot_dc_prf_separate(
                    cfg.out_dir, stats, suffix=f"{vsfx}{sfx}",
                    panels=DIST_PANELS, draw=draw_violin,
                    prefix="dc_prf_dist", **pkw)

    # ---- intensity: panels A-D against the voltage (intensity.py) ----
    # One line per duty cycle x PRF, same PRF colours as the bars above.
    if make(*_INTENSITY_KEYS):
        stats = _intensity.intensity_stats(kept)
        if not stats:
            print("note: no protocol label states a voltage (e.g. '4V'), so "
                  "the intensity figures are skipped")
        else:
            ikw = dict(combos=combos, dc_order=dc_all)
            if make("intensity.png"):
                _intensity.plot_intensity(
                    cfg.out_dir / f"intensity_panels{sfx}.png", stats, **ikw)
            if make("intensity.csv"):
                _write_csv(cfg.out_dir / f"intensity_panels{sfx}.csv",
                           _intensity.CSV_COLUMNS,
                           _intensity.intensity_rows(stats))
            if make("intensity_single.png"):
                _intensity.plot_intensity_separate(cfg.out_dir, stats,
                                                   suffix=sfx, **ikw)
            if make("intensity_act.png"):
                _intensity.plot_intensity(
                    cfg.out_dir / f"intensity_activations{sfx}.png", stats,
                    panels=ACT_PANELS, **ikw)
            if make("intensity_act_single.png"):
                _intensity.plot_intensity_separate(
                    cfg.out_dir, stats, suffix=sfx, panels=ACT_PANELS, **ikw)
            # one set per duty cycle x PRF combination
            if make("intensity_combo.png",
                         "intensity_combo_single.png"):
                _intensity.plot_intensity_per_combo(
                    cfg.out_dir, stats, suffix=sfx, combos=combos,
                    panels=make("intensity_combo.png"),
                    single=make("intensity_combo_single.png"))
            if make("intensity_combo_act.png",
                         "intensity_combo_act_single.png"):
                _intensity.plot_intensity_per_combo(
                    cfg.out_dir, stats, suffix=sfx, combos=combos,
                    panels=make("intensity_combo_act.png"),
                    single=make("intensity_combo_act_single.png"),
                    which=ACT_PANELS, name="activations")
            if make("intensity_combo_dist.png",
                         "intensity_combo_dist_single.png"):
                _intensity.plot_intensity_per_combo(
                    cfg.out_dir, stats, suffix=sfx, combos=combos,
                    panels=make("intensity_combo_dist.png"),
                    single=make("intensity_combo_dist_single.png"),
                    which=DIST_PANELS, name="distribution", draw=draw_violin,
                    prefix="intensity_dist")
            if make("intensity_combo_dist.csv"):
                _write_csv(cfg.out_dir / f"intensity_distribution{sfx}.csv",
                           _intensity.DIST_CSV_COLUMNS,
                           _intensity.intensity_dist_rows(stats))

    return n_groups


# --------------------------------------------------------------------------
# Chemical: per-condition summary (no dose axis, no duty cycle)
# --------------------------------------------------------------------------
_COND_FIELDS = ["wf_peak_dff", "wf_mean_dff", "wf_auc", "wf_onset_lat_s",
                "wf_t_to_peak_s", "frac_responding", "mean_responder_peak_dff",
                "mean_responder_onset_lat_s", "mean_responder_t_to_peak_s",
                "mean_responder_n_activations"]


def _mean(values):
    """Mean of the numeric, non-NaN values (NaN if there are none)."""
    vals = []
    for v in values:
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if not np.isnan(x):
            vals.append(x)
    return float(np.mean(vals)) if vals else float("nan")


def _chemical_outputs(cfg: SessionConfig, records: list) -> int:
    """Per-condition summary built from the per-epoch rows (calcium_metrics).

    One row per condition label (e.g. ISO, Yoda1), averaging the epoch metrics
    across all epochs/files with that label. Returns the number of conditions.
    """
    by_label: dict[str, list] = {}
    for r in records:
        by_label.setdefault(r["label"], []).append(r)

    if not wanted(cfg, "condition_summary.csv"):
        return 0

    rows = []
    for label, rs in by_label.items():
        row = {"label": label,
               "n_epochs": len(rs),
               "n_files": len({r["file"] for r in rs}),
               "n_cells_total": int(sum(float(r["n_cells"]) for r in rs)),
               "n_responders_total": int(sum(float(r["n_responders"])
                                             for r in rs))}
        for k in _COND_FIELDS:
            row[k] = _mean(r[k] for r in rs)
        rows.append(row)

    _write_csv(cfg.out_dir / "condition_summary.csv",
               ["label", "n_epochs", "n_files", "n_cells_total",
                "n_responders_total"] + _COND_FIELDS, rows)
    return len(rows)


def run_settings(cfg: SessionConfig) -> dict:
    """Everything that decided this run's results, for ``settings.json``:
    the session settings, the fixed analysis constants, the code version."""
    from . import health
    return {
        "written": datetime.now().isoformat(timespec="seconds"),
        "code_version": _code_version(),
        "session": cfg.to_dict(),
        "outputs_chosen": sorted(k for k in applicable_keys(cfg.experiment_type)
                                 if wanted(cfg, k)),
        "constants": {
            "health.DROP_FRAC": health.DROP_FRAC,
            "health.STEP_FRAC": health.STEP_FRAC,
            "health.MIN_FRAMES": health.MIN_FRAMES,
            "health.LOW_FRAC": health.LOW_FRAC,
            "baseline_skip_frames": 3,
        },
    }


def _code_version() -> str:
    """Git commit of the code (with "+changes" if it has uncommitted edits)."""
    repo = Path(__file__).resolve().parents[2]
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo,
                             capture_output=True, text=True, timeout=5)
        if rev.returncode != 0:
            return "unknown"
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "src"],
                               cwd=repo, capture_output=True, text=True,
                               timeout=5).stdout.strip()
        return rev.stdout.strip() + ("+changes" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def write_run_settings(cfg: SessionConfig) -> Path:
    path = cfg.out_dir / "settings.json"
    path.write_text(json.dumps(run_settings(cfg), indent=2, ensure_ascii=False,
                               default=str) + "\n", encoding="utf-8")
    return path


def stim_colors(cfg: SessionConfig) -> dict:
    """Protocol label -> its duty cycle x PRF colour, for every label of the
    session (empty for chemical sessions: their epochs keep the default)."""
    if cfg.experiment_type != "lifu":
        return {}
    return label_colors({lab for events in cfg.protocol.values()
                         for _t, lab in events
                         if lab not in cfg.off_labels and not is_end(lab)},
                        cfg.default_dc)


def recorded_file_ids(cfg: SessionConfig) -> list[str]:
    """The file ids whose TIFs are in the data folder. Recordings planned but
    not imaged yet (no TIF) are skipped with a note; none at all is an error."""
    found, missing = [], []
    for fid in cfg.file_ids:
        paths = session_paths(cfg, fid)
        (found if all(p.exists() for p in paths) else missing).append(fid)
    if missing:
        print(f"note: no TIFs yet for file(s) {', '.join(missing)} in "
              f"{cfg.data_dir}; skipped")
    if not found:
        raise FileNotFoundError(
            f"session {cfg.name}: no TIF files found in {cfg.data_dir}")
    return found


def run_session(cfg: SessionConfig):
    """Run the full pipeline for one session, writing all outputs."""
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    write_run_settings(cfg)
    stim = stim_colors(cfg)
    records, cell_records = [], []

    for fid in recorded_file_ids(cfg):
        res = analyze_file(cfg, fid)
        records += res.epoch_rows
        cell_records += res.cell_rows

        if wanted(cfg, "cells.png"):
            plotting.plot_cells(cfg.out_dir / f"{fid}_cells.png", fid,
                                res.proj, res.labels, res.plot_dff, res.t_min,
                                res.eps, res.ncells, stim_colors=stim,
                                end_min=res.end_min,
                                ignored_eps=res.ignored_eps)
        if wanted(cfg, "celltraces.png"):
            plotting.plot_celltraces(cfg.out_dir / f"{fid}_celltraces.png",
                                     fid, res.t_min, res.plot_dff, res.eps,
                                     res.ncells, stim_colors=stim,
                                     end_min=res.end_min,
                                     ignored_eps=res.ignored_eps)
        if wanted(cfg, "traces.csv"):
            write_cell_traces(cfg.out_dir / f"{fid}_traces.csv", fid,
                              res.t_s, res.plot_dff, res.eps)
        if wanted(cfg, "responders.csv"):
            write_responders(cfg.out_dir / f"{fid}_responders.csv",
                             res.cell_rows)
        if wanted(cfg, "cell_health.csv"):
            write_cell_health(cfg.out_dir / f"{fid}_cell_health.csv",
                              res.t_s, res.lost_frame, res.valid_until_s)
        print(f"File {fid}: {len(res.t_min)} frames, {res.ncells} cells, "
              f"{len(res.eps)} epochs")
        lost = [(c + 1, res.t_s[k] / 60) for c, k in enumerate(res.lost_frame)
                if k >= 0]
        if lost:
            print("  warning: cell(s) that lost their fluorescence (left out "
                  "of the statistics from the affected epochs on): "
                  + ", ".join(f"{c} at {t:.1f} min" for c, t in lost))

    if cfg.experiment_type == "lifu":
        n_groups = _lifu_outputs(cfg, cell_records)
        group_name = "duty cycle x PRF groups"
    else:
        n_groups = _chemical_outputs(cfg, records)
        group_name = "conditions"

    if wanted(cfg, "metrics.csv"):
        _write_csv(cfg.out_dir / "calcium_metrics.csv",
                   ["file", "label", "dose", "dc", "volt", "prf",
                    "t_start_min", "t_end_min", "t_window_end_min",
                    "dur_min", "n_cells", "wf_peak_dff", "wf_mean_dff",
                    "wf_auc", "wf_onset_lat_s", "wf_t_to_peak_s",
                    "n_responders", "frac_responding",
                    "mean_responder_peak_dff", "mean_responder_onset_lat_s",
                    "mean_responder_t_to_peak_s",
                    "mean_responder_n_activations"], records)

    print(f"\n{len(records)} epoch rows, {n_groups} {group_name} "
          f"-> {cfg.out_dir}")
