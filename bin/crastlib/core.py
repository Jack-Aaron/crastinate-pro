"""Shared task operations, rendering and undo history."""
import base64
from pathlib import Path
import datetime as dt
import json
import time
import unicodedata
import subprocess
import sys

from . import bundles
from .dates import parse_when, PastTime
from .platforms import notification_gate, stop_notifications, color_enabled, editor_command

ACTIVE = ("pending", "notified")


def display_status(row, now, suspended=False):
    status = row["status"]
    if suspended and status in ACTIVE:
        return "can't even"
    if status == "pending":
        return "now" if row["due_at"] <= now else "finna"
    return {"notified": "panic", "paused": "not now", "completed": "noice"}.get(status, status)


def task_text(row):
    try:
        value = base64.b64decode(row['task_b64'], validate=True).decode('utf-8', errors='replace')
    except (ValueError, TypeError):
        value = '[unreadable task]'
    return ''.join(c if c.isprintable() else ' ' for c in value)


def fmt(epoch):
    if epoch == 0:
        return "Whenever"
    return dt.datetime.fromtimestamp(epoch).strftime('%b %d %H:%M')


def local_day(epoch):
    return dt.datetime.fromtimestamp(epoch).date()


def midnight(day):
    return int(dt.datetime.combine(day, dt.time.min).timestamp())


def move_to_day(epoch, day):
    # Use local wall time, not a fixed 86400-second offset. A nonexistent
    # spring-forward time is normalized forward by the local time conversion.
    original = dt.datetime.fromtimestamp(epoch)
    return int(dt.datetime.combine(day, original.time().replace(fold=0)).timestamp())


# Journal only user-initiated mutations. Before/after comparisons are made
# under the same write transaction; only changed rows are persisted.

def snapshot(db):
    return {
        r["id"]: dict(r)
        for r in db.execute("SELECT * FROM reminders")
    }


def snapshot_bundles(db):
    exists = db.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type='table' AND name='bundles'"
    ).fetchone()

    if not exists:
        return {}

    return {
        r["id"]: dict(r)
        for r in db.execute("SELECT * FROM bundles")
    }


def start_change(db):
    db.execute('BEGIN IMMEDIATE')
    return snapshot(db)



def finish_change(db, command, before, before_bundles=None):
    after = snapshot(db)

    reminder_changes = [
        {"before": before.get(i), "after": after.get(i)}
        for i in sorted(before.keys() | after.keys())
        if before.get(i) != after.get(i)
    ]

    if before_bundles is None:
        changes = reminder_changes
        has_changes = bool(reminder_changes)
    else:
        after_bundles = snapshot_bundles(db)

        bundle_changes = [
            {
                "before": before_bundles.get(i),
                "after": after_bundles.get(i)
            }
            for i in sorted(
                before_bundles.keys() | after_bundles.keys()
            )
            if before_bundles.get(i) != after_bundles.get(i)
        ]

        changes = {
            "version": 2,
            "reminders": reminder_changes,
            "bundles": bundle_changes
        }

        has_changes = bool(reminder_changes or bundle_changes)

    if has_changes:
        db.execute(
            """
            INSERT INTO crast_undo_log
                (command, created_at, changes_json)
            VALUES (?, ?, ?)
            """,
            (
                command,
                int(time.time()),
                json.dumps(changes, ensure_ascii=False)
            )
        )

    db.commit()


MIN_GAP = 30 * 60
SEARCH_STEP = 15 * 60
MAX_DELAY = 4 * 60 * 60


def find_slot(requested, occupied, earliest=None):
    """Earliest allowed candidate on a 15-minute grid from requested."""
    for delta in range(0, MAX_DELAY + 1, SEARCH_STEP):
        candidate = requested + delta
        if (earliest is None or candidate >= earliest) and all(abs(candidate - other) >= MIN_GAP for other in occupied):
            return candidate
    return None


