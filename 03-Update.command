#!/usr/bin/env bash
set -euo pipefail
trap 'echo "更新停止，請保留錯誤訊息。"; read -r -p "按 Enter 關閉"' ERR
[[ "$(uname -s)" == Darwin ]]
echo '此版僅建立獨立的 Springbock PX V4.4.6 台架 App。請先斷開車輛及 USB，退出 JetLink 和 HUD helper。'
read -r -p '完成後按 Enter 建置台架版'
HERE="$(cd "$(dirname "$0")" && pwd)"
"$HOME/CarrotMacHUD/carrot/.mac-hud-venv/bin/python" "$HERE/scripts/mac_maintenance.py" bench
echo '台架版在 ~/CarrotMacHUD/px-446-bench/Jetlink.app。原有 App 和登入服務已保留。'
read -r -p '按 Enter 關閉'
