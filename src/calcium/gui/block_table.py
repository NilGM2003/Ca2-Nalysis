"""Protocol editors of ① Plan: one recording's block table, the grid of
every recording, and the "Add series" dialog.

Both editors turn their cells into the protocol text (``gui.blocks``) and
hand it back through a callback, so the session keeps its ``time, label``
form and every check works as before.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from . import theme
from .blocks import (Block, blocks_to_text, check_blocks, fields_of,
                     is_control, label_of, next_block, series, spread_values,
                     text_to_blocks)

# (key, heading, entry width) of the parameter columns
PARAMS = {"lifu": [("v", "Voltage (V)", 8), ("prf", "PRF (Hz)", 8),
                   ("dc", "DC (%)", 6)],
          "chemical": [("name", "Condition", 16), ("conc", "Concentration", 10)]}
SHORT = {"start": "Start", "stop": "Stop", "v": "V", "prf": "PRF",
         "dc": "DC", "name": "Condition", "conc": "Conc.",
         "until": "Analyse until"}
TABLE_HINT = ("Times in mm.ss (5.30 = 5 min 30 s).  Empty stop: on until the "
              "next block.  Analyse until: later blocks are controls "
              "(delivered, drawn greyed out, not analysed).")

_styled = False


def _styles():
    global _styled
    if _styled:
        return
    _styled = True
    st = ttk.Style()
    st.configure("Bad.TEntry", fieldbackground=theme.RED["light"],
                 foreground=theme.RED["dark"])
    st.configure("Control.TEntry", foreground=theme.MUTED)
    st.configure("Fill.TButton", padding=(2, 0))


def _off_label(off_labels) -> str:
    off = list(off_labels) or ["STOP"]
    return "STOP" if "STOP" in off else sorted(off)[0]


def _param_keys(kind, fields):
    """Parameter cells of a row: the kind's columns, or one free label."""
    return ["label"] if "label" in fields else [k for k, _, _ in PARAMS[kind]]


