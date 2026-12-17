"""Intensity curves: the four panels A-D against the LIFUS amplitude (V).

Every duty cycle x PRF combination has its own colour
(:func:`figstyle.combo_colors`), the same colour its bars have in the duty
cycle x PRF figures (``dcprf.py``). Two kinds of figure:

* per combination: bars against the voltage, all in that combination's
  colour (means, SEM error bars, single responding cells as white dots);
* all combinations: one line per combination (marker / line style = duty
  cycle), to compare them.

Labels that state no PRF (e.g. ``"4V"``) form one combination per duty cycle.

Like ``dcprf.py`` the statistics come straight from ``cell_records`` (the
per-cell rows of ``metrics.epoch_metrics``), pooled across files; epochs whose
label states no voltage are left out.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe

from .figstyle import (DIST_COLUMNS, PANELS, STYLE, SUMMARY_COLUMNS,
                       combo_colors, combo_label, combo_order,
                       distribution_rows, draw_bar, mean_sem, panel_grid,
                       panel_letter, set_panel_ylim, summarize_cells,
                       summary_values)
from .levels import combo_of

CSV_COLUMNS = ["dc", "prf", "volt"] + SUMMARY_COLUMNS
MARKERS = ["o", "s", "^", "D", "v", "P"]
LINESTYLES = ["-", "--", ":", "-."]
X_LABEL = "LIFUS amplitude (V)"


# ----------------------------------------------------------------- statistics
def intensity_stats(cell_records):
    """``{(dc, prf): {volt: cell}}``; ``prf`` is None when labels state none.

    ``cell`` is :func:`figstyle.summarize_cells` of the cells at that duty
    cycle, PRF and voltage. Records without a voltage are skipped.
    """
    recs = [r for r in cell_records
            if r.get("volt") is not None and np.isfinite(r["volt"])]
    groups: dict = {}
    for r in recs:
        groups.setdefault(combo_of(r), {}).setdefault(
            float(r["volt"]), []).append(r)
    return {key: {v: summarize_cells(cells)
                  for v, cells in sorted(by_v.items())}
            for key, by_v in sorted(groups.items(),
                                    key=lambda kv: combo_order(kv[0]))}


def intensity_rows(stats):
    """Flat rows (one per duty cycle x PRF x voltage) for the CSV."""
    return [dict(dc=dc, prf="" if prf is None else prf, volt=v,
                 **summary_values(c))
            for (dc, prf), by_v in stats.items() for v, c in by_v.items()]


DIST_CSV_COLUMNS = ["dc", "prf", "volt"] + DIST_COLUMNS


def intensity_dist_rows(stats):
    """Long-format rows for the distribution CSV: one per duty cycle x PRF
    x voltage x metric (see :func:`figstyle.distribution_values`)."""
    return distribution_rows(
        [(dict(dc=dc, prf="" if prf is None else prf, volt=v), c)
         for (dc, prf), by_v in stats.items() for v, c in by_v.items()])


# ------------------------------------------------------------------- drawing
def _combos(stats, combos):
    """The colour of every series: the session's mapping if given."""
    return combos if combos else combo_colors(stats)


def _series_styles(stats, combos=None, dc_order=None):
    """Colour (by duty cycle x PRF combination, as in the DC x PRF bars),
    marker and line style (by duty cycle) per series."""
    colors = _combos(stats, combos)
    dcs = list(dc_order) if dc_order is not None else sorted({d for d, _ in stats})
    styles = {}
    for dc, prf in stats:
        i = dcs.index(dc) if dc in dcs else len(dcs)
        styles[(dc, prf)] = dict(
            color=colors[(dc, prf)],
            marker=MARKERS[i % len(MARKERS)],
            linestyle=LINESTYLES[i % len(LINESTYLES)])
    return styles


def _dodge(stats):
    """Small x offset per series so overlapping points stay readable, and the
    voltage step it is scaled to."""
    volts = sorted({v for by_v in stats.values() for v in by_v})
    step = float(min(np.diff(volts))) if len(volts) > 1 else 1.0
    n = len(stats)
    return {key: (i - (n - 1) / 2) * step * 0.06
            for i, key in enumerate(stats)}, step


