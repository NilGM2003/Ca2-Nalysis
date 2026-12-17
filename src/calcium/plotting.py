"""Per-file figures: ROI overlay + per-cell heatmap, and all cell traces.

Each function saves a PNG and closes the figure. They use the same style as
the session summary figures (``figstyle.py``, ``dcprf.py``,
``intensity.py``), applied with ``rc_context`` so importing this module does
not change matplotlib's global settings.
"""
from __future__ import annotations

import re

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.transforms import offset_copy

from .figstyle import COLOR_FAMILIES, STYLE
from .protocol import parse_params

# Per-file figures are wider than tall and hold more text: a size down.
FILE_STYLE = {**STYLE, "font.size": 13, "axes.labelsize": 15,
              "xtick.labelsize": 13, "ytick.labelsize": 13,
              "legend.fontsize": 12}

# Traces are neutral grey: colour is reserved for the stimulation, which is
# drawn in its duty cycle x PRF colour (figstyle.combo_colors).
TRACE_COLOR = "0.72"          # single cells
BAND_COLOR = "0.45"           # SEM band
MEAN_COLOR = "0.08"           # across-cell mean
STIM_COLOR = COLOR_FAMILIES["purple"][1]   # chemical stimulation: no combination
ROI_COLOR = "#D9A9DC"         # ROI outlines on the projection
MUTED_COLOR = "0.85"          # stimulation after END (not analysed)


def stim_text(label, dc=None):
    """Two lines for a stimulation label: ``(main, detail)``.

    ``"4V 10Hz@DC20"`` -> ``("4 V", "10 Hz, 20% DC")``; a label with only a
    PRF puts it first; chemical labels split name and dose
    (``"Yoda1@10uM"`` -> ``("Yoda1", "10 µM")``). Unknown labels are kept.
    """
    volt, prf, dc_lab = parse_params(label, dc if dc is not None else 0)
    dc = dc_lab if dc_lab else dc
    if np.isfinite(volt) or np.isfinite(prf):
        parts = []
        if np.isfinite(volt):
            parts.append(f"{volt:g} V")
        if np.isfinite(prf):
            parts.append(f"{prf:g} Hz")
        if dc:
            parts.append(f"{dc:g}% DC")
        return parts[0], ", ".join(parts[1:])
    name, _, dose = label.partition("@")
    dose = re.sub(r"(?<=\d)\s*u(?=[MmgLl])", " µ", dose.strip())
    return name.strip(), dose


def _stimulation(ax, eps, colors=None, shade=True, size=11, muted=False):
    """Shade each epoch lightly and draw a labelled bar above the axes.

    ``colors`` maps an epoch label to its colour (the duty cycle x PRF
    combination colour of the summary figures); labels it lacks use the
    default purple. Each label is two lines (:func:`stim_text`): the main
    parameter larger in black, the others below it, smaller, in grey.
    ``muted`` draws the epochs in grey, unshaded (stimulations after the
    protocol's END, which are not analysed).
    """
    colors = colors or {}
    tr = ax.get_xaxis_transform()
    up = offset_copy(tr, fig=ax.figure, y=size * 1.0, units="points")
    for (s, e, _v, dc, lab) in eps:
        col = MUTED_COLOR if muted else colors.get(lab, STIM_COLOR)
        if shade and not muted:
            ax.axvspan(s, e, color=col, alpha=0.18 if lab in colors else 0.45,
                       lw=0, zorder=0)
        ax.add_patch(Rectangle((s, 1.012), e - s, 0.028, transform=tr,
                               facecolor=col,
                               edgecolor="0.55" if muted else "black", lw=0.6,
                               clip_on=False))
        main, detail = stim_text(lab, dc)
        x = (s + e) / 2
        if detail:
            ax.text(x, 1.05, detail, transform=tr, ha="center", va="bottom",
                    fontsize=size * 0.78, color="0.6" if muted else "0.35")
        ax.text(x, 1.05, main, transform=up if detail else tr, ha="center",
                va="bottom", fontsize=size * 1.1,
                color="0.55" if muted else "black")


