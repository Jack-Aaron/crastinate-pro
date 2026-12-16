#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID != 0 ]] || { echo 'Run as your own user without sudo.' >&2; exit 1; }
case "${1:-}" in
  --cli-only|'') ;;
  *) echo "Usage: bash install.sh [--cli-only]" >&2; exit 2 ;;
esac
need=(bash python3 date base64 flock)
if [[ $# == 0 ]]; then
  need+=(systemctl loginctl gdbus busctl zenity notify-send stdbuf timeout)
fi
for cmd in "${need[@]}"; do
  command -v "$cmd" >/dev/null || { echo "Missing: $cmd. See README." >&2; exit 1; }
done
python3 -c 'import sqlite3, fcntl, sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
date -d tomorrow +%s >/dev/null
if [[ $# == 0 ]]; then
  help_text=$(notify-send --help)
  [[ $help_text == *--action* && $help_text == *--print-id* ]] || { echo 'Update libnotify-bin for notification actions.' >&2; exit 1; }
  systemctl --user show-environment >/dev/null
fi
dest="$HOME/.local/bin"
units="$HOME/.config/systemd/user"
mkdir -p "$dest"
for file in bin/crast bin/crast-local bin/crast-bundles.py; do
  install -m 755 "$file" "$dest/"
done
"$dest/crast" help >/dev/null
if [[ $# == 0 ]]; then
  mkdir -p "$units"
  install -m 644 systemd/crast.timer systemd/crast.service systemd/crast-notify@.service "$units/"
  systemctl --user daemon-reload
  systemctl --user enable --now crast.timer
fi
echo 'Installed. Try crast help'
case ":$PATH:" in
  *":$dest:"*) ;;
  *) echo 'For this shell, run: export PATH="$HOME/.local/bin:$PATH"' ;;
esac
