#!/usr/bin/env bash
set -euo pipefail
trap 'echo "更新停止，請保留錯誤訊息。"; read -r -p "按 Enter 關閉"' ERR
[[ "$(uname -s)" == Darwin ]]
echo '請退出 JetLink，停止舊 02-Start.command 的 HUD helper。'
read -r -p '完成後按 Enter 更新'
BASE="$HOME/CarrotMacHUD"
mkdir -p "$BASE/overlay-releases"
RELEASE="$(mktemp -d "$BASE/overlay-releases/update.XXXXXX")"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_BRANCH="$(git -C "$SOURCE_DIR" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
case "$SOURCE_BRANCH" in
  test/tony-external-hud-20261130) UPDATE_BRANCH="$SOURCE_BRANCH" ;;
  *) UPDATE_BRANCH=main ;;
esac
git clone --depth 1 --branch "$UPDATE_BRANCH" https://github.com/FANHAOHSIANG/carrotMAC-HUD.git "$RELEASE/overlay"
"$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/scripts/update_mac.py"
echo 'JetLink App 更新完成。接著更新同一版本分支的 HUD 顯示。請先不要開啟 JetLink。'
DEST="$BASE/carrot/openpilot/selfdrive/carrot/cluster"
"$BASE/carrot/.mac-hud-venv/bin/python" -m pip install "fonttools==4.61.1"
"$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/MacVision/hud_cjk_font.py" || echo "未找到合適中文字型，HUD 仍可安裝。"
if [[ -f "$DEST/hud_style.py" && -f "$DEST/mac_vision_overlay.py" ]]; then
  "$BASE/carrot/.mac-hud-venv/bin/python" "$RELEASE/overlay/MacVision/install.py" "$DEST"
else
  bash "$RELEASE/overlay/Start-IONIQ5-HUD.command"
fi
echo 'HUD 更新完成。可重新開啟 JetLink；照片及外觀設定保留。'
read -r -p '按 Enter 關閉'
