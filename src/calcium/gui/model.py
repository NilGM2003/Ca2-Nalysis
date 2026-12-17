"""Logic behind the app's session form. No Tk here, so it is fully testable.

The window keeps the form as a plain dict of strings/bools (see
``default_form``). ``build_config`` turns it into a validated
``SessionConfig`` (or raises ``FormError`` listing *every* problem at once),
and ``form_from_config`` goes the other way when a saved session is opened.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from ..config import EXPERIMENT_TYPES, FG_LOADS, SessionConfig
from ..dff import BASELINE_METHODS
from ..dyes import DYES
from ..outputs import applicable_keys, default_keys
from ..protocol import build_epochs, is_end, mmss, split_dc
from ..sessionstore import validate_session_name
from ..workspace import results_dir, rois_dir


class FormError(ValueError):
    """The form has one or more problems; ``.problems`` lists them all."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


# --------------------------------------------------------------- defaults
def default_form() -> dict:
    return dict(
        name="", data_dir="", dye="calbryte", experiment_type="lifu",
        file_prefix="", file_ids=[], protocols={},
        outputs=sorted(default_keys("lifu")),
        off_labels="STOP", default_dc="40",
        dose_unit="V", dose_label="LIFUS amplitude (V)",
        dose_exclude_files="", dose_exclude_dose="",
        truncate="", detrend=True, detrend_sec="200", detrend_pct="20",
        baseline_method="rolling", baseline_window_s="40",
        resp_dff="0.10", resp_k="3.0", resp_min_frames="3", resp_pre_s="60",
        resp_post_s="60", resp_rise_s="60", auc_post_peak_s="60",
        min_area="15", max_area="4000",
        fg_carrier_khz="1500", fg_load="50",
        # kept as they are (written by ② Sonicate, not edited here)
        planned_protocol={}, fg_runs={})


# ---------------------------------------------------------- protocol text
def _fmt_time(t: float) -> str:
    return str(int(t)) if t == int(t) else f"{t:.2f}"


def protocol_to_text(events) -> str:
    """[(2, 'ISO'), (18.3, 'ISO')] -> '2, ISO\\n18.30, ISO'."""
    return "\n".join(f"{_fmt_time(t)}, {lab}" for t, lab in events)


