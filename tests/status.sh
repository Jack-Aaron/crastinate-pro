#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

export HOME="$tmp" CRAST_DEV_ISOLATED=1
export PATH="$HOME/.local/bin:$PATH"
export NO_COLOR=1

bash install.sh --cli-only

crast prob "Future task" "tomorrow 10am"
crast prob "Due task" "tomorrow 11am"
crast prob "Overdue task" "tomorrow 12pm"
crast prob "Paused task" "tomorrow 1pm"
crast k "Unscheduled task"

crast later 4

python3 - <<'PY'
import sqlite3
import time
from pathlib import Path

with sqlite3.connect(
    Path.home() / ".local/share/crast/crast.db"
) as db:
    db.execute(
        "UPDATE reminders SET due_at=? WHERE display_id=2",
        (int(time.time()) - 60,)
    )
    db.execute(
        "UPDATE reminders SET due_at=?, status='notified' WHERE display_id=3",
        (int(time.time()) - 3600,)
    )
PY

output=$(crast what)

echo "$output"

grep -E 'finna +Future task' <<< "$output"
grep -E 'now +Due task' <<< "$output"
grep -E 'panic +Overdue task' <<< "$output"
grep -E 'not now +Paused task' <<< "$output"
grep -E 'whenever +Unscheduled task' <<< "$output"

crast what 1 | grep -E 'Status: +finna'
crast what 2 | grep -E 'Status: +now'
crast what 3 | grep -E 'Status: +panic'
crast what 4 | grep -E 'Status: +not now'
crast what 5 | grep -E 'Status: +whenever'

crast what paused | grep -F 'Paused task'

crast clump create "Status test" 1 2 3 4 5

output=$(crast clump show C1)

echo "$output"

grep -E 'finna +.*Future task' <<< "$output"
grep -E 'now +.*Due task' <<< "$output"
grep -E 'panic +.*Overdue task' <<< "$output"
grep -E 'not now +.*Paused task' <<< "$output"
grep -E 'whenever +.*Unscheduled task' <<< "$output"

# Suspended bundle presentation.
crast later C1

output=$(crast what paused)
echo "$output"

grep -F "CAN'T EVEN" <<< "$output"
grep -F "can't even" <<< "$output"

crast what 1 | grep -F "can't even"
crast clump show C1 | grep -F "CAN'T EVEN"

# Restore the bundle suspension through undo.
crast oops --last

# Completion command and display status.
crast noice 5
crast what all | grep -E 'noice +.*Unscheduled task'

# Completed reminders must stay out of the default view.
if crast what | grep -q 'Unscheduled task'; then
    echo "Completed task appeared in default view" >&2
    exit 1
fi

# Undo must restore the original unscheduled state.
crast oops --last
crast what 5 | grep -E 'Status: +whenever'

echo "PASS: status rendering"
