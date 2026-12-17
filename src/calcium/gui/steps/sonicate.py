"""② Sonicate: run the selected recording's plan on the function generator.

Connect the AFG1022 (or tick Simulation), select the recording in the
sidebar and press **Start experiment** at the same moment as Start in
AQUACOSMOS. Each stimulation is switched on and off at its time; afterwards
the real times are written into the session (``fg/record.py``), so the
analysis needs nothing typed in.

Start does all its checks without dialogs (problems are listed beforehand),
so the moment of the click is t = 0.

**Manual stimulation** (a small card under the generator) switches CH1 on
at chosen settings for a chosen time, outside any session or protocol
(``fg/manual.py``). It runs through the same Runner, so it has the same
safety paths; it is logged to ``fg/sonication_log.jsonl`` as session
"manual" and changes no session.
"""
from __future__ import annotations

import json
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from ...fg import manual
from ...fg.afg1022 import AFG1022, SimulatedAFG
from ...fg.record import append_log, apply_run
from ...fg.runner import ON, WAITING, Runner
from ...fg.schedule import check_experiment, fmt_mmss
from ...fg.sonication import Limits
from ...sessionstore import load_session, save_session, session_path
from ...workspace import fg_dir
from .. import model, theme
from ..timeline import Timeline

TICK_MS = 20
COLUMNS = (("n", "#", 30), ("on", "On", 60), ("off", "Off", 60),
           ("label", "Label", 150), ("v", "Vpp", 50), ("prf", "PRF", 70),
           ("dc", "DC %", 50), ("cycles", "Cycles/burst", 95),
           ("real_on", "Real on", 70), ("real_off", "Real off", 70))


