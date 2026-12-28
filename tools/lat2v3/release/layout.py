"""Encode original R3 using byte ranges shared with the JetLink model."""
import base64
import hashlib
import json
import mmap
from pathlib import Path
import sys

import onnx


def layout(directory):
    original = directory / "Lat2V3-R3.onnx"
    graph = onnx.load(original, load_external_data=False).graph
    ops = []
    src = dest = 0
    with (directory / "Lat2V3-JetLink.onnx").open("rb") as old, original.open("rb") as new, \
            mmap.mmap(old.fileno(), 0, access=mmap.ACCESS_READ) as a, \
            mmap.mmap(new.fileno(), 0, access=mmap.ACCESS_READ) as b:
        for tensor in graph.initializer:
            raw = tensor.raw_data
            if len(raw) < 4096:
                continue
            start = a.find(raw[:256], src)
            end = b.find(raw[:256], dest)
            if start < 0 or end < 0 or a[start:start+len(raw)] != raw or b[end:end+len(raw)] != raw:
                continue
            ops.append([base64.b64encode(b[dest:end]).decode("ascii"), start, len(raw)])
            src, dest = start + len(raw), end + len(raw)
        ops.append([base64.b64encode(b[dest:]).decode("ascii"), 0, 0])
    data = json.dumps(ops, separators=(",", ":")).encode("ascii")
    if hashlib.sha256(data).hexdigest() != "28ecf0087683d9f15cc33c0108c7ee85435304d455dd2cb9e8f4559f41b2f62a":
        raise ValueError("Unexpected R3 layout")
    (directory / "R3-layout.json").write_bytes(data)


if __name__ == "__main__":
    layout(Path(sys.argv[1]))
