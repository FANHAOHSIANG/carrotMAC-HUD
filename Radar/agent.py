"""Opt-in per-user launch agent for the Mac HUD diagnostics worker."""
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request


LABEL = "io.carrot.machud.radar"
FILES = ("recorder.py", "signals.py", "radar.capnp", "index.html", "page.js")


def configure(remove=False):
    os.umask(0o077)
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    if subprocess.run(["launchctl", "print", target], capture_output=True).returncode == 0:
        subprocess.run(["launchctl", "bootout", target], check=True)
    if remove:
        plist.unlink(missing_ok=True)
        print("已停用雷達紀錄，既有檔案保留。")
        return
    from recorder import HOME, URL
    runtime = HOME / "worker"
    for path in (runtime, HOME / "Inbox", HOME / "Recordings", plist.parent):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    for f in FILES:
        shutil.copyfile(Path(__file__).with_name(f), runtime/f)
    spec = dict(Label=LABEL, RunAtLoad=True, KeepAlive=dict(SuccessfulExit=False),
                WorkingDirectory=str(runtime), Nice=10, ThrottleInterval=15,
                ProgramArguments=[sys.executable, "-u", str(runtime/"recorder.py")])
    if "CARROT_HUD_DIR" in os.environ:
        spec["EnvironmentVariables"] = {"CARROT_HUD_DIR": os.environ["CARROT_HUD_DIR"]}
    with tempfile.NamedTemporaryFile(dir=plist.parent, delete=False) as f:
        f.write(plistlib.dumps(spec))
    os.replace(f.name, plist)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(50):
        try:
            with opener.open(URL + "/state", timeout=.3) as response:
                if b'"importing"' in response.read(65536):
                    subprocess.run(["open", str(HOME/"Inbox")])
                    subprocess.run(["open", URL], check=True)
                    print("雷達自動記錄已啟用。關閉瀏覽器不會停止記錄。", URL)
                    return
        except OSError:
            pass
        time.sleep(.2)
    raise SystemExit("無法啟動雷達頁面，請檢查 18474 埠是否被占用。")


if __name__ == "__main__":
    configure("--remove" in sys.argv)
