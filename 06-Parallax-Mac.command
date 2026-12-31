#!/bin/bash
# Apple Silicon PX host. The App worker never opens a second USB connection.
set -euo pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 GIT_LFS_SKIP_SMUDGE=1 GIT_TERMINAL_PROMPT=0
rev='cff0fe691a51549aff0ddd43309cd9e39186b2ea'
digest='74830595ed4276e9b897b3a38bb214f93fa58e684e1d1ccd3ee47241813e8be9'
repo='https://github.com/FANHAOHSIANG/openpilot-carrot.git'
url='https://upload.shind0.synology.me/models/carrot-parallax-v35-74830595ed4276e9/big_driving_supercombo.onnx'
fail() { echo "$*" >&2; exit 2; }
usb=0
app=0
if [[ "${1:-}" == --app-worker ]]; then
  [[ $# == 1 ]] && "${PYTHON312:-python3.12}" -c 'import socket, sys
with socket.socket(fileno=0) as channel:
    sys.exit(0 if channel.family == socket.AF_UNIX else 1)' || fail '需要 JetLink App 的本機連線及 arm64 Python 3.12。'
  shift
  app=1
  exec 9<&0 </dev/null
  mkdir -p "$HOME/Library/Logs/CarrotMacPX446"
  exec >"$HOME/Library/Logs/CarrotMacPX446/worker.log" 2>&1
elif [[ "${1:-}" == --usb-bench ]]; then
  usb=1
  shift
  echo 'USB 模式僅限已與車輛完全斷開的 C4 實驗台。請退出 JetLink App。'
else
  echo '正在執行 Mac 單機測試，請先拔除 C4。程式不會開啟 USB 或更新 App。'
fi
[[ $# -le 1 ]] || fail '用法為 bash 06-Parallax-Mac.command [--usb-bench] [模型路徑]'
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || fail '需要原生 Apple Silicon Mac，請勿使用 Rosetta。'
python="${PYTHON312:-python3.12}"
"$python" -c 'import sys, platform; sys.exit(0 if sys.version_info[:2]==(3,12) and platform.machine()=="arm64" else 1)' 2>/dev/null || fail '需要原生 arm64 Python 3.12。可用 PYTHON312 指定其完整路徑。'
git --version >/dev/null || fail '需要 Git 及 Xcode 命令列工具。'
if [[ $# -eq 1 ]]; then
  [[ -f "$1" ]] || fail '指定的模型檔案不存在。'
fi
if [[ "$app" == 1 ]]; then
  work="$HOME/CarrotMacHUD/px-446-host/$rev"
  mkdir -p "$work"
  cd "$work"
else
  work="$(mktemp -d "${TMPDIR:-/tmp}/CarrotMacPX.XXXXXXXX")"
  trap 'rm -rf -- "$work"' EXIT
fi
src="$work/src"
py="$work/venv/bin/python"
if [[ ! -f "$work/.ready" ]]; then
echo "取得已固定版本的 PX V4.4.6 程式 $rev"
git init -q "$src"
git -C "$src" remote get-url origin >/dev/null 2>&1 || git -C "$src" remote add origin "$repo"
[[ "$(git -C "$src" remote get-url origin)" == "$repo" ]] || fail 'PX 來源不符。'
git -C "$src" config remote.origin.promisor true
git -C "$src" config remote.origin.partialclonefilter blob:none
git -C "$src" sparse-checkout init --no-cone
git -C "$src" sparse-checkout set --no-cone --stdin <<'SPARSE'
/third_party/jetlink/jetlink/
/openpilot/selfdrive/modeld/parallax/
/openpilot/selfdrive/modeld/model_catalog/parallax*.json
/openpilot/selfdrive/modeld/constants.py
/openpilot/selfdrive/modeld/parse_model_outputs.py
/openpilot/common/jetlink_peer.py
/openpilot/common/transformations/
/tools/jetlink/research/
SPARSE
git -C "$src" fetch -q --depth=1 --filter=blob:none origin "$rev"
git -C "$src" checkout -q --detach "$rev"
[[ "$(git -C "$src" rev-parse HEAD)" == "$rev" ]] || fail '版本不符，已停止。'
"$python" -m venv "$work/venv"
"$py" -m pip install --disable-pip-version-check --only-binary=:all: 'numpy==2.5.5' 'onnx==1.23.2' 'onnxruntime==1.32.0'
touch "$work/.ready"
fi
[[ "$(git -C "$src" rev-parse HEAD)" == "$rev" ]] && git -C "$src" diff --quiet HEAD -- || fail 'PX 版本不符。'
if [[ "$usb" == 1 ]]; then
  "$py" -m pip install --disable-pip-version-check 'libusb1>=3,<4'
  "$py" -c 'import usb1
with usb1.USBContext() as ctx:
  pass' || fail '無法載入 libusb。請確認 Mac 已安裝 arm64 libusb。'
fi
"$py" -c 'import onnxruntime as ort
ort.disable_telemetry_events()
if "CoreMLExecutionProvider" not in ort.get_available_providers():
  raise SystemExit("找不到 CoreML，已停止。")'
# Check the installed policy before fetching the much larger vision graph.
"$py" -I - "$src" <<'PY446'
import sys
sys.path.insert(0, sys.argv[1] + "/tools/jetlink/research")
from parallax_mac_preflight import pinned_spec, px
if (px.V8 or px.CAPABILITY != px.STANDARD_CAPABILITY or
    px.MODEL_SHA != "74830595ed4276e9b897b3a38bb214f93fa58e684e1d1ccd3ee47241813e8be9" or
    px.SPEC_SHA != "50f643820370cb61799f1c871b71ee3753ba517cc5e00a5813b1065a84cd2900" or
    px.STANDARD_CAPABILITY != "carrot_parallax_v446_ready1" or
    px.WEIGHTS_SHA != "b339df9b9a148a5cd162af8d749e124679d18f6e7848a74629746888d76ce60a" or px.REPLY != 2214):
  raise SystemExit("Parallax V4.4.6 profile mismatch")
policy = px.HostPolicy(pinned_spec())
if policy.runner.heads.name != "V4.4.6":
  raise SystemExit("Unexpected Parallax head")
PY446
verify_model() {
  [[ "$(wc -c < "$1")" -eq 766236295 && "$(shasum -a 256 < "$1" | cut -d " " -f 1)" == "$digest" ]]
}
if [[ $# -eq 1 ]]; then
  model="$1"
else
  cache="$HOME/Library/Caches/CarrotMacPX"
  mkdir -p "$cache"
  model="$cache/$digest.onnx"
  if [[ ! -e "$model" ]]; then
    echo '首次下載 Springbock PX 視覺模型，約 766 MB。'
    curl --fail --location --proto '=https' --proto-redir '=https' --show-error --retry 2 --max-time 900 "$url" --output "$work/model.onnx"
    verify_model "$work/model.onnx" || fail '模型大小或 SHA-256 不符，已停止。'
    mv -n "$work/model.onnx" "$model"
  fi
fi
verify_model "$model" || fail "模型驗證失敗，未覆寫檔案 $model"
if [[ "$app" == 1 ]]; then
  reports="$HOME/Library/Logs/CarrotMacPX446"
  out="$(mktemp -d "$reports/bench.XXXXXXXX")"
  exec "$py" "$src/tools/jetlink/research/mac_px_app_worker.py" "$model" "$out/report.json" <&9 9<&-
fi
out="$(mktemp -d "$HOME/Parallax-Mac446.XXXXXXXX")"
echo "開始編譯，循序與並行各測試 81 幀，包含巡航縱向、混合、退出和重設。通過後的統計報告會放在 $out/report.json"
set -- --model "$model" --report "$out/report.json"
if [[ "$usb" == 1 ]]; then
  set -- "$@" --usb-bench
fi
"$py" "$src/tools/jetlink/research/mac_px_host.py" "$@"
"$py" - "$out/report.json" <<'PYREPORT'
import json, sys
with open(sys.argv[1]) as stream:
    data = json.load(stream)
print("選用並行" if data.get("policy_overlap") else "選用循序")
print(f"縱向 {data['mode1_frames']} 幀，混合 {data['mode2_frames']} 幀。")
print(f"本機耗時中位數 {data['median_ms']:.1f} ms，最高 {data['max_ms']:.1f} ms，逾時 {data['late_frames']} 幀。")
if (data.get("profile") != "carrot_parallax_v446_ready1" or
        data.get("weights") != "b339df9b9a148a5cd162af8d749e124679d18f6e7848a74629746888d76ce60a" or
        data.get("bench_only") is not True or data.get("synthetic") is not True or
        data.get("reset_verified") is not True or data.get("disengage_verified") is not True or
        data.get("mode1_frames") != 20 or data.get("mode2_frames") != 20 or
        data.get("ready_for_driving") is not False):
    raise SystemExit("報告缺少標準 Springbock PX V4.4.6 台架識別，請勿混用工具包。")
print(f"Springbock PX V4.4.6 {data['profile']} / {data['weights'][:12]}")
if data['late_frames'] or not data['machine']['physical_mac_confirmed']:
    print("未達 USB 台架測試條件。")
print("單機數據不含 USB 往返時間，尚未驗證實車巡航。")
PYREPORT
