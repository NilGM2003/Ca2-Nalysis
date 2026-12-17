"""A session's protocol for one recording -> the sonication blocks to deliver.

The protocol is the same ``(minute, label)`` list the analysis reads (times in
``mm.ss``, see :func:`calcium.protocol.mmss`). Each stimulation label
(``"3V 10Hz@20DC"``) is switched on at its time and off at the next event
(a STOP / off label or the next stimulation). ``END`` only marks where the
analysis stops: the generator ignores it, so controls after it are still
delivered.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..protocol import is_end, mmss, parse_params, split_dc
from .sonication import Limits, Protocol

# Shortest pause between two blocks for which the next one can be programmed
# in time (configure + readback take about 1-2 s on the AFG1022).
MIN_GAP_S = 3.0


@dataclass
class Block:
    label: str
    on_s: float          # planned switch-on, seconds after the start of imaging
    off_s: float         # planned switch-off
    protocol: Protocol   # generator settings (duration = off_s - on_s)


def to_mmss(seconds: float) -> float:
    """Seconds -> the protocol's ``mm.ss`` number, rounded to whole seconds
    (550 s -> 9.10, which :func:`calcium.protocol.mmss` reads back as 9:10)."""
    total = int(round(max(0.0, seconds)))
    m, s = divmod(total, 60)
    return round(m + s / 100.0, 2)


def fmt_mmss(seconds: float) -> str:
    total = int(round(max(0.0, seconds)))
    return f"{total // 60}:{total % 60:02d}"


def build_schedule(events, carrier_hz, load="50", default_dc=40,
                   off_labels=("STOP",)):
    """``(blocks, errors, warnings)`` for one recording's protocol.

    ``blocks`` holds every stimulation whose settings could be read; an
    error means the experiment must not be started.
    """
    errors: list[str] = []
    warnings: list[str] = []
    ev = []
    for t, lab in events:
        try:
            ev.append((mmss(float(t)) * 60.0, str(lab).strip()))
        except (TypeError, ValueError):
            errors.append(f"time {t!r} of '{lab}' is not a number")
    if errors:
        return [], errors, warnings
    for (t0, a), (t1, b) in zip(ev, ev[1:]):
        if t1 < t0:
            errors.append(f"'{b}' at {fmt_mmss(t1)} comes before '{a}' at "
                          f"{fmt_mmss(t0)}: put the protocol in time order")

    # END is not a switching event for the generator.
    switching = [(t, lab) for t, lab in ev if not is_end(lab)]
    blocks: list[Block] = []
    for i, (t, lab) in enumerate(switching):
        if lab in off_labels:
            continue
        if i + 1 >= len(switching):
            errors.append(f"'{lab}' at {fmt_mmss(t)} has no end: add a STOP "
                          f"after it")
            continue
        t_off = switching[i + 1][0]
        volt, prf, dc = parse_params(lab, default_dc)
        if math.isnan(volt) or math.isnan(prf):
            missing = " and ".join(n for n, x in (("voltage (e.g. 3V)", volt),
                                                  ("PRF (e.g. 10Hz)", prf))
                                   if math.isnan(x))
            errors.append(f"'{lab}' at {fmt_mmss(t)} states no {missing}")
            continue
        if split_dc(lab)[1] is None:
            warnings.append(f"'{lab}' states no duty cycle: using the "
                            f"session default {default_dc} %")
        p = Protocol(name=lab, freq_hz=float(carrier_hz), amplitude_vpp=volt,
                     prf_hz=prf, duty_cycle_pct=float(dc),
                     duration_s=t_off - t, load=load, channels=[1])
        blocks.append(Block(lab, t, t_off, p))
    if not blocks and not errors:
        errors.append("the protocol has no stimulation")
    for a, b in zip(blocks, blocks[1:]):
        if b.on_s - a.off_s < MIN_GAP_S:
            warnings.append(
                f"'{b.label}' starts {b.on_s - a.off_s:.0f} s after the "
                f"previous block: it may switch on up to ~2 s late while the "
                f"generator is programmed (the real time is recorded)")
    return blocks, errors, warnings


def validate_blocks(blocks, limits: Limits):
    """Check every block against the generator limits: ``(errors, warnings)``."""
    errors: list[str] = []
    warnings: list[str] = []
    for b in blocks:
        e, w = b.protocol.validate(limits)
        errors += [f"'{b.label}' at {fmt_mmss(b.on_s)}: {x}" for x in e]
        warnings += [f"'{b.label}' at {fmt_mmss(b.on_s)}: {x}" for x in w]
    return errors, warnings


def check_experiment(events, carrier_hz, load, default_dc, off_labels,
                     limits: Limits, experiment_type="lifu"):
    """Everything that must be right before Start: ``(blocks, errors, warnings)``."""
    if experiment_type != "lifu":
        return [], ["only LIFU sessions drive the function generator"], []
    blocks, errors, warnings = build_schedule(events, carrier_hz, load,
                                              default_dc, off_labels)
    e, w = validate_blocks(blocks, limits)
    return blocks, errors + e, warnings + w