# ====================================================== single recording
class BlockTable(ttk.Frame):
    """One recording's protocol: a row per stimulation block."""

    def __init__(self, parent, on_change):
        super().__init__(parent, style="Flat.TFrame")
        _styles()
        self.on_change = on_change
        self.kind = "lifu"
        self.off_label = "STOP"
        self.readonly = False
        self.blocks: list[Block] = []
        self.fields: list[dict] = []
        self.cells: dict[tuple[int, str], ttk.Entry] = {}
        self.row_labels: list[tk.Label] = []
        self._loading = False

        self.scroller = theme.ScrollFrame(self, background=theme.SURFACE,
                                          body_style="Flat.TFrame",
                                          min_height=180)
        self.scroller.pack(fill="both", expand=True)
        self.grid_frame = self.scroller.body

        foot = self.foot = ttk.Frame(self, style="Flat.TFrame")
        foot.pack(fill="x", pady=(6, 0))
        ttk.Label(foot, text="Analyse until", style="Card.TLabel").pack(
            side="left")
        self.until = tk.StringVar()
        self.until_entry = ttk.Entry(foot, textvariable=self.until, width=7)
        self.until_entry.pack(side="left", padx=(6, 4))
        ttk.Label(foot, text="(empty: everything)",
                  style="CardMuted.TLabel").pack(side="left")
        self.until.trace_add("write", lambda *_: self._edited())
        self.series_btn = ttk.Button(foot, text="Add series…",
                                     command=self.add_series)
        self.series_btn.pack(side="right")
        self.add_btn = ttk.Button(foot, text="＋ Add block",
                                  style="Teal.TButton", command=self.add_block)
        self.add_btn.pack(side="right", padx=6)
        ttk.Label(self, text=TABLE_HINT, style="CardMuted.TLabel",
                  wraplength=520, justify="left").pack(anchor="w",
                                                       pady=(4, 0))

    # ---------------------------------------------------------- content
    def load(self, text, kind, off_labels, readonly=False):
        self.kind = kind if kind in PARAMS else "lifu"
        self.off_label = _off_label(off_labels)
        self.blocks, until = text_to_blocks(text or "", off_labels)
        self.fields = [fields_of(b.label, self.kind) for b in self.blocks]
        self.readonly = readonly
        self._loading = True
        try:
            self.until.set(until)
        finally:
            self._loading = False
        state = ["disabled"] if readonly else ["!disabled"]
        for w in (self.until_entry, self.add_btn, self.series_btn):
            w.state(state)
        self._render()

    def text(self) -> str:
        return blocks_to_text(self.blocks, self.until.get(), self.off_label)

    def _render(self):
        g = self.grid_frame
        for w in g.winfo_children():
            w.destroy()
        self.cells.clear()
        self.row_labels = []
        params = PARAMS[self.kind]
        heads = ["#", "Start", "Stop"] + [h for _, h, _ in params]
        for c, h in enumerate(heads):
            ttk.Label(g, text=h, style="CardSection.TLabel").grid(
                row=0, column=c, sticky="w", padx=2)
        ncol = len(heads)
        if not self.blocks:
            ttk.Label(g, style="CardMuted.TLabel",
                      text="No stimulation yet: ＋ Add block or Add series…"
                      ).grid(row=1, column=0, columnspan=ncol, sticky="w",
                             pady=6)
        self._loading = True
        try:
            for i, (b, f) in enumerate(zip(self.blocks, self.fields)):
                r = i + 1
                lab = tk.Label(g, text=str(i + 1), background=theme.SURFACE,
                               foreground=theme.PURPLE["dark"], width=7,
                               anchor="w")
                lab.grid(row=r, column=0, sticky="w")
                self.row_labels.append(lab)
                self._cell(i, "start", b.start, 1, 7)
                self._cell(i, "stop", b.stop, 2, 7)
                keys = _param_keys(self.kind, f)
                if keys == ["label"]:
                    self._cell(i, "label", f["label"], 3, 20,
                               colspan=len(params))
                else:
                    for c, (k, _, w) in enumerate(params, start=3):
                        self._cell(i, k, f.get(k, ""), c, w)
                if not self.readonly:
                    tk.Button(g, text="✕", relief="flat", takefocus=0,
                              background=theme.SURFACE,
                              foreground=theme.RED["mid"],
                              highlightthickness=0, borderwidth=0,
                              command=lambda k=i: self.delete_block(k)).grid(
                        row=r, column=ncol, padx=4)
        finally:
            self._loading = False
        self._mark()

    def _cell(self, i, key, value, col, width, colspan=1):
        var = tk.StringVar(value=value)
        e = ttk.Entry(self.grid_frame, textvariable=var, width=width)
        e.grid(row=i + 1, column=col, columnspan=colspan, sticky="we",
               padx=2, pady=1)
        var.trace_add("write", lambda *_: self._set(i, key, var.get()))
        e.bind("<Return>", lambda ev: self._enter(ev, i, key))
        if self.readonly:
            e.state(["disabled"])
        self.cells[(i, key)] = e

    def _set(self, i, key, value):
        if self._loading:
            return
        b = self.blocks[i]
        if key in ("start", "stop"):
            setattr(b, key, value)
        else:
            self.fields[i][key] = value
            b.label = label_of(self.fields[i], self.kind)
        self._edited()

    def _edited(self):
        if self._loading or self.readonly:
            return
        self._mark()
        self.on_change(self.text())

    def _mark(self):
        until = self.until.get()
        bad = check_blocks(self.blocks, until)
        for (i, key), e in self.cells.items():
            if (i, key) in bad:
                e.configure(style="Bad.TEntry")
            elif is_control(self.blocks[i], until):
                e.configure(style="Control.TEntry")
            else:
                e.configure(style="TEntry")
        for i, lab in enumerate(self.row_labels):
            ctl = is_control(self.blocks[i], until)
            lab.configure(text=f"{i + 1} control" if ctl else str(i + 1),
                          foreground=theme.MUTED if ctl
                          else theme.PURPLE["dark"])
        self.until_entry.configure(
            style="Bad.TEntry" if (-1, "until") in bad else "TEntry")

    def _enter(self, ev, i, key):
        last_key = list(k for (r, k) in self.cells if r == i)[-1]
        if i == len(self.blocks) - 1 and key == last_key and not self.readonly:
            self.add_block()
        else:
            ev.widget.tk_focusNext().focus_set()
        return "break"

    # ---------------------------------------------------------- actions
    def add_block(self):
        b = next_block(self.blocks)
        self.blocks.append(b)
        self.fields.append(fields_of(b.label, self.kind)
                           if b.label else
                           {k: "" for k, _, _ in PARAMS[self.kind]})
        self._render()
        self._edited()
        e = self.cells.get((len(self.blocks) - 1, "start"))
        if e is not None:
            e.focus_set()
            self.scroller.scroll_into_view(e)

    def delete_block(self, i):
        del self.blocks[i]
        del self.fields[i]
        self._render()
        self._edited()

    def add_series(self):
        template = self.fields[-1] if self.fields else {}
        start = next_block(self.blocks).start if self.blocks else "2"
        dlg = SeriesDialog(self, self.kind, start, template)
        if dlg.result is None:
            return
        new, replace = dlg.result
        if replace:
            self.blocks, self.fields = [], []
        self.blocks += new
        self.fields += [fields_of(b.label, self.kind) for b in new]
        self._render()
        self._edited()


