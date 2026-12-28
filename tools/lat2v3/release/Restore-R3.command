#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
python3 -I -S - <<'PY'
from pathlib import Path
import base64, hashlib, json, os, tempfile

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()

src = Path("Lat2V3-JetLink.onnx")
out = Path("Lat2V3-R3.onnx")
layout = Path("R3-layout.json")
want = "346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2"
if out.exists():
    if digest(out) != want:
        raise SystemExit("已有同名檔案且未通過驗證，檔案保持原狀。")
elif not src.is_file() or digest(src) != "eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c":
    raise SystemExit("請先執行 Assemble.command")
elif digest(layout) != "28ecf0087683d9f15cc33c0108c7ee85435304d455dd2cb9e8f4559f41b2f62a":
    raise SystemExit("R3 版面資料雜湊不符")
else:
    with src.open("rb") as f, tempfile.NamedTemporaryFile(dir=".") as dst:
        for meta, start, length in json.loads(layout.read_bytes()):
            dst.write(base64.b64decode(meta, validate=True))
            f.seek(start)
            dst.write(f.read(length))
        dst.flush()
        os.fsync(dst.fileno())
        if digest(Path(dst.name)) != want:
            raise SystemExit("還原檔案與原版 SHA-256 不符，停止。")
        os.link(dst.name, out)
print("已驗證原始 R3 模型", out.resolve())
PY
