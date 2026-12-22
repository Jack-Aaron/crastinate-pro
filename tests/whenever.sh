#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

export HOME="$tmp" CRAST_DEV_ISOLATED=1
export PATH="$HOME/.local/bin:$PATH"
export NO_COLOR=1

bash install.sh --cli-only

check() {
    python3 - "$@" <<'PY'
import sqlite3
import sys
from pathlib import Path

id_, expected = sys.argv[1:]
with sqlite3.connect(
    Path.home() / ".local/share/crast/crast.db"
) as db:
    row = db.execute(
        "SELECT status, due_at FROM reminders WHERE display_id=?",
        (int(id_),)
    ).fetchone()

    assert row is not None, f"Missing task {id_}"
    assert row[0] == expected, (row, expected)

    if expected == "whenever":
        assert row[1] == 0, row
    else:
        assert row[1] > 0, row
PY
}

# Creation and rendering
crast k "Clean garage" "Organize tools"
crast prob "Organize photos"
crast prob "Call dentist" whenever
crast prob "Scheduled task" "tomorrow 10am"

check 1 whenever
check 2 whenever
check 3 whenever
check 4 pending

crast what whenever | grep -F 'Clean garage'
crast what | grep -E 'finna +Scheduled task'
crast what 1 | grep -F 'Organize tools'

if crast what whenever | grep -q 'Scheduled task'; then
    exit 1
fi

# Invalid scheduling operations
if crast snooze 1 30m; then exit 1; fi
if crast punt 1; then exit 1; fi
if crast prob "Invalid task" "not-a-date"; then exit 1; fi

crast later 1
check 1 whenever

# Scheduling, pausing and undo
crast ugh 1 "tomorrow 11am"
check 1 pending

crast later 1
check 1 paused

crast ugh 1 "tomorrow 12pm"
check 1 pending

crast oops --last
check 1 paused

crast oops --last
check 1 pending

crast oops --last
check 1 whenever

# Completion and restoration
crast noice 2
crast oops --last
check 2 whenever

# Mixed bundles
crast clump create "Mixed tasks" 1 2 4
crast later C1

check 1 whenever
check 2 whenever

crast what paused | grep -F 'Scheduled task'

if crast what paused | grep -q 'Clean garage'; then
    exit 1
fi

crast what whenever | grep -F 'Clean garage'

crast ugh C1 <<< y
check 1 whenever
check 2 whenever
check 4 pending

# Merge unscheduled tasks
crast nacho 1 3 <<< y
check 1 whenever

crast oops --last
check 1 whenever
check 3 whenever

# Unbundling
crast declump C1
check 1 whenever
check 2 whenever
check 4 pending

# Database integrity
python3 - <<'PY'
import sqlite3
from pathlib import Path

with sqlite3.connect(
    Path.home() / ".local/share/crast/crast.db"
) as db:
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    assert db.execute("""
        SELECT COUNT(*) FROM reminders
        WHERE (status='whenever' AND due_at<>0)
           OR (status IN ('pending','notified','paused') AND due_at<=0)
    """).fetchone()[0] == 0
PY

echo "PASS: whenever regression tests"
