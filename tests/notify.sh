#!/usr/bin/env bash
# Simulate the session and notification server. Never contact the real desktop.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" CRAST_DEV_ISOLATED=0
export PATH="$HOME/.local/bin:$PATH"
bash install.sh --cli-only
cd "$HOME/.local/bin"
cat > loginctl <<'STUB'
#!/bin/bash
case "$*" in
  list-sessions*) echo "1 $UID test" ;;
  *Type*) echo wayland ;;
  *Active*) echo yes ;;
  *LockedHint*) echo no ;;
esac
STUB
cat > notify-send <<'STUB'
#!/bin/bash
printf '123\n%s\n' "$TEST_ACTION"
STUB
printf '#!/bin/bash\nexit 0\n' >systemctl
printf '#!/bin/bash\necho "10 minutes"\n' >zenity
chmod +x loginctl notify-send systemctl zenity
for i in 1 2; do crast add "Record $i" 'tomorrow 12:00'; done
python3 - <<'PY'
import sqlite3
from pathlib import Path
with sqlite3.connect(Path.home()/'.local/share/crast/crast.db') as db:
    db.execute('UPDATE reminders SET due_at=1')
PY
TEST_ACTION=done crast _notify 1
TEST_ACTION=snooze crast _notify 2
crast show all | grep -E 'completed +Record 1'
crast show | grep -E 'active +Record 2'
echo PASS
