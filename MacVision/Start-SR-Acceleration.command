#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then
  echo '請在 Mac 上執行。'
  exit 1
fi
installer="$HOME/Library/Application Support/CarrotMacVision/sr-runtime/sr_install.py"
if [[ -f "$PWD/sr_install.py" ]]; then
  installer="$PWD/sr_install.py"
fi
if [[ ! -f "$installer" ]]; then
  echo '請先在完整的 CarrotMacHUD 目錄執行 03-Update.command。'
  exit 1
fi
exec python3 "$installer" "$@"
