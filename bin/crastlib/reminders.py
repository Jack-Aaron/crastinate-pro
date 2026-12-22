"""Due checks, desktop actions and the daily overview."""
import base64
import datetime as dt
from pathlib import Path
import time

from . import core
from .dates import formatted, parse_when
from .platforms import notification_gate

VISIBLE = """NOT EXISTS (SELECT 1 FROM bundles b
             WHERE b.id=reminders.bundle_id AND b.paused=1)"""


def notes(row):
    value = row["info_b64"]
    return "" if value == "-" else base64.b64decode(value).decode("utf-8", "replace")


def content(row, now):
    late = now - row["due_at"]
    title = "Crastinate Pro Reminder"
    when = formatted(row["due_at"])
    body = f"Due: {when}"
    if late >= 120:
        parts = []
        for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
            count, late = divmod(late, size)
            if count:
                parts.append(f"{count} {unit}" + ("s" if count > 1 else ""))
        title = "MISSED — " + title
        body = f"Originally scheduled: {when}\nOverdue by: " + ", ".join(parts)
    info = notes(row)
    return title, core.task_text(row) + "\n" + body + ("\n\n" + info if info else "")


def deliver(db, rid, desktop):
    if not desktop.ready():
        return
    with notification_gate(db):
        now = int(time.time())
        row = db.execute(f"""SELECT * FROM reminders WHERE id=? AND status='pending'
                         AND due_at<=? AND display_id IS NOT NULL AND {VISIBLE}""", (rid, now)).fetchone()
        if row is None:
            return
        title, body = content(row, now)
        due = row["due_at"]
        # The transport must acknowledge delivery before the status changes.
        sent = int(time.time())
        generation = (rid, due, sent)
        wait = desktop.show(generation, title, body)
        try:
            changed = db.execute(f"""UPDATE reminders SET status='notified', notified_at=?
                                  WHERE id=? AND status='pending' AND due_at=? AND {VISIBLE}""",
                                 (sent, rid, due)).rowcount
            if not changed:
                desktop.cancel([rid])
                return
        except Exception:
            desktop.cancel([rid])
            raise
    # D-Bus holds the original connection. Windows activates a separate process.
    if wait:
        action = wait()
        if action:
            try:
                respond(db, generation, action, desktop)
            except ValueError:
                if action != "snooze":
                    raise
                desktop.snooze_error()


def respond(db, generation, action, desktop, valid=lambda: True):
    rid, due, sent = generation

    def current():
        return db.execute(f"""SELECT * FROM reminders WHERE id=? AND due_at=? AND notified_at=?
                              AND status='notified' AND {VISIBLE}""", generation).fetchone()

    with notification_gate(db):
        row = current()
        if row is None or not valid():
            return
    if action == "details":
        body = core.task_text(row) + "\n\n"
        if notes(row):
            body += notes(row) + "\n\n"
        body += f"Scheduled: {formatted(due)}\nStatus: panic\nSnoozed: {row['snooze_count']} time(s)"
        desktop.details(row["display_id"], body)
        return
    if action == "snooze":
        spec = desktop.ask_snooze(row["display_id"])
        if not spec:
            return
        requested = parse_when(spec)
    elif action != "done":
        return
    with notification_gate(db):
        if not valid() or current() is None:
            return
        if action == "done":
            before = core.start_change(db)
            if current() is None:
                db.rollback()
                return
            db.execute("""UPDATE reminders SET status='completed', completed_at=?, display_id=NULL
                          WHERE id=?""", (int(time.time()), rid))
            core.finish_change(db, "done", before)
        else:
            chosen = core.smart_snooze(db, rid, requested, generation=(due, sent))
        desktop.acknowledge(rid)
    if action == "snooze":
        desktop.snoozed(row["display_id"], formatted(chosen))


def overview(db, now):
    today = core.local_day(now)
    start = core.midnight(today)
    end = core.midnight(today + dt.timedelta(days=1))
    sections = {"TODAY": [], "OVERDUE": [], "PAUSED": []}
    rows = db.execute(f"""SELECT * FROM reminders WHERE (status='paused'
                      OR (status IN ('pending','notified') AND due_at<?))
                      AND {VISIBLE} ORDER BY due_at,id""", (end,))
    for row in rows:
        due = row["due_at"]
        task = core.task_text(row)
        if row["status"] == "paused":
            section = "PAUSED"
        elif due < start:
            section = "OVERDUE"
        else:
            section = "TODAY"
            task = f"{dt.datetime.fromtimestamp(due):%H:%M} — {task}"
            if row["status"] == "notified":
                task += " (overdue)"
            elif due <= now:
                task += " (due)"
        sections[section].append(f'• #{row["display_id"]} — {task}')
    if any(sections.values()):
        return "\n\n".join(name + "\n" + ("\n".join(lines) or "None")
                            for name, lines in sections.items())


def tick(db, desktop, stopping=lambda: False):
    if not desktop.ready():
        return
    now = int(time.time())
    ids = db.execute(f"""SELECT id FROM reminders WHERE status='pending' AND due_at<=?
                        AND {VISIBLE} ORDER BY due_at,id""", (now,)).fetchall()
    failure = None
    for (rid,) in ids:
        if stopping():
            return
        try:
            if desktop.launch:
                desktop.launch(rid)
            else:
                deliver(db, rid, desktop)
        except (OSError, RuntimeError) as exc:
            # One rejected toast must not starve the rest of the queue.
            failure = exc
    if failure:
        raise failure
    if stopping():
        return
    today = core.local_day(now)
    marker = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent / "briefing-last-date"
    with notification_gate(db):
        if marker.exists() and marker.read_text().strip() == today.isoformat():
            return
        if not desktop.recent_input():
            return
        body = overview(db, now)
        if body:
            desktop.briefing(f"Crastinate Pro — {today:%A, %B} {today.day}", body)
            print(f"Crastinate Pro daily briefing delivered: {today}")
        marker.write_text(today.isoformat() + "\n")
