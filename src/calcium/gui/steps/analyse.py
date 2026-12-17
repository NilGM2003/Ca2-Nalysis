"""③ Analyse: what to produce, the analysis settings, and Run analysis.

Recordings without TIFs yet are skipped by the analysis (a banner says
which). Edit ROIs works on the recording selected in the sidebar.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...dff import BASELINE_METHODS
from ...outputs import applicable_keys, default_keys, specs_for
from .. import model, theme

RUN_TEXT = "▶  Run analysis"
RUNNING_TEXT = "Running…"

# (title, colour family, [(label, key, kind)], note); kind: entry | check |
# baseline. Groups start closed except the first.
SECTIONS = [
    ("Responders", "orange", [
        ("Min ΔF/F₀", "resp_dff", "entry"),
        ("k (× baseline SD)", "resp_k", "entry"),
        ("Min frames above threshold", "resp_min_frames", "entry"),
        ("Raw-rise window before the stimulation (s)", "resp_pre_s", "entry"),
        ("Max rise time (s, 0 = off)", "resp_rise_s", "entry"),
        ("AUC time after the peak (s, 0 = whole window)", "auc_post_peak_s",
         "entry"),
        ("Analysis window after the stimulation (s)", "resp_post_s", "entry"),
     ], "A responder stays above max(k·SD, min ΔF/F₀) for the min frames, "
        "its raw signal rises by the min ΔF/F₀ over the raw-rise window, and "
        "ΔF/F₀ climbs by the threshold within the max rise time (slow "
        "baseline drift does not count). Peak, time to peak and AUC describe "
        "a responder's first activation; the AUC ends the set time after its "
        "peak. "
        "Metrics cover each stimulation plus the window after it (late "
        "responders), up to the next baseline window."),
    ("Baseline / photobleaching", "teal", [
        ("Detrend photobleaching", "detrend", "check"),
        ("Detrend window (s)", "detrend_sec", "entry"),
        ("Detrend percentile", "detrend_pct", "entry"),
        ("Baseline (LIFU)", "baseline_method", "baseline"),
        ("Per-epoch baseline window (s)", "baseline_window_s", "entry"),
     ], "'rolling' = low percentile over the detrend window; 'epoch' = "
        "median of the window before each stimulation (never looks ahead). "
        "For Fura-2 the ratio mostly cancels photobleaching: you may untick "
        "Detrend."),
    ("Segmentation", "blue", [
        ("Min cell area (px)", "min_area", "entry"),
        ("Max cell area (px)", "max_area", "entry"),
     ], "Only for Otsu masks; hand-corrected masks (Edit ROIs) are used as "
        "they are."),
    ("Data", "purple", [
        ("Truncate (recording: minutes, …)", "truncate", "entry"),
        ("Leave recordings out of the summary figures", "dose_exclude_files",
         "entry"),
        ("Leave doses out", "dose_exclude_dose", "entry"),
     ], "e.g. truncate '6: 27' crops recording 6 at minute 27."),
    ("Figures (LIFU)", "green", [
        ("Dose unit", "dose_unit", "entry"),
        ("Axis label", "dose_label", "entry"),
     ], "Used when the labels state no PRF. Each run writes settings.json "
        "to the results folder: everything that decided the results."),
]


class AnalyseStep(ttk.Frame):
    title = "Analyse"

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._open = {SECTIONS[0][0]}
        self.banner = tk.Label(self, anchor="w", justify="left",
                               background=theme.ORANGE["light"],
                               foreground=theme.ORANGE["dark"], padx=10,
                               pady=6)
        cols = ttk.Frame(self)
        cols.pack(fill="both", expand=True)
        self.cols = cols
        cols.columnconfigure(0, weight=1, uniform="c")
        cols.columnconfigure(1, weight=1, uniform="c")
        cols.rowconfigure(0, weight=1)

        left = ttk.Frame(cols, style="Card.TFrame", padding=(12, 8))
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ttk.Label(left, text="What to produce", style="CardSection.TLabel"
                  ).pack(anchor="w")
        head = ttk.Frame(left, style="Flat.TFrame")
        head.pack(fill="x", pady=(4, 0))
        ttk.Button(head, text="Default", command=self._set_default).pack(
            side="left")
        ttk.Button(head, text="All", style="Teal.TButton",
                   command=lambda: self._set_all(True)).pack(side="left",
                                                             padx=4)
        ttk.Button(head, text="Clear", style="Red.TButton",
                   command=lambda: self._set_all(False)).pack(side="left")
        sc = theme.ScrollFrame(left, background=theme.SURFACE,
                               body_style="Flat.TFrame", style="Flat.TFrame")
        sc.pack(fill="both", expand=True, pady=(6, 0))
        self.outputs = sc.body

        right = ttk.Frame(cols, style="Card.TFrame", padding=(12, 8))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ttk.Label(right, text="Settings", style="CardSection.TLabel").pack(
            anchor="w")
        sc = theme.ScrollFrame(right, background=theme.SURFACE,
                               body_style="Flat.TFrame", style="Flat.TFrame")
        sc.pack(fill="both", expand=True, pady=(6, 0))
        self.settings = sc.body

        actions = ttk.Frame(self, padding=(0, 10, 0, 0))
        actions.pack(fill="x")
        self.run_btn = ttk.Button(actions, text=RUN_TEXT, style="Run.TButton",
                                  command=app.run_analysis)
        self.run_btn.pack(side="left")
        self.roi_btn = ttk.Button(actions, style="Teal.TButton",
                                  command=lambda: app.edit_rois(
                                      app.selected_fid))
        self.roi_btn.pack(side="left", padx=10)
        self._build_settings()

    # ------------------------------------------------------------ outputs
    def rebuild_outputs(self):
        """The checkbox grid for the current experiment type."""
        f = self.outputs
        for w in f.winfo_children():
            w.destroy()
        f.columnconfigure(0, weight=1)
        for col, text in ((1, "png"), (2, "csv")):
            tk.Label(f, text=text, background=theme.SURFACE,
                     foreground=theme.MUTED).grid(row=0, column=col, padx=6)
        families = ("purple", "teal", "orange", "blue", "green", "red")
        r, group, n = 1, None, -1
        for spec in specs_for(self.app.vars["experiment_type"].get()):
            if spec.group != group:
                group, n = spec.group, n + 1
                fam = theme.FAMILY[families[n % len(families)]]
                tk.Label(f, text="  " + group, anchor="w",
                         background=fam["light"], foreground=fam["dark"],
                         font=self.app.fonts["bold"], pady=2).grid(
                    row=r, column=0, columnspan=3, sticky="we", pady=(8, 2))
                r += 1
            lab = tk.Label(f, text=spec.label, anchor="w", justify="left",
                           background=theme.SURFACE, foreground=theme.INK,
                           wraplength=300)
            lab.grid(row=r, column=0, sticky="w", padx=(12, 0))
            if spec.note:
                lab.configure(text=f"{spec.label}\n{spec.note}")
            for col, fmt in ((1, "png"), (2, "csv")):
                if fmt in spec.formats:
                    ttk.Checkbutton(f, style="Card.TCheckbutton",
                                    variable=self.app.out_vars[
                                        f"{spec.name}.{fmt}"]).grid(
                        row=r, column=col)
            r += 1

    def _set_default(self):
        etype = self.app.vars["experiment_type"].get()
        for key in applicable_keys(etype):
            self.app.out_vars[key].set(key in default_keys(etype))

    def _set_all(self, on):
        for key in applicable_keys(self.app.vars["experiment_type"].get()):
            self.app.out_vars[key].set(on)

    # ----------------------------------------------------------- settings
    def _build_settings(self):
        f = self.settings
        for w in f.winfo_children():
            w.destroy()
        v = self.app.vars
        for title, fam, rows, note in SECTIONS:
            cols = theme.FAMILY[fam]
            is_open = title in self._open
            box = tk.Frame(f, background=theme.SURFACE,
                           highlightthickness=1,
                           highlightbackground=cols["mid"] if is_open
                           else theme.BORDER)
            box.pack(fill="x", pady=3)
            head = tk.Label(box, anchor="w", cursor="hand2",
                            text=("▾  " if is_open else "▸  ") + title
                            + ("" if is_open else "   " + self._summary(rows)),
                            background=cols["light"] if is_open
                            else theme.SURFACE,
                            foreground=cols["dark"], padx=8, pady=4,
                            font=self.app.fonts["bold"])
            head.pack(fill="x")
            head.bind("<Button-1>", lambda e, t=title: self._toggle(t))
            if not is_open:
                continue
            body = tk.Frame(box, background=theme.SURFACE, padx=10, pady=6)
            body.pack(fill="x")
            body.columnconfigure(0, weight=1)
            for i, (label, key, kind) in enumerate(rows):
                tk.Label(body, text=label, background=theme.SURFACE,
                         foreground=theme.INK, anchor="w").grid(
                    row=i, column=0, sticky="w", pady=2)
                if kind == "check":
                    w = ttk.Checkbutton(body, variable=v[key],
                                        style="Card.TCheckbutton")
                elif kind == "baseline":
                    w = ttk.Combobox(body, textvariable=v[key], width=10,
                                     values=list(BASELINE_METHODS),
                                     state="readonly")
                else:
                    w = ttk.Entry(body, textvariable=v[key], width=12)
                w.grid(row=i, column=1, sticky="e", pady=2)
            tk.Label(body, text=note, background=theme.SURFACE,
                     foreground=theme.MUTED, justify="left", anchor="w",
                     wraplength=320).grid(row=len(rows), column=0,
                                          columnspan=2, sticky="we",
                                          pady=(4, 0))

    def _summary(self, rows):
        v = self.app.vars
        vals = []
        for _label, key, kind in rows[:3]:
            x = v[key].get()
            if kind == "check":
                x = "on" if x else "off"
            if str(x).strip():
                vals.append(str(x))
        return "· " + ", ".join(vals) if vals else ""

    def _toggle(self, title):
        self._open ^= {title}
        self._build_settings()

    # ------------------------------------------------------------ updates
    def on_show(self):
        self.refresh()

    def show_recording(self, fid):
        self.roi_btn.configure(
            text=f"Edit ROIs of recording {fid}…" if fid
            else "Edit ROIs… (select a recording)",
            state="normal" if fid else "disabled")

    def refresh(self):
        self.show_recording(self.app.selected_fid)
        self._build_settings()
        form = self.app.collect_form()
        missing = [f for f in form["file_ids"]
                   if not model.recording_status(form, f, self.app.workspace
                                                 )["tifs"]]
        if missing and form["file_ids"]:
            n = len(form["file_ids"])
            found = n - len(missing)
            self.banner.configure(
                text=f"TIFs found for {found} of {n} recording(s). "
                     f"No TIFs yet for {', '.join(missing)}: "
                     + ("they are skipped by the analysis." if found else
                        "copy them into the data folder (Plan) first."))
            self.banner.pack(fill="x", pady=(0, 8), before=self.cols)
        else:
            self.banner.pack_forget()

    def set_running(self, running: bool):
        self.run_btn.configure(text=RUNNING_TEXT if running else RUN_TEXT,
                               state="disabled" if running else "normal")
