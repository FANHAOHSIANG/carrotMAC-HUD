#!/usr/bin/env bash
set -euo pipefail
trap 'echo "清理停止，請查看上方訊息。"; read -r -p "按 Enter 關閉"' ERR
[[ "$(uname -s)" == Darwin ]]
HERE="$(cd "$(dirname "$0")" && pwd)"
echo '請先關閉 JetLink、HUD helper，並確認沒有正在更新或編譯。'
"$HOME/CarrotMacHUD/carrot/.mac-hud-venv/bin/python" "$HERE/scripts/mac_maintenance.py" cleanup "$@"
if [[ $# == 0 ]]; then
  read -r -p '按 Enter 關閉'
fi
