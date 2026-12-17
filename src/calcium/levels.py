"""Which duty cycles, PRFs and voltages a session's cell records contain.

The cell records are the per-cell, per-epoch rows of ``metrics.epoch_metrics``
(``file``, ``dose``, ``dc``, ``volt``, ``prf``, ...), after the session's
exclusions. The summary figures use these lists so that every figure of a
session shares bar positions and colours.
"""
from __future__ import annotations

import numpy as np


def combo_of(r):
    """The record's ``(duty cycle, PRF)``; PRF None if its label states none."""
    prf = r.get("prf", np.nan)
    return r["dc"], (float(prf) if prf is not None and np.isfinite(prf)
                     else None)


def prf_of(r):
    """The cell's PRF (Hz) if its label states one, else its dose."""
    prf = combo_of(r)[1]
    return r["dose"] if prf is None else prf


def volt_levels(recs):
    """Sorted distinct voltages stated in the labels (empty if none)."""
    return sorted({r["volt"] for r in recs
                   if np.isfinite(r.get("volt", np.nan))})


def dc_prf_levels(recs):
    """All duty cycles and PRFs in the data, so every figure of a session
    (e.g. one per voltage) uses the same colors and bar positions."""
    return sorted({r["dc"] for r in recs}), sorted({prf_of(r) for r in recs})
