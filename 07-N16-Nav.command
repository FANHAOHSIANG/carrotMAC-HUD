#!/bin/bash
# Only stage a verified ONNX. Do not touch the App registry, active model or the C4.
set -eu
umask 077
here="$(cd "$(dirname "$0")" && pwd -P)"
python="$HOME/CarrotMacHUD/carrot/.mac-hud-venv/bin/python"
if [[ ! -x "$python" ]]; then python=python3; fi
exec "$python" -I "$here/scripts/n16_nav.py" "$@"
