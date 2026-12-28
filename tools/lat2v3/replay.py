"""Offline ONNX reference replay. No Jetlink server, ORT, device or network."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import time
import sys

import numpy as np
import onnx
from onnx.reference import ReferenceEvaluator

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / "jetlink.json").read_text())
AMD = "2336818213d513204a8f3389b6fa7f405fc2f8fca97835f73529bf95c881af0e"
FP32 = "94308ffdee00b70e895746592c00e0c93a1d5d9e75334b0a53d292e3c9065d65"
PREPARED = "f361499806173ac2e86882d3cdd3a49bb27dd738bcf4f473c2e9934b278af1ad"
KEYS = ("outputs", "next_state_img_q", "next_state_desire_q", "next_state_feat_q")


def check(path, digest):
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != digest:
            raise ValueError("Unexpected SHA-256: " + path.name)


def self_test(amd):
    check(amd, AMD)
    with amd.open("rb") as f:
        magic, length = struct.unpack("<8sQ", f.read(16))
        if magic != b"SPTGPLN1" or length != 410538:
            raise ValueError("Unexpected header")
        part, = json.loads(f.read(length))["parts"]
        start = ((16 + length + 255) // 256) * 256 + part["blob"][0]
        vector = part["header"]["check"]

        def read(desc):
            a, b = desc["data"]
            f.seek(a + start)
            return np.frombuffer(f.read(b-a), dtype=desc["dtype"]).reshape(desc["shape"]).copy()

        data = {key[0]: read(v) for key, v, _ in vector["inputs"] if len(key) == 1}
        return data, [read(v) for v in vector["outputs"]]


def compare(reference, actual):
    peaks = {}
    for name, ref, trial in zip(KEYS, reference, actual, strict=True):
        dtype = np.uint8 if name == "next_state_img_q" else np.float32
        for a in (ref, trial):
            if list(a.shape) != SPEC["output_shapes"][name] or a.dtype != dtype or not np.isfinite(a).all():
                raise ValueError(f"Bad output: {name}")
        if dtype == np.uint8:
            if not np.array_equal(ref, trial):
                raise ValueError("Image queue changed")
            peaks[name] = 0
        else:
            peaks[name] = float(np.abs(ref - trial).max())
            if not np.allclose(trial, ref, atol=.001, rtol=.001):
                raise ValueError(f"{name} outside native tolerance: {peaks[name]}")
    return peaks


def replay(args):
    aid = {"reference": FP32, "jetlink": SPEC["sha256"], "prepared": PREPARED}[args.kind]
    check(args.model, aid)
    if args.frames < 1:
        raise ValueError("Need at least one frame")
    feed, expected = self_test(args.amd)
    engine = ReferenceEvaluator(onnx.load(args.model, load_external_data=False))
    stats = {"runtime": "ONNX ReferenceEvaluator / NumPy", "model": aid, "synthetic_frames": args.frames,
             "rtol": .001, "atol": .001, "vehicle_qualified": False, "peak_vs_fp32": {}}
    rng = np.random.default_rng(83)
    args.vectors.mkdir(exist_ok=True)
    for i in range(args.frames):
        if i:
            feed["new_img"] = rng.integers(0, 256, feed["new_img"].shape, dtype=np.uint8)
            feed["desire"] = np.zeros(8, np.float32)
            feed["desire"][i % 8] = 1
            feed["traffic_convention"] = np.array([[1, 0]], dtype=np.float32)
            feed["action_t"] = np.array([[.20, .18]], dtype=np.float32)
        staged = feed
        if args.kind == "prepared":
            staged = {k: v.astype(np.float16) if v.dtype == np.uint8 else v for k, v in feed.items()}
        t = time.monotonic()
        out = engine.run(list(KEYS), staged)
        if args.kind == "prepared":
            pixels = out[1]
            if pixels.dtype != np.float16 or not np.isfinite(pixels).all() or not np.array_equal(pixels, pixels.astype(np.uint8)):
                raise ValueError("Image history changed by staging")
            out[1] = pixels.astype(np.uint8)
        if i == 0:
            stats["peak_vs_tony_selftest"] = compare(expected, out)
        dest = args.vectors / f"reference-{i}.npz"
        if args.kind == "reference":
            compare(out, out)
            with dest.open("xb") as f:
                np.savez(f, **dict(zip(KEYS, out, strict=True)))
        else:
            with np.load(dest, allow_pickle=False) as sample:
                peaks = compare([sample[k] for k in KEYS], out)
                for key, value in peaks.items():
                    stats["peak_vs_fp32"][key] = max(stats["peak_vs_fp32"].get(key, 0), value)
        # Independent histories for the reference, input-adapted and Swift-prepared graphs.
        feed.update({key[5:]: value for key, value in zip(KEYS[1:], out[1:], strict=True)})
        print(f"{args.kind} frame {i} OK, {time.monotonic()-t:.2f} s", file=sys.stderr, flush=True)
    return stats


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=("reference", "jetlink", "prepared"))
    p.add_argument("model", type=Path)
    p.add_argument("amd", type=Path)
    p.add_argument("vectors", type=Path)
    p.add_argument("--frames", type=int, default=6)
    print(json.dumps(replay(p.parse_args()), indent=2, allow_nan=False))