class SonicateStep(ttk.Frame):
    title = "Sonicate"

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.driver = None
        self.runner: Runner | None = None
        self.blocks = []
        self.fid: str | None = None
        self._errors: list[str] = ["no recording"]
        self._run_name = ""
        self._run_fid = ""
        self._tick_id = None
        self._scan_result = None
        self._scanning = False
        self.res_var = tk.StringVar()
        self.sim_var = tk.BooleanVar(value=False)
        self.conn_var = tk.StringVar(value="Not connected")
        self.clock_var = tk.StringVar(value="00:00.0")
        self.state_var = tk.StringVar(value="")
        self.limits_var = tk.StringVar()
        self.manual = False                    # the running block is manual
        self._manual_block = None
        self.man_vars = {k: tk.StringVar(value=v)
                         for k, v in manual.DEFAULTS.items()}
        self._build()

    # ------------------------------------------------------------------ UI
    def _build(self):
        gen = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        gen.pack(fill="x")
        gen.columnconfigure(2, weight=1)
        ttk.Label(gen, text="Function generator", style="CardSection.TLabel"
                  ).grid(row=0, column=0, padx=(0, 10))
        ttk.Label(gen, text="Instrument", style="Card.TLabel").grid(
            row=0, column=1, padx=(0, 6))
        self.res_combo = ttk.Combobox(gen, textvariable=self.res_var,
                                      width=24)
        self.res_combo.grid(row=0, column=2, sticky="we")
        self.scan_btn = ttk.Button(gen, text="Scan", command=self._scan)
        self.scan_btn.grid(row=0, column=3, padx=4)
        self.sim_chk = ttk.Checkbutton(gen, text="Simulation",
                                       variable=self.sim_var,
                                       style="Card.TCheckbutton")
        self.sim_chk.grid(row=0, column=4, padx=4)
        self.conn_btn = ttk.Button(gen, text="Connect", style="Teal.TButton",
                                   command=self._toggle_connection)
        self.conn_btn.grid(row=0, column=5)
        ttk.Label(gen, textvariable=self.conn_var, style="CardMuted.TLabel"
                  ).grid(row=1, column=0, columnspan=4, sticky="w",
                         pady=(4, 0))
        self.limits_lbl = ttk.Label(gen, textvariable=self.limits_var,
                                    style="CardMuted.TLabel", wraplength=600)
        self.limits_lbl.grid(row=2, column=0, columnspan=6, sticky="w")

        man = ttk.Frame(self, style="Card.TFrame", padding=(12, 6))
        man.pack(fill="x", pady=(8, 0))
        head = ttk.Frame(man, style="Flat.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text="Manual stimulation", style="CardSection.TLabel"
                  ).pack(side="left")
        ttk.Label(head, text="CH1 on now, outside any session",
                  style="CardMuted.TLabel").pack(side="left", padx=10)
        row = ttk.Frame(man, style="Flat.TFrame")
        row.pack(fill="x", pady=(4, 0))
        for key, text, width in (("vpp", "Vpp", 5), ("prf_hz", "PRF Hz", 6),
                                 ("dc_pct", "DC %", 5),
                                 ("duration_s", "Duration s", 5),
                                 ("carrier_khz", "Carrier kHz", 6)):
            ttk.Label(row, text=text, style="Card.TLabel").pack(
                side="left", padx=(0 if key == "vpp" else 10, 3))
            ttk.Entry(row, textvariable=self.man_vars[key], width=width
                      ).pack(side="left")
        ttk.Label(row, text="Load", style="Card.TLabel").pack(
            side="left", padx=(10, 3))
        ttk.Combobox(row, textvariable=self.man_vars["load"],
                     values=("50", "HighZ"), state="readonly", width=6
                     ).pack(side="left")
        self.man_btn = ttk.Button(head, text="⚡ Stimulate now",
                                  style="Teal.TButton",
                                  command=self._start_manual)
        self.man_btn.pack(side="right")
        self.man_msg = ttk.Label(man, style="CardMuted.TLabel")
        self.man_msg.pack(anchor="w", pady=(4, 0))
        for var in self.man_vars.values():
            var.trace_add("write", lambda *a: self._check_manual())

        card = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="both", expand=True, pady=(8, 0))
        head = ttk.Frame(card, style="Flat.TFrame")
        head.pack(fill="x")
        self.title_lbl = ttk.Label(head, style="CardTitle.TLabel")
        self.title_lbl.pack(side="left")
        ttk.Label(head, style="CardMuted.TLabel",
                  text="runs its plan · press Start with Start in AQUACOSMOS"
                  ).pack(side="left", padx=10)

        self.timeline = Timeline(card, real_row=True)
        self.timeline.pack(fill="x", pady=(8, 0))

        run = ttk.Frame(card, style="Flat.TFrame", padding=(0, 8, 0, 4))
        run.pack(fill="x")
        size = int(tkfont.nametofont("TkDefaultFont").cget("size")) or 13
        self._clock_font = tkfont.Font(family=theme.MONO, size=size + 22,
                                       weight="bold")
        self.clock_lbl = tk.Label(run, textvariable=self.clock_var,
                                  font=self._clock_font,
                                  background=theme.SURFACE,
                                  foreground=theme.INK)
        self.clock_lbl.pack(side="left")
        ttk.Label(run, textvariable=self.state_var, style="CardSection.TLabel",
                  wraplength=260, justify="left").pack(side="left", padx=14)
        self.stop_btn = ttk.Button(run, text="■  Stop (Esc)",
                                   style="Red.TButton", command=self.stop,
                                   state="disabled")
        self.stop_btn.pack(side="right")
        self.start_btn = ttk.Button(run, text="▶  Start experiment",
                                    style="Run.TButton", command=self._start)
        self.start_btn.pack(side="right", padx=8)

        self.msg = tk.Label(card, text="", justify="left", anchor="w",
                            background=theme.SURFACE, wraplength=500)
        self.msg.pack(fill="x", pady=(0, 6))
        card.bind("<Configure>", lambda e: self.msg.configure(
            wraplength=max(300, e.width - 40)))

        tframe = ttk.Frame(card, style="Flat.TFrame")
        tframe.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tframe, columns=[c[0] for c in COLUMNS],
                                 show="headings", height=5)
        for key, text, width in COLUMNS:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, minwidth=30, anchor="w",
                             stretch=key == "label")
        self.tree.tag_configure("active", background=theme.ORANGE["light"])
        self.tree.tag_configure("done", foreground=theme.MUTED)
        sb = ttk.Scrollbar(tframe, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

    # ------------------------------------------------------------- queries
    @property
    def running(self) -> bool:
        return self.runner is not None and self.runner.running

    def _limits(self) -> Limits:
        return Limits.load(fg_dir(self.app.workspace) / "limits.json")

    # ------------------------------------------------------------ preview
    def on_show(self):
        if not getattr(self, "_manual_loaded", False):
            self._manual_loaded = True
            values = manual.load_settings(self._manual_path())
            for k, var in self.man_vars.items():
                var.set(values[k])
        self._check_manual()
        self.show_recording(self.app.selected_fid)

    # ------------------------------------------------------- manual block
    def _manual_path(self):
        return fg_dir(self.app.workspace) / "manual.json"

    def _check_manual(self):
        """Validate the manual settings as they are typed."""
        try:
            limits = self._limits()
        except (OSError, ValueError) as e:
            self._manual_block = None
            self.man_msg.configure(text=f"✖ cannot read the limits: {e}",
                                   foreground=theme.RED["dark"])
            self._update_buttons()
            return
        values = {k: v.get() for k, v in self.man_vars.items()}
        block, errors, warnings = manual.manual_block(values, limits)
        self._manual_block = block
        if errors:
            text, colour = "✖ " + errors[0], theme.RED["dark"]
        else:
            p = block.protocol
            text = (f"CH1 on for {p.duration_s:g} s · "
                    f"{p.cycles_per_burst:,} cycles/burst · "
                    f"{p.n_bursts:,} bursts · not saved in any session")
            if warnings:
                text += "   ⚠ " + warnings[0]
            colour = theme.ORANGE["dark"] if warnings else theme.MUTED
        self.man_msg.configure(text=text, foreground=colour)
        self._update_buttons()

    def _start_manual(self):
        if self.running or self.driver is None:
            return
        self._check_manual()
        block = self._manual_block
        if block is None:
            return
        try:
            manual.save_settings(self._manual_path(),
                                 {k: v.get() for k, v in self.man_vars.items()})
        except OSError:
            pass
        self.manual = True
        self.runner = Runner(self.driver, [block], log=self.app.log)
        self.app.log(f"--- manual stimulation: {block.label}, "
                     f"{block.protocol.duration_s:g} s")
        self.app.open_log()
        self.runner.start()
        self._update_buttons()
        self._tick()

    def show_recording(self, fid):
        if self.running:
            return
        self.fid = fid if fid in self.app.file_ids else None
        self.refresh()

    def refresh(self):
        """Rebuild the schedule of the selected recording from the form."""
        if self.running:
            return
        form = self.app.collect_form()
        try:
            limits = self._limits()
            self.limits_var.set(limits.summary())
        except (OSError, ValueError) as e:
            self._show([], [f"cannot read the limits file: {e}"], [])
            return
        self.clock_var.set("00:00.0")
        fid = self.fid
        self.title_lbl.configure(text=f"Recording {fid}" if fid
                                 else "No recording selected")
        if form["experiment_type"] != "lifu":
            self.timeline.show(None, message="chemical session: nothing to "
                                             "sonicate")
            self._show([], ["chemical sessions do not use the generator"], [])
            return
        if fid is None:
            self.timeline.show(None, message="select a recording in the "
                                             "sidebar")
            self._show([], ["select a recording in the sidebar"], [])
            return
        events, err = model.planned_events(form, fid)
        if err:
            self.timeline.show(None, message="fix the protocol in Plan")
            self._show([], [f"protocol of recording {fid}: {err} (Plan)"], [])
            return
        warnings = []
        runs = form.get("fg_runs", {})
        if fid in runs:
            warnings.append(f"recording {fid} was already sonicated; Start "
                            f"runs its original plan again and replaces the "
                            f"recorded times")
        try:
            carrier = float(form["fg_carrier_khz"]) * 1e3
        except ValueError:
            self._show([], ["carrier frequency (Plan) must be a number"], [])
            return
        blocks, errors, warns = check_experiment(
            events, carrier, form["fg_load"], model._default_dc(form),
            model._off_labels(form), limits, "lifu")
        self.timeline.show(model.timeline_items(
            events, model._default_dc(form), model._off_labels(form)),
            real=model.real_blocks(form, fid))
        self.timeline.set_cursor(None)
        real = (runs.get(fid) or {}).get("blocks", [])
        self._show(blocks, errors, warnings + warns, real)
        if not errors:
            self.state_var.set(f"Ready · first block at "
                               f"{fmt_mmss(blocks[0].on_s)}")
        else:
            self.state_var.set("Cannot start: fix the protocol in Plan")

    def _show(self, blocks, errors, warnings, real=()):
        self.blocks = blocks
        self.tree.delete(*self.tree.get_children())
        real_by_on = {r["planned_on_s"]: r for r in real}
        for i, b in enumerate(blocks):
            p = b.protocol
            r = real_by_on.get(b.on_s, {})
            self.tree.insert("", "end", iid=str(i), values=(
                i + 1, fmt_mmss(b.on_s), fmt_mmss(b.off_s), b.label,
                f"{p.amplitude_vpp:g}", f"{p.prf_hz:g} Hz",
                f"{p.duty_cycle_pct:g}", f"{p.cycles_per_burst:,}",
                _t(r.get("on_s")), _t(r.get("off_s"))))
        lines = ([f"✖ {e}" for e in errors] + [f"⚠ {w}" for w in warnings])
        if not lines and blocks:
            lines = [f"✔ {len(blocks)} stimulation(s), last one off at "
                     f"{fmt_mmss(blocks[-1].off_s)}."]
        self.msg.configure(text="\n".join(lines),
                           foreground=theme.RED["dark"] if errors
                           else theme.ORANGE["dark"] if warnings
                           else theme.GREEN["dark"])
        if not errors:
            self.state_var.set("")
        self._errors = errors
        self._update_buttons()

    def _update_buttons(self):
        running = self.running
        ok = self.driver is not None and not self._errors and bool(self.blocks)
        self.start_btn.configure(state="normal" if ok and not running
                                 else "disabled")
        if hasattr(self, "man_btn"):
            self.man_btn.configure(
                state="normal" if self.driver is not None and not running
                and self._manual_block is not None else "disabled")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.scan_btn.configure(state="normal" if self.driver is None
                                and not self._scanning else "disabled")
        self.sim_chk.configure(state="normal" if self.driver is None
                               else "disabled")
        self.conn_btn.configure(text="Disconnect" if self.driver else "Connect")

    def _set_generator_status(self):
        if self.driver is None:
            self.app.header.set_generator("off", "Generator: not connected")
        elif isinstance(self.driver, SimulatedAFG):
            self.app.header.set_generator("sim", "Generator: simulation")
        else:
            self.app.header.set_generator("on", "AFG1022 connected")

    # ------------------------------------------------------------ instrument
    def _scan(self):
        if self._scanning or self.driver is not None:
            return
        self._scanning = True
        self._scan_result = None
        self.scan_btn.configure(text="Scanning…")
        self._update_buttons()
        self.app.log("Scanning for instruments…")
        threading.Thread(target=self._scan_worker, daemon=True).start()
        self.after(200, self._poll_scan)

    def _scan_worker(self):
        self._scan_result = AFG1022.list_resources()

    def _poll_scan(self):
        if self._scan_result is None:
            self.after(200, self._poll_scan)
            return
        res = self._scan_result
        self._scanning = False
        self.scan_btn.configure(text="Scan")
        self.res_combo["values"] = res
        if res:
            if not self.res_var.get():
                usb = [r for r in res if r.upper().startswith("USB")]
                self.res_var.set((usb or res)[0])
            self.app.log(f"Found {len(res)} instrument(s).")
        else:
            self.app.log("warning: no VISA instruments found. On macOS: "
                         "brew install libusb, check the USB cable and "
                         "power, then Scan again.")
        self._update_buttons()

    def _toggle_connection(self):
        if self.driver is None:
            self._connect()
        else:
            self._disconnect()

    def _connect(self):
        sim = self.sim_var.get()
        if not sim and not self.res_var.get().strip():
            messagebox.showinfo("Connect", "Press Scan and choose the "
                                           "instrument, or tick Simulation.")
            return
        try:
            drv = SimulatedAFG() if sim else AFG1022(self.res_var.get().strip())
            drv.on_command = lambda c: self.app.log(f"   SCPI> {c}")
            drv.connect()
            idn = drv.idn()
            drv.output_off()
        except Exception as exc:  # noqa: BLE001
            self.app.log(f"ERROR: connection failed: {exc}")
            messagebox.showerror("Connection failed", str(exc))
            return
        self.driver = drv
        self.conn_var.set(f"Connected: {idn}")
        self.app.log(f"Connected: {idn}")
        self._set_generator_status()
        self.refresh()

    def _disconnect(self):
        if self.running:
            self.stop("disconnected")
        if self.driver is not None:
            try:
                self.driver.close()
            except Exception:  # noqa: BLE001
                pass
        self.driver = None
        self.conn_var.set("Not connected")
        self.app.log("Disconnected from the generator")
        self._set_generator_status()
        self._update_buttons()

    # ------------------------------------------------------------------ run
    def _start(self):
        t0 = time.monotonic()            # the click is t = 0 (= AQUACOSMOS start)
        if self.running or self.driver is None or self.fid is None:
            return
        fid = self.fid
        name = self.app.save_now()
        if name is None:
            messagebox.showerror("Cannot start",
                                 "The session has problems and is not saved: "
                                 "fix them in Plan first.")
            return
        cfg = self.app.sessions[name]
        events = cfg.planned_protocol.get(fid, cfg.protocol[fid])
        blocks, errors, _ = check_experiment(
            events, cfg.fg_carrier_hz, cfg.fg_load, cfg.default_dc,
            cfg.off_labels, self._limits(), cfg.experiment_type)
        if errors:
            self.refresh()
            messagebox.showerror("Cannot start", "\n".join(errors))
            return
        self._run_name, self._run_fid = name, fid
        self._show(blocks, [], [])
        self.runner = Runner(self.driver, blocks, log=self.app.log)
        self.app.log(f"--- sonication of recording {fid}, session {name}")
        self.app.open_log()
        self.runner.start(now=t0)
        self.app.set_locked(True)
        self._update_buttons()
        self._tick()

    def _tick(self):
        self._tick_id = None
        r = self.runner
        if r is None:
            return
        r.poll()
        t = r.elapsed()
        clock = f"{int(t // 60):02d}:{t % 60:04.1f}"
        self.clock_var.set(clock)
        b = r.current
        if self.manual:
            on = r.state == ON
            if on:
                self.state_var.set(f"MANUAL  {b.label}\noff in "
                                   f"{fmt_mmss(b.off_s - t)}")
            self.app.header.set_running(True, ("MANUAL ON " if on
                                               else "MANUAL ") + clock[:5])
            self.clock_lbl.configure(foreground=theme.RED["dark"] if on
                                     else theme.INK)
            if r.running:
                self._tick_id = self.after(TICK_MS, self._tick)
            else:
                self._finished()
            return
        self.timeline.set_cursor(t / 60.0)
        for i in self.tree.get_children():
            self.tree.item(i, tags=())
        on_index = {bb.on_s: i for i, bb in enumerate(r.blocks)}
        real = []
        for rec in r.records:
            iid = str(on_index[rec["planned_on_s"]])
            on, off = rec.get("on_s"), rec.get("off_s")
            self.tree.set(iid, "real_on", _t(on))
            self.tree.set(iid, "real_off", _t(off))
            if off is not None:
                self.tree.item(iid, tags=("done",))
            if on is not None:
                real.append((on / 60.0, (off if off is not None else t) / 60))
        if real != self.timeline.real:
            self.timeline.real = real
            self.timeline.redraw()
        if r.state == ON:
            self.tree.item(str(r.index), tags=("active",))
            self.state_var.set(f"SONICATING  {b.label}\n"
                               f"off in {fmt_mmss(b.off_s - t)}")
        elif r.state == WAITING:
            what = "BASELINE" if r.index == 0 else "OFF"
            self.state_var.set(f"{what}\nnext: {b.label} in "
                               f"{fmt_mmss(b.on_s - t)}")
        self.app.header.set_running(True, ("SONICATING " if r.state == ON
                                           else "RUNNING ") + clock[:5])
        self.clock_lbl.configure(foreground=theme.RED["dark"]
                                 if r.state == ON else theme.INK)
        if r.running:
            self._tick_id = self.after(TICK_MS, self._tick)
        else:
            self._finished()

    def stop(self, reason="stopped by user"):
        """Stop button, Esc, disconnect, window close: output off now."""
        if not self.running:
            return
        if self._tick_id is not None:
            self.after_cancel(self._tick_id)
            self._tick_id = None
        self.runner.stop(reason)
        self._finished()

    def _finished(self):
        r = self.runner
        if r is None:
            return
        self.runner = None
        self.app.header.set_running(False)
        self._set_generator_status()
        self.clock_lbl.configure(foreground=theme.INK)
        if self.manual:
            self.manual = False
            self._manual_finished(r)
            return
        self.timeline.set_cursor(None)
        self.state_var.set(f"ended: {r.end_reason}")
        self.app.set_locked(False)
        self._update_buttons()
        self.app.log(f"--- sonication of recording {self._run_fid}: finished"
                     if r.end_reason == "completed" else
                     f"warning: sonication of recording {self._run_fid} "
                     f"{r.end_reason}")
        if r.off_failed:
            messagebox.showerror("OUTPUT-OFF FAILED",
                                 "Switch the generator output off manually!"
                                 f"\n\n{r.error}")
        elif r.error:
            messagebox.showerror("Sonication aborted", r.error)
        self._write_back(r)

    def _manual_finished(self, r: Runner):
        """A manual block ended: tell, and log it (no session changes)."""
        self._update_buttons()
        delivered = r.records[0] if r.records else None
        if delivered and delivered.get("off_s") is not None:
            took = delivered["off_s"] - delivered["on_s"]
            self.app.log(f"--- manual stimulation {r.end_reason}: CH1 was on "
                         f"for {took:.1f} s")
        else:
            self.app.log(f"warning: manual stimulation {r.end_reason}")
        try:
            append_log(fg_dir(self.app.workspace) / "sonication_log.jsonl",
                       "manual", "", r.record())
        except OSError as exc:
            self.app.log(f"warning: could not write the sonication log: "
                         f"{exc}")
        if r.off_failed:
            messagebox.showerror("OUTPUT-OFF FAILED",
                                 "Switch the generator output off manually!"
                                 f"\n\n{r.error}")
        elif r.error:
            messagebox.showerror("Manual stimulation aborted", r.error)
        self.refresh()
        self.state_var.set(f"manual: {r.end_reason}")

    def _write_back(self, r: Runner):
        """Store the real times in the session file and reload it."""
        ws = self.app.workspace
        name, fid = self._run_name, self._run_fid
        record = r.record()
        try:
            append_log(fg_dir(ws) / "sonication_log.jsonl", name, fid, record)
            cfg = load_session(session_path(name, ws), ws)
            apply_run(cfg, fid, record, cfg.fg_carrier_hz, cfg.fg_load)
            save_session(cfg, ws)
        except Exception as exc:  # noqa: BLE001
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            dump = fg_dir(ws) / f"unsaved_run_{name}_{fid}_{stamp}.json"
            dump.parent.mkdir(parents=True, exist_ok=True)
            dump.write_text(json.dumps(record, indent=2), encoding="utf-8")
            self.app.log(f"ERROR: could not update session {name}: {exc}; "
                         f"the run was saved to {dump}")
            messagebox.showerror("Session not updated",
                                 f"{exc}\n\nThe run was saved to {dump}")
            return
        self.app.after_run(cfg, fid)
        if record["blocks"]:
            text = model.protocol_to_text(cfg.protocol[fid]).replace(
                "\n", " | ")
            self.app.log(f"recording {fid}: protocol set to the real times: "
                         f"{text}")
        else:
            self.app.log(f"recording {fid}: nothing was delivered, the "
                         f"protocol is unchanged")

    def shutdown(self):
        """Window closing: output off, record the run, close the instrument."""
        if self.running:
            self.stop("window closed")
        if self.driver is not None:
            try:
                self.driver.output_off()
                self.driver.close()
            except Exception:  # noqa: BLE001
                pass


def _t(x):
    return "" if x is None else f"{int(x // 60)}:{x % 60:04.1f}"
