"""Write what the generator really did back into the session.

After a run, ``protocol[fid]`` holds the real switch times (``mm.ss``, whole
seconds), so the analysis uses them with nothing typed in. The plan is kept in
``planned_protocol[fid]`` (from the first run, so a re-run starts from the
plan again) and the full run in ``fg_runs[fid]``.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from ..protocol import is_end, mmss
from .schedule import to_mmss


def off_label(off_labels) -> str:
    labels = sorted(off_labels or ())
    return "STOP" if "STOP" in labels or not labels else labels[0]


def real_events(planned, blocks, stop="STOP"):
    """The protocol as delivered: an entry at each real switch-on, ``stop`` at
    each real switch-off, plus the plan's ``END`` (analysis cut-off)."""
    timed = []
    for r in blocks:
        timed.append((r["on_s"], r["label"]))
        if r.get("off_s") is not None:
            timed.append((r["off_s"], stop))
    timed += [(mmss(float(t)) * 60.0, lab) for t, lab in planned if is_end(lab)]
    timed.sort(key=lambda e: e[0])            # stable: STOP stays before the next ON
    # Times are whole seconds and must increase. A STOP in the same second
    # as the next event is dropped (that event ends the epoch anyway); any
    # other tie is moved one second later.
    out: list[list] = []
    for t, lab in timed:
        sec = int(round(max(0.0, t)))
        if out and sec <= out[-1][0]:
            if out[-1][1] == stop:
                out.pop()
            elif lab == stop:
                continue
            if out and sec <= out[-1][0]:
                sec = out[-1][0] + 1
        out.append([sec, lab])
    return [(to_mmss(sec), lab) for sec, lab in out]


def plan_for(cfg, fid):
    """The planned protocol of ``fid`` (the original one if it was run before)."""
    return list(cfg.planned_protocol.get(fid, cfg.protocol[fid]))


def apply_run(cfg, fid, record, carrier_hz, load):
    """Store a finished run in ``cfg`` (changes it in place)."""
    plan = plan_for(cfg, fid)
    cfg.fg_runs[fid] = {**record, "carrier_hz": carrier_hz, "load": load}
    if not record["blocks"]:
        return                       # nothing was delivered: keep the plan
    cfg.planned_protocol[fid] = plan
    cfg.protocol[fid] = real_events(plan, record["blocks"],
                                    off_label(cfg.off_labels))


def run_status(fg_runs: dict, fid) -> str:
    """'planned', or how and when the last run of ``fid`` ended."""
    run = fg_runs.get(fid)
    if not run:
        return "planned"
    when = run.get("started_at", "")[11:16]
    reason = run.get("end_reason", "")
    if reason == "completed":
        return f"done {when}"
    return f"{reason.split(':')[0]} {when}".strip()


def append_log(log_file: Path, session: str, fid: str, record: dict) -> None:
    """One line per delivered block, in the lifu-gui sonication_log format."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        t0 = datetime.fromisoformat(record["started_at"])
    except (KeyError, ValueError):
        t0 = None
    with log_file.open("a", encoding="utf-8") as fh:
        for r in record["blocks"]:
            on, off = r["on_s"], r.get("off_s")
            line = {
                "started_at": (t0 + timedelta(seconds=on)).isoformat(
                    timespec="seconds") if t0 else None,
                "ended_at": (t0 + timedelta(seconds=off)).isoformat(
                    timespec="seconds") if t0 and off is not None else None,
                "end_reason": r.get("end_reason", record["end_reason"]),
                "requested_duration_s": r["protocol"]["duration_s"],
                "actual_duration_s": (round(off - on, 4)
                                      if off is not None else None),
                "protocol": r["protocol"],
                "derived": r["derived"],
                "instrument_readback": r["instrument_readback"],
                "instrument": record.get("instrument"),
                "note": f"session {session}, experiment {fid}",
                "session": session, "file_id": fid,
                "experiment_t_on_s": on, "experiment_t_off_s": off,
            }
            fh.write(json.dumps(line) + "\n")