def _not_analysed(ax, end_min, t_last, ignored_eps=(), size=11, dark=False):
    """Mark the part of the recording after the protocol's END: a light grey
    band with a dashed line at END, "not analysed" in its top corner, and the
    stimulations in it drawn greyed out (:func:`_stimulation`). ``dark``: on
    a heatmap, only a white line and the note in white."""
    if end_min is None or end_min >= t_last:
        return
    ink = "white" if dark else "0.35"
    if not dark:
        ax.axvspan(end_min, t_last, color="0.5", alpha=0.10, lw=0, zorder=0)
    ax.axvline(end_min, color=ink, lw=1.0, ls="--", zorder=0.5 if not dark else 3)
    ax.text(end_min, 0.985, "  not analysed", transform=ax.get_xaxis_transform(),
            ha="left", va="top", fontsize=size * 0.85, color=ink,
            style="italic", zorder=4)
    _stimulation(ax, ignored_eps or [], size=size, muted=True)


def plot_cells(path, fid, proj, labels, c_dff, t_min, eps, ncells,
               stim_colors=None, end_min=None, ignored_eps=None):
    """Left: projection with the ROI outlines. Right: per-cell ΔF/F₀ heatmap,
    cells sorted by their peak."""
    with plt.rc_context(FILE_STYLE):
        fig, (a0, a1) = plt.subplots(1, 2, figsize=(14, 5.5),
                                     gridspec_kw={"width_ratios": [1, 1.5]})
        a0.imshow(proj, cmap="gray",
                  vmax=np.percentile(proj, 99.5), vmin=np.percentile(proj, 1))
        a0.contour(labels > 0, colors=[ROI_COLOR], linewidths=0.7)
        a0.set_title(f"File {fid}: {ncells} ROIs")
        a0.axis("off")

        if ncells:
            order = np.argsort(c_dff.max(axis=1))[::-1]
            im = a1.imshow(c_dff[order], aspect="auto", cmap="magma",
                           vmin=-0.1, vmax=np.percentile(c_dff, 99.5),
                           extent=[t_min[0], t_min[-1], ncells, 0],
                           interpolation="nearest")
            for ep in eps:                          # epoch starts
                a1.axvline(ep[0], color="white", lw=0.8, ls="--", alpha=0.8)
            _stimulation(a1, eps, stim_colors, shade=False)
            _not_analysed(a1, end_min, t_min[-1], ignored_eps, dark=True)
            fig.colorbar(im, ax=a1, label=r"$\Delta F/F_0$", fraction=0.04,
                         pad=0.02)
        a1.set_xlabel("Time (min)")
        a1.set_ylabel("Cell (sorted by peak)")
        fig.tight_layout()
        fig.savefig(path)
        plt.close(fig)


def plot_celltraces(path, fid, t_min, c_dff, eps, ncells,
                    stim_colors=None, end_min=None, ignored_eps=None):
    """Every cell's ΔF/F₀ (thin), the across-cell mean ± SEM, and the
    stimulation epochs (coloured by ``stim_colors``, label -> colour). The
    legend sits under the plot, clear of the traces."""
    with plt.rc_context(FILE_STYLE):
        fig, ax = plt.subplots(figsize=(11, 5))
        _stimulation(ax, eps, stim_colors)
        _not_analysed(ax, end_min, t_min[-1], ignored_eps)
        if ncells:
            mean = c_dff.mean(axis=0)
            sem = (c_dff.std(axis=0, ddof=1) / np.sqrt(ncells)
                   if ncells > 1 else np.zeros_like(mean))
            for c in range(ncells):
                ax.plot(t_min, c_dff[c], color=TRACE_COLOR, linewidth=0.8,
                        alpha=0.6, zorder=1,
                        label="single cells" if c == 0 else None)
            ax.fill_between(t_min, mean - sem, mean + sem, color=BAND_COLOR,
                            alpha=0.45, linewidth=0, zorder=2)
            ax.plot(t_min, mean, color=MEAN_COLOR, linewidth=2.6, zorder=3,
                    label=rf"mean $\pm$ SEM ($n$ = {ncells} cells)")
            ax.legend(frameon=False, loc="upper center", ncol=2,
                      bbox_to_anchor=(0.5, -0.17))
        ax.axhline(0, color="0.6", linewidth=0.7, linestyle="--", zorder=0)
        ax.set_xlim(t_min[0], t_min[-1])
        ax.set_xlabel("Time (min)")
        ax.set_ylabel(r"$\Delta F/F_0$")
        ax.set_title(f"File {fid}", loc="left", pad=44)
        fig.savefig(path)
        plt.close(fig)
