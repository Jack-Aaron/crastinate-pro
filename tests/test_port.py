"""Run with python -m unittest discover -s tests on either supported OS."""
import concurrent.futures
import contextlib
import datetime as dt
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
from crastlib import cli, core, database, dates, platforms, reminders, windows


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="crast test ")
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "données 雪"
        env = patch.dict(os.environ, HOME=tmp.name, LOCALAPPDATA=tmp.name,
                         CRAST_DEV_ISOLATED="1", CRAST_TEST_DIR=str(self.directory),
                         NO_COLOR="1", PYTHONUTF8="1")
        env.start()
        self.addCleanup(env.stop)

    def crast(self, *args, stdin="", code=0, **env):
        result = subprocess.run([sys.executable, ROOT / "bin/crast", *args],
                                input=stdin, encoding="utf-8", capture_output=True,
                                env={**os.environ, **env}, timeout=30)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def rows(self):
        with database.connect(self.directory) as db:
            return list(core.snapshot(db).values())


class CLI(Sandbox):
    def test_aliases_and_help(self):
        self.assertEqual(cli.ALIASES, {
            "prob": "add", "what": "show", "noice": "done", "nah": "kill",
            "later": "pause", "ugh": "resume", "schedule": "resume", "oops": "undo",
            "hmm": "edit", "clump": "bundle", "pile": "bundle", "declump": "unbundle",
            "flat": "unbundle", "unbund": "unbundle", "nacho": "merge", "bruh": "spread",
            "omg": "help", "-h": "help", "--help": "help"})
        help_text = self.crast("omg")
        self.assertEqual(self.crast(), help_text)
        self.assertIn(self.crast("pile", "help"), help_text)
        self.assertEqual(self.crast("clump", "omg"),
                         self.crast("clump", "help"))
        self.assertIn("crast clump omg", help_text)
        self.assertNotIn("crast clump help", help_text)
        self.crast("bad", code=2)
        self.crast("prob", " ", code=2)
        self.crast("prob", "bad", "not-a-date", code=2)
        self.crast("what", "1", code=1)

    def test_lifecycle(self):
        title = """O'Brien "朝" ☕ & $HOME %windir%"""
        self.crast("k", title, "café")
        self.crast("prob", "B", "whenever")
        self.assertIn(title, self.crast("what", "whenever"))
        self.assertIn("café", self.crast("show", "1"))
        self.crast("snooze", "1", "1h", code=1)
        self.crast("schedule", "1", "tomorrow 10am")
        self.crast("later", "1")
        self.assertIn("not now", self.crast("what", "paused"))
        self.crast("ugh", "1", "tomorrow morning")
        self.crast("hmm", "1", stdin="new\nin 2 hours\nmore\n")
        self.assertIn("more", self.crast("what", "1"))
        self.crast("noice", "1")
        self.assertIn("noice", self.crast("show", "all"))
        self.assertNotIn("new", self.crast("what"))
        self.assertIn("#1:", self.crast("add", "reuse"))
        self.assertIn("Restored #3", self.crast("undo", stdin="1\n"))
        self.crast("oops", "--last")
        self.crast("undo", "--last")
        self.crast("oops", "--last")
        self.assertIn("finna", self.crast("show", "1"))
        self.crast("oops", "--last")
        self.assertIn(title, self.crast("show", "1"))

    def test_clumps_and_merge(self):
        self.crast("add", "A", "tomorrow 11am", "A notes")
        self.crast("k", "B", "B notes")
        self.crast("k", "C", "C notes")
        self.crast("bundle", "create", "予定", "1")
        self.crast("clump", "add", "B1", "2", "3")
        self.crast("pile", "rename", "C1", "café")
        self.assertIn("café", self.crast("clump", "list"))
        self.crast("pause", "C1")
        listing = self.crast("what")
        self.assertIn("can't even", listing)
        self.assertIn("└─", listing)
        self.assertNotIn("\033", listing)
        self.assertNotIn("B notes", self.crast("show", "paused"))
        self.assertIn("whenever", self.crast("clump", "show", "C1"))
        with database.connect(self.directory) as db:
            db.execute("UPDATE reminders SET due_at=1 WHERE display_id=1")
        self.crast("ugh", "C1", stdin="invalid\ntomorrow 11am\ny\n")
        self.assertIn("finna", self.crast("what", "1"))
        self.crast("clump", "remove", "C1", "3")
        self.crast("flat", "C1")
        self.crast("oops", "--last")
        self.assertIn("2 reminders", self.crast("bundle", "list"))
        self.crast("declump", "C1")
        for bad in ("01", "999", "C1"):
            self.crast("nah", "1", bad, code=1)
            self.crast("nacho", "1", bad, code=1)
        self.crast("merge", "1", "2", "3", stdin="n\n")
        self.assertEqual(len(self.rows()), 3)
        self.crast("nacho", "1", "2", "3", stdin="y\n")
        detail = self.crast("what", "1")
        self.assertLess(detail.index("B notes"), detail.index("C notes"))
        self.crast("oops", "--last")
        self.crast("kill", "1", "2", "3")
        self.assertEqual(self.rows(), [])
        self.crast("oops", "--last")
        self.assertEqual(len(self.rows()), 3)

    def test_undo_restoration_ids(self):
        self.crast("k", "Example task")
        self.crast("nah", "1")
        output = self.crast("oops", "--last")
        self.assertIn("Undone: kill (1 reminder, 0 clumps).", output)
        self.assertIn("Restored: #01 · Example task", output)

        self.crast("clump", "create", "Example clump", "1")
        self.crast("declump", "C1")
        output = self.crast("oops", "--last")
        self.assertIn("Restored: C1 · Example clump", output)
        self.assertIn("Restored: #01 · Example task", output)

    def test_editor(self):
        editor = self.directory / "edit notes.py"
        self.crast("k", "A")
        editor.write_text("from pathlib import Path\nimport sys\n"
                          "Path(sys.argv[1]).write_bytes(b'first\\nsecond\\n')\n")
        visual = f'"{sys.executable}" "{editor}"'
        self.crast("k", "B", "source notes")
        self.crast("nacho", "1", "2", "--edit", stdin="y\n", VISUAL=visual)
        self.assertIn("first\nsecond", self.crast("what", "1"))
        self.crast("oops", "--last")
        self.assertIn("source notes", self.crast("what", "2"))
        self.crast("edit", "1", "--info", stdin="y\n", VISUAL=visual)
        self.crast("hmm", "1", stdin="new\n")
        self.assertIn("first\nsecond", self.crast("what", "1"))

    def test_spacing(self):
        for name in ("A", "B"):
            self.crast("prob", name, "tomorrow 10:00")
        due = self.rows()[0]["due_at"]
        self.assertIn("+30m", self.crast("bruh"))
        self.assertEqual(self.rows()[1]["due_at"], due)
        self.crast("spread", "--apply")
        self.assertEqual(self.rows()[1]["due_at"], due + 1800)
        self.crast("snooze", "2", "tomorrow 10am", "--exact")
        self.assertEqual(self.rows()[1]["due_at"], due)
        self.crast("snooze", "2", "tomorrow 10am")
        self.assertEqual(self.rows()[1]["due_at"], due + 1800)
        self.crast("punt", "1")
        self.assertEqual(self.rows()[0]["due_at"], due)

    def test_history_and_punt(self):
        self.crast("prob", "overdue", "tomorrow 9am")
        self.crast("prob", "suspended", "tomorrow 10am")
        self.crast("prob", "paused", "tomorrow 2pm")
        self.crast("k", "unscheduled")
        self.crast("clump", "create", "Test", "2")
        self.crast("later", "C1")
        self.crast("pause", "3")
        yesterday = dt.date.today() - dt.timedelta(days=1)
        due = int(dt.datetime.combine(yesterday, dt.time(9, 15)).timestamp())
        with database.connect(self.directory) as db:
            db.execute("UPDATE reminders SET due_at=? WHERE due_at>0", (due,))
        self.assertIn("No reminders", self.crast("punt"))
        before = self.rows()
        self.crast("punt", "--all")
        after = self.rows()
        self.assertEqual(after[1:], before[1:])
        self.assertEqual(dt.datetime.fromtimestamp(after[0]["due_at"]).time(), dt.time(9, 15))
        self.assertEqual(core.local_day(after[0]["due_at"]), dt.date.today() + dt.timedelta(days=1))
        self.crast("undo", "--last")
        self.assertEqual(self.rows(), before)

    def test_rendering(self):
        self.assertEqual(core.text_width("A雪e\u0301"), 4)
        self.crast("prob", "雪", "tomorrow 1pm")
        with database.connect(self.directory) as db:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), patch.object(core, "color_enabled", return_value=True):
                core.render_bundled_show(db, "active")
            self.assertIn("\033[38;2;", out.getvalue())
            self.assertIn("雪", out.getvalue())
        self.assertNotIn("\033", self.crast("what"))

    def test_concurrent_first_use(self):
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda i: self.crast("k", str(i)), range(12)))
        with database.connect(self.directory) as db:
            self.assertEqual(sorted(r["display_id"] for r in core.snapshot(db).values()), list(range(1, 13)))
            self.assertEqual(db.execute("SELECT count(*) FROM crast_undo_log").fetchone()[0], 12)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_legacy_database(self):
        self.directory.mkdir()
        with contextlib.closing(sqlite3.connect(self.directory / "crast.db")) as db:
            db.executescript("""
                CREATE TABLE bundles(id INTEGER PRIMARY KEY, name TEXT);
                INSERT INTO bundles VALUES(1,'Legacy');
                CREATE TABLE reminders(id INTEGER PRIMARY KEY,task_b64 TEXT,info_b64 TEXT,
                    created_at INTEGER,due_at INTEGER,status TEXT,notified_at INTEGER,
                    completed_at INTEGER,snooze_count INTEGER,last_snoozed_at INTEGER);
                INSERT INTO reminders VALUES(25,'QQ==','-',1,100,'pending',NULL,NULL,0,NULL);
                INSERT INTO reminders VALUES(26,'Qg==','-',1,100,'completed',NULL,2,0,NULL);
            """)
        with database.connect(self.directory) as db:
            self.assertEqual(core.snapshot_bundles(db)[1]["paused"], 0)
            row = core.snapshot(db)[25]
            self.assertEqual(row["display_id"], 1)
            self.assertIsNone(core.snapshot(db)[26]["display_id"])
            del row["bundle_id"]
            db.execute("INSERT INTO crast_undo_log(command,created_at,changes_json) VALUES('add',1,?)",
                       (json.dumps([dict(before=None, after=row)]),))
        self.crast("oops", "--last")
        self.assertEqual([r["id"] for r in self.rows()], [26])

    def test_failed_migration_rolls_back(self):
        with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
            db.execute("CREATE TABLE reminders(id INTEGER PRIMARY KEY, display_id INTEGER)")
            db.executemany("INSERT INTO reminders(display_id) VALUES(?)", [(1,), (1,)])
            with self.assertRaises(sqlite3.IntegrityError):
                database.initialize(db)
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(reminders)")], ["id", "display_id"])
            self.assertFalse(db.execute("PRAGMA table_info(bundles)").fetchall())


