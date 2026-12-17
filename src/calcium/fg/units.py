"""Human-readable formatting of times and frequencies."""
from __future__ import annotations


def fmt_time(s: float) -> str:
    a = abs(s)
    if a >= 1:
        return f"{s:.4g} s"
    if a >= 1e-3:
        return f"{s * 1e3:.4g} ms"
    return f"{s * 1e6:.4g} µs"


def fmt_freq(hz: float) -> str:
    a = abs(hz)
    if a >= 1e6:
        return f"{hz / 1e6:.4g} MHz"
    if a >= 1e3:
        return f"{hz / 1e3:.4g} kHz"
    return f"{hz:.4g} Hz"


def fmt_clock(s: float) -> str:
    """Seconds as mm:ss.s (minutes keep counting past 59)."""
    t = round(max(0.0, s), 1)
    m = int(t // 60)
    return f"{m:02d}:{t - 60 * m:04.1f}"
