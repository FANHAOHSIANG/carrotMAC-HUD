#!/bin/bash
# Standalone reconstruction for macOS. Never opens the Jetlink app or touches its cache.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
root="${LAT2V3_WORKDIR:-$HOME/Downloads/Lat2V3-Offline}"
mkdir -p "$root"
if [[ -f "$root/Lat2V3-JetLink.onnx" ]]; then
  echo "eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c  $root/Lat2V3-JetLink.onnx" | shasum -a 256 -c -
else
  python="${PYTHON:-python3}"
  "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "需要 Python 3.11 或以上版本。")'
  if ! "$python" -c 'import onnx,numpy' 2>/dev/null; then
    "$python" -m venv "$root/venv"
    python="$root/venv/bin/python"
    "$python" -m pip install --disable-pip-version-check 'onnx>=1.17,<2' 'numpy>=1.26,<3'
  fi
  fetch_source() {
    local dest="$root/$1"
    if [[ ! -e "$dest" ]]; then
      curl -fL --proto '=https' --proto-redir '=https' --retry 2 --output "$dest.download" "$2"
      echo "$3  $dest.download" | shasum -a 256 -c -
      mv -n "$dest.download" "$dest"
    fi
  }
  fetch_source base.onnx 'https://huggingface.co/datasets/sunnypilot/sunnypilot_models_v1/resolve/e0530d6d123cee62fa08775c698620ba8a72acc3/models/onnx/ETCW%20Driving%20%28November%2021%2C%202026%29/big_driving_supercombo.onnx' 613f7910e59f3053c98a8656da8fe65b0a82d203f744e9926f2033b31c662d4a
  fetch_source lat2v-3-gfx1200.pkl 'https://github.com/TonyBinheWu/sunnypilot/releases/download/lat2v-3-gfx1200-r1/lat2v-3-gfx1200.pkl' 2336818213d513204a8f3389b6fa7f405fc2f8fca97835f73529bf95c881af0e
  "$python" rebuild.py "$root/base.onnx" "$root/lat2v-3-gfx1200.pkl" "$root"
fi
echo "請拔除 C4，於 JetLink 的 Models → Add Model File… 匯入 $root/Lat2V3-JetLink.onnx。僅供離線評估。"
if [[ "$(uname -s)" == Darwin && -z "${CI:-}" ]]; then open -R "$root/Lat2V3-JetLink.onnx"; fi