def smart_snooze(db, rid, requested, *, slot=None, generation=None, exact=False):
    """Guard CLI requests by display slot and desktop actions by delivery time."""
    if (slot is None) == (generation is None):
        raise ValueError("Expected exactly one reminder guard.")
    before = start_change(db)
    now = int(time.time())
    if requested < now:
        # Existing parse_when may cross a second boundary before the write.
        raise ValueError('Snooze time has passed; try again.')
    row = before.get(rid)
    if not row or row['status'] not in ACTIVE:
        raise ValueError('Reminder state changed; nothing snoozed.')
    if slot is not None and row['display_id'] != slot:
        raise ValueError('Reminder ID changed; nothing snoozed.')
    suspended = {i for i, b in snapshot_bundles(db).items() if b.get('paused', 0)}
    if generation is not None and (row.get('bundle_id') in suspended or row['status'] != 'notified' or
            (row['due_at'], row['notified_at']) != generation):
        raise ValueError('Notification is outdated; nothing snoozed.')
    chosen = requested
    if not exact:
        occupied = [r['due_at'] for i,r in before.items()
                    if i != rid and r['status'] in ACTIVE and r['due_at'] >= now
                    and r.get('bundle_id') not in suspended]
        available = find_slot(requested, occupied)
        if available is None:
            print('Warning: no clear slot within 4 hours; keeping requested time.', file=sys.stderr)
        else:
            chosen = available
    db.execute("""UPDATE reminders SET due_at=?,status='pending',notified_at=NULL,
        completed_at=NULL,snooze_count=snooze_count+1,last_snoozed_at=? WHERE id=?""",
        (chosen, now, rid))
    finish_change(db, 'snooze', before)
    # Do not stop the notification service from inside its own callback.
    if generation is None:
        stop_notifications([rid])
    if chosen != requested:
        print(f'Smart snooze: moved {int((chosen-requested)/60)}m later to avoid nearby reminders.', file=sys.stderr)
    return chosen


def spread_plan(rows, now):
    """Keep original order; choose earliest feasible slot for each reminder."""
    upcoming = sorted((r for r in rows if r['status'] == 'pending' and r['due_at'] > now),
                      key=lambda r: (r['due_at'], r['id']))
    changes = []
    previous = None
    for row in upcoming:
        requested = row['due_at']
        # Only the previous placed reminder matters once order is enforced.
        occupied = [] if previous is None else [previous]
        earliest = None if previous is None else previous + MIN_GAP
        chosen = find_slot(requested, occupied, earliest=earliest)
        if chosen is None:
            raise ValueError(f'Cannot spread #{row["display_id"]} within 4 hours of its original time; '
                             'no reminders changed. Move a reminder manually and retry.')
        if chosen != requested:
            changes.append((row, chosen))
        previous = chosen
    return changes


def spread(db, args):
    if args not in ([], ['--apply']):
        raise ValueError('Usage: crast bruh [--apply]')
    apply = bool(args)
    # Preview reads one consistent snapshot; apply recomputes under a write lock.
    if apply:
        before = start_change(db)
    else:
        before = snapshot(db)
    suspended = {i for i, b in snapshot_bundles(db).items() if b.get("paused", 0)}
    changes = spread_plan((r for r in before.values() if r.get("bundle_id") not in suspended), int(time.time()))
    if not changes:
        if apply:
            db.rollback()
        print('No upcoming reminders need spacing.')
        return
    if apply:
        for row, chosen in changes:
            db.execute('UPDATE reminders SET due_at=? WHERE id=?', (chosen, row['id']))
        finish_change(db, 'spread', before)
        stop_notifications([row['id'] for row, _ in changes])
        print(f'Spread {len(changes)} reminder(s):')
    else:
        print(f'Preview: {len(changes)} reminder(s) would move:')
    for row, chosen in changes:
        def show_time(epoch):
            return dt.datetime.fromtimestamp(epoch).strftime('%b %d %Y %H:%M')
        delay = (chosen - row['due_at']) // 60
        print(f'  #{row["display_id"]:02d}  {show_time(row["due_at"])} -> {show_time(chosen)} (+{delay}m)  {task_text(row)}')
    if not apply:
        print('No reminders changed. Run crast bruh --apply to recompute and apply.')
    else:
        print('Run crast oops --last to restore the previous schedule.')


def compatible(current, expected):
    if current == expected:
        return True
    if current is None or expected is None:
        return False
    # A timer may have delivered the reminder after the user command.
    # This is not a separate user operation and must not block undo.
    if expected['status'] == 'pending' and current['status'] == 'notified' and current['notified_at'] is not None:
        return dict(current, status='pending', notified_at=expected['notified_at']) == expected
    return False


