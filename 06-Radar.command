#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(uname -s)" == Darwin ]] || { echo '需要 macOS'; exit 1; }
base="$HOME/CarrotMacHUD"
py="$base/carrot/.mac-hud-venv/bin/python"
if [[ "${1:-}" == --remove && ! -x "$py" ]]; then exec python3 Radar/agent.py --remove; fi
[[ -x "$py" ]] || { echo '請先安裝 CarrotMacHUD'; exit 1; }
if [[ "${1:-}" != --remove ]] && ! "$py" -c 'import capnp,zstandard' 2>/dev/null; then
  "$py" -m pip install --only-binary=:all: 'pycapnp>=2.0,<3' 'zstandard>=0.22,<1'
fi
exec "$py" Radar/agent.py "$@"
