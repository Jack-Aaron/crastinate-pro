#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

export HOME="$tmp"
export CRAST_DEV_ISOLATED=1
export NO_COLOR=1
export PATH="$HOME/.local/bin:$PATH"

bash install.sh --cli-only

crast k "Task A" "Notes A"
crast k "Task B" "Notes B"
crast k "Task C" "Notes C"
crast k "Task D" "Notes D"

# Invalid batch operations must change nothing.
if crast nah 1 999; then exit 1; fi
if crast nah 1 01; then exit 1; fi
if crast nah 1 C1; then exit 1; fi

for id in 1 2 3 4; do
    crast what "$id" >/dev/null
done

# Batch discard.
crast nah 1 2 3

for id in 1 2 3; do
    if crast what "$id"; then exit 1; fi
done

crast what 4 | grep -F "Task D"

# One undo restores the entire batch.
crast oops --last

for id in 1 2 3 4; do
    crast what "$id" >/dev/null
done

# Invalid multi-source merge.
if crast nacho 1 2 999 <<< y; then exit 1; fi
if crast nacho 1 2 02 <<< y; then exit 1; fi

# Merge cancellation.
crast nacho 1 2 3 4 <<< n

for id in 1 2 3 4; do
    crast what "$id" >/dev/null
done

# Multi-source merge.
crast nacho 1 2 3 4 <<< y

for note in "Notes A" "Notes B" "Notes C" "Notes D"; do
    crast what 1 | grep -F "$note"
done

for id in 2 3 4; do
    if crast what "$id"; then exit 1; fi
done

# One undo restores all merged tasks.
crast oops --last

for id in 1 2 3 4; do
    crast what "$id" >/dev/null
done

echo "PASS: batch discard and multi-source merge"
