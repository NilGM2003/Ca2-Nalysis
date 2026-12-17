"""Look and shared pieces of the session summary figures.

Both summary families (duty cycle x PRF bars in ``dcprf.py``, intensity
curves in ``intensity.py``) draw the same four panels from the same per-cell
numbers, in the same style and colours:

  A  recruitment: % of cells responding
  B  peak ΔF/F₀ of the responding cells
  C  AUC of the responding cells
  D  time to peak of the responding cells, in minutes from stimulation onset

and the activations figures (:data:`ACT_PANELS`) three more:

  A  AUC of every single activation (a cell that fires twice gives two)
  B  global AUC: the whole window, all activations, per responding cell
  C  number of activations per responding cell

The distribution figures (:data:`DIST_PANELS`, :func:`draw_violin`) show
every per-cell number as a violin + box + single cells instead of mean ±
SEM, so the spread between cells is visible.
"""
from __future__ import annotations

import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from .protocol import parse_params

# Computer Modern look without needing a LaTeX installation
STYLE = {
    "font.family": "serif",
    "font.serif": ["cmr10", "DejaVu Serif"],
    "mathtext.fontset": "cm",
    "axes.formatter.use_mathtext": True,
    "axes.unicode_minus": False,
    "font.size": 15,
    "axes.labelsize": 17,
    "xtick.labelsize": 15,
    "ytick.labelsize": 15,
    "legend.fontsize": 14,
    "legend.title_fontsize": 15,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 1.2,
    "xtick.major.width": 1.2,
    "ytick.major.width": 1.2,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
}

# kind, panel letter, y label, key of the per-cell values (None: recruitment)
PANELS = [
    ("recruitment", "A", "Recruitment (%)", None),
    ("peak", "B", r"Peak $\Delta F/F_0$", "peak"),
    ("auc", "C", r"AUC ($\Delta F/F_0 \cdot \mathrm{s}$)", "auc"),
    ("latency", "D", "Time to peak (min)", "ttp_min"),
]

# the activations figures: same layout, other numbers
_AUC_UNIT = r"($\Delta F/F_0 \cdot \mathrm{s}$)"
ACT_PANELS = [
    ("auc_single", "A", "AUC per activation\n" + _AUC_UNIT, "auc_single"),
    ("auc_global", "B", "Global AUC\n" + _AUC_UNIT, "auc_global"),
    ("n_activations", "C", "Activations per cell", "n_act"),
]

# the distribution figures: every per-cell metric (recruitment is one number
# per group, so it has no distribution)
DIST_PANELS = [
    ("peak", "A", r"Peak $\Delta F/F_0$", "peak"),
    ("auc", "B", "AUC\n" + _AUC_UNIT, "auc"),
    ("latency", "C", "Time to peak (min)", "ttp_min"),
    ("auc_single", "D", "AUC per activation\n" + _AUC_UNIT, "auc_single"),
    ("auc_global", "E", "Global AUC\n" + _AUC_UNIT, "auc_global"),
    ("n_activations", "F", "Activations per cell", "n_act"),
]
DIST_COLUMNS = ["metric", "n", "mean", "sd", "sem", "median", "q1", "q3",
                "min", "max"]

# CSV columns of the per-group numbers (after the grouping columns)
SUMMARY_COLUMNS = ["n_files", "n_cells", "n_responders", "recruitment_pct",
                   "mean_peak_dff", "sem_peak_dff", "mean_auc", "sem_auc",
                   "mean_time_to_peak_min", "sem_time_to_peak_min",
                   "mean_n_activations", "sem_n_activations",
                   "n_activations_total", "mean_auc_single", "sem_auc_single",
                   "mean_auc_global", "sem_auc_global"]


def summarize_cells(cells):
    """Counts and responder values of one group of per-cell rows.

    Recruitment uses all cells; ``peak`` (ΔF/F₀), ``auc`` (ΔF/F₀·s) and
    ``ttp_min`` (minutes), ``n_act`` (separate activations in the window)
    ``auc_global`` (whole window) are arrays over the responding cells
    only; ``auc_single`` has one value per activation of those cells.
    """
    resp = [c for c in cells if c["responder"] and np.isfinite(c["t_to_peak_s"])]
    return dict(
        n_files=len({c["file"] for c in cells}),
        n_cells=len(cells),
        n_responders=len(resp),
        recruitment_pct=100.0 * len(resp) / len(cells) if cells else 0.0,
        peak=np.array([c["peak_dff"] for c in resp], float),
        auc=np.array([c["auc"] for c in resp], float),
        ttp_min=np.array([c["t_to_peak_s"] / 60.0 for c in resp], float),
        n_act=np.array([c.get("n_activations", np.nan) for c in resp], float),
        auc_global=np.array([c.get("auc_global", np.nan) for c in resp],
                            float),
        auc_single=np.array([a for c in resp
                             for a in c.get("auc_activations", [])], float))


def mean_sem(a):
    """``(mean, sem)`` of an array; SEM 0 for one value, NaNs for none."""
    a = np.asarray(a, float)
    if len(a) == 0:
        return np.nan, np.nan
    sem = float(a.std(ddof=1) / np.sqrt(len(a))) if len(a) > 1 else 0.0
    return float(a.mean()), sem


