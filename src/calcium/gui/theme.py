"""Colours and ttk styles of the app window.

The colours come from the figure palette in ``figstyle.py`` (the duty cycle
colour families: purple, teal, orange, blue, green, red), so the window looks
like the figures it makes. Purple is the main accent, as in the figures.

ttk's native macOS theme ("aqua") ignores most colours, so the window uses
"clam", which can be styled on every platform.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..figstyle import COLOR_FAMILIES

# each family: light, mid, dark (same values as the figures)
FAMILY = {name: dict(zip(("light", "mid", "dark"), cols))
          for name, cols in COLOR_FAMILIES.items()}
PURPLE, TEAL, ORANGE = FAMILY["purple"], FAMILY["teal"], FAMILY["orange"]
GREEN, RED = FAMILY["green"], FAMILY["red"]

BG = "#F8F4F9"          # window background: a hint of the purple family
SURFACE = "#FFFFFF"     # entries, lists, tables
INK = "#2A1B2D"         # text
MUTED = "#7B6B80"       # help text
BORDER = "#D9C8DE"
HEADER = PURPLE["dark"]
SASH = "#E4D3E9"

MONO = ("Menlo" if sys.platform == "darwin" else "Consolas")

# button styles of the colour families: "<Name>.TButton"
BUTTON_FAMILIES = ("purple", "teal", "orange", "blue", "green", "red")


def _mix(c1: str, c2: str, t: float) -> str:
    """``c1`` moved a fraction ``t`` towards ``c2`` (hex colours)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def apply(root: tk.Tk) -> dict[str, tkfont.Font]:
    """Style ``root`` and every ttk widget; returns the extra fonts (keep a
    reference, Tk drops fonts nobody holds)."""
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(background=BG)

    base = tkfont.nametofont("TkDefaultFont")
    size = int(base.cget("size")) or 13
    fonts = {
        "bold": base.copy(),
        "title": base.copy(),
        "run": base.copy(),
        "section": base.copy(),
    }
    fonts["bold"].configure(weight="bold")
    fonts["title"].configure(weight="bold", size=size + 5)
    fonts["run"].configure(weight="bold", size=size + 1)
    fonts["section"].configure(weight="bold", size=size + 1)

    style.configure(".", background=BG, foreground=INK, bordercolor=BORDER,
                    darkcolor=BG, lightcolor=BG, troughcolor=SASH,
                    focuscolor=PURPLE["mid"], selectbackground=PURPLE["mid"],
                    selectforeground="white", insertcolor=INK)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=INK)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Section.TLabel", foreground=PURPLE["dark"],
                    font=fonts["section"])
    # white cards (sidebar, step pages): framed, with their own label styles
    style.configure("Card.TFrame", background=SURFACE, relief="solid",
                    borderwidth=1, bordercolor=BORDER)
    style.configure("Flat.TFrame", background=SURFACE)
    style.configure("Card.TLabel", background=SURFACE, foreground=INK)
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("CardSection.TLabel", background=SURFACE,
                    foreground=PURPLE["dark"], font=fonts["section"])
    style.configure("CardTitle.TLabel", background=SURFACE,
                    foreground=PURPLE["dark"], font=fonts["title"])
    style.configure("Card.TCheckbutton", background=SURFACE)
    style.map("Card.TCheckbutton", background=[("active", SURFACE)])

    # header bar
    style.configure("Header.TFrame", background=HEADER)
    style.configure("Header.TLabel", background=HEADER, foreground="white")
    style.configure("HeaderTitle.TLabel", background=HEADER,
                    foreground="white", font=fonts["title"])
    style.configure("HeaderMuted.TLabel", background=HEADER,
                    foreground=PURPLE["light"])

    # notebook: purple tabs, the current one dark
    style.configure("TNotebook", background=BG, borderwidth=0,
                    tabmargins=(0, 4, 0, 0))
    style.configure("TNotebook.Tab", background=PURPLE["light"],
                    foreground=PURPLE["dark"], padding=(16, 6),
                    bordercolor=BORDER, lightcolor=PURPLE["light"])
    style.map("TNotebook.Tab",
              background=[("selected", PURPLE["dark"]),
                          ("active", _mix(PURPLE["light"], PURPLE["mid"], .4))],
              foreground=[("selected", "white")],
              lightcolor=[("selected", PURPLE["dark"])],
              expand=[("selected", (1, 2, 1, 0))])

    # buttons: plain ones light purple; one style per colour family
    def button(name, fam):
        style.configure(name, background=fam["light"], foreground=fam["dark"],
                        bordercolor=_mix(fam["light"], fam["mid"], .5),
                        lightcolor=fam["light"], darkcolor=fam["light"],
                        padding=(10, 4), focuscolor=fam["mid"])
        style.map(name,
                  background=[("disabled", "#EEE9EF"),
                              ("pressed", fam["mid"]),
                              ("active", _mix(fam["light"], fam["mid"], .35))],
                  foreground=[("disabled", MUTED), ("pressed", "white")],
                  lightcolor=[("active", _mix(fam["light"], fam["mid"], .35))],
                  darkcolor=[("active", _mix(fam["light"], fam["mid"], .35))])

    button("TButton", PURPLE)
    for fam in BUTTON_FAMILIES:
        button(f"{fam.capitalize()}.TButton", FAMILY[fam])

    style.configure("Run.TButton", background=PURPLE["dark"],
                    foreground="white", font=fonts["run"], padding=(20, 7),
                    bordercolor=PURPLE["dark"], lightcolor=PURPLE["dark"],
                    darkcolor=PURPLE["dark"])
    run_hover = _mix(PURPLE["dark"], PURPLE["mid"], .35)
    style.map("Run.TButton",
              background=[("disabled", PURPLE["mid"]),
                          ("pressed", PURPLE["mid"]), ("active", run_hover)],
              foreground=[("disabled", PURPLE["light"])],
              lightcolor=[("active", run_hover)],
              darkcolor=[("active", run_hover)])

    style.configure("Header.TButton", background=_mix(HEADER, "#FFFFFF", .15),
                    foreground="white", bordercolor=_mix(HEADER, "#FFFFFF", .3),
                    lightcolor=_mix(HEADER, "#FFFFFF", .15),
                    darkcolor=_mix(HEADER, "#FFFFFF", .15), padding=(8, 2))
    style.map("Header.TButton",
              background=[("active", _mix(HEADER, "#FFFFFF", .3))])

    # form fields
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, fieldbackground=SURFACE, bordercolor=BORDER,
                        lightcolor=SURFACE, darkcolor=SURFACE, padding=3,
                        arrowcolor=PURPLE["dark"])
        style.map(name, bordercolor=[("focus", PURPLE["mid"])],
                  lightcolor=[("focus", PURPLE["light"])])
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)],
              selectbackground=[("readonly", SURFACE)],
              selectforeground=[("readonly", INK)])
    root.option_add("*TCombobox*Listbox.selectBackground", PURPLE["mid"])
    root.option_add("*TCombobox*Listbox.selectForeground", "white")

    style.configure("TCheckbutton", background=BG, indicatorbackground=SURFACE,
                    indicatorforeground="white", focuscolor=BG)
    style.map("TCheckbutton",
              indicatorbackground=[("selected", PURPLE["mid"]),
                                   ("active", PURPLE["light"])],
              background=[("active", BG)])

    # sections with a coloured title, one style per family
    for fam in BUTTON_FAMILIES:
        cols = FAMILY[fam]
        st = f"{fam.capitalize()}.TLabelframe"
        style.configure(st, background=BG, bordercolor=cols["mid"],
                        lightcolor=BG, darkcolor=BG)
        style.configure(f"{st}.Label", background=BG, foreground=cols["dark"],
                        font=fonts["bold"])
    style.configure("TLabelframe", background=BG, bordercolor=BORDER)
    style.configure("TLabelframe.Label", background=BG,
                    foreground=PURPLE["dark"], font=fonts["bold"])

    # tables and trees
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                    foreground=INK, bordercolor=BORDER, rowheight=22)
    style.map("Treeview", background=[("selected", PURPLE["mid"])],
              foreground=[("selected", "white")])
    style.configure("Treeview.Heading", background=PURPLE["light"],
                    foreground=PURPLE["dark"], font=fonts["bold"],
                    bordercolor=BORDER, lightcolor=PURPLE["light"])
    style.map("Treeview.Heading",
              background=[("active", _mix(PURPLE["light"], PURPLE["mid"], .3))])

    # draggable dividers: wide enough to grab, with a visible grip
    style.configure("TPanedwindow", background=BG)
    style.configure("Sash", sashthickness=9, gripcount=12,
                    background=SASH, bordercolor=BG, lightcolor=PURPLE["mid"],
                    darkcolor=PURPLE["mid"])
    style.configure("TScrollbar", background=PURPLE["light"],
                    troughcolor=BG, bordercolor=BG, arrowcolor=PURPLE["dark"],
                    lightcolor=PURPLE["light"], darkcolor=PURPLE["light"])
    style.map("TScrollbar", background=[("active", PURPLE["mid"])])
    style.configure("TSeparator", background=BORDER)
    return fonts


