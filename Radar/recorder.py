"""Local-only CarrotMacHUD recorder. Never owns the panel, USB or a car socket."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import tempfile
import zipfile
import os
from pathlib import Path
import re
import shutil
import struct
import threading
import time
from uuid import uuid4

from signals import recorded, snapshot

HOME = Path.home() / "CarrotMacHUD/Radar"
CACHE = Path(os.environ.get("CARROT_HUD_DIR", Path.home() / "Library/Caches/io.zoompilot.jetlink/carrot-hud"))
PORT = 18474
URL = f"http://127.0.0.1:{PORT}"
PATTERN = re.compile(r"(live|rlog(?:-s[0-9]{1,6})?)-[0-9]{8}-[0-9]{6}-[a-f0-9]{12}\.jsonl")
LIMIT = 32 * 1024 * 1024


def paths(folder):
    return sorted((p for p in folder.glob("*.jsonl") if PATTERN.fullmatch(p.name)
                   and not p.is_symlink() and p.is_file()), reverse=True, key=lambda p: p.stat().st_mtime)


def filename(kind):
    return f"{kind}-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:12]}.jsonl"


def line(row):
    return json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n"


class Collector:
    def __init__(self, folder):
        self.folder = folder
        self.file = None
        self.start = self.last = 0
        self.seen = {}
        self.state = {}
        self.count = 0
        self.error = ""
        self.import_status = "等待 rlog.zst"
        self.lock = threading.Lock()

    def close(self):
        if self.file:
            self.file.close()
            self.file = None

    def rotate(self, stamp):
        self.close()
        files = [p for p in paths(self.folder) if p.name.startswith("live-")]
        for old in files[15:]:
            old.unlink()
        if shutil.disk_usage(self.folder).free < 256 * 1024 * 1024:
            raise OSError("disk space")
        self.file = (self.folder / filename("live")).open("x")
        self.start = stamp
        self.count = 0

    def accept(self, rows, stamp):
        with self.lock:
            if stamp - self.last > 2 or stamp < self.last:
                self.close()
                self.seen.clear()
                self.state.clear()
            for ns, key, value in rows:
                if ns <= self.seen.get(key, -1):
                    continue
                if not self.file or stamp-self.start >= 300 or self.file.tell() >= LIMIT:
                    self.rotate(stamp)
                self.file.write(line([ns, key, value, stamp]))
                self.count += 1
                self.seen[key] = ns
                self.state[key] = (stamp, value)
                self.last = stamp
            if self.file:
                self.file.flush()
            self.error = ""

    def status(self, now):
        with self.lock:
            data = {k: v for k, (t, v) in self.state.items() if 0 <= now-t < .5}
            return dict(values=data, error=self.error, count=self.count,
                        active=self.file.name if self.file else None, importing=self.import_status)

    def monitor(self):
        packet = CACHE / "snapshot.packet"
        previous = None
        while True:
            try:
                st = packet.stat()
                identity = st.st_ino, st.st_mtime_ns
                if previous != identity:
                    with packet.open("rb") as fp:
                        data = fp.read(524297)
                    rows = snapshot(data, time.time())
                    if rows:
                        self.accept(rows, struct.unpack_from("<d", data)[0])
                    previous = identity
            except FileNotFoundError:
                pass
            except Exception as exc:
                with self.lock:
                    self.error = "錄製異常 "+type(exc).__name__
                    self.close()
                time.sleep(.5)
            with self.lock:
                if self.file and time.time()-self.last >= 2:
                    self.close()
            time.sleep(.03)


def convert(path, folder, segment=""):
    """Publish a complete replay atomically, never modify the source."""
    target = folder / filename("rlog"+segment)
    tmp = target.with_suffix(".part")
    try:
        with tmp.open("x") as out:
            for row in recorded(path):
                out.write(line(row))
                if out.tell() > LIMIT:
                    raise ValueError("segment output too large")
            if not out.tell():
                raise ValueError("no supported events")
        tmp.replace(target)
        return target
    finally:
        tmp.unlink(missing_ok=True)


def sources(path):
    if path.suffix.lower() != ".zip":
        yield 0, path, path.name
        return
    with zipfile.ZipFile(path) as archive:
        logs = [z for z in archive.infolist() if z.filename.lower().endswith("rlog.zst")
                and not z.filename.startswith("__MACOSX/")]
        if not 1 <= len(logs) <= 100:
            raise ValueError("expected 1 to 100 rlogs")
        for number, entry in enumerate(logs):
            # Never extract a user-supplied pathname or touch images in the archive.
            yield number, (archive, entry), entry.filename


def import_one(path, folder, token, done, save_index):
    count = 0
    failed = 0
    for number, source, name in sources(path):
        part = f"{token}-{number}"
        if part in done:
            continue
        if shutil.disk_usage(folder).free < 256 * 1024 * 1024:
            raise OSError("low disk space")
        match = re.search(r"--(\d{1,6})(?:/|--)rlog\.zst$", name)
        segment = "-s" + match[1] if match else ""
        try:
            if isinstance(source, tuple):
                archive, entry = source
                if entry.file_size > 96 * 1024 * 1024:
                    raise ValueError("compressed segment too large")
                with tempfile.TemporaryDirectory(dir=folder) as td:
                    tmp = Path(td) / "rlog.zst"
                    with archive.open(entry) as src, tmp.open("xb") as dest:
                        shutil.copyfileobj(src, dest)
                    convert(tmp, folder, segment)
            else:
                convert(source, folder, segment)
        except OSError:
            raise
        except Exception:
            if not isinstance(source, tuple):
                raise
            failed += 1
            continue
        count += 1
        done.add(part)
        save_index()
    if failed:
        raise ValueError(f"{failed} unreadable archive entries")
    return count


def imports(watch, collector):
    index = watch.parent / "imported.json"
    try:
        done = set(json.loads(index.read_text()))
    except (OSError, ValueError, TypeError):
        done = set()

    def save_index():
        tmp = index.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(done)))
        tmp.replace(index)

    failed = set()
    while True:
        time.sleep(3)
        try:
            for p in sorted(watch.iterdir()):
                if (p.is_symlink() or not p.is_file() or p.name.startswith(".")
                        or not p.name.lower().endswith(("rlog.zst", ".zip"))):
                    continue
                st = p.stat()
                token = f"{st.st_ino}-{st.st_mtime_ns}-{st.st_size}"
                if token in done or token in failed or time.time()-st.st_mtime < 5:
                    continue
                collector.import_status = "正在匯入"
                try:
                    n = import_one(p, collector.folder, token, done, save_index)
                    done.add(token)
                    save_index()
                    collector.import_status = f"已匯入 {n} 段，請更新清單選取回放"
                except Exception as exc:
                    failed.add(token)
                    collector.import_status = "部分或全部匯入失敗，請更新清單，檢查檔案與空間後重啟 "+type(exc).__name__
        except OSError:
            collector.import_status = "無法存取匯入資料夾"


class View(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        c = self.server.collector
        if self.path in ("/", "/page.js"):
            name = "index.html" if self.path == "/" else "page.js"
            self.send(Path(__file__).with_name(name).read_bytes(), "text/html" if name=="index.html" else "text/javascript")
        elif self.path == "/state":
            self.send(line(c.status(time.time())).encode())
        elif self.path == "/files":
            self.send(line([p.name for p in paths(c.folder)]).encode())
        elif self.path.startswith("/log/") and PATTERN.fullmatch(self.path[5:]):
            try:
                with os.fdopen(os.open(c.folder/self.path[5:], os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                    data = f.read(LIMIT+65536)
                self.send(data[:data.rfind(b"\n")+1], "application/x-ndjson")
            except OSError:
                self.send_error(404)
        else:
            self.send_error(404)


def run():
    os.umask(0o077)
    watch = HOME / "Inbox"
    folder = HOME / "Recordings"
    for p in (watch, folder):
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ThreadingHTTPServer(("127.0.0.1", PORT), View) as http:
        c = http.collector = Collector(folder)
        threading.Thread(target=c.monitor, daemon=True).start()
        threading.Thread(target=imports, args=(watch,c), daemon=True).start()
        http.serve_forever()


if __name__ == "__main__":
    run()
