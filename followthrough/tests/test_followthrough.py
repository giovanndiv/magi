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
        self.ev = ft.gather_calendar(files, FIX, now, {})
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
    def write(self, text, mode=0o600):
        fh = tempfile.NamedTemporaryFile("w", delete=False)
        fh.write(text)
        fh.close()
        os.chmod(fh.name, mode)
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_env_must_be_600(self):
        good = "TASK_BRIDGE_URL=https://example.invalid/b\nNERV_READER_KEY=x\nICAL_A=https://example.invalid/a.ics\n"
        with self.assertRaises(ft.StageError):
            ft.read_env(self.write(good, 0o644))
        self.assertEqual(ft.read_env(self.write(good))["NERV_READER_KEY"], "x")

    def test_env_requires_bridge_and_calendar(self):
        with self.assertRaises(ft.StageError):
            ft.read_env(self.write("NERV_READER_KEY=x\nICAL_A=u\n"))
        with self.assertRaises(ft.StageError):
            ft.read_env(self.write("TASK_BRIDGE_URL=u\nNERV_READER_KEY=x\n"))


class Fixes(unittest.TestCase):
    """Regression tests for the PR #83 review findings."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state", "state.json")

    def tearDown(self):
        os.environ.pop("FOLLOWTHROUGH_FAKE_MODEL", None)

    def run_main(self, model, now=NOW):
        os.environ["FOLLOWTHROUGH_FAKE_MODEL"] = model
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = ft.main(["--fixtures", FIX, "--state", self.state, "--now", now])
        return code, buf.getvalue()

    def load(self):
        with open(self.state) as fh:
            return json.load(fh)

    def test_1_quiet_run_does_not_mark_close_offered(self):
        code, out = self.run_main(model_file(self.tmp, send=False, title="", body="", first_move="",
                                             items=[], close_these=["T-9002"]))
        self.assertEqual(code, 0)
        self.assertEqual(self.load()["closed_offered"], [])

    def test_1b_close_offer_only_once(self):
        self.run_main(model_file(self.tmp))
        self.assertEqual(self.load()["closed_offered"], ["T-9002"])
        code, out = self.run_main(model_file(self.tmp, items=[], body="Different text entirely."))
        # T-9002 already offered: dropped from close_these; calendar-only push goes out once
        self.assertEqual(self.load()["closed_offered"], ["T-9002"])

    def test_2_weekly_failure_does_not_fail_run_or_repush(self):
        real = ft.deliver
        def flaky(env, title, body, tag, dry):
            if tag == "magi-followthrough-weekly":
                raise ft.StageError("deliver", "boom")
            return real(env, title, body, tag, dry)
        ft.deliver = flaky
        try:
            code, out = self.run_main(model_file(self.tmp), now="2026-12-13T12:00:00-05:00")
        finally:
            ft.deliver = real
        self.assertEqual(code, 0)
        self.assertIn("T-9001", self.load()["sent"], "state saved before the weekly line")

    def test_3_code_guard_suppresses_unchanged_repeat(self):
        m = model_file(self.tmp, items=[{"key": "T-9003", "class": "decision", "why": "x"}], close_these=[])
        code1, out1 = self.run_main(m)
        code2, out2 = self.run_main(m, now="2026-12-08T13:00:00-05:00")
        self.assertIn("dry-run push", out1)
        self.assertNotIn("dry-run push", out2, "model said send, code held it back as a repeat")
        self.assertEqual(self.load()["weeks"]["2026-W50"].get("suppressed"), 1)

    def test_3b_calendar_only_push_not_repeated(self):
        m = model_file(self.tmp, items=[], close_these=[], body="Flight tomorrow evening; pack tonight.")
        _, out1 = self.run_main(m)
        _, out2 = self.run_main(m, now="2026-12-08T13:00:00-05:00")
        self.assertIn("dry-run push", out1)
        self.assertNotIn("dry-run push", out2)

    def test_3c_escalation_day_allows_resend(self):
        m = model_file(self.tmp, items=[{"key": "T-9004", "class": "obligation", "why": "due"}], close_these=[])
        self.run_main(m)                                            # Dec 8, due Dec 9
        _, out = self.run_main(m, now="2026-12-09T12:00:00-05:00")  # due today
        self.assertIn("dry-run push", out)

    def test_4_safety_blocks_secrets_urls_tokens(self):
        env = {"NERV_READER_KEY": "sekrit-key-value-123"}
        for bad in ("your key is sekrit-key-value-123", "see https://calendar.google.com/x",
                    "token AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", "file private.ics"):
            with self.assertRaises(ft.StageError, msg=bad):
                ft.safety_check(["title", bad], env)
        ft.safety_check(["Pay the bill", "Call billing at the number on the statement."], env)
        code, _ = self.run_main(model_file(self.tmp, body="Open https://evil.example now"))
        self.assertEqual(code, 3)

    def test_6_failure_notice_once_per_streak_any_stage(self):
        bad = model_file(self.tmp)
        with open(bad, "w") as fh:
            json.dump({"send": True}, fh)
        outs = [self.run_main(bad)[1] for _ in range(3)]
        self.assertNotIn("failed", outs[0])
        self.assertIn("MAGI Follow-Through failed", outs[1])
        self.assertNotIn("MAGI Follow-Through failed", outs[2], "one notice per failure streak")
        self.run_main(model_file(self.tmp))
        self.assertFalse(self.load()["failure_notified"], "a success resets the streak")

    def test_8_ical_month_end_until_and_unsupported(self):
        w0 = dt.datetime(2026, 1, 1, tzinfo=ft.TZ)
        w1 = dt.datetime(2026, 6, 1, tzinfo=ft.TZ)
        stats = {}
        start = dt.datetime(2026, 1, 31, 9, tzinfo=ft.TZ)
        occ = ft.expand({"start": start, "rrule": "FREQ=MONTHLY"}, w1, stats)
        self.assertEqual([o.month for o in occ], [1, 3, 5], "skips months without a 31st, keeps going")
        day = dt.date(2026, 3, 1)
        occ = ft.expand({"start": dt.datetime(2026, 3, 1, 18, tzinfo=ft.TZ), "rrule": "FREQ=DAILY;UNTIL=20260303"},
                        w1, stats)
        self.assertEqual(len(occ), 3, "date-only UNTIL includes its whole day")
        occ = ft.expand({"start": start, "rrule": "FREQ=YEARLY;BYDAY=1MO"}, w1, stats)
        self.assertEqual(occ, [start])
        self.assertEqual(stats.get("unsupported_rules"), 1)

    def test_r2_1_dry_run_never_writes_state(self):
        os.environ["FOLLOWTHROUGH_FAKE_MODEL"] = model_file(self.tmp)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = ft.main(["--fixtures", FIX, "--state", self.state, "--now", NOW, "--dry-run"])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.state), "--dry-run must not create or change state")

    def test_r2_2_cancelled_exception_suppresses_occurrence(self):
        ics = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:s1
DTSTART;TZID=America/New_York:20261207T090000
RRULE:FREQ=DAILY
SUMMARY:Standup
END:VEVENT
BEGIN:VEVENT
UID:s1
RECURRENCE-ID;TZID=America/New_York:20261209T090000
DTSTART;TZID=America/New_York:20261209T090000
STATUS:CANCELLED
SUMMARY:Standup
END:VEVENT
END:VCALENDAR"""
        w0 = dt.datetime(2026, 12, 8, tzinfo=ft.TZ)
        ev = ft.parse_ics(ics, "t", w0, w0 + dt.timedelta(days=4), {})
        days = sorted(e["when"][:10] for e in ev)
        self.assertEqual(days, ["2026-12-08", "2026-12-10", "2026-12-11"])

    def test_r2_3_monthly_nth_weekday(self):
        stats = {}
        w1 = dt.datetime(2026, 5, 1, tzinfo=ft.TZ)
        first_mon = ft.expand({"start": dt.datetime(2026, 1, 5, 18, tzinfo=ft.TZ),
                               "rrule": "FREQ=MONTHLY;BYDAY=1MO"}, w1, stats)
        self.assertEqual([o.day for o in first_mon], [5, 2, 2, 6])  # Jan 5, Feb 2, Mar 2, Apr 6 2026
        last_fri = ft.expand({"start": dt.datetime(2026, 1, 30, 12, tzinfo=ft.TZ),
                              "rrule": "FREQ=MONTHLY;BYDAY=-1FR"}, w1, stats)
        self.assertEqual([(o.month, o.day) for o in last_fri], [(1, 30), (2, 27), (3, 27), (4, 24)])
        self.assertEqual(stats, {}, "supported rules are not counted as unsupported")

    def test_r2_3b_calendar_note_when_unsupported(self):
        st = ft.load_state(self.state)
        now = dt.datetime.fromisoformat(NOW)
        self.assertIn('"calendar_note": ""', ft.build_prompt([], [], st, now, {}))
        self.assertIn("may be incomplete", ft.build_prompt([], [], st, now, {"unsupported_rules": 1}))

    def test_9_compose_body_cuts_cleanly(self):
        body = "First sentence here. " * 20
        out = ft.compose_body(body.strip(), "Do the thing.", limit=120)
        self.assertLessEqual(len(out), 120)
        self.assertTrue(out.endswith(".") or out.endswith("…"))

    def test_casper_limits(self):
        long_body = "Call billing about the bill. " * 20
        out = ft.compose_body(long_body, "Find the statement first.")
        self.assertLessEqual(len(out), 240, "CASPER rejects bodies over 240 characters")
        code, printed = self.run_main(model_file(self.tmp, title="Today two things " * 6, body=long_body))
        self.assertEqual(code, 0)
        title, body = printed.split("\n", 1)
        self.assertLessEqual(len(title.replace("[dry-run push] ", "")), 40)
        self.assertLessEqual(len(body.strip()), 240)

    def test_user_agent_set(self):
        self.assertTrue(ft.USER_AGENT.startswith("magi-followthrough/"))

    def test_lockscreen_contract(self):
        code, out = self.run_main(model_file(self.tmp, title="Call ER billing about the statement today please",
                                             body="Open the statement and call the number on it.", first_move=""))
        self.assertEqual(code, 0)
        title, body = out.replace("[dry-run push] ", "").split("\n", 1)
        self.assertLessEqual(len(title), 40)
        self.assertFalse(title.endswith(("statemen", "stat")), "title cut at a word boundary")
        self.assertNotIn("First:", body, "empty first_move adds no extra line")

    def test_9b_non_string_fields_rejected(self):
        code, _ = self.run_main(model_file(self.tmp, title=["x"]))
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main(verbosity=1)
