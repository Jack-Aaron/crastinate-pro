#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/test home" CRAST_DEV_ISOLATED=1
unset CRAST_TEST_DIR
dest="$HOME/.local/bin"
mkdir -p "$dest"
touch "$dest/unrelated"
bash install.sh --cli-only
"$dest/crast" k "Keep this"
bash install.sh --cli-only
"$dest/crast" what | grep -F "Keep this"
bash uninstall.sh --cli-only
[[ ! -e "$dest/crast" && ! -e "$dest/crastlib" && -e "$dest/unrelated" ]]
[[ -s "$HOME/.local/share/crast/crast.db" ]]
bash install.sh --cli-only
"$dest/crast" oops --last | grep 'Removed: Keep this'
echo PASS
