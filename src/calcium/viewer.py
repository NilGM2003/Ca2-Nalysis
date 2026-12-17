"""Interactive viewer: scrub TIF frames alongside per-cell ΔF/F0 traces.

Features
--------
* Frame viewer with a slider, play/pause and ◀ / ▶ buttons (keys ←/→ step one
  frame, shift+←/→ ten). Cell numbers sit just outside their ROI, with a
  short leader line, so the cell itself stays visible.
* Click a cell in the image to plot/unplot its trace; shown cells are marked
  (number highlighted in the cell's colour) so image and plot stay linked.
* **Responders / Non-responders / Detached** show those cells only (from
  ``<fid>_responders.csv`` and ``<fid>_cell_health.csv``): responders
  responded in at least one epoch; non-responders in none and kept their
  fluorescence; detached cells lost it (they may have responded before).
  Each lost cell's legend entry says when it was lost (during which
  stimulation, after END, ...) and which stimulations the statistics left it
  out of; Detached sums that up in the status line, the log lists it when the
  viewer opens, and its number gets a ✕ from the frame it was lost.
* Trace plot carries the stimulation bars of the per-file figures (colour =
  duty cycle x PRF) and a moving vertical cursor at the current frame/time.
* **LUT** (key ``c``, shift+``c`` / ◀ back) cycles the image lookup tables:
  gray, green, magenta, cyan, ice, fire, hot, one per duty cycle colour of
  the figures (teal 5%, purple 20%, orange 40% DC), magma, viridis, inferno,
  cividis; **Save image** (key ``s``) writes the current frame, as
  shown, with the outlines and numbers of the plotted cells, to
  ``<results>/captures/`` (listed in the app's Results tab).

Run via ``view.py``::

    python view.py 20261211 5
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from matplotlib import cm
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.widgets import Button, Slider
from scipy import ndimage as ndi

from .dyes import DYES, load_session_recording
from .export import load_responders
from .figstyle import COLOR_FAMILIES, DC_FAMILY
from .health import describe_losses, load_cell_health, loss_note, loss_summary
from .plotting import _not_analysed, _stimulation
from .protocol import analysis_end, build_epochs, ignored_epochs
from .segmentation import load_or_segment


def _lut(name, colors):
    return LinearSegmentedColormap.from_list(name, colors)


def _dc_luts():
    """One lookup table per duty cycle colour family of the figures
    (figstyle.DC_FAMILY): black -> the family's colour -> its lightest
    shade, so a recording can be shown in the colour of its combination."""
    out = []
    for dc, fam in sorted(DC_FAMILY.items()):
        light, mid, _dark = COLOR_FAMILIES[fam]
        out.append((fam, _lut(fam, ["#000000", mid, light]),
                    f"{fam} ({dc:g}% DC)"))
    return out


# Image lookup tables the LUT buttons cycle through:
# (name used in capture file names, colormap, label on the button)
_LUTS = [
    ("gray", "gray", "gray"),
    ("green", _lut("green", ["#000000", "#00ff5a"]), "green"),
    ("magenta", _lut("magenta", ["#000000", "#ff00ff"]), "magenta"),
    ("cyan", _lut("cyan", ["#000000", "#00ffff"]), "cyan"),
    # ImageJ-style Ice and Fire
    ("ice", _lut("ice", ["#000000", "#0b1d3f", "#1b4f8f", "#2f8fd0",
                         "#7fd3f0", "#ffffff"]), "ice"),
    ("fire", _lut("fire", ["#000000", "#1f0080", "#7a00b0", "#d1004f",
                           "#ff4f00", "#ffb000", "#ffff60", "#ffffff"]),
     "fire"),
    ("hot", "hot", "hot"),
] + _dc_luts() + [
    ("magma", "magma", "magma"),
    ("viridis", "viridis", "viridis"),
    ("inferno", "inferno", "inferno"),
    ("cividis", "cividis", "cividis"),
]
COLORMAPS = [(name, cmap) for name, cmap, _label in _LUTS]
LUT_LABELS = {name: label for name, _cmap, label in _LUTS}


def capture_name(fid, k, t_min, cmap_name) -> str:
    """``<fid>_frame0123_02m30s_<cmap>.png`` for frame ``k`` at ``t_min``."""
    total = int(round(t_min * 60))
    return f"{fid}_frame{k:04d}_{total // 60:02d}m{total % 60:02d}s_{cmap_name}.png"


# 8 directions to try for a cell number, up-right first
_DIRS = [(np.cos(a), -np.sin(a)) for a in np.deg2rad(
    [45, 90, 0, 135, 315, 180, 270, 225])]


def label_positions(labels, ncells=None):
    """Where to put each cell's number: just outside its ROI.

    Returns ``{cell: ((x, y) label, (x, y) edge)}`` in pixel coordinates;
    ``edge`` is the ROI boundary point the leader line starts from. For each
    cell (largest first) the 8 directions around it are tried; the chosen
    spot is inside the image, off every ROI and as far as possible from the
    numbers placed before it.
    """
    labels = np.asarray(labels)
    H, W = labels.shape
    n = int(labels.max()) if ncells is None else ncells
    size = max(H, W)
    gap = max(2.0, 0.006 * size)          # ROI edge -> leader end
    half = max(3.0, 0.012 * size)         # about half a label
    crowd = 4 * half                      # labels closer than this compete
    objs = ndi.find_objects(labels, n)
    cells = {}
    for c in range(1, n + 1):
        if objs[c - 1] is None:
            continue
        sl = objs[c - 1]
        ys, xs = np.nonzero(labels[sl] == c)
        cells[c] = np.stack([xs + sl[1].start, ys + sl[0].start], 1).astype(float)
    placed: dict[int, tuple] = {}
    for c in sorted(cells, key=lambda c: -len(cells[c])):
        pts = cells[c]
        ctr = pts.mean(axis=0)
        best = None
        for i, d in enumerate(_DIRS):
            d = np.asarray(d)
            reach = float(((pts - ctr) @ d).max()) if len(pts) else 0.0
            edge = ctr + d * reach
            pos = ctr + d * (reach + gap + half)
            x, y = pos
            score = -0.01 * i                         # prefer the first dirs
            if not (half <= x <= W - 1 - half and half <= y <= H - 1 - half):
                score -= 1000
            xi, yi = int(round(np.clip(x, 0, W - 1))), int(round(np.clip(y, 0, H - 1)))
            r = int(half)
            box = labels[max(0, yi - r):yi + r + 1, max(0, xi - r):xi + r + 1]
            score -= 50 * float((box > 0).mean()) if box.size else 0
            for (q, _e) in placed.values():
                dist = float(np.hypot(*(pos - np.asarray(q))))
                if dist < crowd:
                    score -= 20 * (crowd - dist) / crowd
            if best is None or score > best[0]:
                best = (score, (float(x), float(y)), (float(edge[0]), float(edge[1])))
        placed[c] = (best[1], best[2])
    return placed


def render_frame_png(path, frame, labels, cells, cmap, clim, colors=None,
                     caption=None, positions=None):
    """Save ``frame`` as it is shown in the viewer, as a PNG.

    ``cells`` are the ROI numbers to outline and number (in ``colors[c]``,
    white by default), the number outside the ROI (``positions``, see
    :func:`label_positions`); ``clim`` is the ``(vmin, vmax)`` contrast. The image
    keeps its aspect ratio at 3x its pixel size, with ``caption`` (e.g. the
    time and stimulation) in the corner. Drawn off-screen, so it does not
    disturb the interactive window.
    """
    h, w = frame.shape
    fig = Figure(figsize=(w / 100, h / 100))
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.imshow(frame, cmap=cmap, vmin=clim[0], vmax=clim[1],
              interpolation="nearest")
    ax.set_axis_off()
    if cells and positions is None:
        positions = label_positions(labels)
    for c in sorted(cells):
        col = colors.get(c, "white") if colors else "white"
        ax.contour(labels == c, levels=[0.5], colors=[col], linewidths=0.8)
        if c in positions:
            (x, y), (ex, ey) = positions[c]
            ax.plot([ex, x], [ey, y], color=col, lw=0.4, alpha=0.8)
            ax.text(x, y, str(c), color=col, fontsize=5, ha="center",
                    va="center", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.15", fc="black",
                              ec="none", alpha=0.55))
    if caption:
        ax.text(0.01, 0.99, caption, transform=ax.transAxes, color="white",
                fontsize=6, ha="left", va="top",
                bbox=dict(fc="black", ec="none", alpha=0.5, pad=1.5))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300)
    return Path(path)


class TraceViewer:
    def __init__(self, cfg, fid):
        self.cfg = cfg
        self.fid = str(fid)

        # ---- data ----
        # frames = the stack shown and segmented: raw frames for Calbryte,
        # the F380 stack for Fura-2 (same image the pipeline segments on).
        self.ratiometric = DYES[cfg.dye].ratiometric
        _stacks, frames, _wf, t_s = load_session_recording(cfg, self.fid)
        del _stacks
        self.frames = frames
        self.t_s = t_s
        self.t_min = t_s / 60.0
        self.T, self.H, self.W = frames.shape
        self.eps = build_epochs(cfg.protocol[self.fid], self.t_min[-1],
                                cfg.default_dc, cfg.off_labels)
        # after the protocol's END: shown greyed out, not analysed
        self.end_min = analysis_end(cfg.protocol[self.fid])
        self.ignored_eps = ignored_epochs(cfg.protocol[self.fid],
                                          self.t_min[-1], cfg.default_dc,
                                          cfg.off_labels)

        self.labels, self.proj = load_or_segment(cfg, frames, self.fid)
        self.ncells = int(self.labels.max())
        self.positions = label_positions(self.labels, self.ncells)

        self.traces = self._load_traces(cfg.out_dir / f"{self.fid}_traces.csv")
        # cells flagged as having lost their fluorescence: {cell: minute}
        health = cfg.out_dir / f"{self.fid}_cell_health.csv"
        self.lost = load_cell_health(health)
        self.loss_lines: dict[int, object] = {}
        # when each was lost and which stimulations it was left out of
        self.loss_info = self._describe_losses(
            load_cell_health(health, "valid_until_min"))
        # {cell: labels of the epochs it responded to}; None: not written
        self.responded = load_responders(
            cfg.out_dir / f"{self.fid}_responders.csv")
        self.stim_colors = self._stim_colors()

        # contrast from a temporal sample (fast, stable)
        sample = frames[:: max(1, self.T // 30)]
        self.vmin = float(np.percentile(sample, 1))
        self.vmax = float(np.percentile(sample, 99.5))

        # ---- state ----
        self.k = 0
        self.shown: set[int] = set()
        self.lines: dict[int, object] = {}
        self.playing = False
        self.cmap_i = 0

        self._build_gui()

    # ------------------------------------------------------------------ data
    def _load_traces(self, path):
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found. Run the analysis for session "
                f"'{self.cfg.name}' first.")
        with open(path) as f:
            r = csv.reader(f)
            hdr = next(r)
            data = list(r)
        col = {h: i for i, h in enumerate(hdr)}
        cell_cols = [h for h in hdr if h.startswith("cell_") and h != "cell_mean"]
        arr = np.array(data, dtype=object)
        traces = np.array([arr[:, col[c]].astype(float) for c in cell_cols])
        if traces.shape[0] != self.ncells:
            raise ValueError(
                f"CSV has {traces.shape[0]} cells but segmentation found "
                f"{self.ncells}. Re-run analyze.py for session {self.cfg.name}.")
        return traces

    def _describe_losses(self, valid_min):
        try:
            from .pipeline import analysis_window_ends
            ends = analysis_window_ends(self.cfg, self.eps, self.t_s,
                                        self.end_min)
        except Exception:                  # report only, never block viewing
            return {c: dict(lost_min=t, when="", left_out=[])
                    for c, t in self.lost.items()}
        info = describe_losses(self.lost, valid_min, self.eps, ends,
                               self.end_min)
        if info:
            print(f"File {self.fid}: " + loss_summary(info), flush=True)
            for c, i in info.items():
                print(f"  cell {c}: {loss_note(i)}", flush=True)
        return info

    def _label(self, c):
        if c not in self.loss_info:
            return f"cell {c}"
        return f"cell {c} ({loss_note(self.loss_info[c])})"

    def _show_loss(self, c, on):
        """Dotted line at the minute a flagged cell lost its fluorescence."""
        if c not in self.lost:
            return
        if c not in self.loss_lines:
            if not on:
                return
            self.loss_lines[c] = self.ax_plot.axvline(
                self.lost[c], color=self.color_for(c), ls=":", lw=1.2, zorder=4)
        self.loss_lines[c].set_visible(on)

    def _stim_colors(self):
        try:
            from .pipeline import stim_colors
            return stim_colors(self.cfg)
        except Exception:                  # colours are cosmetic
            return {}

    def groups(self):
        """``{name: cells}`` for the selection buttons (None: no data)."""
        lost = set(self.lost)
        if self.responded is None:
            resp = non = None
        else:
            resp = {c for c, hits in self.responded.items() if hits}
            non = set(range(1, self.ncells + 1)) - resp - lost
        return {"Responders": resp, "Non-responders": non, "Detached": lost}

    def color_for(self, c):
        return cm.tab20((c - 1) % 20)

    def _stim_at(self, k):
        tm = self.t_min[k]
        for (s, e, v, dc, lab) in self.eps:
            if s <= tm < e:
                return lab
        return "OFF"

    # ------------------------------------------------------------------- gui
    def _build_gui(self):
        self.fig = plt.figure(figsize=(15, 7))
        self.fig.canvas.manager.set_window_title(f"Calcium viewer — {self.fid}")
        # buttons on top, a status line under them, room for the two-line
        # stimulation labels above the trace plot, legend on its right
        gs = self.fig.add_gridspec(2, 2, width_ratios=[1, 1.3],
                                   height_ratios=[24, 1], wspace=0.12,
                                   hspace=0.18, left=0.06, right=0.88,
                                   top=0.80, bottom=0.06)
        self.ax_img = self.fig.add_subplot(gs[0, 0])
        self.ax_plot = self.fig.add_subplot(gs[0, 1])
        self.ax_slider = self.fig.add_subplot(gs[1, :])

        # image + cell numbers, outside the ROIs with a short leader line
        self.im = self.ax_img.imshow(self.frames[0], cmap="gray",
                                     vmin=self.vmin, vmax=self.vmax)
        self.ax_img.axis("off")
        self.texts, self.leaders = {}, {}
        for c, ((x, y), (ex, ey)) in self.positions.items():
            self.leaders[c], = self.ax_img.plot([ex, x], [ey, y], color="0.8",
                                                lw=0.5, alpha=0.6)
            self.texts[c] = self.ax_img.text(x, y, str(c), fontsize=7,
                                             ha="center", va="center")
            self._mark(c, False)
        self.ax_img.set_xlim(-0.5, self.W - 0.5)
        self.ax_img.set_ylim(self.H - 0.5, -0.5)

        # trace plot: stimulation bars as in the figures (duty cycle x PRF
        # colour, two-line labels above the axes) + cursor
        for side in ("top", "right"):
            self.ax_plot.spines[side].set_visible(False)
        _stimulation(self.ax_plot, self.eps, self.stim_colors, size=9)
        _not_analysed(self.ax_plot, self.end_min, self.t_min[-1],
                      self.ignored_eps, size=9)
        self.ax_plot.axhline(0, color="gray", lw=0.5, ls="--")
        self.cursor = self.ax_plot.axvline(self.t_min[0], color="k", lw=1.0, zorder=5)
        self.ax_plot.set_xlabel("Time (min)")
        self.ax_plot.set_ylabel(r"$\Delta R/R_0$  (F340/F380)" if self.ratiometric
                                else r"$\Delta F/F_0$")
        self.ax_plot.set_ylim(-0.2, 1.0)

        # slider, with ◀ / ▶ to step one frame on its right
        pos = self.ax_slider.get_position()
        self.ax_slider.set_position([pos.x0, pos.y0, pos.width - 0.09,
                                     pos.height])
        self.slider = Slider(self.ax_slider, "Frame", 0, self.T - 1,
                             valinit=0, valstep=1)
        self.slider.on_changed(self._on_slider)
        x1 = pos.x0 + pos.width
        self.btn_prev = Button(self.fig.add_axes(
            [x1 - 0.08, pos.y0 - 0.005, 0.035, pos.height + 0.01]), "◀")
        self.btn_next = Button(self.fig.add_axes(
            [x1 - 0.04, pos.y0 - 0.005, 0.035, pos.height + 0.01]), "▶")
        self.btn_prev.on_clicked(lambda e: self._step(-1))
        self.btn_next.on_clicked(lambda e: self._step(1))

        # buttons
        self.btn_play = Button(self.fig.add_axes([0.01, 0.94, 0.07, 0.05]), "Play")
        self.btn_all = Button(self.fig.add_axes([0.09, 0.94, 0.09, 0.05]), "Show all")
        self.btn_none = Button(self.fig.add_axes([0.19, 0.94, 0.09, 0.05]), "Hide all")
        # lookup table: ◀ previous, the button itself = next
        self.btn_cmap_prev = Button(self.fig.add_axes([0.29, 0.94, 0.022, 0.05]),
                                    "◀")
        self.btn_cmap = Button(self.fig.add_axes([0.314, 0.94, 0.125, 0.05]),
                               "LUT: gray ▶")
        self.btn_save = Button(self.fig.add_axes([0.447, 0.94, 0.08, 0.05]),
                               "Save image")
        # select groups of cells
        self.group_btns = {}
        x = 0.537
        for name, cells in self.groups().items():
            label = f"{name} ({len(cells)})" if cells is not None else name
            w = 0.02 + 0.0052 * len(label)
            b = Button(self.fig.add_axes([x, 0.94, w, 0.05]), label)
            b.on_clicked(lambda e, n=name: self._select_group(n))
            self.group_btns[name] = b
            x += w + 0.008
        self.btn_play.on_clicked(self._toggle_play)
        self.btn_all.on_clicked(lambda e: self._set_all(True))
        self.btn_none.on_clicked(lambda e: self._set_all(False))
        self.btn_cmap.on_clicked(lambda e: self._next_cmap())
        self.btn_cmap_prev.on_clicked(lambda e: self._next_cmap(-1))
        self.btn_save.on_clicked(lambda e: self._save_image())

        # c / s / arrows are ours; free them from matplotlib's navigation
        # (back / forward / save-dialog) keys
        for keymap, key in (("keymap.back", "c"), ("keymap.save", "s"),
                            ("keymap.back", "left"),
                            ("keymap.forward", "right")):
            if key in plt.rcParams[keymap]:
                plt.rcParams[keymap] = [k for k in plt.rcParams[keymap]
                                        if k != key]
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)

        # events + timer
        self.fig.canvas.mpl_connect("button_press_event", self._on_click)
        self.fig.canvas.mpl_connect("pick_event", self._on_pick)
        self.timer = self.fig.canvas.new_timer(interval=80)
        self.timer.add_callback(self._advance)

        self._set_frame(0)
        self.status = self.fig.text(0.5, 0.895, "", ha="center", va="center",
                                    fontsize=10, color="0.25")
        self._say(f"File {self.fid}: click cells to plot their traces "
                  f"({self.ncells} cells)   (←/→ step a frame, shift ×10)")

    # --------------------------------------------------------------- updates
    def _set_frame(self, k):
        self.k = int(k)
        self.im.set_data(self.frames[self.k])
        tm = self.t_min[self.k]
        for c, t in self.lost.items():           # ✕: lost by this frame
            if c in self.texts:
                self.texts[c].set_text(f"{c}✕" if tm >= t else str(c))
        self.cursor.set_xdata([self.t_min[self.k], self.t_min[self.k]])
        self.ax_img.set_title(
            f"frame {self.k}/{self.T - 1}   t={self.t_min[self.k]:.2f} min   "
            f"{'LIFUS' if self.cfg.experiment_type == 'lifu' else 'condition'}"
            f": {self._stim_at(self.k)}", fontsize=10)
        self.fig.canvas.draw_idle()

    def _on_slider(self, val):
        self._set_frame(val)

    def _mark(self, c, on):
        t = self.texts.get(c)
        if t is None:
            return
        if on:
            col = self.color_for(c)
            t.set_color(col)
            t.set_fontweight("bold")
            t.set_bbox(dict(boxstyle="round,pad=0.2", fc="white", ec=col,
                            lw=1.2, alpha=0.9))
            self.leaders[c].set(color=col, lw=1.0, alpha=0.9)
        else:
            t.set_color("0.9")
            t.set_fontweight("normal")
            t.set_bbox(dict(boxstyle="round,pad=0.15", fc="black", ec="none",
                            alpha=0.45))
            self.leaders[c].set(color="0.8", lw=0.5, alpha=0.6)

    def _toggle_cell(self, c):
        if c in self.shown:
            self.shown.discard(c)
            self.lines[c].set_visible(False)
            self._show_loss(c, False)
            self._mark(c, False)
        else:
            self.shown.add(c)
            if c in self.lines:
                self.lines[c].set_visible(True)
            else:
                ln, = self.ax_plot.plot(self.t_min, self.traces[c - 1],
                                        color=self.color_for(c), lw=1.2,
                                        label=self._label(c), picker=5)
                self.lines[c] = ln
            self._show_loss(c, True)
            self._mark(c, True)
        self._refresh_plot()

    def _set_all(self, on):
        for c in range(1, self.ncells + 1):
            if on and c not in self.shown:
                self._toggle_cell(c)
            elif not on and c in self.shown:
                self._toggle_cell(c)

    def _say(self, text):
        self.status.set_text(text)
        self.fig.canvas.draw_idle()

    def _select_group(self, name):
        cells = self.groups()[name]
        if cells is None:
            self._say(f"No {self.fid}_responders.csv: run the analysis "
                      f"again (output 'Responders per cell and epoch')")
            return
        for c in list(self.shown):
            if c not in cells:
                self._toggle_cell(c)
        for c in sorted(cells):
            if c not in self.shown and 1 <= c <= self.ncells:
                self._toggle_cell(c)
        if name == "Detached":
            self._say(f"File {self.fid}: {loss_summary(self.loss_info)}")
        else:
            self._say(f"File {self.fid}: {name.lower()}, {len(cells)} of "
                      f"{self.ncells} cells")

    def _refresh_plot(self):
        if self.shown:
            allv = np.concatenate([self.traces[c - 1] for c in self.shown])
            lo, hi = float(np.nanmin(allv)), float(np.nanmax(allv))
            pad = 0.1 * (hi - lo + 1e-6)
            self.ax_plot.set_ylim(lo - pad, hi + pad)
            handles = [self.lines[c] for c in sorted(self.shown)]
            self.ax_plot.legend(handles=handles, fontsize=7,
                                ncol=1 if len(handles) <= 20 else 2,
                                loc="upper left", bbox_to_anchor=(1.01, 1.0),
                                frameon=False, borderaxespad=0)
        else:
            leg = self.ax_plot.get_legend()
            if leg:
                leg.remove()
            self.ax_plot.set_ylim(-0.2, 1.0)
        self.fig.canvas.draw_idle()

    def _on_click(self, event):
        if event.inaxes is not self.ax_img or event.xdata is None:
            return
        x, y = int(round(event.xdata)), int(round(event.ydata))
        if 0 <= y < self.H and 0 <= x < self.W:
            c = int(self.labels[y, x])
            if c > 0:
                self._toggle_cell(c)

    def _on_pick(self, event):
        # Click a trace in the plot to isolate it (keep only that one).
        for c, ln in self.lines.items():
            if event.artist is ln:
                self._isolate_cell(c)
                break

    def _isolate_cell(self, c):
        for other in list(self.shown):
            if other != c:
                self.shown.discard(other)
                self.lines[other].set_visible(False)
                self._show_loss(other, False)
                self._mark(other, False)
        if c not in self.shown:
            self.shown.add(c)
            self.lines[c].set_visible(True)
            self._show_loss(c, True)
            self._mark(c, True)
        self._refresh_plot()

    def _on_key(self, event):
        steps = {"left": -1, "right": 1, "shift+left": -10, "shift+right": 10}
        if event.key == "c":
            self._next_cmap()
        elif event.key == "C":
            self._next_cmap(-1)
        elif event.key == "s":
            self._save_image()
        elif event.key in steps:
            self._step(steps[event.key])

    def _step(self, n):
        self.slider.set_val(int(np.clip(self.k + n, 0, self.T - 1)))

    def _next_cmap(self, step=1):
        self.cmap_i = (self.cmap_i + step) % len(COLORMAPS)
        name, cmap = COLORMAPS[self.cmap_i]
        self.im.set_cmap(cmap)
        self.btn_cmap.label.set_text(f"LUT: {LUT_LABELS[name]} ▶")
        self.fig.canvas.draw_idle()

    def _save_image(self):
        name, cmap = COLORMAPS[self.cmap_i]
        path = (Path(self.cfg.out_dir) / "captures"
                / capture_name(self.fid, self.k, self.t_min[self.k], name))
        total = int(round(self.t_min[self.k] * 60))
        caption = (f"file {self.fid}   t = {total // 60} min {total % 60:02d} s"
                   f"   {self._stim_at(self.k)}")
        render_frame_png(path, self.frames[self.k], self.labels, self.shown,
                         cmap, self.im.get_clim(),
                         {c: self.color_for(c) for c in self.shown}, caption,
                         self.positions)
        print(f"saved {path}", flush=True)
        self._say(f"Saved {path.name} (Results tab: Captures)")

    def _toggle_play(self, event):
        self.playing = not self.playing
        self.btn_play.label.set_text("Pause" if self.playing else "Play")
        (self.timer.start if self.playing else self.timer.stop)()

    def _advance(self):
        self.slider.set_val((self.k + 1) % self.T)

    def show(self):
        plt.show()
