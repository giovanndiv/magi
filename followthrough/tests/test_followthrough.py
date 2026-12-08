"""Tests for magi_followthrough.py. Synthetic fixtures only; no network, no model.

Run: python3 -I followthrough/tests/test_followthrough.py
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import magi_followthrough as ft  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
NOW = "2026-12-08T12:00:00-05:00"


def model_file(tmp, **over):
    out = {"send": True, "title": "Two things today", "body": "Call billing about the hospital bill.",
           "first_move": "Find the statement.", "items": [{"key": "T-9001", "class": "obligation", "why": "overdue"}],
           "close_these": ["T-9002"]}
    out.update(over)
    p = os.path.join(tmp, "model.json")
    with open(p, "w") as fh:
        json.dump(out, fh)
    return p


class Calendar(unittest.TestCase):
    def setUp(self):
        now = dt.datetime.fromisoformat(NOW).astimezone(ft.TZ)
        files = {"personal": os.path.join(FIX, "personal.ics"), "second": os.path.join(FIX, "second.ics")}
        self.ev = ft.gather_calendar(files, FIX, now)
        self.titles = [e["summary"] for e in self.ev]

    def test_window_and_recurrence(self):
        daily = [e for e in self.ev if e["summary"] == "Daily synthetic reminder"]
        # Dec 8..11 window, Dec 9 excluded by EXDATE -> 8, 10, 11
        self.assertEqual(len(daily), 3)
        self.assertNotIn("Too far ahead", self.titles)
        self.assertNotIn("Cancelled thing", self.titles)
        self.assertIn("Synthetic all-day", self.titles)

    def test_override_and_weekly(self):
        self.assertIn("Synthetic class (moved)", self.titles)
        plain = [e for e in self.ev if e["summary"] == "Synthetic class"]
        self.assertEqual(plain, [], "the Wed Dec 9 instance is replaced by its override")

    def test_cross_calendar_dedupe(self):
        flights = [e for e in self.ev if e["summary"] == "Synthetic flight, outbound"]
        self.assertEqual(len(flights), 1)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state", "state.json")

    def run_main(self, model, now=NOW):
        os.environ["FOLLOWTHROUGH_FAKE_MODEL"] = model
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = ft.main(["--fixtures", FIX, "--state", self.state, "--now", now])
        return code, buf.getvalue()

    def tearDown(self):
        os.environ.pop("FOLLOWTHROUGH_FAKE_MODEL", None)

    def load(self):
        with open(self.state) as fh:
            return json.load(fh)

    def test_send_records_state(self):
        code, out = self.run_main(model_file(self.tmp))
        self.assertEqual(code, 0)
        self.assertIn("[dry-run push] Two things today", out)
        st = self.load()
        self.assertIn("T-9001", st["sent"])
        self.assertEqual(st["closed_offered"], ["T-9002"])
        self.assertEqual(oct(os.stat(self.state).st_mode & 0o777), "0o600")

    def test_quiet_sends_nothing(self):
        code, out = self.run_main(model_file(self.tmp, send=False, title="", body="", first_move="",
                                             items=[], close_these=[]))
        self.assertEqual(code, 0)
        self.assertNotIn("dry-run push", out)
        self.assertEqual(self.load()["sent"], {})

    def test_unknown_keys_dropped(self):
        code, _ = self.run_main(model_file(self.tmp, items=[{"key": "T-NOPE", "class": "obligation", "why": "x"}],
                                           close_these=["T-NOPE"]))
        self.assertEqual(code, 0)
        st = self.load()
        self.assertEqual(st["sent"], {})
        self.assertEqual(st["closed_offered"], [])

    def test_failure_then_notice_on_second(self):
        bad = model_file(self.tmp)
        with open(bad, "w") as fh:
            json.dump({"send": True}, fh)
        code1, out1 = self.run_main(bad)
        code2, out2 = self.run_main(bad)
        self.assertEqual((code1, code2), (3, 3))
        self.assertNotIn("failed", out1.lower())
        self.assertIn("MAGI Follow-Through failed", out2)
        self.assertEqual(self.load()["consecutive_failures"], 2)
        with open(os.path.join(os.path.dirname(self.state), "log.txt")) as fh:
            log = fh.read()
        self.assertNotIn("hospital", log, "log must never carry task text")

    def test_sunday_weekly_line(self):
        code, out = self.run_main(model_file(self.tmp, send=False, title="", body="", first_move="",
                                             items=[], close_these=[]), now="2026-12-13T12:00:00-05:00")
        self.assertEqual(code, 0)
        self.assertIn("MAGI Follow-Through this week", out)
        code, out = self.run_main(model_file(self.tmp, send=False, title="", body="", first_move="",
                                             items=[], close_these=[]), now="2026-12-13T13:00:00-05:00")
        self.assertNotIn("this week", out, "weekly line only once per week")

    def test_prompt_contains_inputs_not_secrets(self):
        st = ft.load_state(self.state)
        with open(os.path.join(FIX, "tasks.json")) as fh:
            tasks = ft.shape_tasks(json.load(fh))
        p = ft.build_prompt(tasks, [], st, dt.datetime.fromisoformat(NOW))
        self.assertIn("T-9001", p)
        self.assertIn("previously_sent", p)
        self.assertNotIn("x-magi-nerv-key", p)


class Env(unittest.TestCase):
    def test_env_must_be_600(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as fh:
            fh.write("NERV_READER_KEY=x\n")
        os.chmod(fh.name, 0o644)
        with self.assertRaises(ft.StageError):
            ft.read_env(fh.name)
        os.chmod(fh.name, 0o600)
        self.assertEqual(ft.read_env(fh.name)["NERV_READER_KEY"], "x")
        os.unlink(fh.name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
