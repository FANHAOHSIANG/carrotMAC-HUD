#!/bin/bash
# Offline Mac NOO v8 research only. No device access.
set -euo pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 GIT_LFS_SKIP_SMUDGE=1 GIT_TERMINAL_PROMPT=0
rev='049a7362d591a8af032484d3d33c5da31ae666c5'
upstream='4b736d3d9b250f27b66f9008befa96fcea33f660'
digest='74830595ed4276e9b897b3a38bb214f93fa58e684e1d1ccd3ee47241813e8be9'
repo='https://github.com/FANHAOHSIANG/openpilot-carrot.git'
url='https://upload.shind0.synology.me/models/carrot-parallax-v35-74830595ed4276e9/big_driving_supercombo.onnx'
fail() { echo "$*" >&2; exit 2; }
echo 'Springbock NOO v8 離線檢查，不連線至 C4、不會啟用控車。'
root="$(cd "$(dirname "$0")" && pwd)"
official=0
if [[ "${1:-}" == --official ]]; then
  official=1
  shift
fi
swift=0
if [[ "${1:-}" == --swift ]]; then
  swift=1
  shift
fi
sr108=''
verify_relay=0
if [[ "${1:-}" == --test-relay ]]; then
  [[ "$swift" == 1 && $# -eq 1 ]] || fail '測試替身只限 --swift --test-relay，不可混用其他參數。'
  verify_relay=1
  export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
  shift
fi
if [[ "${1:-}" == --sr108 ]]; then
  [[ $# -eq 2 && -d "$2" && -f "$2/instructions.jsonl" ]] || fail '請指定 SR108 離線匯出目錄，不能同時使用模型參數。'
  sr108="$2"
  shift 2
fi
[[ $# -le 2 ]] || fail '用法為 bash 07-Springbock-NOO-v8.command [--official] [--swift] [--sr108 匯出目錄 | 模型資料夾 [Springbock主模型.onnx]]'
bundle="${1:-}"
if [[ $# -gt 0 ]]; then
  for name in turn.onnx curb.onnx sha256.json; do
    [[ -d "$bundle" && -f "$bundle/$name" && ! -L "$bundle/$name" ]] || fail "缺少可讀的 $name，停止模型測試。"
  done
  if [[ $# == 2 ]]; then
    [[ -f "$2" ]] || fail '找不到指定的 Springbock 主模型。'
  fi
elif [[ -n "$sr108" ]]; then
  echo '只核對 SR108 地圖與指令封包。影像為測試資料，不執行模型。'
else
  echo '未指定 turn.onnx 和 curb.onnx，這次只驗證 JetLink 回傳、導航有效期與重新連線。'
fi
if [[ "$(uname -s)" == Linux && -z "$bundle" ]]; then
  echo 'Linux 測試只驗證傳輸，不能驗證 macOS 或 CoreML。'
else
  [[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || fail '需要原生 Apple Silicon Mac，請勿使用 Rosetta。'
fi
python="${PYTHON312:-python3.12}"
"$python" -c 'import sys, platform; sys.exit(0 if sys.version_info[:2]==(3,12) and (sys.platform=="linux" or platform.machine()=="arm64") else 1)' 2>/dev/null || fail '需要 Python 3.12，Mac 限原生 arm64。可用 PYTHON312 指定其完整路徑。'
git --version >/dev/null || fail '需要 Git 及 Xcode 命令列工具。'
work="$(mktemp -d "${TMPDIR:-/tmp}/CarrotMacPX.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
src="$work/src"
echo "取得已固定版本的 NOO v8 程式 $rev"
checkout_pinned() {
  local target="$1" remote="$2" commit="$3" paths="$4"
  git init -q "$target"
  git -C "$target" remote add origin "$remote"
  git -C "$target" config remote.origin.promisor true
  git -C "$target" config remote.origin.partialclonefilter blob:none
  git -C "$target" sparse-checkout init --no-cone
  git -C "$target" sparse-checkout set --no-cone --stdin < "$paths"
  git -C "$target" fetch -q --depth=1 --filter=blob:none origin "$commit"
  git -C "$target" checkout -q --detach "$commit"
  [[ "$(git -C "$target" rev-parse HEAD)" == "$commit" ]] || fail '版本不符，已停止。'
}
cat > "$work/model-paths" <<'SPARSE'
/third_party/jetlink/jetlink/
/openpilot/selfdrive/modeld/parallax/
/openpilot/selfdrive/modeld/model_catalog/parallax*.json
/openpilot/selfdrive/modeld/constants.py
/openpilot/selfdrive/modeld/parse_model_outputs.py
/openpilot/common/jetlink_peer.py
/openpilot/common/transformations/
/openpilot/selfdrive/modeld/model_catalog/noo-release.json
/openpilot/selfdrive/modeld/jetlink/__init__.py
/openpilot/selfdrive/modeld/jetlink/noo_readout.py
/openpilot/selfdrive/modeld/jetlink/noo_v8.py
/openpilot/selfdrive/modeld/jetlink/weights7.json
/openpilot/selfdrive/modeld/jetlink/weights8.json
SPARSE
echo '/tools/jetlink/research/' > "$work/research-paths"
if [[ "$official" == 1 ]]; then
  echo "官方 carrot-wip 模型與傳輸程式，Parallax 4.2.25，版本 $upstream"
  checkout_pinned "$src" https://github.com/ajouatom/openpilot.git "$upstream" "$work/model-paths"
  checkout_pinned "$work/harness" "$repo" "$rev" "$work/research-paths"
  mkdir -p "$src/tools/jetlink"
  cp -R "$work/harness/tools/jetlink/research" "$src/tools/jetlink/research"
else
  echo '1221 測試版本，Parallax 4.2.2'
  cat "$work/research-paths" >> "$work/model-paths"
  checkout_pinned "$src" "$repo" "$rev" "$work/model-paths"
fi
"$python" -m venv "$work/venv"
py="$work/venv/bin/python"
entry="$src/tools/jetlink/research/mac_noo_link.py"
run_replay() {
  if [[ "$swift" == 1 ]]; then
    echo '正在暫存目錄編譯 JetLink 0.11.2 的 Mac 傳輸程式，保留已安裝的 App。'
    "$py" "$root/scripts/build_noo_replay.py" "$work"
    "$py" "$entry" --relay "$work/noo-replay" "$@"
  else
    "$py" "$entry" "$@"
  fi
}
out="$(mktemp -d "$HOME/Springbock-NOO-v8.XXXXXXXX")"
echo "通過後的統計報告會放在 $out/report.json"
if [[ -z "$bundle" ]]; then
  "$py" -m pip install --disable-pip-version-check --only-binary=:all: 'numpy==2.5.5'
  if [[ -n "$sr108" ]]; then
    run_replay --sr108 "$sr108" --report "$out/report.json"
  else
    run_replay --report "$out/report.json"
  fi
  if [[ "$verify_relay" == 1 ]]; then
    echo '對照合成測試資料，不代表原版模型的預測結果或效能。'
    "$py" -m pip install --disable-pip-version-check --only-binary=:all: 'pytest>=8,<10'
    "$py" "$root/scripts/check_noo_relay.py" "$src/tools/jetlink/research" "$work/noo-replay"
  fi
  echo '封包測試通過。尚未執行轉向與路緣模型，不能啟用 NOO v8。'
  exit 0
fi
"$py" -m pip install --disable-pip-version-check --only-binary=:all: 'numpy==2.5.5' 'onnx==1.23.2' 'onnxruntime==1.32.0'
"$py" - "$src/tools/jetlink/research" "$bundle" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from mac_noo_v8 import read_heads
read_heads(Path(sys.argv[2]))
PY
"$py" -c 'import onnxruntime as ort
ort.disable_telemetry_events()
if "CoreMLExecutionProvider" not in ort.get_available_providers():
  raise SystemExit("找不到 CoreML，已停止。")'
verify_model() {
  [[ "$(wc -c < "$1")" -eq 766236295 && "$(shasum -a 256 < "$1" | cut -d " " -f 1)" == "$digest" ]]
}
if [[ $# -eq 2 ]]; then
  model="$2"
else
  cache="$HOME/Library/Caches/CarrotMacPX"
  mkdir -p "$cache"
  model="$cache/$digest.onnx"
  if [[ ! -e "$model" ]]; then
    echo '首次下載 Parallax 模型，約 766 MB。'
    curl --fail --location --proto '=https' --proto-redir '=https' --show-error --retry 2 --max-time 900 "$url" --output "$work/model.onnx"
    verify_model "$work/model.onnx" || fail '模型大小或 SHA-256 不符，已停止。'
    mv -n "$work/model.onnx" "$model"
  fi
fi
verify_model "$model" || fail "模型驗證失敗，未覆寫檔案 $model"
run_replay --bundle "$bundle" --model "$model" --report "$out/report.json"
echo '已執行兩個模型的離線測試。未驗證實車行為、Jetson 數值對照或 USB 延遲。'
