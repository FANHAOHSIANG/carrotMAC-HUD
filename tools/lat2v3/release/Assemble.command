#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
model=Lat2V3-JetLink.onnx
want=eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c
verify_model() {
  local sum
  sum=$(shasum -a 256 "$1")
  [[ "${sum%% *}" == "$want" ]]
}
if [[ -e "$model" || -L "$model" ]]; then
  if [[ -f "$model" ]] && verify_model "$model"; then
    printf '%s\n' "已驗證 $PWD/$model"
    exit 0
  fi
  echo "已有同名檔案且未通過驗證，請移至新的資料夾重試。" >&2
  exit 1
fi
[[ -f Lat2V3.part1 ]] || { echo "請先將第一包完整解壓縮。" >&2; exit 1; }
tmp=$(mktemp ./Lat2V3.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
cat Lat2V3.part1 > "$tmp"
found=0
for folder in . .. ../Lat2V3-Mac-2 ./Lat2V3-Mac-2; do
  if [[ -f "$folder/Lat2V3.part2" ]]; then
    cat "$folder/Lat2V3.part2" >> "$tmp"
    found=1
    break
  fi
  if [[ -f "$folder/Lat2V3-Mac-2.zip" ]]; then
    unzip -p "$folder/Lat2V3-Mac-2.zip" Lat2V3.part2 >> "$tmp"
    found=1
    break
  fi
done
[[ "$found" == 1 ]] || { echo '請把 Lat2V3-Mac-2.zip 放在此工具旁再執行。' >&2; exit 1; }
verify_model "$tmp" || { echo 'SHA-256 不符，未輸出模型，請核對分卷。' >&2; exit 1; }
ln "$tmp" "$model"
printf '完成 SHA-256 驗證\n%s/%s\n' "$PWD" "$model"
echo '僅供離線驗證。請先拔除 C4，於 JetLink 的 Models → Add Model File… 匯入。'