# ============================================================ the series
class SeriesDialog(tk.Toplevel):
    """Ask for n blocks, evenly spaced; each parameter can be a list."""

    def __init__(self, parent, kind, start, template):
        super().__init__(parent)
        self.withdraw()
        self.title("Add series")
        self.configure(background=theme.BG)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.kind = kind
        self.result = None
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        self.vars = {}
        rows = [("start", "First start (mm.ss)", start),
                ("on", "On for (seconds)", "30"),
                ("every", "One every (mm.ss)", "2"),
                ("n", "Number of blocks", "3")]
        rows += [(k, h, template.get(k, "")) for k, h, _ in PARAMS[kind]]
        for r, (k, h, v) in enumerate(rows):
            ttk.Label(f, text=h).grid(row=r, column=0, sticky="w", pady=2)
            self.vars[k] = tk.StringVar(value=v)
            ttk.Entry(f, textvariable=self.vars[k], width=14).grid(
                row=r, column=1, sticky="we", padx=(8, 0), pady=2)
        r = len(rows)
        ttk.Label(f, style="Muted.TLabel", justify="left",
                  text="A parameter can change from block to block:\n"
                       "2,3,4,5   ·   2-6:1 (2 to 6 in steps of 1)   ·   "
                       "2,3 x2 (2,2,3,3)").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(6, 4))
        self.replace = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Replace the existing blocks",
                        variable=self.replace).grid(
            row=r + 1, column=0, columnspan=2, sticky="w")
        bar = ttk.Frame(f)
        bar.grid(row=r + 2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Add", style="Teal.TButton",
                   command=self._ok).pack(side="right", padx=6)
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.deiconify()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        v = {k: var.get().strip() for k, var in self.vars.items()}
        try:
            n = int(v["n"])
            per = {k: (spread_values(v[k], n) if v[k] else [""] * n)
                   for k, _, _ in PARAMS[self.kind]}
            labels = [label_of({k: per[k][i] for k in per}, self.kind)
                      for i in range(n)]
            if not all(labels):
                raise ValueError("fill in the parameters")
            new = series(v["start"], float(v["on"]), v["every"], n, labels)
        except ValueError as e:
            messagebox.showerror("Add series", str(e), parent=self)
            return
        self.result = (new, self.replace.get())
        self.destroy()


