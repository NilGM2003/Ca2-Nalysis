"""Four-panel figure: bars grouped by duty cycle, one per PRF.

Panels (as in the thesis figure):

  A  recruitment: % of cells responding, with the responders/cells count
  B  peak ΔF/F₀ of the responding cells
  C  AUC of the responding cells
  D  time to peak of the responding cells, in minutes from stimulation onset

Bars are means, error bars SEM, and the white dots are single cells. The
x-axis groups are duty cycles (dashed lines between them) and each bar has the
colour of its duty cycle x PRF combination (:func:`figstyle.combo_colors`). A
group that has no responders at some PRF simply has no bar there (panel A
still shows its 0/n).

The statistics come straight from ``cell_records`` (the per-cell rows made by
``metrics.epoch_metrics``): cells are pooled across files, nothing else is
recomputed.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt

from .figstyle import (DIST_COLUMNS, PANELS, STYLE, SUMMARY_COLUMNS,
                       combo_label, distribution_rows, draw_bar, family_color,
                       panel_grid, panel_letter, set_panel_ylim,
                       summarize_cells, summary_values)

CSV_COLUMNS = ["dc", "dose"] + SUMMARY_COLUMNS


# ----------------------------------------------------------------- statistics
def dc_prf_stats(recs):
    """Group the per-cell rows by duty cycle and dose.

    Returns ``{dc: {dose: cell}}`` where ``cell`` has ``n_files``, ``n_cells``,
    ``n_responders``, ``recruitment_pct`` and, for the responding cells only,
    the arrays ``peak`` (ΔF/F₀), ``auc`` (ΔF/F₀·s) and ``ttp_min`` (minutes).
    """
    out: dict = {}
    for dc in sorted({r["dc"] for r in recs}):
        out[dc] = {}
        for dose in sorted({r["dose"] for r in recs if r["dc"] == dc}):
            out[dc][dose] = summarize_cells(
                [r for r in recs if r["dc"] == dc and r["dose"] == dose])
    return out


def dc_prf_rows(stats):
    """Flat rows (one per duty cycle x dose) for the CSV."""
    return [dict(dc=dc, dose=dose, **summary_values(stats[dc][dose]))
            for dc in sorted(stats) for dose in sorted(stats[dc])]


def dc_prf_dist_rows(stats):
    """Long-format rows for the distribution CSV: one per duty cycle x dose
    x metric (see :func:`figstyle.distribution_values`)."""
    return distribution_rows(
        [(dict(dc=dc, dose=dose), stats[dc][dose])
         for dc in sorted(stats) for dose in sorted(stats[dc])])


DIST_CSV_COLUMNS = ["dc", "dose"] + DIST_COLUMNS


# ------------------------------------------------------------------- drawing
GROUP_GAP = 1.3     # between duty cycles, in bar widths


def _layout(dc_order, levels):
    """x position of every (dc, level) slot, group centres, separator x's."""
    xpos, centers, seps = {}, {}, []
    cursor = 0.0
    for gi, dc in enumerate(dc_order):
        start = cursor
        for lv in levels:
            xpos[(dc, lv)] = cursor
            cursor += 1.0
        centers[dc] = (start + cursor - 1.0) / 2
        cursor += GROUP_GAP
        if gi < len(dc_order) - 1:
            seps.append(cursor - GROUP_GAP / 2 - 0.5)
    return xpos, centers, seps


class _Look:
    """Bar positions, colours and legend shared by the panels of a figure.

    Each bar is coloured by its (duty cycle, PRF) combination via ``combos``
    (from :func:`figstyle.combo_colors`, the same mapping as the intensity
    figures). Bars keyed by a dose instead (labels that state no PRF) get a
    shade of their duty cycle's colour family, light to dark with the dose.
    The legend lists the combinations the session has, or the bars drawn.
    """

    def __init__(self, stats, dose_unit, dc_order=None, levels=None,
                 combos=None, legend_title="PRF"):
        self.dc_order = sorted(stats) if dc_order is None else list(dc_order)
        self.levels = (sorted({lv for dc in stats.values() for lv in dc})
                       if levels is None else list(levels))
        self.combos = combos or {}
        slots = [(dc, lv) for dc in self.dc_order for lv in self.levels]
        self.legend_keys = ([k for k in slots if k in self.combos]
                            or [(dc, lv) for dc, lv in slots
                                if lv in stats.get(dc, {})])
        self.legend_labels = [combo_label(dc, lv, dose_unit or "")
                              for dc, lv in self.legend_keys]
        self.legend_title = "Duty cycle, " + legend_title

    def color(self, dc, lv):
        if (dc, lv) in self.combos:
            return self.combos[(dc, lv)]
        n = len(self.levels)
        shade = self.levels.index(lv) / (n - 1) if n > 1 else 0.75
        return family_color(dc, shade, self.dc_order)

    def legend(self, target, **kw):
        handles = [plt.Rectangle((0, 0), 1, 1, facecolor=self.color(dc, lv),
                                 edgecolor="black", linewidth=1.3)
                   for dc, lv in self.legend_keys]
        target.legend(handles, self.legend_labels, title=self.legend_title,
                      ncol=min(len(handles), 4), frameon=False,
                      handlelength=2.0, handleheight=0.9, columnspacing=1.6,
                      handletextpad=0.6, **kw)