def undo_last(db):
    db.execute("BEGIN IMMEDIATE")

    row = db.execute("""
        SELECT * FROM crast_undo_log
        WHERE undone_at IS NULL
        ORDER BY seq DESC LIMIT 1
    """).fetchone()

    if row is None:
        db.rollback()
        print("No recorded changes to undo.")
        return

    payload = json.loads(row["changes_json"])

    if isinstance(payload, list):
        reminder_changes = payload
        bundle_changes = []
        version = 1
    elif isinstance(payload, dict) and payload.get("version") == 2:
        reminder_changes = payload["reminders"]
        bundle_changes = payload["bundles"]
        version = 2
    else:
        raise ValueError("Unsupported undo journal format.")

    current = snapshot(db)
    current_bundles = snapshot_bundles(db)

    affected_ids = {
        (change["before"] or change["after"])["id"]
        for change in reminder_changes
    }

    # Validate reminder states before changing anything.
    for change in reminder_changes:
        old = change["before"]
        expected = change["after"]
        rid = (old or expected)["id"]
        actual = current.get(rid)

        if version == 1 and expected is not None and actual is not None:
            # Historical snapshots predate bundle_id.
            actual = {
                key: actual[key]
                for key in expected
            }

        if not compatible(actual, expected):
            raise ValueError(
                f"Reminder internal ID {rid} changed; nothing undone."
            )

        # A historical undo that deletes a newly created reminder
        # must not silently delete a subsequent bundle membership.
        if (
            version == 1
            and old is None
            and current.get(rid) is not None
            and current[rid].get("bundle_id") is not None
        ):
            raise ValueError(
                "Reminder now belongs to a clump; "
                "remove it from the clump before undoing its creation."
            )

    # Validate bundle states.
    for change in bundle_changes:
        expected = change["after"]
        bid = (change["before"] or expected)["id"]

        actual = current_bundles.get(bid)

        # Older journal entries predate bundles.paused.
        # Compare only fields recorded in the original snapshot.
        if expected is not None and actual is not None:
            actual = {key: actual.get(key) for key in expected}

        if actual != expected:
            raise ValueError(
                f"Clump C{bid} changed; nothing undone."
            )

    # Check for display-ID collisions.
    used = {
        reminder["display_id"]
        for rid, reminder in current.items()
        if rid not in affected_ids
        and reminder["display_id"] is not None
    }

    for change in reminder_changes:
        old = change["before"]
        if old is not None and old["display_id"] is not None:
            if old["display_id"] in used:
                raise ValueError(
                    "A previous display ID is occupied; nothing undone."
                )
            used.add(old["display_id"])

    # Restore deleted bundles before restoring memberships.
    for change in bundle_changes:
        old, new = change["before"], change["after"]

        if old is not None and new is None:
            columns = list(old)
            quoted = ",".join('"' + key + '"' for key in columns)
            placeholders = ",".join("?" for _ in columns)

            db.execute(
                f"INSERT INTO bundles({quoted}) VALUES({placeholders})",
                [old[key] for key in columns]
            )

    # Release display-ID slots before multi-row restoration.
    for rid in affected_ids:
        db.execute(
            "UPDATE reminders SET display_id=NULL WHERE id=?",
            (rid,)
        )

    for change in reminder_changes:
        old, new = change["before"], change["after"]

        if old is None:
            db.execute(
                "DELETE FROM reminders WHERE id=?",
                (new["id"],)
            )

        elif new is None:
            columns = list(old)
            quoted = ",".join('"' + key + '"' for key in columns)
            placeholders = ",".join("?" for _ in columns)

            db.execute(
                f"INSERT INTO reminders({quoted}) VALUES({placeholders})",
                [old[key] for key in columns]
            )

        else:
            fields = [key for key in old if key != "id"]
            setters = ",".join(f'"{key}"=?' for key in fields)

            db.execute(
                f"UPDATE reminders SET {setters} WHERE id=?",
                [old[key] for key in fields] + [old["id"]]
            )

    # Restore renamed bundles.
    for change in bundle_changes:
        old, new = change["before"], change["after"]

        if old is not None and new is not None:
            fields = [key for key in old if key != "id"]
            setters = ",".join(f'"{key}"=?' for key in fields)

            db.execute(
                f"UPDATE bundles SET {setters} WHERE id=?",
                [old[key] for key in fields] + [old["id"]]
            )

    # Delete newly created bundles only after their memberships
    # have been restored.
    for change in bundle_changes:
        old, new = change["before"], change["after"]

        if old is None and new is not None:
            remaining = db.execute(
                "SELECT COUNT(*) FROM reminders WHERE bundle_id=?",
                (new["id"],)
            ).fetchone()[0]

            if remaining:
                raise ValueError(
                    f"Clump C{new['id']} has additional members; "
                    "nothing undone."
                )

            db.execute(
                "DELETE FROM bundles WHERE id=?",
                (new["id"],)
            )

    violations = db.execute("PRAGMA foreign_key_check").fetchall()

    if violations:
        raise ValueError(
            "Undo would violate foreign-key constraints; nothing undone."
        )

    db.execute(
        "UPDATE crast_undo_log SET undone_at=? WHERE seq=?",
        (int(time.time()), row["seq"])
    )

    db.commit()

    # Restoring a suspended bundle invalidates outstanding member callbacks.
    suspended = {i for i, b in snapshot_bundles(db).items() if b.get("paused", 0)}
    changed_bids = {(c["before"] or c["after"])["id"] for c in bundle_changes}
    affected_ids.update(r["id"] for r in snapshot(db).values()
                        if r.get("bundle_id") in suspended & changed_bids)
    stop_notifications(sorted(affected_ids))

    nr = len(reminder_changes)
    nc = len(bundle_changes)
    print(
        f'Undone: {row["command"]} '
        f'({nr} {"reminder" if nr == 1 else "reminders"}, '
        f'{nc} {"clump" if nc == 1 else "clumps"}).'
    )

    for change in reminder_changes:
        old, new = change["before"], change["after"]

        if old is None:
            print(f'  Removed: {task_text(new)}')
        else:
            number = old["display_id"]
            prefix = f"#{number:02d} · " if number is not None else ""
            print(
                f'  Restored: {prefix}{task_text(old)} '
                f'[{old["status"]}; {fmt(old["due_at"])}]'
            )

    for change in bundle_changes:
        old, new = change["before"], change["after"]
        if old is None:
            print(f'  Removed: C{new["id"]} · {new["name"]}')
        else:
            print(f'  Restored: C{old["id"]} · {old["name"]}')


