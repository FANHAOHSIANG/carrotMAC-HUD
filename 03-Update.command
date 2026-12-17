#!/usr/bin/env bash
set -euo pipefail
trap 'echo "更新停止，請保留錯誤訊息。"; read -r -p "按 Enter 關閉"' ERR
[[ "$(uname -s)" == Darwin ]]
echo '請退出 JetLink，停止舊 02-Start.command 的 HUD helper。'
read -r -p '完成後按 Enter 更新'
HERE="$(cd "$(dirname "$0")" && pwd)"
"$HOME/CarrotMacHUD/carrot/.mac-hud-venv/bin/python" "$HERE/scripts/mac_maintenance.py" update
echo 'HUD 更新完成。可重新開啟 JetLink；照片及外觀設定保留。'
read -r -p '按 Enter 關閉'