def summary_values(c):
    """The :data:`SUMMARY_COLUMNS` of one group (blank where undefined)."""
    def r(x):
        return "" if not np.isfinite(x) else round(x, 4)
    out = dict(n_files=c["n_files"], n_cells=c["n_cells"],
               n_responders=c["n_responders"],
               recruitment_pct=round(c["recruitment_pct"], 2))
    for key, name in (("peak", "peak_dff"), ("auc", "auc"),
                      ("ttp_min", "time_to_peak_min"),
                      ("n_act", "n_activations"),
                      ("auc_single", "auc_single"),
                      ("auc_global", "auc_global")):
        m, s = mean_sem(c[key])
        out[f"mean_{name}"], out[f"sem_{name}"] = r(m), r(s)
    out["n_activations_total"] = len(c["auc_single"])
    return out


def panel_grid(panels):
    """``(rows, cols, figsize)`` of a figure with all ``panels``: 2 x 2 for
    four, 2 x 3 for six, one row otherwise."""
    if len(panels) == 4:
        return 2, 2, (16, 10.5)
    if len(panels) == 6:
        return 2, 3, (24, 10.5)
    return 1, len(panels), (8 * len(panels), 6.2)


def distribution_values(vals):
    """n, mean, SD, SEM, median, quartiles, min and max of one group's
    values (blank where undefined), for the distribution CSVs."""
    a = np.asarray(vals, float)
    a = a[np.isfinite(a)]

    def r(x):
        return "" if x is None or not np.isfinite(x) else round(float(x), 4)
    if len(a) == 0:
        return dict(n=0, **{k: "" for k in DIST_COLUMNS[2:]})
    m, sem = mean_sem(a)
    q1, med, q3 = np.percentile(a, [25, 50, 75])
    return dict(n=len(a), mean=r(m),
                sd=r(a.std(ddof=1)) if len(a) > 1 else 0.0, sem=r(sem),
                median=r(med), q1=r(q1), q3=r(q3), min=r(a.min()),
                max=r(a.max()))


def distribution_rows(groups):
    """Long-format rows: for every ``(group_columns, cell)`` in ``groups``,
    one row per metric of :data:`DIST_PANELS`."""
    rows = []
    for cols, c in groups:
        for kind, _l, _y, key in DIST_PANELS:
            rows.append(dict(cols, metric=kind,
                             **distribution_values(c[key])))
    return rows


def panel_letter(ax, letter):
    if letter:
        ax.text(-0.17, 1.10, letter, transform=ax.transAxes, fontsize=30,
                ha="left", va="top")


# ------------------------------------------------- DC x PRF combinations
def combo_order(combo):
    """Sort key of a ``(dc, prf)`` combination (``prf`` None: no PRF)."""
    dc, prf = combo
    return (dc, -1.0 if prf is None else prf)


# Each duty cycle has its own colour family (light -> dark); the PRF picks
# the shade inside it. Both are fixed by value, not by what a session
# contains, so a combination has the same colour in every session.
COLOR_FAMILIES = {
    "teal":   ["#D3EFEA", "#3FA99B", "#0B4D45"],
    "purple": ["#EBD9EF", "#B56AC8", "#4A1048"],
    "orange": ["#FDE3C8", "#F08C2E", "#7F3604"],
    "blue":   ["#DCE8F7", "#4C86C6", "#173D6B"],
    "green":  ["#DDF0D2", "#6AAE4A", "#1F5512"],
    "red":    ["#F9DADA", "#D8504D", "#6E1110"],
}
DC_FAMILY = {5: "teal", 20: "purple", 40: "orange"}   # other DCs: next free
PRF_RANGE_HZ = (1.0, 1000.0)     # lightest .. darkest shade (log scale)
SHADE_RANGE = (0.3, 1.0)         # part of each family used (0 = near white)


def dc_family(dc, all_dcs=()):
    """Name of the colour family of a duty cycle.

    Known duty cycles use :data:`DC_FAMILY`; others take the free families
    in order of their value among ``all_dcs``.
    """
    if dc in DC_FAMILY:
        return DC_FAMILY[dc]
    free = [f for f in COLOR_FAMILIES if f not in DC_FAMILY.values()]
    others = sorted({d for d in set(all_dcs) | {dc} if d not in DC_FAMILY})
    return free[others.index(dc) % len(free)]


def prf_shade(prf):
    """0..1 position of a PRF inside its family (log scale over
    :data:`PRF_RANGE_HZ`, clipped); 0.75 when the label states no PRF."""
    if prf is None or not np.isfinite(prf) or prf <= 0:
        return 0.75
    lo, hi = np.log10(PRF_RANGE_HZ[0]), np.log10(PRF_RANGE_HZ[1])
    return float(np.clip((np.log10(prf) - lo) / (hi - lo), 0.0, 1.0))