def parse_protocol_text(text: str) -> list[tuple[float, str]]:
    """One event per line: ``time, label``. Times are mm.ss (5.30 = 5 min 30 s).

    ``#`` starts a comment; blank lines are ignored. Raises ValueError naming
    the offending line.
    """
    events: list[tuple[float, str]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = re.split(r"[,\s]+", line, maxsplit=1)
        if len(parts) != 2 or not parts[1].strip():
            raise ValueError(f"line {n}: expected 'time, label' "
                             f"(e.g. '2, 4.5V'), got {raw.strip()!r}")
        try:
            t = float(parts[0])
        except ValueError:
            raise ValueError(f"line {n}: time {parts[0]!r} is not a number")
        if t < 0:
            raise ValueError(f"line {n}: time cannot be negative")
        secs = round((t - int(t)) * 100)
        if secs >= 60:
            raise ValueError(f"line {n}: time {parts[0]} means {secs} seconds; "
                             f"times are mm.ss (5.30 = 5 min 30 s)")
        events.append((int(t) if t == int(t) else t, parts[1].strip()))
    for (t0, _), (t1, _) in zip(events, events[1:]):
        if mmss(t1) <= mmss(t0):
            raise ValueError(f"times must increase: {_fmt_time(t1)} comes "
                             f"after {_fmt_time(t0)}")
    return events


# ------------------------------------------------------ small text parsers
def _items(text: str) -> list[str]:
    return [t.strip() for t in re.split(r"[,;\n]+", str(text)) if t.strip()]


def parse_truncate(text: str) -> dict[str, float]:
    """'6: 27, 1: 15' -> {'6': 27.0, '1': 15.0} (file id: minutes)."""
    out: dict[str, float] = {}
    for item in _items(text):
        m = re.fullmatch(r"(.+?)\s*[:=]\s*([-+]?\d*\.?\d+)", item)
        if not m:
            raise ValueError(f"cannot read {item!r}; use 'file: minutes' "
                             f"(e.g. '6: 27')")
        out[m.group(1).strip()] = float(m.group(2))
    return out


def format_truncate(d: dict) -> str:
    return ", ".join(f"{k}: {v:g}" for k, v in d.items())


# ------------------------------------------------------------- the config
def build_config(form: dict, workspace) -> SessionConfig:
    """Validate ``form`` and build a SessionConfig, or raise FormError."""
    problems: list[str] = []
    ws = Path(workspace)

    def num(key, label, cast=float, minimum=None):
        try:
            v = cast(float(str(form[key]).strip()))
        except (ValueError, TypeError, OverflowError):
            problems.append(f"{label} must be a number")
            return cast(0)
        if cast is int and float(str(form[key]).strip()) != v:
            problems.append(f"{label} must be a whole number")
        if minimum is not None and v < minimum:
            problems.append(f"{label} must be at least {minimum:g}")
        return v

    name = str(form["name"]).strip()
    try:
        validate_session_name(name)
    except ValueError as e:
        problems.append(str(e))

    # The data folder may not exist yet: sessions are planned before the
    # experiment (see form_notes); the analysis reports missing TIFs itself.
    data_dir = str(form["data_dir"]).strip()
    if not data_dir:
        problems.append("choose the data folder")

    file_prefix = str(form.get("file_prefix", "")).strip()
    if "/" in file_prefix or "\\" in file_prefix:
        problems.append("file name prefix cannot contain '/' or '\\'")

    dye = form["dye"]
    if dye not in DYES:
        problems.append(f"dye must be one of {sorted(DYES)}")
    etype = form["experiment_type"]
    if etype not in EXPERIMENT_TYPES:
        problems.append(f"experiment type must be one of {EXPERIMENT_TYPES}")

    # ---- which results to produce (None = the default set for this type)
    outputs = None
    if etype in EXPERIMENT_TYPES and "outputs" in form:
        chosen = set(form["outputs"]) & applicable_keys(etype)
        if not chosen:
            problems.append("choose at least one result to produce "
                            "(③ Analyse)")
        elif chosen != default_keys(etype):
            outputs = chosen

    file_ids = [str(f) for f in form["file_ids"]]
    if not file_ids:
        problems.append("no files in the session (scan the data folder)")
    if len(set(file_ids)) != len(file_ids):
        problems.append("duplicate file ids")

    off_labels = set(_items(form["off_labels"]))
    default_dc = num("default_dc", "Default duty cycle", int, 0)

    # ---- per-file protocols
    protocol: dict[str, list] = {}
    for fid in file_ids:
        try:
            events = parse_protocol_text(form["protocols"].get(fid, ""))
        except ValueError as e:
            problems.append(f"file {fid}: {e}")
            continue
        if not events:
            problems.append(f"file {fid}: protocol is empty")
            continue
        try:
            eps = build_epochs(events, 1e9, default_dc, off_labels)
        except ValueError as e:
            problems.append(f"file {fid}: {e}")
            continue
        if not eps:
            problems.append(f"file {fid}: no stimulation starts before the "
                            f"end of the protocol (every label is an 'off' "
                            f"label, or comes after END), so there is "
                            f"nothing to analyse")
            continue
        if etype == "lifu":
            for _s, _e, dose, _dc, lab in eps:
                if math.isnan(dose):
                    problems.append(
                        f"file {fid}: label {lab!r} has no number; LIFU "
                        f"labels look like '4.5V' or '100Hz@DC20'")
        protocol[fid] = events

    # ---- optional settings
    try:
        truncate = parse_truncate(form["truncate"])
    except ValueError as e:
        problems.append(f"Truncate: {e}")
        truncate = {}
    for fid in truncate:
        if fid not in file_ids:
            problems.append(f"Truncate: no file '{fid}' in this session")

    excl_files = set(_items(form["dose_exclude_files"]))
    try:
        excl_dose = {float(x) for x in _items(form["dose_exclude_dose"])}
    except ValueError:
        problems.append("Excluded doses must be numbers")
        excl_dose = set()

    values = dict(
        detrend_sec=num("detrend_sec", "Detrend window (s)", float, 1),
        detrend_pct=num("detrend_pct", "Detrend percentile", int, 0),
        resp_dff=num("resp_dff", "Responder min ΔF/F₀", float, 0),
        resp_k=num("resp_k", "Responder k (× baseline SD)", float, 0),
        baseline_window_s=num("baseline_window_s",
                              "Per-epoch baseline window (s)", float, 1),
        resp_min_frames=num("resp_min_frames",
                            "Responder min frames above threshold", int, 1),
        resp_pre_s=num("resp_pre_s", "Responder raw-rise window (s)",
                       float, 1),
        resp_post_s=num("resp_post_s", "Analysis window after stimulation (s)",
                        float, 0),
        resp_rise_s=num("resp_rise_s", "Responder max rise time (s)",
                        float, 0),
        auc_post_peak_s=num("auc_post_peak_s", "AUC time after the peak (s)",
                            float, 0),
        min_area=num("min_area", "Min cell area", int, 1),
        max_area=num("max_area", "Max cell area", int, 1))

    fg_carrier_khz = num("fg_carrier_khz", "Carrier frequency (kHz)", float)
    if fg_carrier_khz <= 0:
        problems.append("Carrier frequency (kHz) must be positive")
    fg_load = str(form.get("fg_load", "50")).strip()
    if fg_load not in FG_LOADS:
        problems.append(f"load must be one of {FG_LOADS}")
    planned = {f: list(ev) for f, ev in form.get("planned_protocol", {}).items()
               if f in file_ids}
    fg_runs = {f: r for f, r in form.get("fg_runs", {}).items()
               if f in file_ids}

    baseline_method = str(form["baseline_method"]).strip()
    if baseline_method not in BASELINE_METHODS:
        problems.append(f"baseline method must be one of {BASELINE_METHODS}")

    if problems:
        raise FormError(problems)

    try:
        return SessionConfig(
            name=name, data_dir=Path(data_dir),
            out_dir=results_dir(ws) / name, rois_dir=rois_dir(ws),
            file_ids=file_ids, protocol=protocol, file_prefix=file_prefix,
            outputs=outputs,
            experiment_type=etype, dye=dye, off_labels=off_labels,
            default_dc=default_dc, truncate_min=truncate,
            dose_unit=str(form["dose_unit"]),
            dose_label=str(form["dose_label"]),
            dose_exclude_files=excl_files, dose_exclude_dose=excl_dose,
            detrend=bool(form["detrend"]), baseline_method=baseline_method,
            fg_carrier_hz=fg_carrier_khz * 1e3, fg_load=fg_load,
            planned_protocol=planned, fg_runs=fg_runs,
            **values)
    except ValueError as e:                    # SessionConfig's own checks
        raise FormError([str(e)])


def form_from_config(cfg: SessionConfig) -> dict:
    """Inverse of :func:`build_config`, used when a session is opened."""
    return dict(
        name=cfg.name, data_dir=str(cfg.data_dir), dye=cfg.dye,
        experiment_type=cfg.experiment_type, file_prefix=cfg.file_prefix,
        outputs=sorted(default_keys(cfg.experiment_type)
                       if cfg.outputs is None
                       else set(cfg.outputs) & applicable_keys(cfg.experiment_type)),
        file_ids=list(cfg.file_ids),
        protocols={fid: protocol_to_text(cfg.protocol.get(fid, []))
                   for fid in cfg.file_ids},
        off_labels=", ".join(sorted(cfg.off_labels)),
        default_dc=str(cfg.default_dc),
        dose_unit=cfg.dose_unit, dose_label=cfg.dose_label,
        dose_exclude_files=", ".join(sorted(cfg.dose_exclude_files)),
        dose_exclude_dose=", ".join(f"{d:g}" for d in sorted(cfg.dose_exclude_dose)),
        truncate=format_truncate(cfg.truncate_min),
        detrend=cfg.detrend, detrend_sec=f"{cfg.detrend_sec:g}",
        detrend_pct=str(cfg.detrend_pct),
        baseline_method=cfg.baseline_method,
        baseline_window_s=f"{cfg.baseline_window_s:g}",
        resp_dff=f"{cfg.resp_dff:g}", resp_k=f"{cfg.resp_k:g}",
        resp_min_frames=str(cfg.resp_min_frames),
        resp_pre_s=f"{cfg.resp_pre_s:g}",
        resp_post_s=f"{cfg.resp_post_s:g}",
        resp_rise_s=f"{cfg.resp_rise_s:g}",
        auc_post_peak_s=f"{cfg.auc_post_peak_s:g}",
        min_area=str(cfg.min_area), max_area=str(cfg.max_area),
        fg_carrier_khz=f"{cfg.fg_carrier_hz / 1e3:g}", fg_load=cfg.fg_load,
        planned_protocol={f: list(ev) for f, ev in cfg.planned_protocol.items()},
        fg_runs=dict(cfg.fg_runs))


def form_notes(cfg: SessionConfig) -> list[str]:
    """Things worth saying about a valid session (not problems)."""
    notes = []
    if not Path(cfg.data_dir).is_dir():
        notes.append(f"the data folder does not exist yet ({cfg.data_dir}); "
                     f"fine while planning, put the TIFs there before "
                     f"running the analysis")
    return notes


# ------------------------------------------------------- form operations
def apply_scan(form: dict, scan) -> list[str]:
    """Fill dye and file ids from a ``ScanResult``; returns messages to show.

    Files found are added as recordings (new ones with an empty protocol).
    Recordings not found are kept when they are planned (they have a
    protocol or a generator run: the TIFs come later); empty ones go.
    """
    msgs = list(scan.warnings)
    if scan.dye is None:
        return msgs
    form["dye"] = scan.dye
    form["file_prefix"] = scan.prefix
    found = list(scan.file_ids)
    runs = form.get("fg_runs", {})
    keep = [f for f in form["file_ids"]
            if f in found or form["protocols"].get(f, "").strip()
            or f in runs]
    ids = keep + [f for f in found if f not in keep]
    form["file_ids"] = ids
    form["protocols"] = {fid: form["protocols"].get(fid, "") for fid in ids}
    msgs.append(f"found {len(found)} file(s), dye: {scan.dye}")
    planned = [f for f in ids if f not in found]
    if planned:
        msgs.append(f"no TIFs yet for planned recording(s) "
                    f"{', '.join(planned)}")
    return msgs


# ------------------------------------------------------- results browser
PREVIEW_SUFFIXES = (".png", ".csv", ".json")
CAPTURES_DIR = "captures"
_METRICS = r"(?:auc_single|auc_global|n_activations|recruitment|peak|auc|latency)"
_KINDS = rf"(?:distribution|activations|panels|dist_{_METRICS}|{_METRICS})"
_INTENSITY = re.compile(
    rf"^intensity_{_KINDS}(?:_(?P<dc>[\d.]+)DC(?:_(?P<prf>[\d.]+)Hz)?)?(?:_|\.)")
_DC_PRF = re.compile(rf"^dc_prf_{_KINDS}(?:_(?P<v>[\d.]+)V)?(?:_|\.)")
INTENSITY_ALL = "Intensity: all DC × PRF"
DC_PRF_ALL = "Duty cycle × PRF"


def _result_sort_key(path: Path):
    """Four-panel figures first, then the activations and distribution
    figures, then PNG before CSV, then by name."""
    return ("_panels" not in path.stem,
            not re.match(r"(?:intensity|dc_prf)_activations", path.stem),
            not re.match(r"(?:intensity|dc_prf)_distribution", path.stem),
            path.suffix != ".png", path.name)


def _summary_group(name: str):
    """``(title, order)`` of a summary figure/CSV, or None.

    Intensity figures are grouped per duty cycle x PRF combination (plus one
    group for the all-combinations figure), DC x PRF figures per voltage.
    """
    m = _INTENSITY.match(name)
    if m:
        if m["dc"] is None:
            return INTENSITY_ALL, (0, 0.0, -1.0)
        prf = float(m["prf"]) if m["prf"] else -1.0
        hz = f", {m['prf']} Hz" if m["prf"] else ""
        return f"Intensity: {m['dc']}% DC{hz}", (0, float(m["dc"]), prf)
    m = _DC_PRF.match(name)
    if m:
        if m["v"] is None:
            return DC_PRF_ALL, (1, 0.0, 0.0)
        return f"{DC_PRF_ALL}: {m['v']} V", (1, float(m["v"]), 0.0)
    return None


def group_result_files(folder, file_ids) -> list[tuple[str, list[Path]]]:
    """The files of a results folder, grouped for the Results tab.

    Groups, in this order (empty ones left out): the intensity figures (all
    combinations, then one group per duty cycle x PRF), the duty cycle x PRF
    figures (one group per voltage), one group per file id (``<fid>_...``),
    "Captures" (images saved from the viewer, in ``captures/``) and
    "Session tables" (everything else: ``calcium_metrics.csv``,
    ``settings.json``, ...). Only previewable files are listed.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir()
             if p.is_file() and p.suffix.lower() in PREVIEW_SUFFIXES
             and not p.name.startswith(".")]
    groups: dict[str, list[Path]] = {}
    summary_order: dict[str, tuple] = {}
    fids = sorted((str(f) for f in file_ids), key=len, reverse=True)
    for p in files:
        found = _summary_group(p.name)
        if found:
            title, order = found
            summary_order[title] = order
        else:
            fid = next((f for f in fids if p.name.startswith(f + "_")), None)
            title = f"File {fid}" if fid is not None else "Session tables"
        groups.setdefault(title, []).append(p)
    caps = folder / CAPTURES_DIR
    if caps.is_dir():
        shots = [p for p in caps.iterdir()
                 if p.is_file() and p.suffix.lower() == ".png"]
        if shots:
            groups["Captures"] = shots

    order = (sorted(summary_order, key=summary_order.get)
             + [f"File {f}" for f in file_ids] + ["Captures", "Session tables"])
    return [(t, sorted(groups[t], key=_result_sort_key))
            for t in order if t in groups]


def file_id_of_group(title: str) -> str | None:
    """``"File 3"`` -> ``"3"`` (None for the other groups)."""
    return title[5:] if title.startswith("File ") else None


def read_csv_preview(path, max_rows=200) -> tuple[list[str], list[list[str]], int]:
    """``(header, rows, total_rows)`` of a CSV, at most ``max_rows`` rows."""
    import csv
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        rows, total = [], 0
        for row in reader:
            total += 1
            if len(rows) < max_rows:
                rows.append(row)
    return header, rows, total


# ------------------------------------------------- recordings (sidebar etc.)
def _off_labels(form) -> set[str]:
    return set(_items(form.get("off_labels", "STOP"))) or {"STOP"}


def _default_dc(form) -> int:
    try:
        return int(float(form.get("default_dc", 40)))
    except (TypeError, ValueError):
        return 40


def needs_default_dc(form: dict) -> bool:
    """True when a LIFU protocol has a stimulation label stating no duty
    cycle (e.g. ``"3V"``): only then does the default duty cycle matter."""
    if form.get("experiment_type") != "lifu":
        return False
    off = _off_labels(form)
    texts = list(form.get("protocols", {}).values())
    texts += [plan for plan in form.get("planned_protocol", {}).values()]
    for text in texts:
        try:
            events = (parse_protocol_text(text) if isinstance(text, str)
                      else [tuple(e) for e in text])
        except ValueError:
            continue
        for _, label in events:
            if label in off or is_end(label):
                continue
            if split_dc(label)[1] is None:
                return True
    return False


def recording_events(form: dict, fid: str):
    """``(events, error)``: the protocol of ``fid`` as typed in the form."""
    try:
        return parse_protocol_text(form["protocols"].get(fid, "")), None
    except ValueError as e:
        return [], str(e)


def planned_events(form: dict, fid: str):
    """``(events, error)``: what the generator would run for ``fid``: the
    original plan if it was sonicated before, else the protocol."""
    plan = form.get("planned_protocol", {}).get(fid)
    if plan is not None:
        return [tuple(e) for e in plan], None
    return recording_events(form, fid)


def timeline_items(events, default_dc=40, off_labels=("STOP",),
                   experiment_type="lifu"):
    """What the timeline draws for one protocol.

    ``{"blocks": [...], "total_min": float, "end_min": float | None}``. Each
    block is ``dict(start, end, label, short, color, ignored, open)`` in
    minutes: ``ignored`` after END (greyed out), ``open`` for a last
    stimulation with nothing after it (no STOP). LIFU colours are the
    figures' duty cycle x PRF colours (:func:`figstyle.label_colors`).
    """
    from matplotlib.colors import to_hex
    from ..figstyle import COLOR_FAMILIES, label_colors
    from ..protocol import analysis_end

    ev = [(mmss(float(t)), str(lab)) for t, lab in events]
    end = analysis_end(events)
    last = max([t for t, _ in ev] + [0.0])
    total = max(30.0, 5.0 * math.ceil((last + 2.0) / 5.0))
    stims = []
    for i, (t, lab) in enumerate(ev):
        if lab in off_labels or is_end(lab):
            continue
        nxt = next((t2 for t2, l2 in ev[i + 1:] if not is_end(l2)), None)
        stims.append((t, nxt, lab))
    if experiment_type == "lifu":
        color = {lab: to_hex(c) for lab, c in label_colors(
            {lab for _t, _n, lab in stims}, default_dc).items()}
    else:
        fams = list(COLOR_FAMILIES.values())
        names = sorted({lab for _t, _n, lab in stims})
        color = {n: fams[i % len(fams)][1] for i, n in enumerate(names)}
    blocks = []
    for t, nxt, lab in stims:
        stop = nxt if nxt is not None else total
        short = lab.split()[0] if experiment_type == "lifu" else lab
        blocks.append(dict(start=t, end=stop, label=lab, short=short,
                           color=color[lab], open=nxt is None,
                           ignored=end is not None and t >= end))
    return dict(blocks=blocks, total_min=total, end_min=end)


def real_blocks(form: dict, fid: str) -> list[tuple[float, float]]:
    """Real (on, off) minutes of the last generator run of ``fid``."""
    run = form.get("fg_runs", {}).get(fid) or {}
    out = []
    for b in run.get("blocks", []):
        if b.get("on_s") is not None:
            off = b.get("off_s")
            out.append((b["on_s"] / 60.0,
                        (off if off is not None else b["on_s"]) / 60.0))
    return out


def recording_status(form: dict, fid: str, workspace) -> dict:
    """Sidebar status of one recording: ``sonicated`` (run status text or
    None), ``tifs`` (all its TIFs are in the data folder), ``analysed``
    (results exist for it) and a short ``note``."""
    from ..fg.record import run_status
    runs = form.get("fg_runs", {})
    sonicated = run_status(runs, fid) if fid in runs else None
    tifs = False
    data_dir = str(form.get("data_dir", "")).strip()
    dye = DYES.get(form.get("dye"))
    if data_dir and dye is not None and Path(data_dir).is_dir():
        paths = dye.paths(Path(data_dir), fid, form.get("file_prefix", ""))
        tifs = all(p.exists() for p in paths)
    name = str(form.get("name", "")).strip()
    out = results_dir(Path(workspace)) / name if name else None
    analysed = bool(out and out.is_dir()
                    and any(out.glob(f"{glob_escape(fid)}_*")))
    if sonicated:
        note = sonicated
    elif analysed:
        note = "analysed"
    elif tifs:
        note = "TIFs found"
    else:
        note = "planned"
    return dict(sonicated=sonicated, tifs=tifs, analysed=analysed, note=note)


def glob_escape(text: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", text)


def recording_checks(form: dict, fid: str, limits=None) -> list[tuple[str, str]]:
    """``[(level, text)]`` for one recording, level ``ok`` | ``warn`` |
    ``error``: the analysis checks of :func:`build_config` and, for LIFU,
    the generator checks (``fg.schedule.check_experiment``)."""
    events, err = recording_events(form, fid)
    if err:
        return [("error", err)]
    if not events:
        return [("error", "the protocol is empty")]
    off = _off_labels(form)
    dc = _default_dc(form)
    etype = form.get("experiment_type", "lifu")
    out: list[tuple[str, str]] = []
    try:
        eps = build_epochs(events, 1e9, dc, off)
    except ValueError as e:
        return [("error", str(e))]
    bad = [lab for _s, _e, dose, _dc, lab in eps
           if etype == "lifu" and math.isnan(dose)]
    if not eps:
        out.append(("error", "Analysis: no stimulation before END"))
    elif bad:
        out.append(("error", f"Analysis: {bad[0]!r} has no number "
                             f"(LIFU labels look like '3V 10Hz@20DC')"))
    else:
        out.append(("ok", f"Analysis: {len(eps)} stimulation(s)"))
    if etype != "lifu":
        return out
    from ..fg.schedule import check_experiment, fmt_mmss
    from ..fg.sonication import Limits
    plan, perr = planned_events(form, fid)
    if perr:
        return out
    try:
        carrier = float(form.get("fg_carrier_khz", 1500)) * 1e3
    except (TypeError, ValueError):
        return out + [("error", "Generator: carrier frequency must be a number")]
    blocks, errors, warnings = check_experiment(
        plan, carrier, form.get("fg_load", "50"), dc, off,
        limits if limits is not None else Limits())
    out += [("error", "Generator: " + e) for e in errors]
    out += [("warn", "Generator: " + w) for w in warnings]
    if blocks and not errors:
        out.append(("ok", f"Generator: {len(blocks)} block(s) within the "
                          f"limits, last one off at "
                          f"{fmt_mmss(blocks[-1].off_s)}"))
    return out


def try_build(form: dict, workspace):
    """``(cfg, problems)``: the session if the form is valid (autosave
    saves it), else None and every problem (shown in the Plan step)."""
    try:
        return build_config(form, workspace), []
    except FormError as e:
        return None, e.problems
