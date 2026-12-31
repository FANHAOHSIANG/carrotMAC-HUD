#!/usr/bin/env bash
set -euo pipefail
# Use the downloaded test package. A second clone of main silently drops PX.
BASE="$HOME/CarrotMacHUD"
RELEASE="${1:?missing update workspace}"
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
[[ -f "$ROOT/overlays/protocol3/jetlink-mac-px-app.patch" && -f "$ROOT/06-Parallax-Mac.command" ]]
case "$RELEASE/" in "$ROOT/"*) echo '請先把工具包解壓到下載項目。' >&2; exit 1;; esac
bash -n "$ROOT/06-Parallax-Mac.command"
ditto "$ROOT" "$RELEASE/overlay"
PY="$BASE/carrot/.mac-hud-venv/bin/python"
"$PY" "$RELEASE/overlay/scripts/update_mac.py"
