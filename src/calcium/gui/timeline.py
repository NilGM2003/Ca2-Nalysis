"""The protocol drawn as a timeline (Tk canvas), used by Plan, Sonicate and
Results so a recording looks the same in every step.

A time axis in minutes (a light line every minute, a stronger one with its
number every 5 minutes), one coloured block per stimulation in the figures'
duty cycle x PRF colours, hatched red when a stimulation has no end. With
an END, a bracket above the blocks shows what is analysed (0 to END) and what
is not (after END, greyed). Optionally a thin row of the real on/off times under the plan and
a red "now" cursor while sonicating. The data comes from
``model.timeline_items`` (tested without Tk).
"""
from __future__ import annotations

import tkinter as tk

from . import theme

PAD_X = 18
TOP = 22          # blocks start here (voltage labels above)
BAND_H = 16       # the analysed / not analysed bracket, only with an END
BLOCK_H = 22
REAL_H = 7
AXIS_GAP = 6      # between the last row and the axis


class Timeline(tk.Canvas):
    def __init__(self, parent, real_row=False, height=None):
        self.real_row = real_row
        self.fixed_height = height
        self.top = TOP
        h = height or self._height()
        super().__init__(parent, height=h, background=theme.BG,
                         highlightthickness=0, borderwidth=0)
        self.items = dict(blocks=[], total_min=30.0, end_min=None)
        self.real: list[tuple[float, float]] = []
        self.cursor: float | None = None
        self.message = ""
        self.bind("<Configure>", lambda e: self.redraw())

    # ------------------------------------------------------------- data
    def show(self, items, real=(), message=""):
        self.items = items or dict(blocks=[], total_min=30.0, end_min=None)
        self.real = list(real)
        self.message = message
        top = TOP + (BAND_H if self._has_end() else 0)
        if top != self.top:
            self.top = top
            if not self.fixed_height:
                self.configure(height=self._height())
        self.redraw()

    def _has_end(self):
        end = self.items.get("end_min")
        return end is not None and end < self.items["total_min"]

    def _height(self):
        return (self.top + BLOCK_H + (REAL_H + 4 if self.real_row else 0)
                + AXIS_GAP + 26)

    def set_cursor(self, minutes: float | None):
        self.cursor = minutes
        self.delete("cursor")
        if minutes is not None:
            x = self._x(min(minutes, self.items["total_min"]))
            self.create_rectangle(x - 1, self.top - 8, x + 2, self._axis_y(),
                                  fill=theme.RED["mid"], width=0,
                                  tags="cursor")

    # ------------------------------------------------------------ drawing
    def _x(self, minutes: float) -> float:
        w = max(self.winfo_width(), 100) - 2 * PAD_X
        return PAD_X + w * minutes / self.items["total_min"]

    def _axis_y(self) -> int:
        return (self.top + BLOCK_H + (REAL_H + 4 if self.real_row else 0)
                + AXIS_GAP)

    def _draw_end(self, x, right):
        """The bracket above the blocks: analysed from 0 to END (solid),
        not analysed after it (dotted, grey)."""
        y = 9
        left = self._x(0)
        purple, grey = theme.PURPLE["mid"], "#A898AD"
        font = ("TkDefaultFont", 9)
        self.create_line(left, y, x, y, fill=purple, width=2)
        self.create_line(left, y - 4, left, y + 4, fill=purple, width=2)
        self.create_line(x, y - 5, x, y + 5, fill=purple, width=2)
        self.create_line(x, y, right, y, fill=grey, width=2, dash=(2, 3))
        self.create_line(right, y - 4, right, y + 4, fill=grey, width=1)
        for x0, x1, texts, colour in (
                (left, x, ("analysed", ""), theme.PURPLE["dark"]),
                (x, right, ("not analysed (after END)", "after END",
                            "END"), theme.MUTED)):
            for text in texts:
                t = self.create_text((x0 + x1) / 2, y, text=text,
                                     fill=colour, font=font)
                bb = self.bbox(t)
                if not text or bb[2] - bb[0] + 12 > x1 - x0:
                    self.delete(t)
                    continue
                g = self.create_rectangle(bb[0] - 4, bb[1], bb[2] + 4, bb[3],
                                          fill=theme.BG, outline="")
                self.tag_lower(g, t)
                break

    def redraw(self):
        self.delete("all")
        total = self.items["total_min"]
        axis = self._axis_y()
        right = self._x(total)
        if self.message:
            self.create_text(PAD_X, self.top + BLOCK_H / 2, anchor="w",
                             text=self.message, fill=theme.MUTED)
        # grid: light every minute, strong + number every 5
        for m in range(int(total) + 1):
            x = self._x(m)
            if m % 5 == 0:
                self.create_line(x, self.top - 6, x, axis + 6, fill="#9C88A2")
                self.create_text(x, axis + 9, anchor="n", text=str(m),
                                 fill="#4D3D52", font=("TkDefaultFont", 10))
            else:
                self.create_line(x, self.top, x, axis, fill="#E4D3E9")
                self.create_line(x, axis, x, axis + 3, fill="#7B6B80")
        self.create_line(PAD_X, axis, right, axis, fill="#7B6B80")
        self.create_text(right, axis + 9, anchor="ne", text="min   ",
                         fill=theme.MUTED, font=("TkDefaultFont", 9))
        # END: everything after it is not analysed
        end = self.items.get("end_min")
        if end is not None and end < total:
            self.create_rectangle(self._x(end), self.top - 6, right, axis,
                                  fill="#EFE8F1", outline="", stipple="gray50")
            self.create_line(self._x(end), self.top - 6, self._x(end), axis,
                             fill=theme.PURPLE["mid"], dash=(4, 3))
        for b in self.items["blocks"]:
            x0, x1 = self._x(b["start"]), self._x(b["end"])
            if b["open"]:
                self.create_rectangle(x0, self.top, x1, self.top + BLOCK_H,
                                      fill=theme.RED["light"],
                                      outline=theme.RED["mid"], dash=(3, 2))
                self.create_text(x0 + 4, self.top + BLOCK_H / 2, anchor="w",
                                 text="no end: add a STOP",
                                 fill=theme.RED["dark"],
                                 font=("TkDefaultFont", 9))
            else:
                fill = "#CFC4D2" if b["ignored"] else b["color"]
                self.create_rectangle(x0, self.top, max(x1, x0 + 2),
                                      self.top + BLOCK_H, fill=fill,
                                      outline="")
            lab = self.create_text(x0, self.top - 3, anchor="sw",
                                   text=b["short"],
                                   fill=theme.MUTED if b["ignored"]
                                   else theme.INK,
                                   font=("TkDefaultFont", 10))
            bb = self.bbox(lab)
            if bb:
                bg = self.create_rectangle(bb[0] - 2, bb[1], bb[2] + 2, bb[3],
                                           fill=theme.BG, outline="")
                self.tag_lower(bg, lab)
        if self._has_end():
            self._draw_end(self._x(end), right)
        if self.real_row:
            y = self.top + BLOCK_H + 4
            for on, off in self.real:
                self.create_rectangle(self._x(on), y,
                                      max(self._x(off), self._x(on) + 2),
                                      y + REAL_H, fill=theme.GREEN["mid"],
                                      outline="")
        self.set_cursor(self.cursor)
