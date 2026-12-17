"""Manual stimulation: one block at chosen settings, outside any session.

The block is run by the same :class:`~calcium.fg.runner.Runner` as a planned
experiment (switched on at once, off after its duration), so it gets the same
safety: programmed and read back with the outputs off, cycle count checked,
output off on Stop / Esc / disconnect / close / any error.

The last settings are kept in ``<workspace>/fg/manual.json``.
"""
from __future__ import annotations

import json
from pathlib import Path

from .schedule import Block
from .sonication import Limits, Protocol

FIELDS = ("vpp", "prf_hz", "dc_pct", "duration_s", "carrier_khz", "load")
DEFAULTS = {"vpp": "1", "prf_hz": "10", "dc_pct": "20", "duration_s": "10",
            "carrier_khz": "1500", "load": "50"}
_NAMES = {"vpp": "Amplitude (Vpp)", "prf_hz": "PRF (Hz)",
          "dc_pct": "Duty cycle (%)", "duration_s": "Duration (s)",
          "carrier_khz": "Carrier (kHz)"}


def label_of(p: Protocol) -> str:
    """``'manual 3V 10Hz@20DC'``: the same style as protocol labels."""
    return (f"manual {p.amplitude_vpp:g}V {p.prf_hz:g}Hz@"
            f"{p.duty_cycle_pct:g}DC")


def manual_block(values: dict, limits: Limits):
    """``(block, errors, warnings)`` for the manual settings ``values``
    (strings, as typed). ``block`` is None when anything is wrong."""
    errors: list[str] = []
    nums = {}
    for key, name in _NAMES.items():
        try:
            nums[key] = float(str(values.get(key, "")).replace(",", "."))
        except ValueError:
            errors.append(f"{name} must be a number")
    load = values.get("load", "50")
    if load not in ("50", "HighZ"):
        errors.append("Load must be 50 or HighZ")
    if errors:
        return None, errors, []
    p = Protocol(name="manual", freq_hz=nums["carrier_khz"] * 1e3,
                 amplitude_vpp=nums["vpp"], prf_hz=nums["prf_hz"],
                 duty_cycle_pct=nums["dc_pct"],
                 duration_s=nums["duration_s"], load=load, channels=[1])
    e, w = p.validate(limits)
    if e:
        return None, e, w
    p.name = label_of(p)
    return Block(p.name, 0.0, p.duration_s, p), [], w


def load_settings(path: Path) -> dict:
    """The last manual settings (defaults for anything missing)."""
    out = dict(DEFAULTS)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        out.update({k: str(raw[k]) for k in FIELDS if k in raw})
    except (OSError, ValueError, TypeError):
        pass
    return out


def save_settings(path: Path, values: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({k: values.get(k, DEFAULTS[k])
                                for k in FIELDS}, indent=2), encoding="utf-8")