# ======================================================= every recording
class OverviewGrid(ttk.Frame):
    """Every recording of the session on one row, its blocks side by side.

    ``on_edit(fid, text)`` gets a recording's new protocol text;
    ``on_select(fid)`` is called when a recording's name is clicked.
    """

    def __init__(self, parent, on_edit, on_select):
        super().__init__(parent, style="Flat.TFrame")
        _styles()
        self.on_edit = on_edit
        self.on_select = on_select
        self.kind = "lifu"
        self.off_label = "STOP"
        self.fids: list[str] = []
        self.blocks: dict[str, list[Block]] = {}
        self.fields: dict[str, list[dict]] = {}
        self.until: dict[str, str] = {}
        self.vars: dict[tuple, tk.StringVar] = {}
        self.cells: dict[tuple, ttk.Entry] = {}
        self.nblocks = 1
        self._loading = False

        bar = ttk.Frame(self, style="Flat.TFrame")
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, style="CardMuted.TLabel",
                  text="Click a column's ▾ to fill it for every recording "
                       "(e.g. 2,2,3,3,4 or 2-6:1). Click a recording to "
                       "open it.").pack(side="left")
        ttk.Button(bar, text="＋ Block column",
                   command=self._add_column).pack(side="right")
        self.scroller = theme.ScrollFrame(self, background=theme.SURFACE,
                                          body_style="Flat.TFrame",
                                          fit_width=False)
        self.scroller.pack(fill="both", expand=True)
        self.grid_frame = self.scroller.body

    def _cols(self):
        return [("start", 6), ("stop", 6)] + [
            (k, max(5, w - 3)) for k, _, w in PARAMS[self.kind]]

    def load(self, fids, texts, kind, off_labels, sonicated=()):
        self.kind = kind if kind in PARAMS else "lifu"
        off = list(off_labels)
        self.off_label = _off_label(off)
        self.fids = list(fids)
        self.sonicated = set(sonicated)
        for fid in self.fids:
            bl, until = text_to_blocks(texts.get(fid, "") or "", off)
            self.blocks[fid] = bl
            self.fields[fid] = [fields_of(b.label, self.kind) for b in bl]
            self.until[fid] = until
        self.nblocks = max([len(self.blocks[f]) for f in self.fids] + [1])
        self._render()

    def _render(self):
        g = self.grid_frame
        for w in g.winfo_children():
            w.destroy()
        self.vars.clear()
        self.cells.clear()
        cols = self._cols()
        ttk.Label(g, text="Recording", style="CardSection.TLabel").grid(
            row=0, column=0, rowspan=2, sticky="sw", padx=(0, 8))
        c = 1
        for k in range(self.nblocks):
            fam = theme.FAMILY["teal" if k % 2 == 0 else "purple"]
            tk.Label(g, text=f"Block {k + 1}", background=fam["light"],
                     foreground=fam["dark"],
                     font=("TkDefaultFont", 11, "bold")).grid(
                row=0, column=c, columnspan=len(cols), sticky="we",
                padx=(6, 0))
            for key, _w in cols:
                self._head(c, k, key)
                c += 1
        until_col = c
        self._head(until_col, None, "until")
        self._loading = True
        try:
            for r, fid in enumerate(self.fids, start=2):
                name = tk.Label(g, text=fid, background=theme.SURFACE,
                                foreground=theme.PURPLE["dark"],
                                cursor="hand2", anchor="w",
                                font=("TkDefaultFont", 12, "bold"))
                name.grid(row=r, column=0, sticky="w", padx=(0, 8))
                name.bind("<Button-1>", lambda _e, f=fid: self.on_select(f))
                if fid in self.sonicated:
                    name.configure(text=f"{fid}  ●")
                c = 1
                for k in range(self.nblocks):
                    for key, w in cols:
                        self._cell(fid, k, key, r, c, w)
                        c += 1
                self._cell(fid, None, "until", r, until_col, 7)
        finally:
            self._loading = False
        for fid in self.fids:
            self._mark(fid)

    def _head(self, col, k, key):
        b = ttk.Button(self.grid_frame, text=f"{SHORT[key]} ▾",
                       style="Fill.TButton",
                       command=lambda: self._fill(k, key))
        b.grid(row=1, column=col, sticky="we",
               padx=(6 if key == "start" or key == "until" else 1, 1))

    def _value(self, fid, k, key):
        if key == "until":
            return self.until[fid]
        bl = self.blocks[fid]
        if k >= len(bl):
            return ""
        if key in ("start", "stop"):
            return getattr(bl[k], key)
        f = self.fields[fid][k]
        if "label" in f:
            return f["label"] if key == PARAMS[self.kind][0][0] else ""
        return f.get(key, "")

    def _cell(self, fid, k, key, r, c, w):
        var = tk.StringVar(value=self._value(fid, k, key))
        e = ttk.Entry(self.grid_frame, textvariable=var, width=w)
        e.grid(row=r, column=c, sticky="we", pady=1,
               padx=(6 if key in ("start", "until") else 1, 1))
        var.trace_add("write", lambda *_: self._set(fid, k, key, var.get()))
        e.bind("<Return>", lambda ev: (ev.widget.tk_focusNext().focus_set(),
                                       "break")[1])
        if (k is not None and k < len(self.fields[fid])
                and "label" in self.fields[fid][k]
                and key in [p for p, _, _ in PARAMS[self.kind]][1:]):
            e.state(["disabled"])          # a free-text label: one cell
        self.vars[(fid, k, key)] = var
        self.cells[(fid, k, key)] = e

    def _ensure(self, fid, k, editing=None):
        """Make sure ``fid`` has a block ``k``: new ones copy the block of
        the recording above (or follow the previous block)."""
        bl, fl = self.blocks[fid], self.fields[fid]
        i = self.fids.index(fid)
        while len(bl) <= k:
            j = len(bl)
            tmpl = None
            for other in reversed(self.fids[:i]):
                if len(self.blocks[other]) > j:
                    tmpl = self.blocks[other][j]
                    break
            if tmpl is not None:
                nb = Block(tmpl.start, tmpl.stop, tmpl.label)
            else:
                nb = next_block(bl)
            bl.append(nb)
            fl.append(fields_of(nb.label, self.kind) if nb.label
                      else {p: "" for p, _, _ in PARAMS[self.kind]})
            self._show_block(fid, j, editing)

    def _show_block(self, fid, k, skip=None):
        self._loading = True
        try:
            for key, _w in self._cols():
                if key == skip:
                    continue
                var = self.vars.get((fid, k, key))
                if var is not None:
                    var.set(self._value(fid, k, key))
        finally:
            self._loading = False

    def _apply(self, fid, k, key, value):
        if key == "until":
            self.until[fid] = value
            return
        self._ensure(fid, k, editing=key)
        b, f = self.blocks[fid][k], self.fields[fid][k]
        if key in ("start", "stop"):
            setattr(b, key, value)
        elif "label" in f:
            if key != PARAMS[self.kind][0][0]:
                return                  # a free-text label has one cell
            f["label"] = value
            b.label = label_of(f, self.kind)
        else:
            f[key] = value
            b.label = label_of(f, self.kind)

    def _emit(self, fid):
        self._mark(fid)
        self.on_edit(fid, blocks_to_text(self.blocks[fid], self.until[fid],
                                         self.off_label))

    def _set(self, fid, k, key, value):
        if self._loading:
            return
        self._apply(fid, k, key, value)
        self._emit(fid)

    def _fill(self, k, key):
        where = "" if k is None else f" of block {k + 1}"
        spec = simpledialog.askstring(
            "Fill column",
            f"{SHORT[key]}{where} for the {len(self.fids)} recordings, top "
            f"to bottom:\n2,3,4,5   ·   2-6:1   ·   2,3 x2 (= 2,2,3,3)\n"
            f"(a shorter list repeats)", parent=self)
        if not spec:
            return
        try:
            values = spread_values(spec, len(self.fids))
        except ValueError as e:
            messagebox.showerror("Fill column", str(e), parent=self)
            return
        for fid, value in zip(self.fids, values):
            self._apply(fid, k, key, value)
            self._loading = True
            try:
                self.vars[(fid, k, key)].set(self._value(fid, k, key))
            finally:
                self._loading = False
            self._emit(fid)

    def _add_column(self):
        self.nblocks += 1
        self._render()

    def _mark(self, fid):
        bl, until = self.blocks[fid], self.until[fid]
        bad = check_blocks(bl, until)
        for key, _w in self._cols():
            for k in range(self.nblocks):
                e = self.cells.get((fid, k, key))
                if e is None:
                    continue
                if (k, key) in bad:
                    e.configure(style="Bad.TEntry")
                elif k < len(bl) and is_control(bl[k], until):
                    e.configure(style="Control.TEntry")
                else:
                    e.configure(style="TEntry")
        e = self.cells.get((fid, None, "until"))
        if e is not None:
            e.configure(style="Bad.TEntry" if (-1, "until") in bad
                        else "TEntry")