def style_text(t: tk.Text, background: str = SURFACE) -> None:
    t.configure(background=background, foreground=INK, borderwidth=0,
                highlightthickness=1, highlightbackground=BORDER,
                highlightcolor=PURPLE["mid"], insertbackground=INK,
                selectbackground=PURPLE["light"], selectforeground=INK,
                padx=6, pady=4)


# Widgets with their own wheel / trackpad bindings: the pointer over one of
# them scrolls it, not the ScrollFrame around it.
_SELF_SCROLLING = ("Treeview", "Text", "Listbox", "TScrollbar", "Scrollbar")
# Tk changes a combobox's value on wheel / trackpad scrolling: easy to do by
# accident while scrolling the page past one, so that is switched off.
_NO_WHEEL = ("TCombobox", "TSpinbox", "Spinbox")


def _wheel_pixels(delta) -> int:
    """Mouse-wheel delta -> pixels (Tk 9 sends 120 per notch, Tk 8.6 on
    macOS sends about 1)."""
    px = -delta / 3 if abs(delta) >= 30 else -delta * 20
    return int(px) or (1 if px > 0 else -1)


def _touchpad_deltas(delta) -> tuple[int, int]:
    """Decode a <TouchpadScroll> delta (dx in the high 16 bits, dy in the
    low 16 bits, both signed), as tk::PreciseScrollDeltas does."""
    high = (delta >> 16) & 0xFFFF
    dx = high if high < 0x8000 else high - 0x10000
    low = delta & 0xFFFF
    dy = low if low < 0x8000 else low - 0x10000
    return dx, dy