class Dates(unittest.TestCase):
    def test_dates(self):
        base = dt.datetime(2030, 1, 7, 11, 15)
        now = int(base.timestamp())
        for spec, expected in [
            ("in 1 hour", base + dt.timedelta(hours=1)), ("30m", base + dt.timedelta(minutes=30)),
            ("2 hours from now", base + dt.timedelta(hours=2)), ("1d", base + dt.timedelta(days=1)),
            ("tomorrow morning", dt.datetime(2030, 1, 8, 9)), ("9am", dt.datetime(2030, 1, 8, 9)),
            ("tomorrow 12pm", dt.datetime(2030, 1, 8, 12)), ("3pm", dt.datetime(2030, 1, 7, 15)),
            ("next friday 3pm", dt.datetime(2030, 1, 11, 15)), ("next monday", dt.datetime(2030, 1, 14)),
            ("2030-01-08 09:00", dt.datetime(2030, 1, 8, 9)), ("01/08/2030 09:00", dt.datetime(2030, 1, 8, 9))
        ]:
            with self.subTest(spec=spec):
                self.assertEqual(dates.parse_when(spec, now=now), int(expected.timestamp()))
        with self.assertRaises(dates.PastTime):
            dates.parse_when("9am", strict=True, now=now)
        with self.assertRaises(dates.PastTime):
            dates.parse_when("2020-01-01", now=now)

    @unittest.skipUnless(hasattr(time, "tzset"), "Host zone changes require tzset")
    def test_dst(self):
        try:
            with patch.dict(os.environ, TZ="America/Chicago"):
                time.tzset()
                for month, day, hours in [(3, 7, 23), (10, 31, 25)]:
                    base = dt.datetime(2026, month, day, 12)
                    epoch = int(base.timestamp())
                    next_day = core.move_to_day(epoch, base.date() + dt.timedelta(days=1))
                    self.assertEqual(next_day - epoch, hours * 3600)
                    self.assertEqual(dates.parse_when("1d", now=epoch), next_day)
                    self.assertEqual(dates.parse_when("24h", now=epoch), epoch + 86400)
        finally:
            time.tzset()