def undo(db, args):
    if args == ['--last']:
        with notification_gate(db):
            return undo_last(db)
    if args:
        raise ValueError('Usage: crast oops [--last]')
    rows = db.execute("SELECT * FROM reminders WHERE status='completed' ORDER BY completed_at DESC, id DESC LIMIT 20").fetchall()
    if not rows:
        print('No completed reminders to restore.')
        return
    print('Recently completed reminders (newest first):')
    for n, row in enumerate(rows, 1):
        completed = fmt(row['completed_at']) if row['completed_at'] is not None else 'unknown'
        print(f'{n:>2}. {task_text(row)}  [done {completed}; scheduled {fmt(row["due_at"])}]')
    try:
        selection = input('Restore which reminder? [number, Enter to cancel]: ').strip()
    except (EOFError, KeyboardInterrupt):
        print('\nCancelled.')
        return
    if not selection or selection.lower() in ('q', 'quit', 'cancel'):
        print('Cancelled.')
        return
    if not selection.isascii() or not selection.isdecimal() or not 1 <= int(selection) <= len(rows):
        raise ValueError('Invalid selection; nothing changed.')
    chosen = rows[int(selection)-1]
    # Revalidate the exact row under a write transaction after prompting.
    before = start_change(db)
    current = db.execute('SELECT * FROM reminders WHERE id=?', (chosen['id'],)).fetchone()
    if current is None or tuple(current) != tuple(chosen):
        raise ValueError('Reminder changed while selecting; nothing restored. Try again.')
    used = {r[0] for r in db.execute('SELECT display_id FROM reminders WHERE display_id IS NOT NULL')}
    slot = 1
    while slot in used:
        slot += 1
    # A previously completed reminder can still have a notification worker.
    # Stop it before making this reminder eligible for notifications again.
    stop_notifications([chosen['id']])
    db.execute("UPDATE reminders SET status=CASE WHEN due_at=0 THEN 'whenever' ELSE 'pending' END, display_id=?, notified_at=NULL, completed_at=NULL WHERE id=? AND status='completed'", (slot, chosen['id']))
    finish_change(db, 'undo completion', before)
    print(f'Restored #{slot}: {task_text(chosen)}\nWhen: {fmt(chosen["due_at"])}')


