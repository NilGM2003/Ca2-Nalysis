"""① Plan: the session setup and the selected recording's protocol.

The setup card holds what applies to every recording (data folder, dye,
experiment type, generator carrier/load). Below it the selected recording:
its protocol as a table of stimulation blocks (or every recording at
once in the overview), the checks (analysis and generator, so problems show
while planning) and its timeline.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ...config import EXPERIMENT_TYPES, FG_LOADS
from ...dyes import DYES
from ...fg.sonication import Limits
from ...scan import scan_folder
from ...workspace import fg_dir
from .. import model, theme
from ..block_table import BlockTable, OverviewGrid
from ..timeline import Timeline

CHECK_COLORS = {"ok": theme.GREEN["dark"], "warn": theme.ORANGE["dark"],
                "error": theme.RED["dark"]}
CHECK_MARKS = {"ok": "✔", "warn": "⚠", "error": "✖"}


class PlanStep(ttk.Frame):
    title = "Plan"

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.fid: str | None = None
        self.showing_plan = False
        self.overview_mode = False
        self._kind = None
        self._setup_open = True
        self._after = None
        self._build_setup()
        self._build_problems()
        self._build_recording()

    # ------------------------------------------------------------- setup
    def _build_setup(self):
        v = self.app.vars
        card = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="x")
        head = ttk.Frame(card, style="Flat.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text="Session setup", style="CardSection.TLabel").pack(
            side="left")
        self.name_label = ttk.Label(head, style="CardMuted.TLabel")
        self.name_label.pack(side="left", padx=8)
        self.toggle_btn = ttk.Button(head, text="Collapse ▴",
                                     command=self._toggle_setup)
        self.toggle_btn.pack(side="right")
        ttk.Button(head, text="Rename…", command=self.app.rename_session).pack(
            side="right", padx=6)
        self.summary = ttk.Label(head, style="CardMuted.TLabel")

        g = self.grid_frame = ttk.Frame(card, style="Flat.TFrame",
                                        padding=(0, 8, 0, 0))
        g.pack(fill="x")
        for c in (1, 3, 5):
            g.columnconfigure(c, weight=1)

        def lab(r, c, text):
            w = ttk.Label(g, text=text, style="Card.TLabel")
            w.grid(row=r, column=c, sticky="w", padx=(0 if c == 0 else 14, 6),
                   pady=3)
            return w

        lab(0, 0, "Data folder")
        folder = ttk.Frame(g, style="Flat.TFrame")
        folder.grid(row=0, column=1, columnspan=5, sticky="we")
        folder.columnconfigure(0, weight=1)
        ttk.Entry(folder, textvariable=v["data_dir"]).grid(
            row=0, column=0, sticky="we")
        ttk.Button(folder, text="Browse…", command=self._browse).grid(
            row=0, column=1, padx=4)
        ttk.Button(folder, text="Scan", style="Teal.TButton",
                   command=self._scan).grid(row=0, column=2)

        lab(1, 0, "Experiment type")
        etype = ttk.Combobox(g, textvariable=v["experiment_type"],
                             values=list(EXPERIMENT_TYPES), state="readonly",
                             width=10)
        etype.grid(row=1, column=1, sticky="we")
        lab(1, 2, "Dye")
        ttk.Combobox(g, textvariable=v["dye"], values=list(DYES),
                     state="readonly", width=10).grid(row=1, column=3,
                                                      sticky="we")
        lab(1, 4, "File name prefix")
        ttk.Entry(g, textvariable=v["file_prefix"], width=12).grid(
            row=1, column=5, sticky="we")
        lab(2, 0, "'Off' labels")
        ttk.Entry(g, textvariable=v["off_labels"], width=12).grid(
            row=2, column=1, sticky="we")
        # Only shown when a label states no duty cycle (e.g. "3V"): then
        # this is the duty cycle the analysis and the generator use for it.
        self.dc_widgets = (
            lab(2, 2, "Default duty cycle (%)"),
            ttk.Entry(g, textvariable=v["default_dc"], width=8))
        self.dc_widgets[1].grid(row=2, column=3, sticky="we")

        self.gen_row = tk.Frame(g, background=theme.BG, padx=8, pady=5)
        self.gen_row.grid(row=3, column=0, columnspan=6, sticky="we",
                          pady=(6, 0))
        gr = self.gen_row
        tk.Label(gr, text="Generator", background=theme.BG,
                 foreground=theme.TEAL["dark"],
                 font=self.app.fonts["bold"]).pack(side="left")
        tk.Label(gr, text="   Carrier (kHz)", background=theme.BG,
                 foreground=theme.INK).pack(side="left")
        ttk.Entry(gr, textvariable=v["fg_carrier_khz"], width=7).pack(
            side="left", padx=4)
        tk.Label(gr, text="   CH1 load", background=theme.BG,
                 foreground=theme.INK).pack(side="left")
        ttk.Combobox(gr, textvariable=v["fg_load"], values=list(FG_LOADS),
                     state="readonly", width=6).pack(side="left", padx=4)
        tk.Label(gr, text="   Vpp, PRF and duty cycle come from each label",
                 background=theme.BG, foreground=theme.MUTED).pack(
            side="left")

    def _toggle_setup(self):
        self._setup_open = not self._setup_open
        if self._setup_open:
            self.summary.pack_forget()
            self.grid_frame.pack(fill="x")
            self.toggle_btn.configure(text="Collapse ▴")
        else:
            self.grid_frame.pack_forget()
            self.summary.pack(side="left", padx=8)
            self.toggle_btn.configure(text="Edit ▾")
        self._update_summary()

    def _update_summary(self):
        v = self.app.vars
        parts = [v["experiment_type"].get().upper(), v["dye"].get()]
        if v["experiment_type"].get() == "lifu":
            parts.append(f"{v['fg_carrier_khz'].get()} kHz")
        parts.append(v["data_dir"].get() or "no data folder")
        self.summary.configure(text="  ·  ".join(parts))
        self.name_label.configure(text=f"session {v['name'].get()}")

    def _browse(self):
        start = self.app.vars["data_dir"].get()
        path = filedialog.askdirectory(title="Choose the data folder",
                                       initialdir=start or None)
        if path:
            self.app.vars["data_dir"].set(path)
            self._scan()

    def _scan(self):
        folder = self.app.vars["data_dir"].get().strip()
        if not folder:
            messagebox.showinfo("Scan", "Choose the data folder first.")
            return
        try:
            result = scan_folder(folder)
        except (NotADirectoryError, OSError) as e:
            messagebox.showinfo("Scan", f"{e}\n\nWhile planning the folder "
                                        f"may not exist yet: add the "
                                        f"recordings by hand in the sidebar.")
            return
        form = self.app.collect_form()
        for msg in model.apply_scan(form, result):
            self.app.log(msg)
        self.app.set_form(form, keep_selection=True)
        self.app.changed()

    # ----------------------------------------------------------- problems
    def _build_problems(self):
        self.problems = tk.Label(self, justify="left", anchor="w",
                                 background=theme.RED["light"],
                                 foreground=theme.RED["dark"], padx=10, pady=6)

    def set_problems(self, problems):
        if problems:
            shown = problems[:6] + ([f"… {len(problems) - 6} more"]
                                    if len(problems) > 6 else [])
            self.problems.configure(
                text="Not saved yet — fix these and it saves by itself:\n"
                     + "\n".join("• " + p for p in shown))
            self.problems.pack(fill="x", pady=(8, 0), after=self.setup_card())
        else:
            self.problems.pack_forget()

    def setup_card(self):
        return self.winfo_children()[0]

    # ---------------------------------------------------------- recording
    def _build_recording(self):
        card = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="both", expand=True, pady=(8, 0))
        head = ttk.Frame(card, style="Flat.TFrame")
        head.pack(fill="x")
        self.rec_title = ttk.Label(head, style="CardTitle.TLabel")
        self.rec_title.pack(side="left")
        self.rec_sub = ttk.Label(head, style="CardMuted.TLabel")
        self.rec_sub.pack(side="left", padx=10)
        self.copy_btn = ttk.Button(head, text="Copy protocol to all "
                                              "recordings",
                                   command=self._copy_to_all)
        self.copy_btn.pack(side="right")
        self.mode_btn = ttk.Button(head, text="All recordings ▦",
                                   command=self._toggle_overview)
        self.plan_btn = ttk.Button(head, text="Show plan",
                                   command=self._toggle_plan)
        self.overview = OverviewGrid(card, on_edit=self._on_overview_edit,
                                     on_select=self._open_from_overview)

        self.placeholder = ttk.Label(
            card, style="CardMuted.TLabel",
            text="Select a recording in the sidebar to plan its protocol, "
                 "or add one (＋ Add recording).")
        body = self.rec_body = ttk.Frame(card, style="Flat.TFrame")
        self.banner = tk.Label(body, anchor="w", justify="left",
                               background=theme.PURPLE["light"],
                               foreground=theme.PURPLE["dark"], padx=8, pady=4)
        row = ttk.Frame(body, style="Flat.TFrame")
        row.pack(fill="both", expand=True, pady=(8, 0))
        row.columnconfigure(0, weight=3)
        row.columnconfigure(1, weight=2)
        row.rowconfigure(0, weight=1)
        ed = ttk.Frame(row, style="Flat.TFrame")
        ed.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.table = BlockTable(ed, on_change=self._on_table_change)
        self.table.pack(fill="both", expand=True)
        self.checks = ttk.Frame(row, style="Flat.TFrame")
        self.checks.grid(row=0, column=1, sticky="nsew")

        ttk.Label(body, style="CardMuted.TLabel",
                  text="Timeline · minutes after Start (= AQUACOSMOS start) · "
                       "the figures' duty cycle × PRF colours · green row: "
                       "real times of the last sonication",
                  wraplength=640, justify="left").pack(
            anchor="w", pady=(10, 2))
        self.timeline = Timeline(body, real_row=True)
        self.timeline.pack(fill="x")

    def store(self):
        """Put the table's protocol back into the app's protocols."""
        if self.fid in self.app.protocols and not self.showing_plan:
            self.app.protocols[self.fid] = self.table.text()

    def _on_table_change(self, text):
        if self.showing_plan or self.fid not in self.app.protocols:
            return
        self.app.protocols[self.fid] = text
        if self._after is not None:
            self.after_cancel(self._after)
        self._after = self.after(300, self._derived)
        self.app.changed()

    def _on_overview_edit(self, fid, text):
        if fid in self.app.protocols:
            self.app.protocols[fid] = text
            self.app.changed()

    def _toggle_overview(self):
        self.store()
        self.overview_mode = not self.overview_mode
        self.show_recording(self.app.selected_fid)

    def _open_from_overview(self, fid):
        self.overview_mode = False
        self.app.select_recording(fid)

    def _copy_to_all(self):
        if self.fid is None:
            return
        self.store()
        n = len(self.app.file_ids) - 1
        if n and not messagebox.askokcancel(
                "Copy protocol",
                f"Replace the protocol of the other {n} recording(s) with "
                f"this one?"):
            return
        for other in self.app.file_ids:
            self.app.protocols[other] = self.app.protocols[self.fid]
        self.app.log(f"copied the protocol of recording {self.fid} to all")
        self.app.changed()

    def _toggle_plan(self):
        self.store()
        self.showing_plan = not self.showing_plan
        self._load_text()

    # ------------------------------------------------------------ updates
    def on_show(self):
        self.show_recording(self.app.selected_fid)

    def show_recording(self, fid):
        self.store()
        self.fid = fid if fid in self.app.file_ids else None
        self.showing_plan = False
        for b in (self.copy_btn, self.mode_btn, self.plan_btn):
            b.pack_forget()
        if not self.app.file_ids:
            self.overview_mode = False
        if self.overview_mode:
            # the table is not shown: nothing of it may be stored back over
            # what the overview edits
            self.fid = None
            self.placeholder.pack_forget()
            self.rec_body.pack_forget()
            self.mode_btn.pack(side="right", padx=6)
            self.mode_btn.configure(text="Back to the recording")
            self.rec_title.configure(text="All recordings")
            self.rec_sub.configure(text="● sonicated: its protocol holds the "
                                        "real times")
            self._load_overview()
            self.overview.pack(fill="both", expand=True, pady=(8, 0))
            self.refresh()
            return
        self.overview.pack_forget()
        self.mode_btn.configure(text="All recordings ▦")
        if self.fid is None:
            self.rec_title.configure(text="Recordings")
            self.rec_sub.configure(text="")
            self.rec_body.pack_forget()
            if self.app.file_ids:
                self.mode_btn.pack(side="right", padx=6)
            self.placeholder.pack(anchor="w", pady=12)
        else:
            self.placeholder.pack_forget()
            self.copy_btn.pack(side="right")
            self.mode_btn.pack(side="right", padx=6)
            self.rec_body.pack(fill="both", expand=True)
            self.rec_title.configure(text=f"Recording {self.fid}")
            self._load_text()
        self.refresh()

    def _load_overview(self):
        form = self.app.collect_form()
        self._kind = form["experiment_type"]
        sonicated = set(self.app.passthrough["planned_protocol"])
        self.overview.load(self.app.file_ids, self.app.protocols,
                           form["experiment_type"], model._off_labels(form),
                           sonicated)

    def _load_text(self):
        planned = self.app.passthrough["planned_protocol"].get(self.fid)
        if planned is not None:
            self.plan_btn.configure(text="Show real times" if self.showing_plan
                                    else "Show plan")
            self.plan_btn.pack(side="right", padx=6)
        else:
            self.plan_btn.pack_forget()
            self.showing_plan = False
        kind = self.app.vars["experiment_type"].get()
        off = model._off_labels({"off_labels": self.app.vars["off_labels"].get()})
        self._kind = kind
        if self.showing_plan:
            self.table.load(model.protocol_to_text(planned), kind, off,
                            readonly=True)
            self.banner.configure(text="The original plan (read-only). It is "
                                       "what Sonicate runs again; the analysis "
                                       "uses the real times.")
            self.banner.pack(fill="x", before=self.rec_body.winfo_children()[1])
        else:
            self.table.load(self.app.protocols.get(self.fid, ""), kind, off)
            if planned is not None:
                self.banner.configure(text="Sonicated: this protocol holds "
                                           "the real switch times, which the "
                                           "analysis uses. 'Show plan' shows "
                                           "what was planned.")
                self.banner.pack(fill="x",
                                 before=self.rec_body.winfo_children()[1])
            else:
                self.banner.pack_forget()

    def refresh(self):
        """Re-derive everything shown from the app's form."""
        self._update_summary()
        lifu = self.app.vars["experiment_type"].get() == "lifu"
        if lifu:
            self.gen_row.grid()
        else:
            self.gen_row.grid_remove()
        need_dc = model.needs_default_dc(self.app.collect_form())
        for w in self.dc_widgets:
            if need_dc:
                w.grid()
            else:
                w.grid_remove()
        kind = self.app.vars["experiment_type"].get()
        if self._kind is not None and kind != self._kind:
            if self.overview_mode:
                self._load_overview()
            elif self.fid is not None:
                self._load_text()
        self._derived()

    def _derived(self):
        self._after = None
        if self.fid is None or self.overview_mode:
            return
        form = self.app.collect_form()
        st = model.recording_status(form, self.fid, self.app.workspace)
        self.rec_sub.configure(text=st["note"])
        try:
            limits = Limits.load(fg_dir(self.app.workspace) / "limits.json")
        except (OSError, ValueError):
            limits = Limits()
        for w in self.checks.winfo_children():
            w.destroy()
        ttk.Label(self.checks, text="Checks", style="CardSection.TLabel").pack(
            anchor="w")
        for level, text in model.recording_checks(form, self.fid, limits):
            tk.Label(self.checks, text=f"{CHECK_MARKS[level]} {text}",
                     foreground=CHECK_COLORS[level],
                     background=theme.SURFACE, justify="left", anchor="w",
                     wraplength=260).pack(anchor="w", fill="x", pady=1)
        events, err = (model.planned_events(form, self.fid)
                       if self.showing_plan
                       else model.recording_events(form, self.fid))
        if err:
            self.timeline.show(None, message="fix the protocol to see its "
                                             "timeline")
            return
        items = model.timeline_items(events, model._default_dc(form),
                                     model._off_labels(form),
                                     form["experiment_type"])
        self.timeline.show(items, real=model.real_blocks(form, self.fid))
