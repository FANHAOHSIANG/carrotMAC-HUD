#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then echo "Apple Silicon Mac required"; exit 1; fi
BASE="$HOME/Library/Application Support/CarrotMacHUD"
VENV="$BASE/QwenDriveResearch/venv"
OLD="$BASE/Alpamayo-MLX-Offline/venv/bin/python"
if [[ ! -x "$VENV/bin/python" ]]; then
  if [[ -x "$OLD" ]]; then "$OLD" -m venv "$VENV"; else python3 -m venv "$VENV"; fi
fi
if ! "$VENV/bin/python" -c 'import importlib.metadata as m; assert m.version("mlx-vlm")=="0.6.0" and m.version("mlx")=="0.31.2"' 2>/dev/null; then
  "$VENV/bin/python" -m pip install "mlx-vlm==0.6.0" "mlx==0.31.2"
fi
"$VENV/bin/python" -m pip check
"$VENV/bin/python" probe.py "$@"
