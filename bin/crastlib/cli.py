"""Crastinate Pro's command line, shared by source and frozen builds."""
import base64
import datetime as dt
import os
import re
import sqlite3
import sys
import time

from . import core, platforms, reminders
from .database import connect
from .dates import parse_when, formatted, PastTime
from .help import HELP, CLUMPS

ALIASES = {
    "prob": "add", "what": "show", "noice": "done", "nah": "kill",
    "later": "pause", "ugh": "resume", "schedule": "resume", "oops": "undo",
    "hmm": "edit", "clump": "bundle", "pile": "bundle", "declump": "unbundle",
    "flat": "unbundle", "unbund": "unbundle", "nacho": "merge", "bruh": "spread",
    "omg": "help", "-h": "help", "--help": "help",
}


class Usage(ValueError):
    pass


def encode(text):
    return base64.b64encode(text.encode()).decode() or "-"


def one_line(text):
    return re.sub(r"[\t\r\n]", " ", text)


def add(db, args):
    if not 1 <= len(args) <= 3:
        raise Usage('Usage: crast prob "TASK" ["WHEN" ["INFO"]]')
    task = one_line(args[0].strip())
    if not task:
        raise Usage("Error: empty task.")
    spec = args[1].strip() if len(args) > 1 else "whenever"
    info = one_line(args[2]) if len(args) == 3 else ""
    try:
        due = 0 if spec.lower() == "whenever" else parse_when(spec)
    except PastTime:
        raise Usage("Error: that time is in the past.")
    except ValueError:
        raise Usage(f"Error: could not understand: {spec}")
    before = core.start_change(db)
    used = {r["display_id"] for r in before.values()}
    slot = 1
    while slot in used:
        slot += 1
    db.execute("""INSERT INTO reminders(task_b64,info_b64,created_at,due_at,status,display_id)
                  VALUES(?,?,?,?,?,?)""",
               (encode(task), encode(info), int(time.time()), due, "pending" if due else "whenever", slot))
    core.finish_change(db, "add", before)
    print(f"Added #{slot}: {task}\nWhen: {formatted(due)}")
    if info:
        print(f"Info: {info}")


def lookup(db, slot):
    row = db.execute("SELECT * FROM reminders WHERE display_id=?", (int(slot),)).fetchone()
    if not row:
        raise ValueError(f"#{slot} not found.")
    return dict(row)


def show(db, args):
    db.execute("BEGIN")
    if len(args) == 1 and re.fullmatch("[0-9]+", args[0]):
        row = lookup(db, args[0])
        suspended = core.snapshot_bundles(db).get(row["bundle_id"], {}).get("paused")
        status = core.display_status(row, int(time.time()), suspended)
        fields = [("THING:", args[0]), ("Task:", core.task_text(row)), ("Status:", status),
                  ("When:", formatted(row["due_at"])), ("Info:", reminders.notes(row) or "(none)")]
        for key, value in fields:
            print(f"{key:<9} {value}")
    elif not args or (len(args) == 1 and args[0] in ("active", "all", "paused", "whenever")):
        core.render_bundled_show(db, args[0] if args else "active")
    else:
        raise Usage("Usage: crast what [all|paused|whenever|THING]")


def prompt(label, initial):
    if not sys.stdin.isatty():
        return input()
    try:
        import readline
    except ImportError:
        return input(f"{label} [{initial}]: ") or initial
    readline.set_startup_hook(lambda: readline.insert_text(initial))
    try:
        return input(label + ": ")
    finally:
        readline.set_startup_hook()


def edit_fields(row):
    task = one_line(prompt("Task", core.task_text(row)).strip())
    spec = None
    if row["status"] in core.ACTIVE:
        spec = prompt("When", dt.datetime.fromtimestamp(row["due_at"]).strftime("%m/%d/%Y %H:%M"))
    info = reminders.notes(row)
    if "\n" in info or "\r" in info or encode(info) != row["info_b64"]:
        print(f'Preserving multiline notes. Use crast hmm {row["display_id"]} --info to change them.')
    else:
        info = one_line(prompt("Info", info))
    if not task:
        raise Usage("Error: empty task.")
    fields = dict(task_b64=encode(task), info_b64=encode(info))
    if spec is not None:
        try:
            fields.update(due_at=parse_when(spec), status="pending", notified_at=None, completed_at=None)
        except ValueError:
            raise Usage("Error: invalid/past time.")
    return fields


