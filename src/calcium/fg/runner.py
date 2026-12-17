"""Deliver a schedule of sonication blocks at their times.

The runner has no timer of its own: the GUI calls :meth:`Runner.poll` every
few tens of ms and the runner does whatever is due. Every switch time is
measured from the start (``t0``), so delays never add up.

Safety, as in lifu-gui: each block is programmed with the outputs OFF
(``configure`` -> ``readback`` -> cycle-count check) while waiting for it, so
switching on is only ``output_on``. Any error switches the output off and
aborts the run. :meth:`stop` (Stop, Esc, disconnect, window close) always
sends ``output_off``.
"""
from __future__ import annotations

import time
from dataclasses import asdict
from datetime import datetime
from typing import Callable

from .schedule import Block

IDLE, WAITING, ON, FINISHED = "idle", "waiting", "on", "finished"


class Runner:
    def __init__(self, driver, blocks: list[Block],
                 clock: Callable[[], float] = time.monotonic,
                 log: Callable[[str], None] | None = None):
        self.driver = driver
        self.blocks = blocks
        self.clock = clock
        self.log = log or (lambda _msg: None)
        self.state = IDLE
        self.index = 0                 # block being waited for / delivered
        self.t0: float | None = None
        self.started_at = ""
        self.ended_at = ""
        self.end_reason = ""
        self.error: str | None = None
        self.off_failed = False
        self.records: list[dict] = []  # one per block that was switched on

    # ------------------------------------------------------------ queries
    @property
    def running(self) -> bool:
        return self.state in (WAITING, ON)

    def elapsed(self, now: float | None = None) -> float:
        if self.t0 is None:
            return 0.0
        return (self.clock() if now is None else now) - self.t0

    @property
    def current(self) -> Block | None:
        return self.blocks[self.index] if self.index < len(self.blocks) else None

    # ------------------------------------------------------------ control
    def start(self, now: float | None = None) -> None:
        """Start of imaging (t = 0). Programs the first block, outputs off."""
        self.t0 = self.clock() if now is None else now
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self.state = WAITING
        self.log("Experiment started (t = 0)")
        self._prepare()

    def poll(self, now: float | None = None) -> None:
        """Do every switch that is due at ``now`` (default: the clock)."""
        try:
            while self.running:
                t = self.elapsed(now)
                b = self.current
                if self.state == WAITING and t >= b.on_s:
                    self.driver.output_on()
                    real = self.elapsed()
                    self.records[-1]["on_s"] = round(real, 3)
                    self.state = ON
                    self.log(f"{_clock(real)}  ON  {b.label} "
                             f"(planned {_clock(b.on_s)})")
                elif self.state == ON and t >= b.off_s:
                    self._switch_off()
                    self.index += 1
                    if self.current is None:
                        self._finish("completed")
                    else:
                        self.state = WAITING
                        self._prepare()
                else:
                    break
        except Exception as exc:  # noqa: BLE001
            self._abort(exc)

    def stop(self, reason: str = "stopped by user") -> None:
        """Switch the output off and end the run (safe to call any time)."""
        if not self.running:
            return
        if self.state == ON:
            reason = self._switch_off(reason)
        else:
            try:
                self.driver.output_off()
            except Exception as exc:  # noqa: BLE001
                self.off_failed = True
                reason += " (OUTPUT-OFF COMMAND FAILED)"
                self.error = str(exc)
        self._finish(reason)

    # ------------------------------------------------------------ internals
    def _prepare(self) -> None:
        """Program the current block with the outputs OFF."""
        b = self.current
        try:
            self.driver.configure(b.protocol)
            readback = self.driver.readback()
            self.log("Readback: " + ", ".join(f"{k}={v}"
                                              for k, v in readback.items()))
            got = readback.get("ch1_ncycles", "n/a")
            try:
                held = float(got)
            except ValueError:
                held = None
                self.log("Warning: the generator did not report its cycle "
                         "count; check it on the scope.")
            if held is not None and abs(held - b.protocol.cycles_per_burst) > 0.5:
                raise RuntimeError(
                    f"'{b.label}': the generator holds {got} cycles per burst "
                    f"instead of the requested {b.protocol.cycles_per_burst} "
                    f"(probably clamped). Experiment aborted.")
        except Exception as exc:  # noqa: BLE001
            self._abort(exc)
            return
        self.records.append({
            "label": b.label,
            "planned_on_s": b.on_s, "planned_off_s": b.off_s,
            "on_s": None, "off_s": None,
            "protocol": asdict(b.protocol),
            "derived": {
                "cycles_per_burst": b.protocol.cycles_per_burst,
                "actual_duty_cycle_pct": b.protocol.actual_duty_cycle_pct,
                "n_bursts": b.protocol.n_bursts,
            },
            "instrument_readback": readback,
        })
        self.log(f"Ready: {b.label} at {_clock(b.on_s)} "
                 f"({b.protocol.cycles_per_burst} cycles/burst)")

    def _switch_off(self, reason: str | None = None) -> str | None:
        """Output off and record it; returns ``reason`` (marked if the
        off command failed). Without a reason a failure is raised."""
        try:
            self.driver.output_off()
        except Exception as exc:  # noqa: BLE001
            self.off_failed = True
            self.error = str(exc)
            if reason is not None:
                reason += " (OUTPUT-OFF COMMAND FAILED)"
            else:
                raise
        real = self.elapsed()
        rec = self.records[-1]
        rec["off_s"] = round(real, 3)
        rec["end_reason"] = reason or "completed"
        self.log(f"{_clock(real)}  OFF {rec['label']} "
                 f"(planned {_clock(rec['planned_off_s'])})")
        return reason

    def _abort(self, exc: Exception) -> None:
        self.error = str(exc)
        self.log(f"ERROR: {exc}")
        was_on = self.state == ON
        try:
            self.driver.output_off()
        except Exception as exc2:  # noqa: BLE001
            self.off_failed = True
            self.error += f"\nOutput-off also failed: {exc2}"
        if was_on and self.records and self.records[-1]["off_s"] is None:
            self.records[-1]["off_s"] = round(self.elapsed(), 3)
            self.records[-1]["end_reason"] = "aborted"
        self._finish("aborted: " + str(exc).splitlines()[0])

    def _finish(self, reason: str) -> None:
        # A block programmed but never switched on is not a delivered block.
        self.records = [r for r in self.records if r["on_s"] is not None]
        self.state = FINISHED
        self.end_reason = reason
        self.ended_at = datetime.now().isoformat(timespec="seconds")
        self.log(f"Experiment ended at {_clock(self.elapsed())}: {reason}")

    def record(self) -> dict:
        """Everything about this run, for the session file."""
        return {
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "end_reason": self.end_reason,
            "instrument": getattr(self.driver, "name", "?"),
            "blocks": self.records,
        }


def _clock(seconds: float) -> str:
    s = max(0.0, seconds)
    return f"{int(s // 60):02d}:{s % 60:04.1f}"