def _draw_panel(ax, stats, kind, ylabel, key, letter, styles, rng):
    """All combinations: one line + markers per combination."""
    dodge, step = _dodge(stats)
    outline = [pe.Stroke(linewidth=3.6, foreground="black"), pe.Normal()]
    top = 0.0
    for skey, by_v in stats.items():
        st, dx = styles[skey], dodge[skey]
        xs, ms, ss = [], [], []
        for v, c in by_v.items():
            if kind == "recruitment":
                m, s = c["recruitment_pct"], 0.0
            else:
                vals = c[key]
                if len(vals) == 0:
                    continue                    # no responders: no point
                m, s = mean_sem(vals)
                jitter = (rng.random(len(vals)) - 0.5) * step * 0.05
                ax.scatter(v + dx + jitter, vals, s=14, facecolor="white",
                           edgecolor="0.35", linewidth=0.6, alpha=0.8,
                           zorder=2)
                top = max(top, float(vals.max()))
            xs.append(v + dx)
            ms.append(m)
            ss.append(s)
            top = max(top, m + s)
        if not xs:
            continue
        ax.errorbar(xs, ms, yerr=ss, fmt="none", ecolor="black",
                    elinewidth=1.4, capsize=4, capthick=1.4, zorder=3)
        ax.plot(xs, ms, color=st["color"], linestyle=st["linestyle"],
                linewidth=2.4, path_effects=outline, zorder=4)
        ax.plot(xs, ms, linestyle="none", marker=st["marker"], markersize=9,
                markerfacecolor=st["color"], markeredgecolor="black",
                markeredgewidth=1.2, zorder=5)

    volts = sorted({v for by_v in stats.values() for v in by_v})
    ax.set_xticks(volts)
    ax.set_xticklabels([f"{v:g}" for v in volts])
    if volts:
        pad = (volts[-1] - volts[0]) * 0.08 or 0.5
        ax.set_xlim(volts[0] - pad, volts[-1] + pad)
    ax.set_xlabel(X_LABEL)
    ax.set_ylabel(ylabel)
    if kind == "recruitment":
        ax.set_ylim(0, 105)
        ax.set_yticks(range(0, 101, 20))
    else:
        ax.set_ylim(0, (top if top > 0 else 1.0) * 1.08)
    panel_letter(ax, letter)


def _handles(styles):
    return [plt.Line2D(
        [0], [0], color=st["color"], linestyle=st["linestyle"],
        linewidth=2.4, marker=st["marker"], markersize=9,
        markerfacecolor=st["color"], markeredgecolor="black",
        path_effects=[pe.Stroke(linewidth=3.6, foreground="black"),
                      pe.Normal()],
        label=combo_label(dc, prf)) for (dc, prf), st in styles.items()]


def plot_intensity(path, stats, combos=None, dc_order=None, panels=PANELS):
    """All combinations: the four panels A-D in one figure, one line per
    duty cycle x PRF and one shared legend on top.

    ``combos`` (:func:`figstyle.combo_colors` of the session) and
    ``dc_order`` fix each combination's colour and each duty cycle's marker,
    as in the other figures of the session.
    """
    styles = _series_styles(stats, combos, dc_order)
    rng = np.random.default_rng(0)              # same jitter on every run
    with plt.rc_context(STYLE):
        rows, cols, size = panel_grid(panels)
        if rows > 1:
            size = (16, 11)
        fig, axes = plt.subplots(rows, cols, figsize=size, squeeze=False)
        fig.subplots_adjust(left=0.08, right=0.98,
                            top=0.86 if rows > 1 else 0.82,
                            bottom=0.07 if rows > 1 else 0.13,
                            hspace=0.42, wspace=0.24 if rows > 1 else 0.3)
        for ax, (kind, letter, ylabel, key) in zip(axes.ravel(), panels):
            _draw_panel(ax, stats, kind, ylabel, key, letter, styles, rng)
        fig.legend(handles=_handles(styles), loc="upper center",
                   ncol=min(len(styles), 4), frameon=False,
                   bbox_to_anchor=(0.5, 0.99), handlelength=3.2)
        fig.savefig(path)
        plt.close(fig)


def plot_intensity_separate(folder, stats, suffix="", combos=None,
                            dc_order=None, panels=PANELS):
    """All combinations, each panel as its own file:
    intensity_<kind><suffix>.png. Returns the paths."""
    styles = _series_styles(stats, combos, dc_order)
    folder = Path(folder)
    paths = []
    with plt.rc_context(STYLE):
        for kind, _letter, ylabel, key in panels:
            rng = np.random.default_rng(0)
            fig, ax = plt.subplots(figsize=(8.5, 5.5))
            _draw_panel(ax, stats, kind, ylabel, key, None, styles, rng)
            ax.legend(handles=_handles(styles), loc="upper left",
                      bbox_to_anchor=(1.02, 1.0), frameon=False,
                      handlelength=3.2)
            path = folder / f"intensity_{kind}{suffix}.png"
            fig.savefig(path)
            plt.close(fig)
            paths.append(path)
    return paths


