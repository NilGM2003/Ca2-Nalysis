"""Main window of the calcium analysis app (Tkinter).

The window follows the day of an experiment: a **session** is the day, its
**recordings** are the experiments, and four steps act on the recording
selected in the sidebar:

    ① Plan      session setup + each recording's protocol, checks, timeline
    ② Sonicate  run a recording's plan on the function generator
    ③ Analyse   what to produce, analysis settings, Run analysis, Edit ROIs
    ④ Results   the results of the session or of the selected recording

The header shows the steps, the save state and the generator status (red
while sonicating). The session is saved by itself whenever it is valid
(autosave); problems are listed in Plan instead. The analysis, ROI editor and
viewer run as separate processes (the same scripts as on the command line),
their output goes to the log at the bottom.

All form logic lives in ``model.py``; the steps are in ``steps/``.
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont
from tkinter.scrolledtext import ScrolledText

from ..outputs import DEFAULT_KEYS, all_keys, applicable_keys, wanted
from ..sessionstore import (add_example, load_all_sessions, save_session, session_path,
                            validate_session_name)
from ..workspace import (REPO_ROOT, ensure_workspace, fg_dir, get_workspace,
                         results_dir, rois_dir, set_workspace)
from . import model, theme
from .sidebar import Sidebar
from .steps.analyse import AnalyseStep
from .steps.plan import PlanStep
from .steps.results import ResultsStep
from .steps.sonicate import SonicateStep
from .util import log_tag, open_in_file_manager, open_path

STRING_KEYS = ["name", "data_dir", "file_prefix", "dye", "experiment_type",
               "off_labels",
               "default_dc", "dose_unit", "dose_label",
               "dose_exclude_files", "dose_exclude_dose", "truncate",
               "detrend_sec", "detrend_pct", "baseline_method",
               "baseline_window_s", "resp_dff", "resp_k", "resp_min_frames",
               "resp_pre_s", "resp_post_s", "resp_rise_s", "auc_post_peak_s",
               "min_area",
               "max_area",
               "fg_carrier_khz", "fg_load"]
BOOL_KEYS = ["detrend"]
# Form entries written by a sonication, kept as they are (not edited).
PASSTHROUGH_KEYS = ["planned_protocol", "fg_runs"]

STEPS = (("plan", "①  Plan"), ("sonicate", "②  Sonicate"),
         ("analyse", "③  Analyse"), ("results", "④  Results"))
AUTOSAVE_MS = 700
RUN_RED = "#A3201E"
_FID_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class Header(tk.Frame):
    """Title, session, step buttons, save state, generator status, ⚙."""

    def __init__(self, parent, app):
        super().__init__(parent, background=theme.HEADER, padx=14, pady=8)
        self.app = app
        self._bg = theme.HEADER
        self._step = "plan"
        self._gen = ("off", "Generator: not connected")
        self._run = None                       # "SONICATING 09:42" while on
        self._plain = []                       # recoloured with the header
        f = app.fonts
        self._add(tk.Label(self, text="Ca²⁺", font=f["title"],
                           foreground="white"), padx=(0, 14))
        self.session_lbl = self._add(tk.Label(self, foreground="white"),
                                     padx=(0, 18))
        self.pills = {}
        for key, text in STEPS:
            pill = tk.Label(self, text=text, padx=14, pady=4, cursor="hand2",
                            font=f["bold"])
            pill.pack(side="left", padx=2)
            pill.bind("<Button-1>", lambda e, k=key: app.show_step(k))
            self.pills[key] = pill
            if key == "plan":
                self.badge = tk.Label(self, background=theme.RED["mid"],
                                      foreground="white", padx=5,
                                      font=("TkDefaultFont", 10, "bold"))
        self.gear = tk.Menubutton(self, text="⚙", foreground="white",
                                  relief="flat", font=f["title"],
                                  activebackground=theme.PURPLE["mid"])
        menu = tk.Menu(self.gear, tearoff=False)
        menu.add_command(label="Change workspace…",
                         command=app.change_workspace)
        menu.add_command(label="Open workspace folder",
                         command=lambda: open_in_file_manager(app.workspace))
        menu.add_command(label="Open generator limits file",
                         command=app.open_limits)
        self.gear.configure(menu=menu)
        self.gear.pack(side="right")
        self._plain.append(self.gear)
        self.gen = tk.Label(self, padx=12, pady=4, cursor="hand2",
                            font=f["bold"])
        self.gen.pack(side="right", padx=10)
        self.gen.bind("<Button-1>", lambda e: app.show_step("sonicate"))
        self.saved = self._add(tk.Label(self, foreground=theme.PURPLE["light"]),
                               side="right")
        self._paint()

    def _add(self, w, side="left", padx=0):
        w.pack(side=side, padx=padx)
        self._plain.append(w)
        return w

    def _paint(self):
        self.configure(background=self._bg)
        for w in self._plain:
            w.configure(background=self._bg)
        inactive = theme._mix(self._bg, "#FFFFFF", .16)
        for key, pill in self.pills.items():
            on = key == self._step
            pill.configure(background="white" if on else inactive,
                           foreground=theme.PURPLE["dark"] if on else "white")
        kind, text = ("run", self._run) if self._run else self._gen
        bg, fg = {"off": (inactive, theme.PURPLE["light"]),
                  "sim": (theme.ORANGE["light"], theme.ORANGE["dark"]),
                  "on": (theme.GREEN["light"], theme.GREEN["dark"]),
                  "run": ("white", RUN_RED)}[kind]
        self.gen.configure(text="●  " + text, background=bg, foreground=fg)

    def set_session(self, name):
        self.session_lbl.configure(text=f"Session {name}" if name
                                   else "No session")

    def set_step(self, key):
        self._step = key
        self._paint()

    def set_badge(self, n):
        if n:
            self.badge.configure(text=str(n))
            self.badge.pack(side="left", after=self.pills["plan"],
                            padx=(0, 4))
        else:
            self.badge.pack_forget()

    def set_saved(self, text):
        self.saved.configure(text=text)

    def set_generator(self, kind, text):
        self._gen = (kind, text)
        self._paint()

    def set_running(self, running, text=""):
        """Red header with the clock while sonicating."""
        self._bg = RUN_RED if running else theme.HEADER
        self._run = text if running else None
        self._paint()


class MainWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self._reported: set[str] = set()
        root.report_callback_exception = self._report_callback_exception
        root.title("Ca²⁺ analysis")
        root.geometry("1240x820")
        root.minsize(720, 480)

        self.workspace = ensure_workspace(get_workspace())
        self.sessions: dict = {}
        self.file_ids: list[str] = []
        self.protocols: dict[str, str] = {}
        self.passthrough: dict = {k: {} for k in PASSTHROUGH_KEYS}
        self.selected_fid: str | None = None
        self.locked = False                 # a sonication is running
        self.problems: list[str] = []
        self._saved_name: str | None = None  # name of the session on disk
        self._loading = False
        self._autosave_id = None
        self._etype = None
        self._job_queue: queue.Queue = queue.Queue()
        self._analysis_running = False

        self.vars: dict[str, tk.Variable] = {}
        for k in STRING_KEYS:
            self.vars[k] = tk.StringVar()
        for k in BOOL_KEYS:
            self.vars[k] = tk.BooleanVar()
        self.out_vars: dict[str, tk.BooleanVar] = {
            k: tk.BooleanVar(value=k in DEFAULT_KEYS) for k in sorted(all_keys())}

        self.fonts = theme.apply(root)
        self._build()
        for var in list(self.vars.values()) + list(self.out_vars.values()):
            var.trace_add("write", lambda *a: self.changed())

        example = add_example(self.workspace)
        self._load_sessions()
        recent = self._most_recent_session()
        if recent:
            self.open_session(recent, force=True)
            if example:
                self.log(f"opened the session '{example}' to show how a "
                         f"plan looks: press ＋ New for your own.")
        else:
            self._apply_form(model.default_form())
            self.log("No sessions yet: press ＋ New in the sidebar.")
        self.show_step("plan")
        self.root.after(100, self._poll_jobs)
        root.bind("<Escape>", lambda e: self.steps["sonicate"].stop(
            "stopped (Esc)"))
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._resync_id = None
        # A tag only the root window carries: binding on the root itself
        # would also run Python for every Expose/FocusIn of every widget in
        # the window (they all carry the root's tag), thousands of times
        # per relayout, which made adding a protocol block take seconds.
        root.bindtags(root.bindtags() + ("ResyncWindow",))
        for seq in ("<Map>", "<Activate>", "<FocusIn>", "<Expose>"):
            root.bind_class("ResyncWindow", seq, self._on_window_shown,
                            add="+")

    # ------------------------------------------------------------------ UI
    def _on_window_shown(self, event):
        """The window was shown, activated or uncovered again (after a
        minimise, a switch of desktop or screen, leaving full screen…)."""
        if event.widget is not self.root:
            return
        if self._resync_id is not None:
            self.root.after_cancel(self._resync_id)
        self._resync_id = self.root.after(120, self._resync_size)

    def _resync_size(self):
        """Work around Tk on macOS keeping the old size when a full-screen
        window comes back from another desktop (the rest stayed black): make
        Tk's size match the screen again and lay everything out anew."""
        self._resync_id = None
        r = self.root
        try:
            full = bool(int(r.attributes("-fullscreen")))
        except (tk.TclError, ValueError):
            full = False
        if full:
            w, h = r.winfo_screenwidth(), r.winfo_screenheight()
            if (r.winfo_width(), r.winfo_height()) != (w, h):
                r.geometry(f"{w}x{h}+0+0")
        r.update_idletasks()
        # A relayout also repaints the areas the window system left blank.
        for child in r.winfo_children():
            try:
                child.event_generate("<Configure>")
            except tk.TclError:
                pass

    def mono_bold(self, size):
        f = tkfont.Font(family=theme.MONO, size=size, weight="bold")
        self.fonts[f"mono_bold_{size}"] = f
        return f

    def _build(self):
        self.header = Header(self.root, self)
        self.header.pack(fill="x")

        # The whole page scrolls (both ways) when the window is smaller than
        # what the step needs; a larger window stretches it as before.
        self.page = theme.ScrollFrame(self.root, fill=True, fit_width=False,
                                      min_height=200, min_width=300)
        self.page.pack(fill="both", expand=True)
        body = ttk.Frame(self.page.body, padding=(10, 10, 10, 6))
        body.pack(fill="both", expand=True)
        self.sidebar = Sidebar(body, self)
        self.sidebar.pack(side="left", fill="y")
        self.stage = ttk.Frame(body)
        self.stage.pack(side="left", fill="both", expand=True)
        self.steps = {
            "plan": PlanStep(self.stage, self),
            "sonicate": SonicateStep(self.stage, self),
            "analyse": AnalyseStep(self.stage, self),
            "results": ResultsStep(self.stage, self),
        }
        self.step = None

        logf = ttk.Frame(self.root, style="Card.TFrame", padding=(10, 4))
        logf.pack(fill="x", side="bottom", before=self.page)
        bar = ttk.Frame(logf, style="Flat.TFrame")
        bar.pack(fill="x")
        self.log_btn = ttk.Button(bar, text="Log ▸", command=self.toggle_log)
        self.log_btn.pack(side="left")
        self.log_last = ttk.Label(bar, style="CardMuted.TLabel")
        self.log_last.pack(side="left", padx=10, fill="x", expand=True)
        self.log_text = ScrolledText(logf, height=7, state="disabled",
                                     font=(theme.MONO, 10))
        theme.style_text(self.log_text, background="#FCFAFD")
        bold = self.mono_bold(10)
        self.log_text.tag_configure("job", foreground=theme.PURPLE["dark"],
                                    font=bold)
        self.log_text.tag_configure("ok", foreground=theme.GREEN["dark"],
                                    font=bold)
        self.log_text.tag_configure("warn", foreground=theme.ORANGE["dark"])
        self.log_text.tag_configure("error", foreground=theme.RED["mid"],
                                    font=bold)
        self._log_open = False

    def toggle_log(self):
        self._log_open = not self._log_open
        if self._log_open:
            self.log_text.pack(fill="x", pady=(4, 2))
            self.log_text.see("end")
        else:
            self.log_text.pack_forget()
        self.log_btn.configure(text="Log ▾" if self._log_open else "Log ▸")

    def open_log(self):
        if not self._log_open:
            self.toggle_log()

    def log(self, text: str):
        self.log_text.config(state="normal")
        self.log_text.insert("end", text + "\n", log_tag(text))
        self.log_text.see("end")
        self.log_text.config(state="disabled")
        if not text.startswith("   SCPI>"):
            self.log_last.configure(text=text.strip().splitlines()[-1][:160]
                                    if text.strip() else "")
        if log_tag(text) == "error":
            self.open_log()

    # --------------------------------------------------------------- steps
    def show_step(self, key):
        if self.step is not None:
            self.steps[self.step].pack_forget()
        self.step = key
        self.steps[key].pack(fill="both", expand=True)
        self.header.set_step(key)
        self.steps[key].on_show()

    def _current(self):
        return self.steps[self.step] if self.step else None

    # ----------------------------------------------------- form <-> widgets
    def collect_form(self) -> dict:
        if hasattr(self, "steps"):
            self.steps["plan"].store()
        form = {k: self.vars[k].get() for k in STRING_KEYS + BOOL_KEYS}
        form["file_ids"] = list(self.file_ids)
        form["protocols"] = dict(self.protocols)
        form["outputs"] = [k for k, v in self.out_vars.items() if v.get()]
        form.update({k: dict(v) for k, v in self.passthrough.items()})
        return form

    def _apply_form(self, form: dict):
        """Put ``form`` in the widgets (no autosave triggered)."""
        self.steps["plan"].fid = None   # its editor text belongs to the old form
        self._loading = True
        try:
            for k in STRING_KEYS + BOOL_KEYS:
                self.vars[k].set(form[k])
            chosen = set(form["outputs"])
            applicable = applicable_keys(form["experiment_type"])
            for key, var in self.out_vars.items():
                var.set(key in chosen if key in applicable
                        else key in DEFAULT_KEYS)
            self.file_ids = list(form["file_ids"])
            self.protocols = dict(form["protocols"])
            self.passthrough = {k: dict(form.get(k, {}))
                                for k in PASSTHROUGH_KEYS}
        finally:
            self._loading = False
        self.header.set_session(form["name"])
        self._etype = form["experiment_type"]
        self.steps["analyse"].rebuild_outputs()

    def set_form(self, form: dict, keep_selection=False):
        self._apply_form(form)
        sel = self.selected_fid if keep_selection else None
        if sel not in self.file_ids:
            sel = self.file_ids[0] if self.file_ids else None
        self.selected_fid = sel
        self._refresh_all()

    def _refresh_all(self):
        self.refresh_sidebar()
        cur = self._current()
        if cur is not None:
            cur.on_show()

    def refresh_sidebar(self):
        form = self.collect_form()
        rows = [(f, model.recording_status(form, f, self.workspace))
                for f in self.file_ids]
        self.sidebar.set_recordings(rows, self.selected_fid)

    # ------------------------------------------------------------ autosave
    def changed(self):
        """Something in the form changed: autosave soon."""
        if self._loading:
            return
        if self._autosave_id is not None:
            self.root.after_cancel(self._autosave_id)
        self._autosave_id = self.root.after(AUTOSAVE_MS, self._autosave)
        self.header.set_saved("editing…")

    def _autosave(self):
        self._autosave_id = None
        self.save_now()
        etype = self.vars["experiment_type"].get()
        if etype != self._etype:
            self._etype = etype
            self.steps["analyse"].rebuild_outputs()
        self.refresh_sidebar()
        cur = self._current()
        if cur is not None and cur is not self.steps["sonicate"]:
            cur.refresh()

    def save_now(self) -> str | None:
        """Save the form if it is valid; returns the session name, or None
        (the problems are shown in Plan)."""
        if self._autosave_id is not None:
            self.root.after_cancel(self._autosave_id)
            self._autosave_id = None
        name = self.vars["name"].get().strip()
        if not name:
            self.header.set_saved("")
            return None
        if self.locked:
            self.header.set_saved("saved after the sonication")
            return name if name in self.sessions else None
        cfg, problems = model.try_build(self.collect_form(), self.workspace)
        self.problems = problems
        self.steps["plan"].set_problems(problems)
        self.header.set_badge(len(problems))
        if cfg is None:
            self.header.set_saved("not saved: see Plan")
            return None
        save_session(cfg, self.workspace)
        self.sessions[cfg.name] = cfg
        if cfg.name != self._saved_name:
            self._saved_name = cfg.name
            self._load_sessions(keep=cfg)
        self.header.set_saved(f"Saved ✓ {datetime.now():%H:%M}")
        for note in model.form_notes(cfg):
            if note != getattr(self, "_last_note", None):
                self.log(f"note: {note}")
                self._last_note = note
        return cfg.name

    # ------------------------------------------------------------ sessions
    def _load_sessions(self, keep=None):
        self.sessions, problems = load_all_sessions(self.workspace)
        if keep is not None:
            self.sessions[keep.name] = keep
        for msg in problems:
            self.log(f"warning: {msg}")
        names = sorted(self.sessions, reverse=True)
        self.sidebar.set_sessions(names, self.vars["name"].get().strip())

    def _most_recent_session(self):
        paths = [session_path(n, self.workspace) for n in self.sessions]
        paths = [p for p in paths if p.exists()]
        return max(paths, key=lambda p: p.stat().st_mtime).stem if paths \
            else None

    def _leave_ok(self) -> bool:
        """May the current session be left? (Asks when it has problems.)"""
        if self.experiment_busy():
            return False
        name = self.vars["name"].get().strip()
        if name and self.save_now() is None and self.problems:
            return messagebox.askokcancel(
                "Unsaved changes",
                f"Session '{name}' has problems and its latest changes are "
                f"not saved:\n\n" + "\n".join("• " + p
                                              for p in self.problems[:5])
                + "\n\nLeave it anyway (the changes are lost)?")
        return True

    def open_session(self, name, force=False):
        if not force and name == self.vars["name"].get().strip():
            return
        if not force and not self._leave_ok():
            self.sidebar.set_sessions(sorted(self.sessions, reverse=True),
                                      self.vars["name"].get().strip())
            return
        self._load_sessions()
        cfg = self.sessions.get(name)
        if cfg is None:
            return
        self._saved_name = name
        self.problems = []
        self.steps["plan"].set_problems([])
        self.header.set_badge(0)
        self.set_form(model.form_from_config(cfg))
        self.sidebar.set_sessions(sorted(self.sessions, reverse=True), name)
        self.header.set_saved("")

    def new_session(self):
        if not self._leave_ok():
            return
        name = simpledialog.askstring(
            "New session", "Name of the new session (e.g. the date, "
                           "20261214):", parent=self.root)
        if not name:
            return
        name = name.strip()
        try:
            validate_session_name(name)
        except ValueError as e:
            messagebox.showerror("New session", str(e))
            return
        if name in self.sessions:
            messagebox.showerror("New session",
                                 f"A session '{name}' already exists.")
            return
        form = model.default_form()
        form["name"] = name
        self._saved_name = None
        self.set_form(form)
        self.sidebar.set_sessions(sorted(self.sessions, reverse=True), name)
        self.show_step("plan")
        self.save_now()
        self.log(f"new session {name}: choose the data folder and add its "
                 f"recordings")

    def rename_session(self):
        if self.experiment_busy():
            return
        old = self.vars["name"].get().strip()
        if not old:
            return
        if any(rois_dir(self.workspace).glob(f"{model.glob_escape(old)}_*.npy")) \
                or (results_dir(self.workspace) / old).exists():
            messagebox.showinfo(
                "Rename", f"Session '{old}' already has ROI masks or results "
                          f"under its name, so it keeps it.")
            return
        new = simpledialog.askstring("Rename session", "New name:",
                                     initialvalue=old, parent=self.root)
        if not new or new.strip() == old:
            return
        new = new.strip()
        try:
            validate_session_name(new)
        except ValueError as e:
            messagebox.showerror("Rename", str(e))
            return
        if new in self.sessions:
            messagebox.showerror("Rename", f"A session '{new}' already "
                                           f"exists.")
            return
        self.vars["name"].set(new)
        if self.save_now() is None:
            self.vars["name"].set(old)
            messagebox.showerror("Rename", "Fix the problems shown in Plan "
                                           "first.")
            return
        old_path = session_path(old, self.workspace)
        if old_path.exists():
            old_path.unlink()
        self.sessions.pop(old, None)
        self._load_sessions()
        self.header.set_session(new)
        self.log(f"renamed session {old} to {new}")

    def change_workspace(self):
        if not self._leave_ok():
            return
        path = filedialog.askdirectory(title="Choose the workspace folder",
                                       initialdir=str(self.workspace))
        if not path:
            return
        self.workspace = ensure_workspace(set_workspace(path))
        self.log(f"workspace: {self.workspace}")
        self._load_sessions()
        recent = self._most_recent_session()
        if recent:
            self.open_session(recent, force=True)
        else:
            self._saved_name = None
            self.set_form(model.default_form())

    def open_limits(self):
        from ..fg.sonication import Limits
        path = fg_dir(self.workspace) / "limits.json"
        Limits.load(path)                       # creates it with defaults
        open_path(path)

    # ---------------------------------------------------------- recordings
    def select_recording(self, fid):
        self.steps["plan"].store()
        self.selected_fid = fid
        self.sidebar.select(fid)
        cur = self._current()
        if cur is not None:
            cur.show_recording(fid)

    def add_recording(self, fid) -> bool:
        if not _FID_OK.match(fid):
            messagebox.showerror("Add recording",
                                 "Use letters, digits, '_', '-' or '.' "
                                 "(the name of its TIF, e.g. 1 for 1.TIF).")
            return False
        if fid in self.file_ids:
            messagebox.showinfo("Add recording", f"Recording '{fid}' is "
                                                 f"already listed.")
            return False
        self.steps["plan"].store()
        self.file_ids.append(fid)
        self.protocols[fid] = ""
        self.selected_fid = fid
        self.refresh_sidebar()
        self.show_step("plan")
        self.changed()
        return True

    def remove_recording(self):
        fid = self.selected_fid
        if fid is None or self.experiment_busy():
            return
        if self.protocols.get(fid, "").strip() and not messagebox.askokcancel(
                "Remove recording",
                f"Remove recording {fid} and its protocol from the session?"):
            return
        i = self.file_ids.index(fid)
        self.steps["plan"].fid = None
        self.file_ids.pop(i)
        self.protocols.pop(fid, None)
        for d in self.passthrough.values():
            d.pop(fid, None)
        self.selected_fid = (self.file_ids[min(i, len(self.file_ids) - 1)]
                             if self.file_ids else None)
        self._refresh_all()
        self.changed()

    # ------------------------------------------------------------- sonicate
    def experiment_busy(self) -> bool:
        """True (after telling the user) while a sonication is running."""
        if self.locked:
            messagebox.showinfo("Sonication running",
                                "Stop the sonication first (② Sonicate).")
            return True
        return False

    def set_locked(self, locked):
        self.locked = locked
        state = "disabled" if locked else "readonly"
        self.sidebar.session_combo.configure(state=state)
        if not locked:
            self.save_now()

    def after_run(self, cfg, fid):
        """A sonication wrote ``cfg`` to disk: take its run into the form
        (edits made meanwhile stay) and save."""
        self.protocols[fid] = model.protocol_to_text(cfg.protocol[fid])
        for k in PASSTHROUGH_KEYS:
            self.passthrough[k] = {f: v for f, v in getattr(cfg, k).items()}
        self.sessions[cfg.name] = cfg
        self.save_now()
        self.steps["plan"].fid = None   # reload its editor with the real times
        self._refresh_all()

    # ----------------------------------------------------------------- jobs
    def _session_for_job(self, fids) -> str | None:
        """Save, then check that the TIFs of ``fids`` are there."""
        name = self.save_now()
        if name is None:
            messagebox.showerror("Not saved", "The session has problems: fix "
                                              "them in ① Plan first.")
            self.show_step("plan")
            return None
        form = self.collect_form()
        have = [f for f in fids
                if model.recording_status(form, f, self.workspace)["tifs"]]
        if not have:
            which = ", ".join(fids)
            messagebox.showerror(
                "No TIFs", f"No TIF files found for {which} in\n"
                           f"{form['data_dir']}\n\nCheck the data folder and "
                           f"the file name prefix in ① Plan.")
            return None
        return name

    def run_analysis(self):
        if self._analysis_running:
            return
        name = self._session_for_job(self.file_ids)
        if name:
            self._start_job(f"analysis of {name}", "analyze.py", name,
                            analysis=True)

    def edit_rois(self, fid):
        if not fid:
            return
        name = self._session_for_job([fid])
        if name:
            self._start_job(f"ROI editor: {name} recording {fid}",
                            "edit_rois.py", name, fid)

    def view_traces(self, fid):
        if not fid:
            return
        name = self._session_for_job([fid])
        if not name:
            return
        cfg = self.sessions.get(name)
        if cfg is not None and not wanted(cfg, "traces.csv"):
            messagebox.showinfo(
                "View traces",
                "This session does not produce the per-cell traces CSV that "
                "the viewer reads.\n\nTick it in ③ Analyse and run the "
                "analysis again.")
            return
        self._start_job(f"viewer: {name} recording {fid}", "view.py", name,
                        fid)

    def _start_job(self, label, script, *extra, analysis=False):
        env = os.environ.copy()
        env["CALCIUM_WORKSPACE"] = str(self.workspace)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        args = [sys.executable, str(REPO_ROOT / script), *extra]
        self.log(f"--- {label}")
        self.open_log()
        try:
            proc = subprocess.Popen(
                args, cwd=str(REPO_ROOT), env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1,
                encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            messagebox.showerror("Could not start", str(e))
            return
        if analysis:
            self._analysis_running = True
            self.steps["analyse"].set_running(True)

        def reader():
            for line in proc.stdout:
                self._job_queue.put(("line", line.rstrip("\n")))
            code = proc.wait()
            self._job_queue.put(("done", (label, code, analysis)))

        threading.Thread(target=reader, daemon=True).start()

    def _poll_jobs(self):
        try:
            while True:
                kind, payload = self._job_queue.get_nowait()
                if kind == "line":
                    self.log(payload)
                else:
                    label, code, analysis = payload
                    outcome = ("finished" if code == 0
                               else "FAILED (exit code %s)" % code)
                    self.log(f"--- {label}: {outcome}")
                    if analysis:
                        self._analysis_running = False
                        self.steps["analyse"].set_running(False)
                    self.refresh_sidebar()
                    if self.step == "results":
                        self.steps["results"].refresh()
        except queue.Empty:
            pass
        self.root.after(100, self._poll_jobs)

    # ----------------------------------------------------------------- misc
    def _on_close(self):
        if self.steps["sonicate"].running and not messagebox.askokcancel(
                "Sonication running",
                "A sonication is running. Close anyway? The generator "
                "output is switched off and the run is recorded."):
            return
        self.steps["sonicate"].shutdown()
        name = self.vars["name"].get().strip()
        if name and self.save_now() is None and self.problems:
            if not messagebox.askokcancel(
                    "Unsaved changes",
                    f"Session '{name}' has problems, so its latest changes "
                    f"are not saved. Close anyway?"):
                return
        self.root.destroy()

    def _report_callback_exception(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        print(text, file=sys.stderr)
        self.log("ERROR (the app hit a bug; please send this text):\n" + text)
        key = f"{exc.__name__}: {val}"
        if key not in self._reported:             # one dialog per distinct error
            self._reported.add(key)
            try:
                messagebox.showerror(
                    "Unexpected error",
                    f"{key}\n\nThe details are in the log at the bottom of "
                    f"the window.")
            except Exception:
                pass


def main():
    root = tk.Tk()
    MainWindow(root)
    root.mainloop()