def change(db, command, args):
    if command == "edit" and len(args) == 2 and args[1] == "--info":
        return core.combine_notes(db, args[:1], single=True)
    if command in ("pause", "resume") and len(args) == 1 and re.fullmatch("[BbCc][0-9]+", args[0]):
        return (core.bundle_pause if command == "pause" else core.bundle_resume)(db, args)
    usage = {"done": "noice THING", "pause": "later THING", "resume": 'ugh THING ["WHEN"]',
             "edit": "hmm THING", "snooze": "snooze THING [DURATION] [--exact]"}
    exact = command == "snooze" and args[-1:] == ["--exact"]
    if exact:
        args = args[:-1]
    if (not args or not re.fullmatch("[0-9]+", args[0])
            or len(args) > (2 if command in ("resume", "snooze") else 1)):
        raise Usage("Usage: crast " + usage[command])
    slot = args[0]
    row = lookup(db, slot)
    rid, status = row["id"], row["status"]
    spec = args[1] if len(args) == 2 else ""
    message = core.task_text(row)
    if command == "snooze":
        if status not in core.ACTIVE:
            raise ValueError(f"#{slot} is {status}. Schedule it with crast ugh {slot}.")
        spec = spec or input("Snooze for [10m]: " if sys.stdin.isatty() else "") or "10m"
        try:
            requested = parse_when(spec)
        except ValueError:
            raise Usage(f"Error: could not understand snooze: {spec}")
        with platforms.notification_gate(db):
            due = core.smart_snooze(db, rid, requested, slot=int(slot), exact=exact)
        print(f"Snoozed #{slot} until {formatted(due)}")
        return
    if command == "pause":
        if status in ("paused", "whenever"):
            label = "unscheduled" if status == "whenever" else "paused"
            print(f"#{slot} is already {label}.")
            return
        fields = dict(status="paused", notified_at=None)
        verb = "Paused"
    elif command == "done":
        fields = dict(status="completed", completed_at=int(time.time()), display_id=None)
        verb = "Completed"
    elif command == "resume":
        if status not in ("paused", "whenever"):
            raise ValueError(f"#{slot} is neither paused nor unscheduled.")
        if not spec and not sys.stdin.isatty():
            raise Usage("Error: a new scheduled time is required.")
        spec = spec or input("Schedule when: ")
        if not spec.strip():
            print("Resume cancelled.")
            return
        try:
            due = parse_when(spec)
        except ValueError:
            raise Usage(f"Error: invalid or past time: {spec}")
        fields = dict(status="pending", due_at=due, notified_at=None, completed_at=None)
        verb = "Scheduled"
    else:
        fields = edit_fields(row)
        verb = "Updated"
        message = core.task_text(fields)
        if "due_at" not in fields:
            message += f"\nStatus: {status}"
    if "due_at" in fields:
        message += "\nWhen: " + formatted(fields["due_at"])
    with platforms.notification_gate(db):
        before = core.start_change(db)
        if before.get(rid) != row:
            raise ValueError("reminder state changed.")
        setters = ", ".join(f"{name}=?" for name in fields)
        db.execute(f"UPDATE reminders SET {setters} WHERE id=?", (*fields.values(), rid))
        core.finish_change(db, command, before)
        if status == "notified":
            platforms.stop_notifications([rid])
    print(f"{verb} #{slot}: {message}")


def dispatch(db, command, args):
    if command == "k":
        if not 1 <= len(args) <= 2:
            raise Usage('Usage: crast k "TASK" ["INFO"]')
        return add(db, [args[0], "whenever", *args[1:]])
    if command in ("done", "pause", "resume", "snooze", "edit"):
        return change(db, command, args)
    if command == "unbundle":
        return core.bundle_command(db, ["unbund", *args])
    if command in ("tick", "_notify"):
        if platforms.isolated():
            if command == "tick":
                print("Development tick: desktop notifications disabled.")
            return
        if command == "_notify":
            if len(args) != 1 or not re.fullmatch("[0-9]+", args[0]):
                raise Usage("Invalid reminder ID.")
            return reminders.deliver(db, int(args[0]), platforms.desktop())
        return reminders.tick(db, platforms.desktop())
    actions = {"add": add, "show": show, "bundle": core.bundle_command,
               "merge": core.combine_notes, "undo": core.undo, "kill": core.discard_tasks,
               "punt": core.punt, "spread": core.spread}
    if command not in actions:
        raise Usage(f"Unknown command: {command}\n{HELP}\n\n{CLUMPS}")
    if command in ("punt", "spread"):
        with platforms.notification_gate(db):
            return actions[command](db, args)
    return actions[command](db, args)


def main():
    if sys.platform == "win32":
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if stream and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    else:
        os.umask(0o077)
    command, *args = sys.argv[1:] or ["help"]
    command = ALIASES.get(command, command)
    try:
        if command == "help":
            print(HELP + "\n\n" + CLUMPS)
        elif command == "bundle" and (not args or args[0] in ("omg", "help", "-h", "--help")):
            print(CLUMPS)
        elif command == "_parse-resume-date":
            if len(args) != 1:
                return 1
            try:
                print(parse_when(args[0], strict=True), end="")
            except PastTime:
                return 2
        else:
            with connect(platforms.data_dir()) as db:
                dispatch(db, command, args)
        return 0
    except Usage as exc:
        print(exc, file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        return 1
    except (ValueError, sqlite3.Error, OverflowError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
