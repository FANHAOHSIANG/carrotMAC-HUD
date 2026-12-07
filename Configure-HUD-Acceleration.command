#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then
  echo "此設定視窗僅支援 macOS；不會變更車輛加速或自動開啟特效。" >&2
  exit 1
fi
exec python3 MacVision/configure_appearance.py --acceleration-only
