"""Install the optional SR worker outside 03's ephemeral checkout. No JetLink writes."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

from sr_accel import STATE, WEIGHTS, WEIGHTS_SHA256, PRIVATE_WEIGHTS

SOURCE = Path(__file__).resolve().parent
RUNTIME = STATE / "sr-runtime"
START = "Start-SR-Acceleration.command"
LAUNCHER = Path.home() / "CarrotMacHUD" / START
LABEL = "io.carrot.machud.srvision"
DOMAIN = f"gui/{os.getuid()}"
TARGET = DOMAIN + "/" + LABEL
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
MODEL_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"


def replace(path, data, mode=0o600):
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.is_symlink():
        raise ValueError(f"拒絕覆寫連結 {path}")
    if path.is_file() and path.read_bytes() == data and path.stat().st_mode & 0o777 == mode:
        return False
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
    try:
        tmp.write_bytes(data)
        tmp.chmod(mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def ctl(*args, check=True):
    return subprocess.run(["launchctl", *args], check=check, capture_output=True).returncode == 0


def installed():
    return PLIST.exists() and plistlib.loads(PLIST.read_bytes()).get("Label") == LABEL


def deploy():
    """A pre-existing 03 calls the current main checkout's scripts/update_mac.py."""
    if SOURCE == RUNTIME.resolve():
        return
    files = {name: (SOURCE / name).read_bytes() for name in ("sr_accel.py", "sr_install.py", "SR-ACCEL.md", START)}
    for name in ("sr_install.py", "sr_accel.py"):
        compile(files[name], name, "exec")
    for name in ("sr_accel.py", "sr_install.py", "SR-ACCEL.md"):
        replace(RUNTIME / name, files[name])
    replace(LAUNCHER, files[START], 0o755)
    print(f"SR 雙鏡頭工具已更新。首次配對請開啟 {LAUNCHER}", flush=True)


def model_ok(path):
    return (path.is_file() and path.stat().st_size <= 6_000_000
            and hashlib.sha256(path.read_bytes()).hexdigest() == WEIGHTS_SHA256)


def ensure_model():
    if model_ok(PRIVATE_WEIGHTS) or (not PRIVATE_WEIGHTS.exists() and model_ok(WEIGHTS)):
        return
    # Do not overwrite an existing user-selected Mac Vision model.
    PRIVATE_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PRIVATE_WEIGHTS.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        subprocess.run(["curl", "--proto", "=https", "--proto-redir", "=https", "-fsSL", "--max-time", "90",
                        "--retry", "1", "--max-filesize", "6000000", "-o", str(tmp), MODEL_URL], check=True)
        if not model_ok(tmp):
            raise ValueError("YOLO11n 檔案驗證失敗")
        os.replace(tmp, PRIVATE_WEIGHTS)
    finally:
        tmp.unlink(missing_ok=True)


def modules(python, imports):
    return subprocess.run([str(python), "-c", imports], capture_output=True).returncode == 0


def prepare(offline=False):
    # Reuse the installed detector but isolate optional SR dependencies from the HUD.
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false")
    python = STATE / "env/bin/python"
    core = "import cv2, numpy, torch, ultralytics, PIL"
    if not python.is_file() or not modules(python, core):
        env = STATE / "sr-env"
        python = env / "bin/python"
        if not python.is_file() and not offline:
            subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
        if not offline and not modules(python, core):
            subprocess.run([str(python), "-m", "pip", "install", "ultralytics==8.4.114"], check=True)
    version = subprocess.check_output([str(python), "-c", "import sys; print(sys.implementation.cache_tag)"], text=True).strip()
    deps = STATE / ("sr-deps-" + version)
    os.environ["PYTHONPATH"] = str(deps)
    extras = "import aiohttp, cryptography, psutil; from keyring.backends.macOS import Keyring"
    if not offline and not modules(python, extras):
        subprocess.run([str(python), "-m", "pip", "install", "--target", str(deps), "--upgrade",
                        "aiohttp>=3.11,<4", "cryptography>=43", "keyring>=25,<26", "psutil>=6"], check=True)
    if not modules(python, core + "; " + extras):
        raise ValueError("SR Python 套件未就緒")
    if not offline:
        ensure_model()
    return [str(python), str(RUNTIME / "sr_accel.py")]


def enable(command):
    # Pair interactively before registering anything at login.
    subprocess.run([*command, "--prepare-key"], check=True)
    definition = dict(Label=LABEL, RunAtLoad=True, Nice=10, ThrottleInterval=30,
                      KeepAlive=dict(SuccessfulExit=False), WorkingDirectory=str(STATE),
                      ProgramArguments=[*command, "--background"],
                      EnvironmentVariables={"PYTHONPATH": os.environ["PYTHONPATH"]})
    replace(PLIST, plistlib.dumps(definition))
    ctl("bootstrap", DOMAIN, str(PLIST))
    print("SR 已設為登入時啟動。")


def perform(action):
    STATE.mkdir(parents=True, exist_ok=True)
    os.chdir(STATE)
    with (STATE / "sr-update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy()
        if action == "update":
            # Do not auto-enable, request Keychain access or install dependencies on a normal 03.
            if installed() and ctl("print", TARGET, check=False):
                ctl("kickstart", "-k", TARGET)
                print("已重新啟動原本啟用的 SR 背景辨識。")
            return
        if installed() and ctl("print", TARGET, check=False):
            if action in ("start", "enable"):
                print("SR 背景辨識已啟動。若要重新配對請先使用 --disable。")
                return
            if action == "pair":
                raise ValueError("請先用 --disable 停止 SR 背景辨識。")
            ctl("bootout", TARGET)
        if action in ("disable", "forget"):
            if installed():
                PLIST.unlink()
            print("SR 登入自動啟動已關閉。")
            if action == "disable":
                return
        command = prepare(offline=action == "forget")
        if action == "enable":
            enable(command)
            return
    args = [] if action == "start" else ["--" + action]
    os.execvp("nice", ["nice", "-n", "10", *command, *args])


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    for action in ("update", "enable", "disable", "forget", "pair"):
        group.add_argument("--" + action, action="store_const", const=action, dest="action")
    if sys.platform != "darwin":
        raise SystemExit("請在 Mac 上執行。")
    try:
        perform(parser.parse_args().action or "start")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"SR 工具作業停止（{exc}）。原有 JetLink 設定保留。") from None


if __name__ == "__main__":
    main()