def _draw_panel(ax, stats, kind, ylabel, key, letter, look, rng, legend=True,
                draw=draw_bar):
    xpos, centers, seps = _layout(look.dc_order, look.levels)
    top = 0.0
    for dc in look.dc_order:
        for lv in look.levels:
            c = stats.get(dc, {}).get(lv)
            if c is not None:
                top = max(top, draw(ax, xpos[(dc, lv)], c, kind, key,
                                    look.color(dc, lv), rng))
    for s in seps:
        ax.axvline(s, color="0.82", linestyle="--", linewidth=1.2, zorder=0)

    ax.set_xticks([centers[dc] for dc in look.dc_order])
    ax.set_xticklabels([f"{dc:g}% DC" for dc in look.dc_order])
    ax.set_xlabel("Duty Cycle")
    ax.set_ylabel(ylabel)
    ax.set_xlim(-0.8, max(xpos.values()) + 0.8)
    set_panel_ylim(ax, kind, top)
    if legend:                                      # above the plot area
        look.legend(ax, loc="lower center", bbox_to_anchor=(0.5, 1.02),
                    borderaxespad=0.0)
    panel_letter(ax, letter)


def plot_dc_prf(path, stats, dose_unit="Hz", legend_title="PRF",
                dc_order=None, levels=None, combos=None, panels=PANELS,
                draw=draw_bar):
    """The four panels A-D in one figure (or ``panels``, e.g.
    :data:`figstyle.ACT_PANELS`, in one row).

    ``dc_order`` / ``levels`` default to what ``stats`` contains; pass the
    session-wide lists (and ``combos`` colours) so that several figures (one
    per voltage) share bar positions and colours.
    """
    look = _Look(stats, dose_unit, dc_order, levels, combos, legend_title)
    rng = np.random.default_rng(0)              # same jitter on every run
    with plt.rc_context(STYLE):
        rows, cols, size = panel_grid(panels)
        fig, axes = plt.subplots(rows, cols, figsize=size, squeeze=False)
        fig.subplots_adjust(left=0.08, right=0.98,
                            top=0.85 if rows > 1 else 0.8,
                            bottom=0.08 if rows > 1 else 0.14,
                            hspace=0.42, wspace=0.22 if rows > 1 else 0.3)
        for ax, (kind, letter, ylabel, key) in zip(axes.ravel(), panels):
            _draw_panel(ax, stats, kind, ylabel, key, letter, look, rng,
                        legend=False, draw=draw)
        look.legend(fig, loc="upper center", bbox_to_anchor=(0.5, 0.995))
        fig.savefig(path)
        plt.close(fig)


def plot_dc_prf_separate(folder, stats, suffix="", dose_unit="Hz",
                         legend_title="PRF", dc_order=None, levels=None,
                         combos=None, panels=PANELS, draw=draw_bar,
                         prefix="dc_prf"):
    """Each panel as its own file: dc_prf_<kind><suffix>.png. Returns paths."""
    look = _Look(stats, dose_unit, dc_order, levels, combos, legend_title)
    folder = Path(folder)
    paths = []
    with plt.rc_context(STYLE):
        for kind, _letter, ylabel, key in panels:
            rng = np.random.default_rng(0)
            fig, ax = plt.subplots(figsize=(8, 5.5))
            _draw_panel(ax, stats, kind, ylabel, key, None, look, rng,
                        draw=draw)
            path = folder / f"{prefix}_{kind}{suffix}.png"
            fig.savefig(path)
            plt.close(fig)
            paths.append(path)
    return paths