class Desktop(Sandbox):
    def setUp(self):
        super().setUp()
        self.crast("prob", "A & <雪>", "tomorrow 9am", "notes")
        self.crast("k", "B")
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.db = stack.enter_context(database.connect(self.directory))
        self.db.execute("UPDATE reminders SET due_at=100 WHERE id=1")
        self.desktop = Mock(launch=None)
        self.desktop.show.return_value = None
        self.desktop.ready.return_value = True
        self.desktop.recent_input.return_value = True

    def test_paths_isolation(self):
        self.assertIn("disabled", self.crast("tick"))
        with patch.dict(os.environ, CRAST_DEV_ISOLATED="0"):
            with patch.object(sys, "platform", "win32"):
                self.assertEqual(platforms.data_dir(), self.directory.parent / "Crastinate Pro")
            with patch.object(sys, "platform", "linux"), patch.object(Path, "home", return_value=self.directory):
                self.assertEqual(platforms.data_dir(), self.directory / ".local/share/crast")

    def test_delivery_and_stale_action(self):
        self.desktop.ready.return_value = False
        reminders.tick(self.db, self.desktop)
        self.desktop.show.assert_not_called()
        self.desktop.ready.return_value = True
        self.desktop.show.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            reminders.tick(self.db, self.desktop)
        self.assertEqual(self.rows()[0]["status"], "pending")
        self.desktop.show.side_effect = None
        with contextlib.redirect_stdout(io.StringIO()):
            reminders.tick(self.db, self.desktop)
            reminders.tick(self.db, self.desktop)
        self.assertEqual(self.desktop.show.call_count, 2)
        self.desktop.briefing.assert_called_once()
        generation, title, body = self.desktop.show.call_args.args
        self.assertIn("MISSED", title)
        self.assertIn("notes", body)
        self.assertEqual(self.rows()[0]["status"], "notified")
        self.crast("snooze", "1", "1h")
        reminders.respond(self.db, generation, "done", self.desktop)
        self.assertEqual(self.rows()[0]["status"], "pending")

    @unittest.skipUnless(sys.platform == "win32", "Windows Runtime required")
    def test_winrt_xml_without_delivery(self):
        xml = windows.toast_xml("Test", "A & <雪>", "crastinate-pro://toast/1/" + "a"*32 + "/")
        windows.transport("validate", tag="1", xml=xml)

    def test_one_failure_does_not_block_later_reminders(self):
        self.db.execute("UPDATE reminders SET due_at=200, status='pending' WHERE id=2")
        self.desktop.show.side_effect = [RuntimeError("rejected"), None]
        with self.assertRaises(RuntimeError):
            reminders.tick(self.db, self.desktop)
        self.assertEqual([r["status"] for r in self.rows()], ["pending", "notified"])

    def test_invalid_custom_snooze(self):
        self.desktop.show.return_value = lambda: "snooze"
        self.desktop.ask_snooze.return_value = "not-a-date"
        reminders.deliver(self.db, 1, self.desktop)
        self.desktop.snooze_error.assert_called_once()
        self.assertEqual(self.rows()[0]["status"], "notified")

    def test_concurrent_delivery(self):
        def deliver():
            with database.connect(self.directory) as db:
                reminders.deliver(db, 1, self.desktop)

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(deliver) for _ in range(2)]
            for future in futures:
                future.result()
        self.desktop.show.assert_called_once()
        self.assertEqual(self.rows()[0]["status"], "notified")

    def test_windows_toast(self):
        with patch.object(windows, "transport") as transport, patch.object(windows, "ready", return_value=True):
            reminders.deliver(self.db, 1, windows)
            xml = ET.fromstring(transport.call_args.kwargs["xml"])
            self.assertIn("A & <雪>", xml.findall(".//text")[1].text)
            actions = {a.get("content"): a.get("arguments") for a in xml.findall(".//action")}
            uri = actions["noice"]
            windows.activate(self.db, uri + '" --help')
            windows.activate(self.db, uri.replace(uri.split("/")[-2], "0"*32))
            self.assertEqual(self.rows()[0]["status"], "notified")
            self.db.execute("UPDATE reminders SET status='pending', notified_at=NULL WHERE id=1")
            reminders.deliver(self.db, 1, windows)
            windows.activate(self.db, uri)
            self.assertEqual(self.rows()[0]["status"], "notified")
            xml = ET.fromstring(transport.call_args.kwargs["xml"])
            windows.activate(self.db, xml.find(".//action[@content='noice']").get("arguments"))
            self.assertEqual(self.rows()[0]["status"], "completed")
            transport.assert_called_with("remove", tags=["1"])
            self.assertFalse(windows.ticket(1).exists())

    def test_cancel_and_suspend(self):
        self.crast("clump", "create", "Test", "1")
        reminders.deliver(self.db, 1, self.desktop)
        with patch.object(core, "stop_notifications") as cancel, contextlib.redirect_stdout(io.StringIO()):
            core.bundle_pause(self.db, ["C1"])
            cancel.assert_called_once_with([1])
        reminders.respond(self.db, self.desktop.show.call_args.args[0], "done", self.desktop)
        self.assertEqual(self.rows()[0]["status"], "notified")
        self.assertIsNone(reminders.overview(self.db, int(time.time())))

    def test_action_snoozes_and_undo(self):
        self.desktop.show.return_value = lambda: "snooze"
        self.desktop.ask_snooze.return_value = "10m"
        reminders.deliver(self.db, 1, self.desktop)
        self.assertEqual(self.rows()[0]["snooze_count"], 1)
        self.crast("oops", "--last")
        self.assertEqual(self.rows()[0]["snooze_count"], 0)


if __name__ == "__main__":
    unittest.main()