def family_color(dc, shade, all_dcs=()):
    """RGBA colour at ``shade`` (0 light .. 1 dark) of a duty cycle's
    family."""
    cmap = LinearSegmentedColormap.from_list(
        "family", COLOR_FAMILIES[dc_family(dc, all_dcs)])
    lo, hi = SHADE_RANGE
    return cmap(lo + (hi - lo) * shade)


def combo_color(dc, prf, all_dcs=()):
    """RGBA colour of one duty cycle x PRF combination."""
    return family_color(dc, prf_shade(prf), all_dcs)


def combo_colors(combos):
    """``{(dc, prf): colour}`` for the given combinations (see
    :func:`combo_color`): a family per duty cycle, a shade per PRF."""
    combos = set(combos)
    dcs = {dc for dc, _ in combos}
    return {c: combo_color(c[0], c[1], dcs) for c in combos}


def label_colors(labels, default_dc):
    """``{label: colour}`` of stimulation labels (``"4V 10Hz@DC20"``): the
    colour of each one's duty cycle x PRF combination. Used for the per-file
    stimulation bars and the app's timeline."""
    combos = {}
    for lab in labels:
        _v, prf, dc = parse_params(lab, default_dc)
        combos[lab] = (dc, prf if np.isfinite(prf) else None)
    colors = combo_colors(combos.values())
    return {lab: colors[c] for lab, c in combos.items()}


def combo_label(dc, prf, unit="Hz"):
    return f"{dc:g}% DC" if prf is None else f"{dc:g}% DC, {prf:g} {unit}"


BAR_W = 0.86


def draw_bar(ax, x, c, kind, key, color, rng, width=BAR_W):
    """One bar of a panel: recruitment % with its n/N label, or the mean of
    the responders' ``c[key]`` with SEM and the single cells as white dots
    (no bar when nobody responded). Returns the highest y drawn."""
    if kind == "recruitment":
        h = c["recruitment_pct"]
        ax.bar(x, h, width=width, color=color, edgecolor="black",
               linewidth=1.3, zorder=2)
        ax.text(x, h + 1.5, f"{c['n_responders']}/{c['n_cells']}",
                ha="center", va="bottom", fontsize=11)
        return h
    vals = c[key]
    if len(vals) == 0:
        return 0.0
    m, sem = mean_sem(vals)
    ax.bar(x, m, width=width, color=color, edgecolor="black", linewidth=1.3,
           zorder=2)
    if sem > 0:
        ax.errorbar(x, m, yerr=sem, fmt="none", ecolor="black", elinewidth=2,
                    capsize=7, capthick=2, zorder=3)
    jitter = (rng.random(len(vals)) - 0.5) * 0.45 * width
    ax.scatter(x + jitter, vals, s=38, facecolor="white", edgecolor="black",
               linewidth=0.9, zorder=4)
    return max(float(vals.max()), m + sem)


MIN_VIOLIN = 5     # fewer values than this: no violin (box + dots only)


def draw_violin(ax, x, c, kind, key, color, rng, width=BAR_W):
    """One group of a distribution panel: a violin (the shape of the
    distribution, cut at the data range) in ``color``, a narrow box inside
    (25-75 %, median, whiskers to 1.5 x IQR) and the single cells as white
    dots. No violin for fewer than :data:`MIN_VIOLIN` values or no spread:
    then the (wider) box takes the colour.
    Same arguments and return value as :func:`draw_bar` (``kind`` unused)."""
    vals = np.asarray(c[key], float)
    vals = vals[np.isfinite(vals)]
    if len(vals) == 0:
        return 0.0
    violin = len(vals) >= MIN_VIOLIN and np.ptp(vals) > 0
    if violin:
        parts = ax.violinplot([vals], positions=[x], widths=width * 0.9,
                              showextrema=False)
        for body in parts["bodies"]:
            body.set_facecolor(color)
            body.set_edgecolor("black")
            body.set_linewidth(1.2)
            body.set_alpha(0.75)
            body.set_zorder(2)
    # inside a violin the box is white; alone it carries the group colour
    box = ax.boxplot([vals], positions=[x],
                     widths=width * (0.22 if violin else 0.45),
                     patch_artist=True, showfliers=False, manage_ticks=False,
                     zorder=3,
                     boxprops=dict(facecolor="white" if violin else color,
                                   edgecolor="black",
                                   linewidth=1.3),
                     medianprops=dict(color="black", linewidth=2.6),
                     whiskerprops=dict(color="black", linewidth=1.3),
                     capprops=dict(color="black", linewidth=1.3))
    jitter = (rng.random(len(vals)) - 0.5) * 0.5 * width
    ax.scatter(x + jitter, vals, s=30, facecolor="white", edgecolor="black",
               linewidth=0.8, alpha=0.9, zorder=4)
    tops = [float(vals.max())] + [float(np.max(w.get_ydata()))
                                  for w in box["whiskers"]]
    return max(tops)


def set_panel_ylim(ax, kind, top):
    if kind == "recruitment":
        ax.set_ylim(0, 108)                         # room for the n/N labels
        ax.set_yticks(range(0, 101, 20))
    else:
        ax.set_ylim(0, (top if top > 0 else 1.0) * 1.08)
