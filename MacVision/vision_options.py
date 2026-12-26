"""Mac-only opt-in interface. No changes on cancellation or failed model verification."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

STATE = Path.home() / "Library/Application Support/CarrotMacVision"
NAMES = {"objects":"前方物件辨識", "dual":"雙鏡頭融合（需物件辨識）",
         "occupancy":"3D 環境佔用（僅非商業研究，首次下載 36 MB）", "gpu":"M4 GPU 優先（可回退 CPU）",
         "mac":"Mac HUD 顯示辨識結果", "c4":"回傳至 C4 HUD（私人區網）"}
DEFAULT = {"objects":True, "dual":False, "occupancy":False, "gpu":True, "mac":True, "c4":True}
MODEL = "formosa-front-occupancy-v1.onnx"
HASH = "d477bac0f82ace6c8663b222d2c0c00987906a6939f545a5fdf60ef81138b787"
URL = "https://github.com/TonyBinheWu/sunnypilot/releases/download/formosa-front-occupancy-research-v1/" + MODEL


def verified(path):
    return path.is_file() and path.stat().st_size == 35939304 and hashlib.sha256(path.read_bytes()).hexdigest() == HASH


def install_model():
    if verified(STATE/MODEL):
        return
    with tempfile.TemporaryDirectory(dir=STATE) as temp:
        path = Path(temp)/MODEL
        subprocess.run(["/usr/bin/curl","--proto","=https","-fL","--retry","2","--max-time","240",
                        "--max-filesize","35939304","-o",str(path),URL],check=True)
        if not verified(path):
            raise SystemExit("研究模型驗證失敗。原本設定已保留。")
        path.replace(STATE/MODEL)


def main():
    STATE.mkdir(parents=True,exist_ok=True)
    file = STATE/"vision-options.json"
    try:
        old = json.loads(file.read_text())
        if not isinstance(old,dict):
            old = {}
    except (ValueError,OSError):
        old = {}
    selected = [label for k,label in NAMES.items() if old.get(k,DEFAULT[k]) is True]
    def items(values):
        return "{" + ", ".join(json.dumps(v,ensure_ascii=False) for v in values) + "}"
    script = f'''set picked to choose from list {items(NAMES.values())} with title "1221 · M4 視覺" with prompt "停車後操作。按住 Command 複選。佔用模型僅供非商業研究。儲存後請執行 Start-IONIQ5-HUD.command。" default items {items(selected)} with multiple selections allowed and empty selection allowed
if picked is false then return "cancel"
set AppleScript's text item delimiters to "|"
return picked as text'''
    result = subprocess.check_output(["/usr/bin/osascript","-e",script],text=True).strip()
    if result == "cancel":
        return
    values = {k:v in result.split("|") for k,v in NAMES.items()}
    if values["dual"] and not values["objects"]:
        raise SystemExit("雙鏡頭融合需同時選取前方物件辨識。原設定已保留。")
    if values["occupancy"]:
        install_model()
    with tempfile.NamedTemporaryFile("w",dir=STATE,delete=False) as tmp:
        json.dump(values,tmp)
    os.replace(tmp.name,file)
    print("已儲存。請退出 JetLink、停止 helper，執行 Start-IONIQ5-HUD.command 後重新開啟。")


if __name__ == "__main__":
    main()