# ------------------------------------------- one duty cycle x PRF: bar plots
def combo_suffix(dc, prf) -> str:
    """File name part of one combination: ``_20DC_100Hz`` (``_40DC``)."""
    return f"_{dc:g}DC" + ("" if prf is None else f"_{prf:g}Hz")


def _draw_combo_panel(ax, by_v, kind, ylabel, key, letter, color, rng,
                      draw=draw_bar):
    """One combination: one bar (or violin, ``draw``) per voltage, all in
    the combination's colour."""
    volts = list(by_v)
    top = 0.0
    for x, v in enumerate(volts):
        top = max(top, draw(ax, x, by_v[v], kind, key, color, rng))
    ax.set_xticks(range(len(volts)))
    ax.set_xticklabels([f"{v:g}" for v in volts])
    ax.set_xlim(-0.7, len(volts) - 0.3)
    ax.set_xlabel(X_LABEL)
    ax.set_ylabel(ylabel)
    set_panel_ylim(ax, kind, top)
    panel_letter(ax, letter)


def plot_combo(path, by_v, color, title, panels=PANELS, draw=draw_bar):
    """One combination's four panels A-D (or ``panels``) as bars against
    the voltage."""
    rng = np.random.default_rng(0)
    with plt.rc_context(STYLE):
        rows, cols, size = panel_grid(panels)
        fig, axes = plt.subplots(rows, cols, figsize=size, squeeze=False)
        fig.subplots_adjust(left=0.08, right=0.98,
                            top=0.88 if rows > 1 else 0.8,
                            bottom=0.08 if rows > 1 else 0.14,
                            hspace=0.42, wspace=0.22 if rows > 1 else 0.3)
        for ax, (kind, letter, ylabel, key) in zip(axes.ravel(), panels):
            _draw_combo_panel(ax, by_v, kind, ylabel, key, letter, color, rng,
                              draw)
        fig.suptitle(title, y=0.985, fontsize=20)
        fig.savefig(path)
        plt.close(fig)


def plot_combo_separate(folder, by_v, color, title, suffix, panels=PANELS,
                        draw=draw_bar, prefix="intensity"):
    """One combination, each panel as its own file:
    intensity_<kind><suffix>.png. Returns the paths."""
    folder = Path(folder)
    paths = []
    with plt.rc_context(STYLE):
        for kind, _letter, ylabel, key in panels:
            rng = np.random.default_rng(0)
            fig, ax = plt.subplots(figsize=(8, 5.5))
            _draw_combo_panel(ax, by_v, kind, ylabel, key, None, color, rng,
                              draw)
            ax.set_title(title, pad=14)
            path = folder / f"{prefix}_{kind}{suffix}.png"
            fig.savefig(path)
            plt.close(fig)
            paths.append(path)
    return paths


def plot_intensity_per_combo(folder, stats, suffix="", combos=None,
                             panels=True, single=True, which=PANELS,
                             name="panels", draw=draw_bar,
                             prefix="intensity"):
    """One set of bar figures per duty cycle x PRF combination.

    For each combination: the four-panel figure
    ``intensity_panels_<DC>DC_<PRF>Hz<suffix>.png`` (``panels``) and/or the
    four panels as ``intensity_<kind>_<DC>DC_<PRF>Hz<suffix>.png``
    (``single``). All bars of a combination have its colour from ``combos``
    (the session's :func:`figstyle.combo_colors`, also used by the DC x PRF
    bars). ``which`` / ``name``: another panel set and the name of its
    figure (e.g. :data:`figstyle.ACT_PANELS`, ``"activations"``); ``draw``
    / ``prefix``: how each group is drawn (:func:`figstyle.draw_violin` for
    the distribution figures) and the start of the single panels' names.
    Returns the paths written.
    """
    folder = Path(folder)
    colors = _combos(stats, combos)
    paths = []
    for (dc, prf), by_v in stats.items():
        tag = combo_suffix(dc, prf) + suffix
        color = colors[(dc, prf)]
        title = combo_label(dc, prf)
        if panels:
            path = folder / f"intensity_{name}{tag}.png"
            plot_combo(path, by_v, color, title, which, draw)
            paths.append(path)
        if single:
            paths += plot_combo_separate(folder, by_v, color, title, tag,
                                         which, draw, prefix)
    return paths
