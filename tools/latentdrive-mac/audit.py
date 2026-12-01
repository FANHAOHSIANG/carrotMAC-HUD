"""Offline LatentDrive package and runtime initialization audit, no inference."""
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = "AutowareFoundation/latent_drive"
TAG = "v1.0.0"
FILE = "camfront-rptw-lane2-e1.onnx"

def guard():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("Apple Silicon macOS required")
    for name in ("Jetlink", "CarrotMacHUD"):
        if subprocess.run(["/usr/bin/pgrep", "-ix", name], stdout=subprocess.DEVNULL).returncode != 1:
            raise RuntimeError("Quit JetLink and HUD; disconnect C4.")

def worker(mode, path):
    guard()
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.log_severity_level = 1
    providers = ["CPUExecutionProvider"]
    if mode == "coreml":
        if "CoreMLExecutionProvider" not in ort.get_available_providers():
            raise RuntimeError("CoreML provider unavailable")
        providers.insert(0, ("CoreMLExecutionProvider", {"ModelFormat":"MLProgram", "MLComputeUnits":"ALL"}))
    t = time.perf_counter()
    session = ort.InferenceSession(path, sess_options=opts, providers=providers)
    print("AUDIT_JSON=" + json.dumps({"mode":mode, "initialization_seconds":time.perf_counter()-t,
        "registered_providers":session.get_providers(), "available_providers":ort.get_available_providers(),
        "ort_version":ort.__version__, "inference_executed":False}), flush=True)

def main():
    guard()
    if input("Parked, C4 unplugged and JetLink/HUD closed? Type OFFLINE: ").strip() != "OFFLINE":
        raise SystemExit("Cancelled")
    from huggingface_hub import HfApi, hf_hub_download
    root = Path.home() / "Library/Application Support/CarrotMacHUD/LatentDriveResearch"
    root.mkdir(parents=True, exist_ok=True)
    out = Path.home() / "Desktop" / ("LatentDriveResearch-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir()
    report = {"status":"running", "repo":REPO, "tag":TAG, "file":FILE, "macos":platform.mac_ver()[0],
        "inference_executed":False, "vehicle_integration":False, "tests":[]}
    def save():
        (out/"latentdrive-summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    save()
    try:
        if shutil.disk_usage(root).free < 8 * 1024**3:
            raise RuntimeError("At least 8 GiB free disk required for this audit")
        revision = HfApi().model_info(REPO, revision=TAG).sha
        if not revision or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise RuntimeError("Cannot resolve release tag")
        report["revision"] = revision
        def download(name):
            return Path(hf_hub_download(REPO, name, revision=revision, cache_dir=str(root/"cache")))
        sums = download("SHA256SUMS").read_text()
        expected = [m.group(1).lower() for line in sums.splitlines()
            if (m := re.match(r"^([0-9a-fA-F]{64})\s+\*?(?:\./)?"+re.escape(FILE)+r"\s*$",line))]
        if len(expected) != 1:
            raise RuntimeError("Missing or ambiguous official checksum")
        print("Downloading/reusing official single-camera ONNX (~1.24 GB)",flush=True)
        model = download(FILE)
        with model.open("rb") as f:
            actual = hashlib.file_digest(f,"sha256").hexdigest()
        if actual != expected[0]:
            raise RuntimeError("SHA256 mismatch")
        report.update(sha256=actual, bytes=model.stat().st_size, checksum_verified=True)
        save()
        for mode in ("cpu","coreml"):
            guard()
            print("Initializing", mode, "(no inference)", flush=True)
            log = out/(mode+"-initialization.log")
            with log.open("w") as f:
                try:
                    proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", mode, str(model)],
                        stdout=f, stderr=subprocess.STDOUT, timeout=600)
                    row = {"mode":mode,"returncode":proc.returncode}
                except subprocess.TimeoutExpired:
                    row = {"mode":mode,"error":"Initialization timeout (600 seconds)"}
            lines = log.read_text(errors="replace").splitlines()
            for line in lines:
                if line.startswith("AUDIT_JSON="):
                    row.update(json.loads(line[len("AUDIT_JSON="):]))
            row["partition_diagnostics"] = [line[-1500:] for line in lines
                if any(word in line.lower() for word in ("partition", "supported nodes", "node placement", "number of nodes"))][-20:]
            row["success"] = row.get("returncode") == 0 and "initialization_seconds" in row
            report["tests"].append(row)
            save()
        report["status"] = "completed" if all(t["success"] for t in report["tests"]) else "partial"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
        raise
    finally:
        save()
        print("Report:",out/"latentdrive-summary.json",flush=True)

if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--worker" and sys.argv[2] in ("cpu","coreml"):
        worker(sys.argv[2],sys.argv[3])
    elif len(sys.argv)==1:
        main()
    else:
        raise SystemExit("Invalid arguments")
