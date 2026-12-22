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

# Simulate the D-Bus transport without contacting the desktop.
mv crast-local crast-local.real

cat > crast-local <<'STUB'
#!/usr/bin/env python3
import os
import sys

if len(sys.argv) >= 3 and sys.argv[2] == "desktop-notify":
    print("123", flush=True)
    print(os.environ.get("TEST_ACTION", ""), flush=True)
else:
    real = os.path.join(os.path.dirname(__file__), "crast-local.real")
    os.execv(sys.executable, [sys.executable, real, *sys.argv[1:]])
STUB

chmod +x crast-local

for i in 1 2; do crast add "Record $i" 'tomorrow 12:00'; done
python3 - <<'PY'
import sqlite3
from pathlib import Path
with sqlite3.connect(Path.home()/'.local/share/crast/crast.db') as db:
    db.execute('UPDATE reminders SET due_at=1')
PY
TEST_ACTION=done crast _notify 1
TEST_ACTION=snooze crast _notify 2
crast show all | grep -E 'noice +Record 1'
crast show | grep -E 'finna +Record 2'
echo PASS
