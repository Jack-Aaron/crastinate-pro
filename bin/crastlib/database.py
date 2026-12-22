"""Keep historical schema repairs and slot assignment in one transaction."""
import sqlite3
from contextlib import contextmanager


@contextmanager
def connect(directory):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "crast.db", timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        initialize(db)
        yield db
    finally:
        db.close()


def initialize(db):
    with db:
        db.execute("BEGIN IMMEDIATE")

        db.execute("""
            CREATE TABLE IF NOT EXISTS bundles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                paused INTEGER NOT NULL DEFAULT 0
                    CHECK (paused IN (0,1))
            )
        """)

        bundle_columns = {
            r[1] for r in db.execute("PRAGMA table_info(bundles)")
        }

        if "paused" not in bundle_columns:
            db.execute("""
                ALTER TABLE bundles ADD COLUMN paused INTEGER
                NOT NULL DEFAULT 0 CHECK (paused IN (0,1))
            """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_b64 TEXT NOT NULL,
                info_b64 TEXT NOT NULL DEFAULT '-',
                created_at INTEGER NOT NULL,
                due_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                notified_at INTEGER,
                completed_at INTEGER,
                snooze_count INTEGER NOT NULL DEFAULT 0,
                last_snoozed_at INTEGER
            )
        """)

        columns = {
            r[1] for r in db.execute("PRAGMA table_info(reminders)")
        }

        if "display_id" not in columns:
            db.execute("""
                ALTER TABLE reminders ADD COLUMN display_id INTEGER
            """)

        if "bundle_id" not in columns:
            db.execute("""
                ALTER TABLE reminders ADD COLUMN bundle_id INTEGER
                REFERENCES bundles(id) ON DELETE SET NULL
            """)

        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_crast_display_id
            ON reminders(display_id)
            WHERE display_id IS NOT NULL
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_crast_reminders_bundle
            ON reminders(bundle_id)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS crast_undo_log (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                command TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                changes_json TEXT NOT NULL,
                undone_at INTEGER
            )
        """)

        db.execute("""
            UPDATE reminders SET display_id=NULL
            WHERE status='completed' AND display_id IS NOT NULL
        """)

        used = {
            r[0] for r in db.execute("""
                SELECT display_id FROM reminders
                WHERE display_id IS NOT NULL
            """)
        }

        missing = db.execute("""
            SELECT id FROM reminders
            WHERE status<>'completed' AND display_id IS NULL
            ORDER BY id
        """).fetchall()

        slot = 1
        for (rid,) in missing:
            while slot in used:
                slot += 1
            db.execute(
                "UPDATE reminders SET display_id=? WHERE id=?",
                (slot, rid)
            )
            used.add(slot)
