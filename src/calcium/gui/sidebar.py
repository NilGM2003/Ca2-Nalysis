"""Left sidebar: the session picker and the session's recordings.

The recordings list is the one selection every step works on. Each row shows
three status dots: sonicated by the app, TIFs found, analysed. The first row,
"Session", stands for the whole session (e.g. the summary figures in
Results).
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme

DOTS = (("sonicated", "purple", "sonicated by the app"),
        ("tifs", "blue", "TIFs found in the data folder"),
        ("analysed", "green", "analysed (results exist)"))
OFF_DOT = "#E4D3E9"


class Sidebar(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(0, 0, 8, 0))
        self.app = app
        self.session_var = tk.StringVar()
        self._rows: dict[str | None, tk.Frame] = {}
        self._selected: str | None = None

        top = ttk.Frame(self, style="Card.TFrame", padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Session", style="CardMuted.TLabel").pack(
            anchor="w")
        row = ttk.Frame(top, style="Flat.TFrame")
        row.pack(fill="x", pady=(2, 0))
        self.session_combo = ttk.Combobox(row, textvariable=self.session_var,
                                          state="readonly", width=16)
        self.session_combo.pack(side="left", fill="x", expand=True)
        self.session_combo.bind("<<ComboboxSelected>>",
                                lambda e: app.open_session(
                                    self.session_var.get()))
        ttk.Button(row, text="＋ New", style="Purple.TButton",
                   command=app.new_session).pack(side="left", padx=(6, 0))

        # Legend and buttons are packed before the list, at the bottom, so
        # they always keep their place; the list scrolls in what is left.
        legend = ttk.Frame(self, padding=(4, 8, 0, 0))
        legend.pack(side="bottom", fill="x")
        card = ttk.Frame(self, style="Card.TFrame", padding=8)
        card.pack(fill="both", expand=True, pady=(8, 0))
        ttk.Label(card, text="Recordings", style="CardSection.TLabel").pack(
            anchor="w", pady=(0, 4))
        self.remove_btn = ttk.Button(card, text="Remove selected recording",
                                     style="Red.TButton",
                                     command=app.remove_recording)
        self.remove_btn.pack(side="bottom", fill="x", pady=(4, 0))
        add = ttk.Frame(card, style="Flat.TFrame")
        add.pack(side="bottom", fill="x", pady=(6, 0))
        self.scroller = theme.ScrollFrame(card, background=theme.SURFACE,
                                          body_style="Flat.TFrame",
                                          style="Flat.TFrame")
        self.scroller.canvas.configure(height=60)  # grows with the window
        self.scroller.pack(fill="both", expand=True)
        self.list = self.scroller.body
        self.new_fid = tk.StringVar()
        ttk.Entry(add, textvariable=self.new_fid, width=6).pack(
            side="left", fill="x", expand=True)
        ttk.Button(add, text="＋ Add recording", style="Teal.TButton",
                   command=self._add).pack(side="left", padx=(4, 0))
        for _key, fam, text in DOTS:
            r = ttk.Frame(legend)
            r.pack(anchor="w")
            c = tk.Canvas(r, width=12, height=12, background=theme.BG,
                          highlightthickness=0)
            c.create_oval(2, 2, 11, 11, fill=theme.FAMILY[fam]["mid"],
                          outline="")
            c.pack(side="left")
            ttk.Label(r, text=text, style="Muted.TLabel").pack(
                side="left", padx=4)

    # ------------------------------------------------------------ sessions
    def set_sessions(self, names, current):
        self.session_combo["values"] = list(names)
        self.session_var.set(current or "")

    # ---------------------------------------------------------- recordings
    def set_recordings(self, rows, selected):
        """``rows``: ``[(fid, status dict)]`` (see model.recording_status)."""
        for w in self.list.winfo_children():
            w.destroy()
        self._rows.clear()
        self._row(None, "Session", "all recordings", None)
        for fid, st in rows:
            self._row(fid, f"Rec. {fid}", st["note"], st)
        self.select(selected)

    def _row(self, fid, name, note, status):
        f = tk.Frame(self.list, background=theme.SURFACE, cursor="hand2",
                     padx=6, pady=5)
        f.pack(fill="x", pady=1)
        a = tk.Label(f, text=name, background=theme.SURFACE,
                     foreground=theme.INK, font=self.app.fonts["bold"],
                     anchor="w", width=8)
        a.pack(side="left")
        b = tk.Label(f, text=note, background=theme.SURFACE,
                     foreground=theme.MUTED, anchor="w")
        b.pack(side="left", fill="x", expand=True)
        widgets = [f, a, b]
        if status is not None:
            c = tk.Canvas(f, width=40, height=12, background=theme.SURFACE,
                          highlightthickness=0)
            for i, (key, fam, _t) in enumerate(DOTS):
                on = bool(status.get(key))
                c.create_oval(2 + 13 * i, 2, 11 + 13 * i, 11, outline="",
                              fill=theme.FAMILY[fam]["mid"] if on else OFF_DOT)
            c.pack(side="right")
            widgets.append(c)
        for w in widgets:
            w.bind("<Button-1>", lambda e, k=fid: self.app.select_recording(k))
        f._widgets = widgets                     # noqa: SLF001 (recolouring)
        self._rows[fid] = f

    def select(self, fid):
        self._selected = fid if fid in self._rows else None
        for key, f in self._rows.items():
            bg = theme.PURPLE["light"] if key == self._selected \
                else theme.SURFACE
            for w in f._widgets:                 # noqa: SLF001
                w.configure(background=bg)
        self.remove_btn.state(["disabled"] if self._selected is None
                              else ["!disabled"])
        if self._selected in self._rows:
            self.scroller.scroll_into_view(self._rows[self._selected])

    def _add(self):
        fid = self.new_fid.get().strip()
        if fid and self.app.add_recording(fid):
            self.new_fid.set("")
