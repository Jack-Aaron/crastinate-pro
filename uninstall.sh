#!/usr/bin/env bash
# Keep all data, undo history, and unrelated executables.
set -euo pipefail
[[ $EUID != 0 ]] || { echo 'Run as your own user without sudo.' >&2; exit 1; }
case "${1:-}" in
  --cli-only) ;;
  '')
    units="$HOME/.config/systemd/user"
    systemctl --user disable --now crast.timer
    systemctl --user stop crast.service 'crast-notify@*.service'
    rm -f -- "$units"/crast{.timer,.service,-notify@.service}
    systemctl --user daemon-reload
    ;;
  *) echo "Usage: bash uninstall.sh [--cli-only]" >&2; exit 2 ;;
esac
dest="$HOME/.local/bin"
rm -f -- "$dest"/crast{,-local,-bundles.py}
rm -f -- "$dest"/crastlib/{__init__,bundles,cli,core,database,dates,help,linux,platforms,reminders,windows,worker}.py
rmdir "$dest/crastlib" 2>/dev/null || true
echo 'Removed Crastinate Pro. Tasks and undo history kept.'