def punt(db, args):
    if len(args) > 1 or (args and args[0] != '--all' and (not args[0].isascii() or not args[0].isdecimal() or not 0 < int(args[0]) < 2**63)):
        raise ValueError('Usage: crast punt [THING|--all]')
    before = start_change(db)
    today = dt.date.today()
    tomorrow = today + dt.timedelta(days=1)
    start, end = midnight(today), midnight(tomorrow)
    if args and args[0] != '--all':
        rows = db.execute("SELECT * FROM reminders WHERE display_id=? AND status IN ('pending','notified')", (int(args[0]),)).fetchall()
        if not rows:
            raise ValueError(f'#{args[0]} is not an active reminder.')
    elif args:
        rows = db.execute("SELECT * FROM reminders WHERE status IN ('pending','notified') AND due_at<? ORDER BY due_at,id", (end,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM reminders WHERE status IN ('pending','notified') AND due_at>=? AND due_at<? ORDER BY due_at,id", (start,end)).fetchall()
    if not args or args == ["--all"]:
        suspended = {i for i, b in snapshot_bundles(db).items() if b.get("paused", 0)}
        rows = [r for r in rows if r["bundle_id"] not in suspended]
    moved = []
    for row in rows:
        new_due = move_to_day(row['due_at'], tomorrow)
        if new_due == row['due_at'] and row['status'] == 'pending' and row['notified_at'] is None and row['completed_at'] is None:
            continue
        db.execute("UPDATE reminders SET due_at=?, status='pending', notified_at=NULL, completed_at=NULL WHERE id=?", (new_due,row['id']))
        moved.append((row,new_due))
    finish_change(db, 'punt', before)
    stop_notifications([row['id'] for row,_ in moved])
    if not moved:
        print('No reminders to punt.')
        return
    print(f'Punted {len(moved)} reminder(s) to {tomorrow:%A, %b %d}:')
    for row,new_due in moved:
        print(f'  #{row["display_id"]}  {fmt(new_due)}  {task_text(row)}')




def get_bundle_id(args):
    if (len(args) != 1 or not args[0].upper().startswith(("B", "C"))
            or not args[0][1:].isascii() or not args[0][1:].isdigit()):
        raise ValueError("Usage: crast later|ugh CLUMP_ID")
    bid = int(args[0][1:])
    if not 0 < bid < 2**63:
        raise ValueError("Invalid clump ID.")
    return bid


def members_of(rows, bid):
    return {i: r for i, r in rows.items() if r.get("bundle_id") == bid}


def bundle_pause(db, args):
    bid = get_bundle_id(args)
    with notification_gate(db):
        before = start_change(db)
        bundles = snapshot_bundles(db)
        bundle = bundles.get(bid)
        if bundle is None:
            raise ValueError(f"Clump C{bid} does not exist.")
        if bundle["paused"]:
            db.rollback()
            print(f"C{bid} is already suspended.")
            return
        db.execute("UPDATE bundles SET paused=1 WHERE id=?", (bid,))
        finish_change(db, "bundle pause", before, bundles)
        stop_notifications(sorted(members_of(before, bid)))
    print(f'Suspended C{bid}: {bundle["name"]}.')


def parse_resume_date(spec):
    try:
        return parse_when(spec, strict=True), None
    except PastTime:
        return None, "That date is in the past or has already arrived. Enter a future date."
    except ValueError:
        return None, "Invalid date. Please try again."


def bundle_resume(db, args):
    bid = get_bundle_id(args)
    # Consistent read snapshot, released before the first prompt.
    db.execute("BEGIN")
    bundle = snapshot_bundles(db).get(bid)
    members = members_of(snapshot(db), bid)
    db.commit()
    if bundle is None or not bundle["paused"]:
        raise ValueError(f"C{bid} is not suspended.")
    active = sorted((r for r in members.values() if r["status"] in ACTIVE),
                    key=lambda r: (r["due_at"], r["id"]))
    proposed = {r["id"]: r["due_at"] for r in active}
    print(f'Resuming C{bid}: {bundle["name"]}')
    try:
        while True:
            for row in active:
                rid = row["id"]
                if proposed[rid] > int(time.time()):
                    continue
                print(f'#{row["display_id"]} {task_text(row)} — expired {fmt(proposed[rid])}')
                while True:
                    spec = input("New due date (blank to cancel): ").strip()
                    if not spec or spec.lower() in ("cancel", "quit", "q"):
                        print("Cancelled; nothing changed.")
                        return
                    epoch, error = parse_resume_date(spec)
                    if error:
                        print(error)
                        continue
                    proposed[rid] = epoch
                    print(f"  New date: {fmt(epoch)}")
                    break
            print("Schedule on resume:")
            for row in active:
                epoch = proposed[row["id"]]
                label = "keeping" if epoch == row["due_at"] else "rescheduling"
                print(f'  #{row["display_id"]} {task_text(row)} — {fmt(epoch)} ({label})')
            answer = input("Resume clump? [Y/n]: ").strip().lower()
            if answer not in ("", "y", "yes"):
                print("Cancelled; nothing changed.")
                return
            with notification_gate(db):
                before = start_change(db)
                bundles = snapshot_bundles(db)
                if bundles.get(bid) != bundle or members_of(before, bid) != members:
                    raise ValueError("Clump or reminders changed while prompting; nothing resumed. Retry.")
                # Dates may have expired during the prompts/confirmation. Ask again.
                if any(epoch <= int(time.time()) for epoch in proposed.values()):
                    db.rollback()
                    print("A scheduled date expired while you were entering dates. Please update it.")
                    continue
                for row in active:
                    epoch = proposed[row["id"]]
                    if epoch != row["due_at"] or row["status"] == "notified":
                        db.execute("UPDATE reminders SET due_at=?, status='pending', notified_at=NULL WHERE id=?",
                                   (epoch, row["id"]))
                db.execute("UPDATE bundles SET paused=0 WHERE id=?", (bid,))
                finish_change(db, "bundle resume", before, bundles)
            changed = sum(proposed[r["id"]] != r["due_at"] for r in active)
            print(f'Resumed C{bid}: {bundle["name"]} ({changed} rescheduled).')
            return
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled; nothing changed.")


def bundle_command(db, args):
    """Run bundle operations using Crastinate Pro's existing undo journal."""
    if not args:
        raise ValueError("Usage: crast clump COMMAND [ARGS...]")

    operation, *arguments = args

    if operation in ("list", "show"):
        if operation == "list":
            if arguments:
                raise ValueError("Usage: crast clump list")
            bundles.list_bundles(db)
        else:
            bundles.show(db, arguments)
        return

    actions = {
        "create": bundles.create,
        "add": bundles.add,
        "remove": bundles.remove,
        "rename": bundles.rename,
        "unbund": bundles.dissolve,
    }

    if operation not in actions:
        raise ValueError(f"Unknown clump operation: {operation}")

    with notification_gate(db):
        before = start_change(db)
        before_bundles = snapshot_bundles(db)
        actions[operation](db, arguments)
        after = snapshot(db)
        suspended = {i for i, b in snapshot_bundles(db).items() if b["paused"]}
        stop_ids = [i for i, r in after.items() if r.get("bundle_id") in suspended
                    and r.get("bundle_id") != before.get(i, {}).get("bundle_id")]
        finish_change(db, f"bundle {operation}", before, before_bundles)
        stop_notifications(stop_ids)


def text_width(value):
    # Most terminals give wide CJK characters two cells and combining marks none.
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in value if not unicodedata.combining(c))


def render_bundled_show(db, mode):
    from collections import defaultdict

    if mode not in ("active", "all", "paused", "whenever"):
        raise ValueError("Usage: crast what [all|paused|whenever|THING]")

    now = int(time.time())
    color = color_enabled()

    RESET = "\033[0m" if color else ""
    GREEN = "\033[38;5;114m" if color else ""
    PURPLE = "\033[38;5;183m" if color else ""
    DEFAULT = "\033[39m" if color else ""
    STATUS_COLORS = {
        "panic": "\033[38;2;255;105;105m",
        "now": "\033[38;2;255;105;105m",
        "finna": "\033[38;2;250;218;125m",
        "whenever": "\033[38;2;130;170;210m",
        "not now": "\033[38;2;240;138;48m",
        "can't even": "\033[38;2;240;138;48m",
        "noice": "\033[38;2;170;170;170m",
    } if color else {}
    GRAY = "\033[38;5;245m" if color else ""
    BOLD = "\033[1m" if color else ""

    def decode(value):
        if not value or value == "-":
            return ""
        try:
            return base64.b64decode(value).decode("utf-8", "replace")
        except Exception:
            return str(value)

    def date_time(epoch, relative=False):
        moment = dt.datetime.fromtimestamp(epoch)
        today = dt.datetime.fromtimestamp(now).date()
        label = moment.strftime("%b %d")
        if relative:
            if moment.date() == today:
                label = "Today"
            elif moment.date() == today + dt.timedelta(days=1):
                label = "Tmrw."
        return f"{label:<6} {moment:%H:%M}"

    def time_only(epoch):
        return dt.datetime.fromtimestamp(epoch).strftime("%H:%M").rjust(12)

    reminders = [
        dict(row)
        for row in db.execute("""
            SELECT id, display_id, task_b64, due_at, status, bundle_id
            FROM reminders
        """)
    ]

    paused_bids = {r["id"] for r in db.execute("SELECT id FROM bundles WHERE paused=1")}
    if mode == "active":
        reminders = [
            row for row in reminders
            if row["status"] != "completed"
        ]
    elif mode == "paused":
        reminders = [
            row for row in reminders
            if row["status"] == "paused" or (row["bundle_id"] in paused_bids and row["status"] in ACTIVE)
        ]

    elif mode == "whenever":
        reminders = [
            row for row in reminders
            if row["status"] == "whenever"
        ]

    bundles = {
        row["id"]: row["name"]
        for row in db.execute("SELECT id, name FROM bundles")
    }

    grouped = defaultdict(list)
    unbundled = []

    for row in reminders:
        if row["bundle_id"] is None:
            unbundled.append(row)
        else:
            grouped[row["bundle_id"]].append(row)

    if mode != "whenever":
        for bid in paused_bids:
            grouped.setdefault(bid, [])

    def chronological(row):
        return row["due_at"] or float("inf"), row["id"]

    def status_group(row):
        if row["status"] == "whenever":
            return 3
        if row["status"] == "paused":
            return 2
        if row["status"] == "completed":
            return 1
        return 0

    # Within each status group, standalone reminders come first.
    # Bundle blocks remain intact and are ordered by their earliest
    # relevant member.
    blocks = []

    for bid, members in grouped.items():
        members.sort(key=chronological)

        if bid in paused_bids:
            section = 4
            relevant = [
                row for row in members
                if row["status"] != "completed"
            ] or members
        else:
            outstanding = [
                row for row in members
                if status_group(row) == 0
            ]
            paused = [
                row for row in members
                if row["status"] == "paused"
            ]

            if outstanding:
                section = 0
                relevant = outstanding
            elif paused:
                section = 2
                relevant = paused
            elif any(row["status"] == "whenever" for row in members):
                section = 3
                relevant = [row for row in members if row["status"] == "whenever"]
            else:
                section = 1
                relevant = members

        first = min(relevant, key=chronological) if relevant else None
        anchor = chronological(first) if first else (0, bid)

        blocks.append((
            (section, 1, *anchor),
            0,
            bid,
            members
        ))

    for row in unbundled:
        blocks.append((
            (status_group(row), 0, *chronological(row)),
            1,
            row["id"],
            [row]
        ))

    blocks.sort(key=lambda item: (item[0], item[2]))

    rendered = []

    suspended_section = False
    for _, kind, identifier, members in blocks:
        if kind == 0 and identifier in paused_bids and not suspended_section:
            rendered.append({"kind": "section", "task": "CAN'T EVEN"})
            suspended_section = True
        if kind == 0:
            rendered.append({
                "kind": "bundle",
                "id": f"C{identifier}",
                "status": "can't even" if identifier in paused_bids else "",
                "task": bundles.get(identifier, f"Clump C{identifier}"),
                "when": "",
                "connector": ""
            })

        previous_date = None

        for index, row in enumerate(members):
            epoch = row["due_at"]
            if epoch == 0:
                when = "—"
                previous_date = None
            else:
                current_date = dt.datetime.fromtimestamp(epoch).date()

                if kind == 0 and current_date == previous_date:
                    when = time_only(epoch)
                else:
                    when = date_time(epoch, display_status(row, now) == "finna" and row["bundle_id"] not in paused_bids)

                previous_date = current_date

            display_id = row["display_id"]
            display_id = (
                f"{display_id:02d}"
                if display_id is not None
                else "-"
            )

            connector = ""
            if kind == 0:
                connector = (
                    "└─" if index == len(members) - 1 else "├─"
                )

            rendered.append({
                "kind": "task",
                "id": display_id,
                "status": display_status(row, now, row["bundle_id"] in paused_bids),
                "task": decode(row["task_b64"]),
                "when": when,
                "connector": connector
            })

    task_width = max(
        [4] + [
            text_width(row["task"])
            for row in rendered
        ]
    )

    display_task_width = task_width + 3
    print(
        f"{'THING':<5} {'STATUS':<11} "
        f"{'TASKS':<{display_task_width}}  WHEN"
    )
    print(
        f"{'-'*5} {'-'*11} "
        f"{'-'*display_task_width}  {'-'*15}"
    )

    stripe = 0

    for row in rendered:
        task = row["task"]
        padding = " " * max(0, task_width - text_width(task))

        if row["kind"] == "section":
            print(f"\n{BOLD}{task}{RESET}")
            continue
        if row["kind"] == "bundle":
            line = (
                f"{row['id']:<5} {row['status']:<11} "
                f"{task}{padding}  "
            )
            print(f"{BOLD}{GREEN}{line}{RESET}")
            continue

        stripe += 1

        background = ""
        if color:
            background = (
                "\033[48;2;64;64;64m"
                if stripe % 2 == 0
                else "\033[48;2;16;16;16m"
            )

        prefix = row["connector"]

        if prefix:
            prefix = f"{GRAY}{prefix}{DEFAULT}" if color else prefix
            task = f"{prefix} {task}"
        else:
            task = f"   {task}"

        padded = task + padding

        line = (
            f"{row['id']:<5} "
            f"{row['status']:<11} "
            f"{padded}  "
            f"{row['when']}"
        )

        if color:
            status_color = STATUS_COLORS.get(row["status"], "")
            id_part = f"{row['id']:<5} "
            status_part = f"{row['status']:<11} "
            rest = line[len(id_part) + len(status_part):]

            print(
                f"{background}{DEFAULT}{id_part}"
                f"{status_color}{status_part}"
                f"{DEFAULT}{rest}{RESET}"
            )
        else:
            print(line)

    if not rendered:
        print("(none)")

    if sys.stdout.isatty():
        print(
            "\n────────────────────────────────────────────────"
            "────────────────────────"
        )
        print(
            f"{PURPLE}prob · k · what · clump · declump · nacho · hmm · snooze"
            f"{RESET}"
        )
        print(
            f"{PURPLE}punt · bruh · later · ugh · noice · oops · nah · omg"
            f"{RESET}"
        )

def edit_notes(text):
    import tempfile

    editor = editor_command()
    if not editor:
        raise ValueError("Set EDITOR to a terminal editor.")
    with tempfile.TemporaryDirectory(prefix="task-edit-") as directory:
        path = Path(directory) / "info.txt"
        path.write_bytes(text.encode("utf-8"))
        if subprocess.run([*editor, str(path)]).returncode:
            raise ValueError("Editor exited unsuccessfully. Nothing changed.")
        result = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        if "\x00" in result:
            raise ValueError("Notes cannot contain NUL characters.")
        return result


def discard_tasks(db, args):
    if not args or not all(
            value.isascii() and value.isdecimal() for value in args):
        raise ValueError("Usage: crast nah THING [THING...]")

    ids = list(map(int, args))
    if min(ids) < 1 or len(set(ids)) != len(ids):
        raise ValueError("Use distinct positive task IDs.")

    with notification_gate(db):
        before = start_change(db)
        by_slot = {
            r["display_id"]: r for r in before.values()
            if r["status"] != "completed"
        }

        for slot in ids:
            if slot not in by_slot:
                raise ValueError(f"Task #{slot} not found.")

        rows = [by_slot[slot] for slot in ids]

        db.executemany(
            "DELETE FROM reminders WHERE id=?",
            [(r["id"],) for r in rows]
        )

        finish_change(db, "kill", before)
        stop_notifications([r["id"] for r in rows])

    for row in rows:
        print(f'Discarded #{row["display_id"]}: {task_text(row)}')


def combine_notes(db, args, single=False):
    edit = single or args[-1:] == ["--edit"]
    if edit and not single:
        args = args[:-1]
    if (len(args) != 1 if single else len(args) < 2) or not all(
            value.isascii() and value.isdecimal() for value in args):
        raise ValueError("Usage: crast hmm THING --info | crast nacho DEST SOURCE [SOURCE ...] [--edit]")
    ids = list(map(int, args))
    if min(ids) < 1 or len(set(ids)) != len(ids):
        raise ValueError("Use distinct positive task IDs.")

    db.execute("BEGIN")
    by_slot = {r["display_id"]: r for r in snapshot(db).values()
               if r["status"] != "completed"}
    bundles = snapshot_bundles(db)
    db.commit()
    for slot in ids:
        if slot not in by_slot:
            raise ValueError(f"Task #{slot} not found.")
    rows = [by_slot[i] for i in ids]
    dest, *sources = rows
    bids = {r["bundle_id"] for r in rows if r["bundle_id"] is not None}

    def decode(value):
        return "" if value == "-" else base64.b64decode(value, validate=True).decode("utf-8")

    def schedule(row):
        if row["due_at"] == 0:
            return "Whenever"
        return dt.datetime.fromtimestamp(row["due_at"]).strftime("%Y-%m-%d %H:%M")

    for index, row in enumerate(rows):
        role = "Editing" if single else ("Absorb" if index else "Keep")
        bid = row["bundle_id"]
        group = f' C{bid} {bundles[bid]["name"]}' if bid is not None else ""
        if bid is not None and bundles[bid]["paused"]:
            group += " (suspended)"
        print(f'{role} #{row["display_id"]}: {task_text(row)} | {schedule(row)} | {row["status"]}{group}')

    original = decode(dest["info_b64"])
    parts = [original] if original else []
    for row in sources:
        parts.append(f'--- Merged from #{row["display_id"]}: {decode(row["task_b64"])} ---\n'
                     f'Previously scheduled: {schedule(row)}\n{decode(row["info_b64"])}')
    text = "\n\n".join(parts)
    try:
        if edit:
            text = edit_notes(text)
        if single and text == original:
            print("No changes.")
            return
        if sources:
            print("Only the first thing keeps its schedule and number. Source reminders will be removed.")
        if not text:
            print("Warning: the resulting notes are empty.")
        if input("Save changes? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Cancelled.")
            return
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return

    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii") or "-"
    with notification_gate(db):
        before = start_change(db)
        current = snapshot_bundles(db)
        if any(before.get(r["id"]) != r for r in rows) or any(
                current.get(bid) != bundles.get(bid) for bid in bids):
            raise ValueError("Task or clump changed during review. Nothing saved. Retry.")
        db.execute("UPDATE reminders SET info_b64=? WHERE id=?", (encoded, dest["id"]))
        db.executemany("DELETE FROM reminders WHERE id=?", [(r["id"],) for r in sources])
        finish_change(db, "edit info" if single else "merge", before)
        stop_notifications([r["id"] for r in sources])
    print(f"Updated #{ids[0]}. Undo with crast oops --last.")
