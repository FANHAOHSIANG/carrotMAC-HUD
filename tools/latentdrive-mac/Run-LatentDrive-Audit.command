#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "Apple Silicon required"; exit 1; }
BASE="$HOME/Library/Application Support/CarrotMacHUD"
VENV="$BASE/LatentDriveResearch/venv"
OLD="$BASE/QwenDriveResearch/venv/bin/python"
mkdir -p "$(dirname "$VENV")"
if [[ ! -x "$VENV/bin/python" ]]; then
  if [[ -x "$OLD" ]]; then "$OLD" -m venv "$VENV"; else python3 -m venv "$VENV"; fi
fi
if ! "$VENV/bin/python" -c 'import importlib.metadata as m; assert m.version("onnxruntime")=="1.23.2" and m.version("huggingface-hub")=="0.36.0"' 2>/dev/null; then
  "$VENV/bin/python" -m pip install "onnxruntime==1.23.2" "huggingface-hub==0.36.0"
fi
"$VENV/bin/python" -m pip check
"$VENV/bin/python" -u audit.py
