"""Parsing the acquisition protocol into stimulation epochs."""
from __future__ import annotations
import math
import re

_LEADING_NUM = re.compile(r"[-+]?\d*\.?\d+")
_NAMED_DOSE = re.compile(r"^[A-Za-z][\w-]*[@\s]+\s*([-+]?\d*\.?\d+)")

# Duty cycle in a label, in any common spelling (case ignored): "@DC40",
# "DC40", "DC 40%", "@40DC", "40DC", "40%DC", "40 % DC".
_NUM = r"(\d+(?:\.\d+)?)"
_DC = re.compile(
    rf"@?\s*(?:\bDC\s*[:=]?\s*{_NUM}\s*%?|(?<![\d.]){_NUM}\s*%?\s*DC\b)",
    re.I)


def split_dc(label):
    """Remove the duty cycle from a label: ``(rest, dc)``, ``dc`` None if
    the label states none. ``'6V 10Hz@DC40'``, ``'6V 10Hz40DC'`` and
    ``'6V 10Hz @40%DC'`` all give ``('6V 10Hz', 40)``."""
    m = _DC.search(label)
    if not m:
        return label, None
    x = float(m.group(1) or m.group(2))
    rest = (label[:m.start()] + " " + label[m.end():]).strip()
    return re.sub(r"\s+", " ", rest), int(x) if x.is_integer() else x


def mmss(x):
    """'mm.ss' -> decimal minutes (18.30 -> 18.5, the '.30' meaning 30 s)."""
    m = int(x)
    s = round((x - m) * 100)
    return m + s / 60.0


def parse_dose(label, default_dc=40):
    """Parse a dose label into ``(dose_value, dc)``.

    Sonication labels: the leading number is the dose.
    ``'4.5V' -> (4.5, 40)``, ``'100Hz@DC20' -> (100.0, 20)``.

    Chemical labels (start with a name): an optional number after the name is
    the dose, otherwise the dose is NaN.
    ``'Yoda1@10uM' -> (10.0, dc)``, ``'Yoda1' -> (nan, dc)``, ``'ISO' -> (nan, dc)``.

    A duty cycle in the label (``@DC20``, ``20DC``, ``20%DC``, ... see
    :func:`split_dc`) overrides ``default_dc`` (sonication only).
    """
    label, dc = split_dc(label)
    dc = default_dc if dc is None else dc
    label = label.strip()

    m = _LEADING_NUM.match(label)
    if m:
        return float(m.group()), dc

    m = _NAMED_DOSE.match(label)
    if m:
        return float(m.group(1)), dc

    if label:                              # a name with no dose, e.g. "ISO", "Yoda1"
        return math.nan, dc
    raise ValueError("empty dose label")


_VOLT = re.compile(r"([-+]?\d*\.?\d+)\s*V\b")
_PRF = re.compile(r"([-+]?\d*\.?\d+)\s*(k?)Hz", re.I)


def parse_params(label, default_dc=40):
    """Parse a sonication label into ``(volt, prf_hz, dc)``.

    Every parameter the label states is returned; ones it does not state are
    NaN (``dc`` falls back to ``default_dc``).
    ``'1V 100Hz@DC20' -> (1.0, 100.0, 20)``, ``'100Hz@DC20' -> (nan, 100.0, 20)``,
    ``'4.5V' -> (4.5, nan, default_dc)``, ``'Yoda1' -> (nan, nan, default_dc)``.

    This does not change :func:`parse_dose`, which still takes the leading
    number as the epoch's ``dose``.
    """
    label, dc = split_dc(label)
    dc = default_dc if dc is None else dc
    v = _VOLT.search(label)
    f = _PRF.search(label)
    volt = float(v.group(1)) if v else math.nan
    prf = (float(f.group(1)) * (1000.0 if f.group(2) else 1.0)
           if f else math.nan)
    return volt, prf, dc


# Protocol label after which nothing is analysed (case ignored). Stimulations
# after it (e.g. a control) stay in the per-file figures, greyed out, but are
# left out of every metric.
END_LABEL = "END"


def is_end(label):
    """True for the end-of-analysis label (``"END"``, case ignored)."""
    return label.strip().upper() == END_LABEL


def analysis_end(events):
    """Time (min) of the first ``END`` event of a protocol, or None."""
    ts = [mmss(t) for t, lab in events if is_end(lab)]
    return min(ts) if ts else None


def build_epochs(events, t_end_min, default_dc=40, off_labels=("STOP",)):
    """Convert (time, label) events into ON epochs.

    Returns a list of ``(start_min, end_min, dose, dc, label)``. Each epoch
    runs from an entry to the next event (an off label, the next entry, or the
    end of the recording). Labels in ``off_labels`` (default just "STOP") end
    the previous epoch but do not start one of their own. Epochs starting
    at/after ``t_end_min`` (e.g. cut off by truncation) are dropped, and epoch
    ends are clamped to ``t_end_min``. An ``END`` event (:func:`analysis_end`)
    does the same from its time on: only what comes before it is analysed.
    """
    stop = analysis_end(events)
    if stop is not None:
        t_end_min = min(t_end_min, stop)
    ev = [(mmss(t), lab) for t, lab in events]
    out = []
    for i, (t, lab) in enumerate(ev):
        if lab in off_labels or is_end(lab) or t >= t_end_min:
            continue
        end = ev[i + 1][0] if i + 1 < len(ev) else t_end_min
        end = min(end, t_end_min)
        dose, dc = parse_dose(lab, default_dc)
        out.append((t, end, dose, dc, lab))
    return out


def ignored_epochs(events, t_end_min, default_dc=40, off_labels=("STOP",)):
    """The epochs after the ``END`` event: not analysed, drawn greyed out in
    the figures. They are what :func:`build_epochs` would give without the
    ``END``. Empty when the protocol has no ``END``."""
    stop = analysis_end(events)
    if stop is None:
        return []
    rest = [(t, lab) for t, lab in events if not is_end(lab)]
    return [ep for ep in build_epochs(rest, t_end_min, default_dc, off_labels)
            if ep[0] >= stop]