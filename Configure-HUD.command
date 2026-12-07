#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" == Darwin && "${1:-}" != --cli ]]; then
  exec python3 MacVision/configure_appearance.py
fi
exec python3 MacVision/hud_style.py
