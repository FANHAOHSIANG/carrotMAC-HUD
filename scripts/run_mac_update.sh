#!/usr/bin/env bash
set -euo pipefail
# Use the downloaded test package. A second clone of main silently drops PX.
BASE="$HOME/CarrotMacHUD"
RELEASE="${1:?missing update workspace}"
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
[[ -f "$ROOT/overlays/protocol3/jetlink-mac-px-app.patch" && -f "$ROOT/06-Parallax-Mac.command" ]]
case "$RELEASE/" in "$ROOT/"*) echo '請先把工具包解壓到下載項目。' >&2; exit 1;; esac
ditto "$ROOT" "$RELEASE/overlay"
PY="$BASE/carrot/.mac-hud-venv/bin/python"
"$PY" "$RELEASE/overlay/scripts/update_mac.py"
echo 'JetLink App 更新完成。接著安裝同版 PX 啟動程式、HUD 和 Mac Vision。請先不要開啟 JetLink。'
mkdir -p "$BASE/px-1221"
install -m 700 "$RELEASE/overlay/06-Parallax-Mac.command" "$BASE/px-1221/launcher.command.new"
mv -f "$BASE/px-1221/launcher.command.new" "$BASE/px-1221/launcher.command"
bash "$RELEASE/overlay/Start-IONIQ5-HUD.command"
