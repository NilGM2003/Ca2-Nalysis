"""Model helpers of the workflow window: timeline, recording status,
per-recording checks, autosave, Scan keeping planned recordings."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.gui import model                         # noqa: E402
from calcium.scan import ScanResult                   # noqa: E402
from calcium.sessionstore import load_all_sessions, load_session    # noqa: E402


def form(tmp, **over):
    f = model.default_form()
    f.update(name="plan1", data_dir=str(Path(tmp) / "data"),
             experiment_type="lifu", file_ids=["1", "2"],
             protocols={"1": "2, 3V 10Hz@20DC\n6, STOP\n8, 4V 100Hz@20DC\n"
                             "12, STOP\n14, END\n15, 6V 10Hz@20DC\n17, STOP",
                        "2": "2, 3V 10Hz@20DC\n6, STOP\n8, 6V 10Hz@20DC"})
    f.update(over)
    return f


class Timeline(unittest.TestCase):
    def test_blocks_colours_end_and_open_blocks(self):
        events = model.parse_protocol_text(form(".")["protocols"]["1"])
        items = model.timeline_items(events)
        self.assertEqual(items["total_min"], 30)
        self.assertEqual(items["end_min"], 14)
        b = items["blocks"]
        self.assertEqual([(x["start"], x["end"]) for x in b],
                         [(2, 6), (8, 12), (15, 17)])
        self.assertEqual([x["short"] for x in b], ["3V", "4V", "6V"])
        self.assertEqual([x["ignored"] for x in b], [False, False, True])
        # same DC x PRF -> same colour, other PRF -> other shade
        self.assertEqual(b[0]["color"], b[2]["color"])
        self.assertNotEqual(b[0]["color"], b[1]["color"])
        last = model.timeline_items(model.parse_protocol_text(
            form(".")["protocols"]["2"]))["blocks"][-1]
        self.assertTrue(last["open"])

    def test_long_protocols_extend_the_axis(self):
        items = model.timeline_items([(2, "1V 10Hz"), (41, "STOP")])
        self.assertEqual(items["total_min"], 45)


class DefaultDutyCycle(unittest.TestCase):
    def test_only_needed_when_a_label_states_no_duty_cycle(self):
        f = form(".")
        self.assertFalse(model.needs_default_dc(f))
        f["protocols"]["2"] = "2, 3V 10Hz\n6, STOP"
        self.assertTrue(model.needs_default_dc(f))
        f["experiment_type"] = "chemical"
        self.assertFalse(model.needs_default_dc(f))

    def test_a_sonicated_plan_counts_too(self):
        f = form(".")
        f["planned_protocol"] = {"1": [[2, "3V 10Hz"], [6, "STOP"]]}
        self.assertTrue(model.needs_default_dc(f))


class Status(unittest.TestCase):
    def test_planned_tifs_sonicated_analysed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            f = form(tmp)
            st = model.recording_status(f, "1", ws)
            self.assertEqual((st["sonicated"], st["tifs"], st["analysed"],
                              st["note"]), (None, False, False, "planned"))
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data" / "1.TIF").write_bytes(b"")
            (ws / "results" / "plan1").mkdir(parents=True)
            (ws / "results" / "plan1" / "1_traces.csv").write_text("x")
            f["fg_runs"] = {"1": {"started_at": "2026-12-14T10:05:00",
                                  "end_reason": "completed", "blocks": []}}
            st = model.recording_status(f, "1", ws)
            self.assertEqual((st["tifs"], st["analysed"], st["note"]),
                             (True, True, "done 10:05"))
            self.assertFalse(model.recording_status(f, "2", ws)["tifs"])


class Checks(unittest.TestCase):
    def test_generator_problems_show_while_planning(self):
        f = form(".")
        ok = model.recording_checks(f, "1")
        self.assertEqual({lvl for lvl, _ in ok}, {"ok"})
        bad = model.recording_checks(f, "2")
        self.assertTrue(any(lvl == "error" and "add a STOP" in t
                            for lvl, t in bad))

    def test_chemical_has_no_generator_checks(self):
        f = form(".", experiment_type="chemical",
                 protocols={"1": "2, ISO\n6, STOP", "2": "1, Yoda1"})
        self.assertEqual([lvl for lvl, _ in model.recording_checks(f, "2")],
                         ["ok"])

    def test_typo_is_reported(self):
        f = form(".", protocols={"1": "two, 3V 10Hz", "2": ""})
        self.assertEqual(model.recording_checks(f, "1")[0][0], "error")
        self.assertEqual(model.recording_checks(f, "2")[0][0], "error")


class Autosave(unittest.TestCase):
    def test_valid_saves_invalid_lists_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, problems = model.try_build(form(tmp), Path(tmp) / "ws")
            self.assertIsNotNone(cfg)
            self.assertEqual(problems, [])
            cfg, problems = model.try_build(form(tmp, data_dir=""),
                                            Path(tmp) / "ws")
            self.assertIsNone(cfg)
            self.assertTrue(problems)

    def test_real_sessions_survive_an_autosave_unchanged(self):
        """Opening a session and autosaving it must not change it."""
        repo = Path(__file__).resolve().parents[1]
        sessions, _ = load_all_sessions(repo)
        sessions["example"] = load_session(repo / "examples" / "example.json",
                                           repo)
        for name, cfg in sessions.items():
            again, problems = model.try_build(model.form_from_config(cfg),
                                              repo)
            if problems:                     # e.g. a session still being planned
                continue
            self.assertEqual(again.to_dict(), cfg.to_dict(), name)


class ScanKeepsPlans(unittest.TestCase):
    def test_planned_recordings_stay_and_found_ones_are_added(self):
        f = model.default_form()
        f["file_ids"] = ["1", "2", "9"]
        f["protocols"] = {"1": "2, 3V 10Hz", "2": "2, 4V 10Hz", "9": ""}
        model.apply_scan(f, ScanResult(Path("."), "calbryte", ["1", "3"], []))
        self.assertEqual(f["file_ids"], ["1", "2", "3"])
        self.assertEqual(f["protocols"]["3"], "")


class PipelineSkipsUnrecorded(unittest.TestCase):
    def test_only_recordings_with_tifs_are_analysed(self):
        from calcium.pipeline import recorded_file_ids
        with tempfile.TemporaryDirectory() as tmp:
            cfg, _ = model.try_build(form(tmp, protocols={
                "1": "2, 3V 10Hz@20DC\n6, STOP",
                "2": "2, 3V 10Hz@20DC\n6, STOP"}), Path(tmp) / "ws")
            with self.assertRaises(FileNotFoundError):
                recorded_file_ids(cfg)
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data" / "2.tif").write_bytes(b"")
            self.assertEqual(recorded_file_ids(cfg), ["2"])


if __name__ == "__main__":
    unittest.main()
