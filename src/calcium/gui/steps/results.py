"""④ Results: what the analysis made, filtered by the sidebar selection.

"Session" shows the session-level files (summary figures, tables,
captures); a recording shows its own files with its timeline above, and
View traces opens the viewer on it.
"""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from .. import model, theme
from ..timeline import Timeline
from ..util import open_in_file_manager, open_path, reveal_path


class ResultsStep(ttk.Frame):
    title = "Results"

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.fid: str | None = None
        card = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="both", expand=True)
        head = ttk.Frame(card, style="Flat.TFrame")
        head.pack(fill="x")
        self.title_lbl = ttk.Label(head, style="CardTitle.TLabel")
        self.title_lbl.pack(side="left")
        self.view_btn = ttk.Button(head, text="View traces…",
                                   style="Orange.TButton",
                                   command=lambda: app.view_traces(self.fid))
        self.view_btn.pack(side="right")
        ttk.Button(head, text="Show in Finder" if sys.platform == "darwin"
                   else "Show in folder", style="Blue.TButton",
                   command=self._reveal).pack(side="right", padx=6)
        ttk.Button(head, text="Open", style="Teal.TButton",
                   command=self._open).pack(side="right")
        self.info = ttk.Label(card, style="CardMuted.TLabel")
        self.info.pack(anchor="w", pady=(2, 4))
        self.timeline = Timeline(card, real_row=True)

        panes = ttk.PanedWindow(card, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=(4, 0))
        self.panes = panes
        left = ttk.Frame(panes, style="Flat.TFrame")
        panes.add(left, weight=1)
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("group", foreground=theme.PURPLE["dark"],
                                font=app.fonts["bold"])
        self.tree.tag_configure("png", foreground=theme.INK)
        self.tree.tag_configure("csv", foreground=theme.TEAL["dark"])
        self.tree.tag_configure("other", foreground=theme.ORANGE["dark"])
        self.tree.bind("<<TreeviewSelect>>", self._select)
        self.tree.bind("<Double-1>", lambda e: self._open())

        self.preview = ttk.Frame(panes, padding=(6, 0, 0, 0),
                                 style="Flat.TFrame")
        panes.add(self.preview, weight=3)
        self.canvas = tk.Canvas(self.preview, background="white",
                                highlightthickness=1,
                                highlightbackground=theme.BORDER)
        self.canvas.bind("<Configure>", self._schedule_redraw)
        tframe = ttk.Frame(self.preview)
        self.table = ttk.Treeview(tframe, show="headings")
        tx = ttk.Scrollbar(tframe, orient="horizontal",
                           command=self.table.xview)
        ty = ttk.Scrollbar(tframe, orient="vertical", command=self.table.yview)
        self.table.configure(xscrollcommand=tx.set, yscrollcommand=ty.set)
        ty.pack(side="right", fill="y")
        tx.pack(side="bottom", fill="x")
        self.table.pack(fill="both", expand=True)
        self.table_frame = tframe
        self.text = ScrolledText(self.preview, wrap="none",
                                 font=(theme.MONO, 10))
        theme.style_text(self.text)
        self._shown = None
        self._paths: dict[str, Path] = {}
        self._img_path: Path | None = None
        self._img_tk = None
        self._img_after = None

    # ------------------------------------------------------------ updates
    def _cfg(self):
        return self.app.sessions.get(self.app.vars["name"].get().strip())

    def on_show(self):
        self.show_recording(self.app.selected_fid)

    def show_recording(self, fid):
        self.fid = fid
        self.refresh()

    def refresh(self):
        fid = self.fid
        self.title_lbl.configure(text=f"Results · recording {fid}" if fid
                                 else "Results · whole session")
        self.view_btn.state(["!disabled"] if fid else ["disabled"])
        if fid:
            form = self.app.collect_form()
            events, err = model.recording_events(form, fid)
            if not err and events:
                self.timeline.show(model.timeline_items(
                    events, model._default_dc(form), model._off_labels(form),
                    form["experiment_type"]),
                    real=model.real_blocks(form, fid))
            else:
                self.timeline.show(None, message="no protocol")
            self.timeline.pack(fill="x", before=self.panes, pady=(0, 4))
        else:
            self.timeline.pack_forget()

        keep = self._selected_path()
        self.tree.delete(*self.tree.get_children())
        self._paths.clear()
        cfg = self._cfg()
        if cfg is None:
            self.info.configure(text="The session is not saved yet (see "
                                     "Plan).")
            self._show(None)
            return
        groups = model.group_result_files(cfg.out_dir, cfg.file_ids)
        if fid:
            groups = [(t, fs) for t, fs in groups
                      if model.file_id_of_group(t) == fid]
        else:
            groups = [(t, fs) for t, fs in groups
                      if model.file_id_of_group(t) is None]
        n = sum(len(fs) for _, fs in groups)
        self.info.configure(
            text=f"{cfg.out_dir}  ({n} files)" if n else
            f"No results yet in {cfg.out_dir}: run the analysis (Analyse).")
        select = None
        for title, files in groups:
            gid = self.tree.insert("", "end", text=f"{title}  ({len(files)})",
                                   open=True, tags=("group",))
            for p in files:
                kind = p.suffix.lower().lstrip(".")
                iid = self.tree.insert(gid, "end", text=p.name, tags=(
                    kind if kind in ("png", "csv") else "other",))
                self._paths[iid] = p
                if keep is not None and p == keep:
                    select = iid
        if select is None and self._paths:
            select = next(iter(self._paths))
        if select is not None:
            self.tree.see(select)
            self.tree.selection_set(select)
        else:
            self._show(None)

    # ------------------------------------------------------------ preview
    def _selected_path(self):
        sel = self.tree.selection()
        return self._paths.get(sel[0]) if sel else None

    def _select(self, _evt=None):
        self._show(self._selected_path())

    def _show_widget(self, widget):
        if self._shown is not widget:
            if self._shown is not None:
                self._shown.pack_forget()
            if widget is not None:
                widget.pack(fill="both", expand=True)
            self._shown = widget

    def _show(self, path):
        self._img_path = None
        if path is None or not path.exists():
            self._show_widget(None)
            return
        suffix = path.suffix.lower()
        if suffix == ".png":
            self._img_path = path
            self._show_widget(self.canvas)
            self._draw_image()
        elif suffix == ".csv":
            self._show_widget(self.table_frame)
            self._fill_table(path)
        else:
            self._show_widget(self.text)
            self.text.config(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", path.read_text(encoding="utf-8",
                                                   errors="replace"))
            self.text.config(state="disabled")

    def _schedule_redraw(self, _evt=None):
        if self._img_after is not None:
            self.after_cancel(self._img_after)
        self._img_after = self.after(120, self._draw_image)

    def _draw_image(self):
        self._img_after = None
        c = self.canvas
        c.delete("all")
        if self._img_path is None:
            return
        from PIL import Image, ImageTk
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        try:
            with Image.open(self._img_path) as im:
                im = im.convert("RGB")
                im.thumbnail((w - 8, h - 8), Image.LANCZOS)
                self._img_tk = ImageTk.PhotoImage(im)
        except OSError as e:
            c.create_text(w // 2, h // 2, text=f"Cannot show image: {e}")
            return
        c.create_image(w // 2, h // 2, image=self._img_tk, anchor="center")

    def _fill_table(self, path):
        t = self.table
        t.delete(*t.get_children())
        header, rows, total = model.read_csv_preview(path)
        cols = [f"c{i}" for i in range(len(header))]
        t.configure(columns=cols)
        for col, name in zip(cols, header):
            t.heading(col, text=name)
            t.column(col, width=max(70, min(220, 9 * len(name))),
                     stretch=False, anchor="e")
        t.tag_configure("odd", background="#F6EEF8")
        for i, row in enumerate(rows):
            t.insert("", "end", values=row, tags=("odd",) if i % 2 else ())
        if total > len(rows):
            t.insert("", "end", values=[f"… {total - len(rows)} more rows "
                                        f"(Open to see all)"])

    def _open(self):
        path = self._selected_path()
        if path is not None:
            open_path(path)

    def _reveal(self):
        path = self._selected_path()
        cfg = self._cfg()
        if path is not None:
            reveal_path(path)
        elif cfg is not None:
            open_in_file_manager(Path(cfg.out_dir))
