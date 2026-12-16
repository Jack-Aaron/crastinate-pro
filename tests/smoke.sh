#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" CRAST_DEV_ISOLATED=1
export PATH="$HOME/.local/bin:$PATH"
bash install.sh --cli-only
crast add "Task A" "tomorrow 10am"
crast add "Task B" "tomorrow 11am"
crast show | grep -F 'Tmrw.  10:00'
crast show 1
crast bundle create "Test" 1 2
crast bundle show B1
crast pause B1
crast show paused | grep 'Task A'
crast resume B1 <<<y
crast unbundle B1
crast snooze 1 2h
crast pause 2
crast resume 2 "tomorrow 11am"
crast punt 1
crast spread
crast done 1
crast undo --last
crast show | grep 'Task A'
crast kill 2
if crast show | grep -q 'Task B'; then exit 1; fi
echo PASS
