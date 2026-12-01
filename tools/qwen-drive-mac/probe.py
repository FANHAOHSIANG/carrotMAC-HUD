"""Local static-image Qwen-Drive VQA research only; never produces driving instructions."""
import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

MODEL="drivetechodyssey/Qwen-Drive-1.0-4B-VLM-mlx-8bit"
REV="3aedd22"
PROMPT="Describe only visible objects, scene layout, and visible markings in this still image. Use concise English. Do not suggest actions, predict movement, estimate distances, transcribe license plates, or give driving advice. State uncertainty when an object is unclear."

def guard():
    if platform.system()!="Darwin" or platform.machine()!="arm64":
        raise RuntimeError("Apple Silicon Mac required")
    for name in ("Jetlink","CarrotMacHUD"):
        if subprocess.run(["/usr/bin/pgrep","-ix",name],stdout=subprocess.DEVNULL).returncode!=1:
            raise RuntimeError("Quit JetLink and HUD; unplug C4 before testing.")

def select_image(explicit=None):
    if explicit is not None:
        return Path(explicit).expanduser()
    while True:
        raw=input("請將一張 JPG 或 PNG 從 Finder 拖到此終端機，再按 Enter（輸入 q 取消）：").strip()
        if raw.lower()=="q":
            raise SystemExit("Cancelled")
        if not raw:
            continue
        direct=Path(raw).expanduser()
        if direct.is_file():
            return direct
        try:
            parts=shlex.split(raw)
        except ValueError:
            parts=[]
        if len(parts)==1:
            candidate=Path(parts[0]).expanduser()
            if candidate.is_file():
                return candidate
        print("找不到圖片，請重新拖入單一檔案。",flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image",help="Path to one previously saved JPEG/PNG")
    args=parser.parse_args()
    guard()
    if input("Parked, C4 disconnected, JetLink and HUD closed? Type OFFLINE: ").strip()!="OFFLINE":
        raise SystemExit("Cancelled")
    path=select_image(args.image)
    if not path.is_file():raise SystemExit("找不到指定圖片。")
    if path.suffix.lower() not in (".jpg",".jpeg",".png") or path.stat().st_size>25*1024**2:
        raise ValueError("Choose a saved JPEG/PNG under 25 MB")
    from PIL import Image
    import mlx.core as mx
    from huggingface_hub import snapshot_download
    from mlx_vlm import load, generate
    from mlx_vlm.prompt_utils import apply_chat_template
    from mlx_vlm.utils import load_config
    if not mx.metal.is_available():raise RuntimeError("Metal unavailable")
    out=Path.home()/"Desktop"/("QwenDriveResearch-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(exist_ok=False)
    report=dict(status="running",offline_static_image_only=True,driving_validated=False,
        perception_head_loaded=False,planning_head_loaded=False,model=MODEL,requested_revision=REV,
        packages={n:importlib.metadata.version(n) for n in ("mlx","mlx-vlm","huggingface-hub")},runs=[])
    def save():
        (out/"qwen-drive-summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    save()
    try:
        with Image.open(path) as src:
            if src.width*src.height>20_000_000:raise ValueError("Image too large")
            report["original_dimensions"]=list(src.size)
            im=src.convert("RGB")
        im.thumbnail((1280,1280))
        # Keep the test image outside the share/repository and strip metadata.
        import tempfile
        with tempfile.TemporaryDirectory(prefix="qwen-vqa-") as tmp:
            image=Path(tmp)/"input.png";im.save(image)
            report["tested_dimensions"]=list(im.size)
            report["image_sha256"]=hashlib.sha256(image.read_bytes()).hexdigest()
            print("Downloading/reusing pinned MLX checkpoint (about 5.16 GB)...",flush=True)
            weights=Path(snapshot_download(MODEL,revision=REV,allow_patterns=["*.json","*.safetensors","*.jinja","LICENSE"]))
            if not weights.name.startswith(REV) or not (weights/"model.safetensors").is_file():
                raise RuntimeError("Unexpected snapshot")
            report["resolved_revision"]=weights.name
            raw=json.loads((weights/"config.json").read_text())
            if raw.get("model_type")!="qwen3_5" or raw.get("quantization",{}).get("bits")!=8:
                raise RuntimeError("Unexpected model or quantization")
            guard()
            t=time.perf_counter()
            model,processor=load(str(weights),trust_remote_code=False,strict=True)
            mx.eval(model.parameters());mx.synchronize()
            report["load_seconds"]=time.perf_counter()-t
            config=load_config(str(weights))
            prompt=apply_chat_template(processor,config,PROMPT,num_images=1,enable_thinking=False)
            for i in range(3):
                guard()
                mx.synchronize();t=time.perf_counter()
                result=generate(model,processor,prompt,image=[str(image)],max_tokens=96,temperature=0.0,verbose=False)
                mx.synchronize()
                seconds=time.perf_counter()-t
                desc=re.sub(r"^\s*(?:<think>.*?</think>|</think>)\s*","",result.text,flags=re.S).strip()
                if not desc:raise RuntimeError("Empty answer")
                row=dict(trial=i+1,wall_seconds=seconds,description=desc)
                for name in ("prompt_tps","generation_tps","prompt_tokens","generation_tokens","peak_memory"):
                    value=getattr(result,name,None)
                    if isinstance(value,(int,float)):row[name]=value
                report["runs"].append(row);save()
                print("Trial",i+1,"seconds",round(seconds,3),desc,flush=True)
        report["status"]="completed"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
        raise
    finally:
        save()
        print("Report:",out/"qwen-drive-summary.json",flush=True)
if __name__=="__main__":main()
