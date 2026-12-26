#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then echo "需要 Apple Silicon Mac"; exit 1; fi
if pgrep -ix Jetlink >/dev/null || pgrep -ix CarrotMacHUD >/dev/null; then echo "請先退出 Jetlink/HUD"; exit 1; fi
echo "Lat2V BF16 相容性候選測試（不替換駕駛模型）。"
echo "僅離線研究。請停車、拔除 C4 USB，並退出 Jetlink/HUD。"
read -r -p "已確認？輸入 OFFLINE 繼續: " confirm
[[ "$confirm" == OFFLINE ]] || exit 1
segment=""
mode=--load-only
audit_segment=""
if [[ "${1:-}" == --final-audit ]]; then
  if [[ $# -gt 2 ]]; then echo "Usage: $0 --final-audit [local segment]"; exit 2; fi
  audit_segment="${2:-}"
  set -- --final-audit
fi
if [[ $# -gt 1 ]]; then echo "Usage: $0 [--load-only|--synthetic-smoke|--benchmark-precision|--profile-lat2v|--benchmark-prefill|segment]"; exit 2; fi
if [[ $# -gt 0 ]]; then segment="$1"; fi
if [[ "$segment" == --rolling-audit ]]; then
  mode=--rolling-audit
  segment=""
  echo "比較非道路滑動影像的快取及推測解碼誤差"
elif [[ "$segment" == --feasibility-closeout ]]; then
  mode=--feasibility-closeout
  segment=""
  echo "最後一輪離線可行性診斷（合成資料）"
elif [[ "$segment" == --prefix-scope-audit ]]; then
  mode=--prefix-scope-audit
  segment=""
  echo "合成輸入前綴可重用範圍診斷（不執行 KV 重用）"
elif [[ "$segment" == --fixed-shadow-audit ]]; then
  mode=--fixed-shadow-audit
  segment=""
  echo "固定合成資料完整模型離線 A/B 診斷"
elif [[ "$segment" == --mixed-language-audit ]]; then
  mode=--mixed-language-audit
  segment=""
  echo "完整獨立語言網路混合精度與融合算子診斷（隨機張量）"
elif [[ "$segment" == --metal-arithmetic-probe ]]; then
  mode=--metal-arithmetic-probe
  segment=""
  echo "Metal 通用隨機矩陣與融合算子診斷（不載入模型）"
elif [[ "$segment" == --final-audit ]]; then
  mode=--final-audit
  segment=""
  echo "一次執行離線研究總驗證"
elif [[ "$segment" == --language-operator-probe ]]; then
  mode=--language-operator-probe
  segment=""
  echo "離線語言模型獨立算子測試（隨機張量，無軌跡輸出）"
elif [[ "$segment" == --coreml-overlap-probe ]]; then
  mode=--coreml-overlap-probe
  segment=""
  echo "離線合成影像快取與獨立硬體工作負載重疊測試"
elif [[ "$segment" == --coreml-output-ab ]]; then
  mode=--coreml-output-ab
  segment=""
  echo "Core ML / MLX 離線合成輸出 A/B 比較"
elif [[ "$segment" == --coreml-vision-probe ]]; then
  mode=--coreml-vision-probe
  segment=""
  echo "Core ML 視覺特徵離線轉換與效能檢查（不輸出軌跡）"
elif [[ "$segment" == --benchmark-prefill ]]; then
  mode=--benchmark-prefill
  segment=""
  echo "BF16 Prefill 分段比較：離線相同合成圖樣，完全快取命中探測"
elif [[ "$segment" == --profile-lat2v ]]; then
  mode=--profile-lat2v
  segment=""
  echo "離線模型分段診斷及完全相同合成影像快取探測"
elif [[ "$segment" == --benchmark-precision ]]; then
  mode=--benchmark-precision
  segment=""
  echo "BF16 / Q8 / Q4 非道路離線比較（不儲存量化模型）"
elif [[ "$segment" == --synthetic-smoke ]]; then
  mode=--synthetic-smoke
  segment=""
  echo "離線合成色彩圖樣推論測試（不是道路影像）"
elif [[ -z "$segment" || "$segment" == --load-only ]]; then
  segment=""
  echo "無行車資料：只檢查真正 Lat2V 權重載入，不進行軌跡推論。"
else
  [[ -d "$segment" ]] || { echo "找不到資料夾"; exit 1; }
  for f in rlog.zst fcamera.hevc ecamera.hevc; do
    [[ -f "$segment/$f" ]] || { echo "缺少 $f"; exit 1; }
  done
fi
base="$HOME/Library/Application Support/CarrotMacHUD/Alpamayo-MLX-Offline"
mkdir -p "$base"
if ! command -v python3.12 >/dev/null; then echo "請先安裝 Python 3.12"; exit 1; fi
venv="$base/venv"
if [[ ! -x "$venv/bin/python" ]]; then python3.12 -m venv "$venv"; fi
py="$venv/bin/python"
"$py" -m pip install numpy scipy av pycapnp zstandard huggingface_hub
"$py" -m pip install 'git+https://github.com/SMJD11/mlx-vla.git@43893667449fd5cdc621a8c8da3624ce014f202f'
"$py" -m unittest discover -s tools/alpamayo-mlx -p 'test_*.py' -v
if [[ -n "${LAT2V_AUDIT_REPLAY_OUTPUT:-}" && -n "$segment" ]]; then
  run="$LAT2V_AUDIT_REPLAY_OUTPUT"
  mkdir "$run"
else
  run="$(mktemp -d "$base/run.XXXXXX")"
fi
if [[ "$mode" == --rolling-audit ]]; then
  "$py" tools/alpamayo-mlx/replay.py --offline-bench --lat2v --synthetic-smoke --rolling-audit --output "$run/rolling"
  open "$run/rolling"
  exit 0
fi
if [[ "$mode" == --feasibility-closeout ]]; then
  if "$py" tools/alpamayo-mlx/feasibility_closeout.py --output "$run/closeout"; then
    open "$run/closeout"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --prefix-scope-audit ]]; then
  if "$py" tools/alpamayo-mlx/prefix_scope_audit.py --output "$run/prefix-scope" 2>&1 | tee "$run/prefix-scope.log"; then
    open "$run/prefix-scope"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --fixed-shadow-audit ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  if "$py" tools/alpamayo-mlx/coreml_vision_probe.py --offline-bench --fixed-shadow-ab --output "$run/coreml" 2>&1 | tee "$run/fixed-shadow-audit.log"; then
    open "$run/coreml"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --mixed-language-audit ]]; then
  if "$py" tools/alpamayo-mlx/mixed_language_audit.py --output "$run/mixed-language" 2>&1 | tee "$run/mixed-language.log"; then
    open "$run/mixed-language"
    exit 0
  else
    open "$run/mixed-language"
    exit 1
  fi
fi
if [[ "$mode" == --metal-arithmetic-probe ]]; then
  if "$py" tools/alpamayo-mlx/metal_arithmetic_probe.py --output "$run/metal" 2>&1 | tee "$run/metal-arithmetic.log"; then
    open "$run/metal"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --final-audit ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  args=(--output "$run/audit")
  if [[ -n "$audit_segment" ]]; then args+=(--segment "$audit_segment"); fi
  "$py" tools/alpamayo-mlx/final_audit.py "${args[@]}"
  open "$run/audit"
  exit 0
fi
if [[ "$mode" == --language-operator-probe ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  if "$py" tools/alpamayo-mlx/language_operator_probe.py --offline-bench --output "$run/language" 2>&1 | tee "$run/language-probe.log"; then
    open "$run"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --coreml-overlap-probe ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  if "$py" tools/alpamayo-mlx/coreml_vision_probe.py --offline-bench --rolling-overlap --output "$run/coreml" 2>&1 | tee "$run/coreml-overlap.log"; then
    open "$run"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --coreml-output-ab ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  if "$py" tools/alpamayo-mlx/coreml_vision_probe.py --offline-bench --compare-synthetic-outputs --output "$run/coreml" 2>&1 | tee "$run/coreml-ab.log"; then
    open "$run"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --coreml-vision-probe ]]; then
  "$py" -m pip install "torch==2.7.0" "coremltools==9.0"
  if "$py" tools/alpamayo-mlx/coreml_vision_probe.py --offline-bench --output "$run/coreml" 2>&1 | tee "$run/coreml.log"; then
    open "$run"
    exit 0
  else
    open "$run"
    exit 1
  fi
fi
if [[ "$mode" == --benchmark-prefill ]]; then
  for step in 512 256 1024 2048; do
    if "$py" tools/alpamayo-mlx/replay.py --offline-bench --synthetic-smoke --lat2v --profile-stages --repeat-cache-probe --smoke-runs 3 --prefill-step-size "$step" --output "$run/prefill-$step" 2>&1 | tee "$run/prefill-$step.log"; then
      echo "prefill $step passed"
    else
      touch "$run/prefill-$step.failed"
    fi
  done
  open "$run"
  "$py" tools/alpamayo-mlx/summarize_prefill.py "$run"
  exit 0
fi
if [[ "$mode" == --profile-lat2v ]]; then
  "$py" tools/alpamayo-mlx/replay.py --offline-bench --synthetic-smoke --lat2v --profile-stages --smoke-runs 3 --output "$run/profile" 2>&1 | tee "$run/profile.log"
  "$py" tools/alpamayo-mlx/replay.py --offline-bench --synthetic-smoke --lat2v --profile-stages --repeat-cache-probe --smoke-runs 3 --output "$run/cache-probe" 2>&1 | tee "$run/cache-probe.log"
  open "$run"
  exit 0
fi
if [[ "$mode" == --benchmark-precision ]]; then
  for precision in bf16 q8 q4; do
    echo "=== $precision ==="
    if "$py" tools/alpamayo-mlx/replay.py --offline-bench --synthetic-smoke --lat2v --precision "$precision" --smoke-runs 4 --output "$run/$precision" 2>&1 | tee "$run/$precision.log"; then
      echo "$precision passed"
    else
      echo "$precision failed; see $run/$precision.log"
      touch "$run/$precision.failed"
    fi
  done
  "$py" tools/alpamayo-mlx/summarize_precision.py "$run"
  open "$run"
  exit 0
fi
if [[ -z "$segment" ]]; then
  "$py" tools/alpamayo-mlx/replay.py --offline-bench "$mode" --output "$run/results" --lat2v
  echo "離線相容性檢查完成（未驗證實車）：$run/results"
  open "$run/results"
  exit 0
fi
tony="$base/tony-source"
if [[ ! -d "$tony/.git" ]]; then
  git clone --filter=blob:none --no-checkout https://github.com/TonyBinheWu/sunnypilot.git "$tony"
  git -C "$tony" checkout --detach 980a186d4b63d6f0a62ab2b487dbdfe3f2939127
fi
if [[ ! -f "$tony/opendbc_repo/opendbc/car/car.capnp" ]]; then
  git -C "$tony" submodule update --init opendbc_repo
fi
"$py" tools/alpamayo-mlx/export_segment.py --segment "$segment" --tony-root "$tony" --output "$run/samples"
"$py" tools/alpamayo-mlx/replay.py --offline-bench --samples "$run/samples" --output "$run/results" --lat2v
echo "完成離線研究：$run/results"
open "$run/results"
