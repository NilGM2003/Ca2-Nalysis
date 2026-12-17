"""Protocols as stimulation blocks, for the table editor in ① Plan.

The session keeps a protocol as ``time, label`` text (one event per line,
with STOP and END lines). The editor shows it as blocks instead: one row per
stimulation with its start, its stop and its parameters, plus the time the
analysis ends (END). This module converts between the two without Tk.

Times stay strings as typed (mm.ss), so a half-typed or wrong cell still
round-trips: the text is written in row order and the usual protocol checks
(``model.parse_protocol_text``) report what is wrong, e.g. "times must
increase" when two blocks overlap.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from ..protocol import is_end, mmss, parse_params, split_dc

END = "END"


@dataclass
class Block:
    start: str = ""
    stop: str = ""          # "" = until the next block / end of the recording
    label: str = ""


# ------------------------------------------------------------------ times
def time_value(text) -> float | None:
    """Minutes of a mm.ss (or mm:ss) time, None if it is not one."""
    s = str(text).strip().replace(":", ".")
    if not s:
        return None
    try:
        t = float(s)
    except ValueError:
        return None
    if t < 0 or round((t - int(t)) * 100) >= 60:
        return None
    return mmss(t)


def fmt_minutes(minutes: float) -> str:
    """Minutes -> mm.ss text (2.5 -> '2.30', 6 -> '6')."""
    total = round(minutes * 60)
    m, s = divmod(total, 60)
    return str(m) if s == 0 else f"{m}.{s:02d}"


def _norm_time(text) -> str:
    """'5:30' -> '5.30' (the text form only knows mm.ss)."""
    return str(text).strip().replace(":", ".")


# ------------------------------------------------------- text <-> blocks
def split_lines(text: str) -> list[tuple[str, str]]:
    """``time, label`` lines as strings, without checking them."""
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = re.split(r"[,\s]+", line, maxsplit=1)
        out.append((parts[0], parts[1].strip() if len(parts) > 1 else ""))
    return out


def text_to_blocks(text: str, off_labels=("STOP",)) -> tuple[list[Block], str]:
    """Protocol text -> ``(blocks, analyse_until)``.

    A stimulation opens a block, an off label stops it, the first END gives
    ``analyse_until`` ("" when there is none). A block followed directly by
    the next one gets that one's start as its stop.
    """
    off = set(off_labels)
    blocks: list[Block] = []
    until = ""
    open_: Block | None = None
    for t, label in split_lines(text):
        if is_end(label):
            until = until or t
            continue
        if label in off:
            if open_ is not None:
                open_.stop = t
            open_ = None
            continue
        if open_ is not None:
            open_.stop = t
        open_ = Block(t, "", label)
        blocks.append(open_)
    return blocks, until


def blocks_to_events(blocks, until="", off_label="STOP") -> list[tuple[str, str]]:
    """Blocks -> ``(time, label)`` events, in row order (not sorted, so
    overlapping or misordered rows show up as protocol errors)."""
    rows = [b for b in blocks if str(b.start).strip() or b.label.strip()]
    events: list[tuple[str, str]] = []
    for i, b in enumerate(rows):
        events.append((_norm_time(b.start) or "?", b.label.strip()))
        stop = _norm_time(b.stop)
        if not stop:
            continue
        nxt = rows[i + 1].start if i + 1 < len(rows) else None
        sv = time_value(stop)
        if nxt is not None and sv is not None and sv == time_value(nxt):
            continue                    # the next block switches over anyway
        events.append((stop, off_label))
    until = _norm_time(until)
    if until:
        uv = time_value(until)
        pos = len(events)
        if uv is not None:
            for i, (t, _) in enumerate(events):
                tv = time_value(t)
                if tv is not None and tv > uv:
                    pos = i
                    break
        events.insert(pos, (until, END))
    return events


def blocks_to_text(blocks, until="", off_label="STOP") -> str:
    return "\n".join(f"{t}, {lab}"
                     for t, lab in blocks_to_events(blocks, until, off_label))


def check_blocks(blocks, until="") -> set[tuple[int, str]]:
    """Cells to mark wrong: ``(row, 'start' | 'stop' | 'until')``; row is -1
    for the analyse-until cell."""
    bad: set[tuple[int, str]] = set()
    prev_end = None
    for i, b in enumerate(blocks):
        if not str(b.start).strip() and not b.label.strip():
            continue                    # an empty row: left out of the text
        s = time_value(b.start)
        e = time_value(b.stop) if str(b.stop).strip() else None
        if s is None:
            bad.add((i, "start"))
        elif prev_end is not None and s < prev_end:
            bad.add((i, "start"))
        if str(b.stop).strip():
            if e is None or (s is not None and e <= s):
                bad.add((i, "stop"))
        prev_end = e if e is not None else s if s is not None else prev_end
    if str(until).strip() and time_value(until) is None:
        bad.add((-1, "until"))
    return bad


def is_control(block: Block, until="") -> bool:
    """True for a block at or after the analysis end (delivered, not analysed)."""
    u, s = time_value(until), time_value(block.start)
    return u is not None and s is not None and s >= u


# ------------------------------------------------------ label <-> fields
def _num(x) -> str:
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) \
        else f"{float(x):g}"


_PARAM_TOKENS = re.compile(r"[-+]?\d*\.?\d+\s*(?:V\b|k?Hz)", re.I)


def lifu_fields(label: str) -> dict | None:
    """``'6V 10Hz@20DC'`` -> ``{'v': '6', 'prf': '10', 'dc': '20'}`` (empty
    strings for what it does not state); None when the label is not made of
    those parameters only (e.g. ``'sham'``), so it is edited as free text."""
    rest, dc = split_dc(label)
    if _PARAM_TOKENS.sub("", rest).strip():
        return None
    v, prf, _ = parse_params(label, default_dc=None)
    if math.isnan(v) and math.isnan(prf):
        return None
    return {"v": _num(v), "prf": _num(prf), "dc": _num(dc)}


def lifu_label(v="", prf="", dc="") -> str:
    """The label of the fields: ``('6', '10', '20')`` -> ``'6V 10Hz@20DC'``."""
    parts = []
    if str(v).strip():
        parts.append(f"{str(v).strip()}V")
    if str(prf).strip():
        parts.append(f"{str(prf).strip()}Hz")
    label = " ".join(parts)
    if str(dc).strip():
        label += f"@{str(dc).strip()}DC"
    return label


def chem_fields(label: str) -> dict:
    """``'Yoda1@10uM'`` -> ``{'name': 'Yoda1', 'conc': '10uM'}``."""
    name, _, conc = label.partition("@")
    return {"name": name.strip(), "conc": conc.strip()}


def chem_label(name="", conc="") -> str:
    name, conc = str(name).strip(), str(conc).strip()
    return f"{name}@{conc}" if conc else name


def fields_of(label: str, kind: str) -> dict:
    """Editable fields of a label: LIFU parameters, chemical name and
    concentration, or ``{'label': ...}`` for a free-text label."""
    if kind == "lifu":
        f = lifu_fields(label)
        return f if f is not None else {"label": label}
    return chem_fields(label)


def label_of(fields: dict, kind: str) -> str:
    if "label" in fields:
        return str(fields["label"]).strip()
    if kind == "lifu":
        return lifu_label(fields.get("v", ""), fields.get("prf", ""),
                          fields.get("dc", ""))
    return chem_label(fields.get("name", ""), fields.get("conc", ""))


# ---------------------------------------------------------------- series
_RANGE = re.compile(r"^\s*([-+]?\d*\.?\d+)\s*-\s*([-+]?\d*\.?\d+)"
                    r"(?:\s*:\s*(\d*\.?\d+))?\s*$")
_REPEAT = re.compile(r"\s*[x×]\s*(\d+)\s*$", re.I)


def spread_values(spec: str, n: int | None = None) -> list[str]:
    """Values written compactly, for a series or a column.

    ``'2,3,4'``; a range ``'2-6:1'`` (step 1 if left out); ``' x2'`` at the
    end repeats each value (``'2,3 x2'`` -> 2,2,3,3). With ``n`` the list is
    cycled or cut to ``n`` values. Non-numbers pass through (``'ISO,Yoda1'``).
    """
    spec = str(spec).strip()
    if not spec:
        raise ValueError("no values")
    rep = 1
    m = _REPEAT.search(spec)
    if m:
        rep = int(m.group(1))
        spec = spec[:m.start()]
        if rep < 1:
            raise ValueError("repeat count must be at least 1")
    values: list[str] = []
    for tok in (t.strip() for t in re.split(r"[,;]+", spec)):
        if not tok:
            continue
        r = _RANGE.match(tok)
        if r:
            a, b = float(r.group(1)), float(r.group(2))
            step = float(r.group(3) or 1)
            if step <= 0:
                raise ValueError(f"step must be positive in {tok!r}")
            k, sign = 0, (1 if b >= a else -1)
            while k <= 10000:
                x = a + sign * k * step
                if (x - b) * sign > 1e-9:
                    break
                values.append(f"{round(x, 9):g}")
                k += 1
        else:
            values.append(tok)
    values = [v for v in values for _ in range(rep)]
    if not values:
        raise ValueError("no values")
    if n is not None:
        values = [values[i % len(values)] for i in range(n)]
    return values


def series(start, on_s, every, n, labels) -> list[Block]:
    """``n`` blocks: the first at ``start`` (mm.ss), each ``on_s`` seconds
    long, one every ``every`` (mm.ss). ``labels``: one label or one per
    block (cycled)."""
    t0 = time_value(start)
    step = time_value(every)
    if t0 is None:
        raise ValueError(f"first start {start!r} is not a mm.ss time")
    if step is None or step <= 0:
        raise ValueError(f"'every' {every!r} is not a positive mm.ss time")
    on = float(on_s) / 60.0
    if on <= 0:
        raise ValueError("the duration must be positive")
    if on > step:
        raise ValueError("each block is longer than the time between starts")
    if n < 1:
        raise ValueError("count must be at least 1")
    if isinstance(labels, str):
        labels = [labels]
    return [Block(fmt_minutes(t0 + i * step), fmt_minutes(t0 + i * step + on),
                  labels[i % len(labels)]) for i in range(n)]


def next_block(blocks) -> Block:
    """A block after the last one: same parameters and duration, same gap
    as between the last two (1 min by default)."""
    if not blocks:
        return Block("1", "2", "")
    last = blocks[-1]
    s, e = time_value(last.start), time_value(last.stop)
    dur = (e - s) if s is not None and e is not None and e > s else 1.0
    gap = 1.0
    if len(blocks) > 1:
        ps = time_value(blocks[-2].stop) or time_value(blocks[-2].start)
        if ps is not None and s is not None and s >= ps:
            gap = s - ps
    base = e if e is not None else (s + dur if s is not None else 0.0)
    start = base + gap
    return Block(fmt_minutes(start), fmt_minutes(start + dur), last.label)
