#!/usr/bin/env bash
set -euo pipefail
# Called by mac_maintenance.py with a private, newly created build directory.
BASE="$HOME/CarrotMacHUD"
RELEASE="${1:?missing update workspace}"
git clone --depth 1 --branch main https://github.com/FANHAOHSIANG/carrotMAC-HUD.git "$RELEASE/overlay"
"$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/scripts/update_mac.py"
echo 'JetLink App 更新完成。接著更新同一版本分支的 HUD 顯示。請先不要開啟 JetLink。'
DEST="$BASE/carrot/openpilot/selfdrive/carrot/cluster"
"$BASE/carrot/.mac-hud-venv/bin/python" -m pip install "fonttools==4.61.1"
"$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/MacVision/hud_cjk_font.py" || echo "未找到合適中文字型，HUD 仍可安裝。"
if [[ -f "$DEST/hud_style.py" && -f "$DEST/mac_vision_overlay.py" ]]; then
  bash "$RELEASE/overlay/Update-HUD-Zh-TW.command"
  "$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/MacVision/install.py" "$DEST"
else
  bash "$RELEASE/overlay/Start-IONIQ5-HUD.command"
fi
