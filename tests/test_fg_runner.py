"""Delivering a schedule (fg/runner.py) and writing it back (fg/record.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.config import SessionConfig                # noqa: E402
from calcium.fg.afg1022 import SimulatedAFG             # noqa: E402
from calcium.fg.record import (append_log, apply_run, real_events,  # noqa: E402
                               run_status)
from calcium.fg.runner import FINISHED, ON, WAITING, Runner   # noqa: E402
from calcium.fg.schedule import build_schedule          # noqa: E402
from calcium.gui import model                           # noqa: E402
from calcium.protocol import build_epochs               # noqa: E402
from calcium.sessionstore import load_session, save_session   # noqa: E402

PLAN = [(0.10, "3V 10Hz@20DC"), (0.30, "STOP"), (0.40, "4V 100Hz@5DC"),
        (1, "STOP"), (1.10, "END")]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_runner(plan=PLAN, driver=None):
    blocks, errors, _ = build_schedule(plan, 1.5e6)
    assert not errors, errors
    clock = Clock()
    drv = driver or SimulatedAFG()
    return Runner(drv, blocks, clock=clock), drv, clock


def at(runner, clock, t):
    clock.t = runner.t0 + t
    runner.poll()


def output_states(drv):
    return [c for c in drv.commands if c.startswith("OUTPut1:STATe")]


class RunnerTiming(unittest.TestCase):
    def test_blocks_switch_at_their_times(self):
        r, drv, clock = make_runner()
        r.start()
        # first block is programmed at start, outputs off
        self.assertEqual(r.state, WAITING)
        self.assertEqual(drv.state["SOURCE1:BURST:NCYCLES"], "30000")
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        at(r, clock, 9.9)
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        n = len(drv.commands)
        at(r, clock, 10.0)
        self.assertEqual(r.state, ON)
        # switching on is only the two output commands (programmed before)
        self.assertEqual(drv.commands[n:], ["OUTPut1:STATe ON", "OUTPut2:STATe ON"])
        at(r, clock, 30.02)
        self.assertEqual(r.state, WAITING)           # second block programmed
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        self.assertEqual(drv.state["SOURCE1:BURST:NCYCLES"], "750")
        at(r, clock, 40.5)
        at(r, clock, 60.0)
        self.assertEqual(r.state, FINISHED)
        self.assertEqual(r.end_reason, "completed")
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        self.assertEqual([(b["on_s"], b["off_s"]) for b in r.records],
                         [(10.0, 30.02), (40.5, 60.0)])

    def test_a_late_poll_catches_up_without_skipping(self):
        """A frozen UI: everything due is done, in order, on the next poll."""
        r, drv, clock = make_runner()
        r.start()
        at(r, clock, 45)
        self.assertEqual(len(r.records), 2)
        self.assertEqual(r.state, ON)
        self.assertEqual(r.current.label, "4V 100Hz@5DC")

    def test_stop_mid_block_switches_off_and_records(self):
        r, drv, clock = make_runner()
        r.start()
        at(r, clock, 15)
        clock.t = r.t0 + 20
        r.stop()
        self.assertEqual(r.state, FINISHED)
        self.assertEqual(r.end_reason, "stopped by user")
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        self.assertEqual(drv.state["OUTPUT2:STATE"], "OFF")
        self.assertEqual(len(r.records), 1)
        self.assertEqual(r.records[0]["off_s"], 20)
        self.assertEqual(r.records[0]["end_reason"], "stopped by user")

    def test_stop_while_waiting_keeps_only_delivered_blocks(self):
        r, drv, clock = make_runner()
        r.start()
        at(r, clock, 5)
        r.stop()
        self.assertEqual(r.records, [])
        self.assertEqual(output_states(drv)[-1], "OUTPut1:STATe OFF")

    def test_clamped_cycle_count_aborts_before_switching_on(self):
        class Clamping(SimulatedAFG):
            def _query(self, cmd):
                if cmd.startswith("SOURce1:BURSt:NCYCles"):
                    return "1000"
                return super()._query(cmd)

        r, drv, clock = make_runner(driver=Clamping())
        r.start()
        self.assertEqual(r.state, FINISHED)
        self.assertIn("aborted", r.end_reason)
        self.assertIn("cycles per burst", r.error)
        self.assertNotIn("OUTPut1:STATe ON", drv.commands)

    def test_error_while_on_switches_off(self):
        class Failing(SimulatedAFG):
            fail = False

            def configure(self, p):
                if self.fail:
                    raise RuntimeError("USB gone")
                super().configure(p)

        drv = Failing()
        r, _, clock = make_runner(driver=drv)
        r.start()
        at(r, clock, 10)
        drv.fail = True
        at(r, clock, 30)                    # off, then programming block 2 fails
        self.assertEqual(r.state, FINISHED)
        self.assertIn("USB gone", r.end_reason)
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")
        self.assertEqual(len(r.records), 1)

    def test_output_off_failure_is_flagged(self):
        class NoOff(SimulatedAFG):
            def output_off(self):
                if getattr(self, "armed", False):
                    raise RuntimeError("no reply")
                super().output_off()

        drv = NoOff()
        r, _, clock = make_runner(driver=drv)
        r.start()
        at(r, clock, 12)
        drv.armed = True
        r.stop()
        self.assertTrue(r.off_failed)
        self.assertIn("OUTPUT-OFF COMMAND FAILED", r.end_reason)


def session(tmp, protocol=None):
    return SessionConfig(name="plan", data_dir=Path(tmp) / "later",
                         out_dir=Path(tmp) / "out", file_ids=["1", "2"],
                         protocol=protocol or {"1": list(PLAN), "2": list(PLAN)},
                         rois_dir=Path(tmp) / "rois", baseline_method="epoch")


class WriteBack(unittest.TestCase):
    def run_exp(self, stop_at=None):
        r, _, clock = make_runner()
        r.start()
        for t in (10.3, 30.6, 41.2, 60.4):
            if stop_at is not None and t > stop_at:
                clock.t = r.t0 + stop_at
                r.stop()
                break
            at(r, clock, t)
        return r.record()

    def test_real_times_replace_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = session(tmp)
            apply_run(cfg, "1", self.run_exp(), 1.5e6, "50")
            self.assertEqual(cfg.planned_protocol["1"], PLAN)
            self.assertEqual(cfg.protocol["1"],
                             [(0.10, "3V 10Hz@20DC"), (0.31, "STOP"),
                              (0.41, "4V 100Hz@5DC"), (1.0, "STOP"),
                              (1.10, "END")])
            self.assertEqual(cfg.protocol["2"], PLAN)
            self.assertEqual(run_status(cfg.fg_runs, "1")[:4], "done")
            self.assertEqual(run_status(cfg.fg_runs, "2"), "planned")
            # the analysis reads it
            eps = build_epochs(cfg.protocol["1"], 30, 40, cfg.off_labels)
            self.assertEqual([(round(s * 60), round(e * 60)) for s, e, *_ in eps],
                             [(10, 31), (41, 60)])
            # it goes through the app form and the session file unchanged
            ws = Path(tmp) / "ws"
            again = model.build_config(model.form_from_config(cfg), ws)
            self.assertEqual(again.protocol, cfg.protocol)
            self.assertEqual(again.planned_protocol, cfg.planned_protocol)
            path = save_session(again, ws)
            loaded = load_session(path, ws)
            self.assertEqual(loaded.planned_protocol, cfg.planned_protocol)
            self.assertEqual(loaded.fg_runs, json.loads(json.dumps(cfg.fg_runs)))

    def test_rerun_keeps_the_original_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = session(tmp)
            apply_run(cfg, "1", self.run_exp(), 1.5e6, "50")
            apply_run(cfg, "1", self.run_exp(stop_at=20), 1.5e6, "50")
            self.assertEqual(cfg.planned_protocol["1"], PLAN)
            self.assertEqual(cfg.protocol["1"],
                             [(0.10, "3V 10Hz@20DC"), (0.20, "STOP"),
                              (1.10, "END")])
            self.assertTrue(run_status(cfg.fg_runs, "1").startswith("stopped"))

    def test_nothing_delivered_keeps_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = session(tmp)
            apply_run(cfg, "1", self.run_exp(stop_at=5), 1.5e6, "50")
            self.assertEqual(cfg.protocol["1"], PLAN)
            self.assertNotIn("1", cfg.planned_protocol)
            self.assertIn("1", cfg.fg_runs)

    def test_same_second_events_stay_increasing(self):
        blocks = [{"label": "A 1V 10Hz", "on_s": 10.2, "off_s": 30.2},
                  {"label": "B 1V 10Hz", "on_s": 30.4, "off_s": 50.0}]
        ev = real_events([(0.50, "END")], blocks)
        # STOP in the same second as B (and as END) is dropped
        self.assertEqual(ev, [(0.10, "A 1V 10Hz"), (0.30, "B 1V 10Hz"),
                              (0.50, "END")])
        model.parse_protocol_text(model.protocol_to_text(ev))   # accepted

    def test_log_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "fg" / "sonication_log.jsonl"
            append_log(log, "plan", "1", self.run_exp())
            lines = [json.loads(x) for x in log.read_text().splitlines()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0]["experiment_t_on_s"], 10.3)
            self.assertEqual(lines[1]["protocol"]["amplitude_vpp"], 4.0)
            self.assertEqual(lines[0]["file_id"], "1")


class OldSessionFiles(unittest.TestCase):
    def test_session_without_generator_fields_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sessions").mkdir()
            d = session(tmp).to_dict()
            for k in ("fg_carrier_hz", "fg_load", "planned_protocol", "fg_runs",
                      "out_dir", "rois_dir"):
                d.pop(k)
            path = ws / "sessions" / "old.json"
            path.write_text(json.dumps({"schema_version": 1, **d, "name": "old"}))
            cfg = load_session(path, ws)
            self.assertEqual((cfg.fg_carrier_hz, cfg.fg_load), (1.5e6, "50"))
            self.assertEqual((cfg.planned_protocol, cfg.fg_runs), ({}, {}))


if __name__ == "__main__":
    unittest.main()
