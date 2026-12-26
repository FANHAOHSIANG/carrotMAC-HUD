"""Read Mac Vision switches only from fresh, parked Carrot Web snapshots."""
import struct
import time
import sys
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

STATE = Path.home() / "Library/Application Support/CarrotMacVision"
NAMES = dict(objects="Objects", dual="Dual", occupancy="Occupancy", gpu="Gpu", mac="Overlay", c4="Return")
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
        subprocess.run(["/usr/bin/curl","--proto","=https","--proto-redir","=https","-fL","--retry","2","--max-time","240",
                        "--max-filesize","35939304","-o",str(path),URL],check=True)
        if not verified(path):
            raise ValueError("研究模型驗證失敗。原本設定已保留。")
        path.replace(STATE/MODEL)



def decode(data, now):
    try:
        stamp, = struct.unpack_from("<d", data)
        if not 0 <= now-stamp < .5:
            return None
        packet = json.loads(data[8:])
        if packet.get("version") != 1 or packet.get("mac_settings_parked") is not True:
            return None
        params = packet["params"]
        values = {k: {"MA==":False, "MQ==":True}[params["ClusterMacVision"+suffix]]
                  for k, suffix in NAMES.items()}
        values["dual"] &= values["objects"]
        return values
    except (struct.error, ValueError, KeyError, AttributeError, TypeError):
        return None


class WebSettings:
    def __init__(self):
        self.next_check = self.retry = 0.
        self.download = None

    def refresh(self, data, active, log):
        now = time.monotonic()
        if now < self.next_check:
            return False
        self.next_check = now + 1.
        wanted = decode(data, time.time())
        if wanted is None:
            return False
        STATE.mkdir(parents=True, exist_ok=True)
        if self.download and self.download.poll() is not None:
            if self.download.returncode:
                log("3D 佔用模型下載或驗證失敗，稍後在停車時重試")
                self.retry = now + 120
            self.download = None
        if wanted["occupancy"] and not active["occupancy"] and not verified(STATE/MODEL):
            if not self.download and now >= self.retry:
                self.download = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--install-model"])
                log("Carrot Web 已選用非商業 3D 佔用，正在下載模型")
            wanted["occupancy"] = False
        if wanted == active:
            return False
        with tempfile.NamedTemporaryFile("w",dir=STATE,delete=False) as tmp:
            json.dump(wanted,tmp)
        os.replace(tmp.name,STATE/"vision-web-v1.json")
        return True


if __name__ == "__main__" and sys.argv[1:] == ["--install-model"]:
    install_model()