class ScrollFrame(ttk.Frame):
    """A frame whose content (``.body``) scrolls when it does not fit, in
    both directions. Two-finger trackpad scrolling (any direction), the mouse
    wheel and Shift+wheel scroll the innermost ScrollFrame under the pointer
    that can still move that way, so nested ones hand over at their ends,
    like on a web page. The scrollbars only show when needed.

    ``fill``: the body also stretches to the visible height (a whole page
    whose cards expand). ``fit_width``: the frame asks its parent for the
    body's full width, so the parent's layout makes room for it (a wider
    parent scrolls instead of this frame cutting its content).
    ``min_height``: the height asked for; the frame grows with the window.
    """

    _wheel_bound = False

    def __init__(self, parent, background=BG, body_style="TFrame",
                 fill=False, fit_width=True, min_height=100, min_width=200,
                 **kw):
        super().__init__(parent, **kw)
        self.fill = fill
        self.fit_width = fit_width
        self.min_width = min_width
        self.canvas = tk.Canvas(self, background=background,
                                highlightthickness=0, borderwidth=0,
                                height=min_height, width=min_width,
                                xscrollincrement=1, yscrollincrement=1)
        self.bar = ttk.Scrollbar(self, orient="vertical",
                                 command=self.canvas.yview)
        self.xbar = ttk.Scrollbar(self, orient="horizontal",
                                  command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.bar.set,
                              xscrollcommand=self.xbar.set)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self._shown = {"y": False, "x": False}
        self.body = ttk.Frame(self.canvas, style=body_style)
        self._win = self.canvas.create_window(0, 0, window=self.body,
                                              anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self._last = None
        self.after(250, self._watch)
        if not ScrollFrame._wheel_bound:
            # One handler for every ScrollFrame: scroll the one under the
            # pointer (Enter/Leave would also fire when moving onto a child).
            ScrollFrame._wheel_bound = True
            for cls in _NO_WHEEL:
                for seq in ("<MouseWheel>", "<Shift-MouseWheel>",
                            "<TouchpadScroll>"):
                    try:
                        self.unbind_class(cls, seq)
                    except tk.TclError:
                        pass
            for seq, kind in (("<MouseWheel>", "y"),
                              ("<Shift-MouseWheel>", "x"),
                              ("<TouchpadScroll>", "pad")):
                try:
                    self.bind_all(seq, lambda e, k=kind:
                                  ScrollFrame._dispatch(e, k), add="+")
                except tk.TclError:          # <TouchpadScroll>: Tk 9 only
                    pass

    # ------------------------------------------------------------ wheel
    @staticmethod
    def _dispatch(evt, kind):
        try:
            w = evt.widget.winfo_containing(evt.x_root, evt.y_root)
        except (tk.TclError, AttributeError, KeyError):
            return
        if w is None:
            return
        try:
            delta = int(evt.delta)
        except (TypeError, ValueError):
            return
        if kind == "pad":                    # trackpad: pixels, both axes
            dx, dy = _touchpad_deltas(delta)
            dx, dy = -dx, -dy
        elif kind == "x":                    # Shift + wheel: horizontal
            dx, dy = _wheel_pixels(delta), 0
        else:
            dx, dy = 0, _wheel_pixels(delta)
        if w.winfo_class() in _SELF_SCROLLING and \
                not isinstance(w.master, ScrollFrame) and \
                ScrollFrame._can_scroll_itself(w, dx, dy):
            return                           # its own bindings scroll it
        while w is not None:
            if isinstance(w, ScrollFrame):
                dx, dy = w._scroll(dx, dy)
                if not dx and not dy:
                    return
            w = getattr(w, "master", None)

    @staticmethod
    def _can_scroll_itself(w, dx, dy):
        """True when a list / text / scrollbar has more to show that way."""
        if w.winfo_class() in ("TScrollbar", "Scrollbar"):
            return True
        try:
            for d, view in ((dx, w.xview), (dy, w.yview)):
                if d:
                    lo, hi = (float(f) for f in view())
                    if (d < 0 and lo > 0) or (d > 0 and hi < 1):
                        return True
        except (tk.TclError, AttributeError, ValueError):
            return True
        return False

    def _scroll(self, dx, dy):
        """Scroll by (dx, dy) pixels as far as possible; return the part
        that is left for an outer ScrollFrame."""
        rest = []
        for d, view, size, total in (
                (dx, self.canvas.xview, self.canvas.winfo_width(),
                 self.body.winfo_width()),
                (dy, self.canvas.yview, self.canvas.winfo_height(),
                 self.body.winfo_height())):
            if not d:
                rest.append(0)
                continue
            pos = view()[0] * total
            room = max(0, total - size)
            # how far it can go that way: down/right to the end, up/left to 0
            move = min(d, room - pos) if d > 0 else max(d, -pos)
            move = int(round(move)) if abs(move) >= 1 else 0
            if move:
                view("scroll", move, "units")
            rest.append(0 if move else d)
        return rest[0], rest[1]

    # ----------------------------------------------------------- layout
    def _on_body(self, _evt=None):
        self._resize()

    def _on_canvas(self, _evt=None):
        self._resize()

    def _watch(self):
        """The body is sized by hand (to stretch it), so a change in what its
        content asks for fires no <Configure>: look for one a few times a
        second while the frame is on screen."""
        try:
            if self.winfo_ismapped():
                self._resize()
            self.after(250, self._watch)
        except tk.TclError:                  # destroyed
            pass

    def _resize(self):
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        rw, rh = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        key = (cw, ch, rw, rh)
        if key == self._last:
            return
        self._last = key
        if self.fit_width:
            want = max(self.min_width, rw)
            if int(self.canvas.cget("width")) != want:
                self.canvas.configure(width=want)
        opts = {"width": max(cw, rw)}
        if self.fill:
            opts["height"] = max(ch, rh)
        else:
            opts["height"] = rh
        self.canvas.itemconfigure(self._win, **opts)
        self.canvas.configure(scrollregion=(0, 0, opts["width"],
                                            opts["height"]))
        self._update_bars(rw > cw + 1, rh > ch + 1)

    def _update_bars(self, need_x, need_y):
        for axis, need, bar, place in (
                ("y", need_y, self.bar, dict(row=0, column=1, sticky="ns")),
                ("x", need_x, self.xbar, dict(row=1, column=0,
                                              sticky="ew"))):
            if need and not self._shown[axis]:
                bar.grid(**place)
            elif not need and self._shown[axis]:
                bar.grid_remove()
                (self.canvas.yview_moveto if axis == "y"
                 else self.canvas.xview_moveto)(0)
            self._shown[axis] = need

    def scroll_into_view(self, widget):
        """Scroll so that ``widget`` (inside ``.body``) is visible, once the
        pending layout is done (forcing it now redraws the whole window)."""
        self.after_idle(self._scroll_into_view, widget)

    def _scroll_into_view(self, widget):
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        self._resize()
        total = max(self.body.winfo_height(), 1)
        top = widget.winfo_rooty() - self.body.winfo_rooty()
        bottom = top + widget.winfo_height()
        view_top, view_bottom = (f * total for f in self.canvas.yview())
        if top < view_top:
            self.canvas.yview_moveto(top / total)
        elif bottom > view_bottom:
            self.canvas.yview_moveto((bottom - (view_bottom - view_top))
                                     / total)
