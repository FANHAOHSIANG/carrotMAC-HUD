"""V1 offline image-only YOLOX/Core ML parity lab. No live input, HUD IPC or car I/O.

Mac arm64, Python 3.11, isolated venv, after quitting Jetlink/HUD:
  python -m pip install 'numpy<2' 'torch==2.5.1' 'torchvision==0.20.1' 'coremltools==8.3.0' opencv-python-headless loguru tqdm ninja tabulate psutil pycocotools
  git clone https://github.com/Megvii-BaseDetection/YOLOX.git ~/YOLOX-v1
  git -C ~/YOLOX-v1 checkout 6ddff4824372906469a7fae2dc3206c7aa4bbaee
  python scripts/yolox_coreml_v1.py --self-test
  python scripts/yolox_coreml_v1.py --source ~/YOLOX-v1 --images ~/road-images --out ~/YOLOX-v1-results --confirm-offline
Only locally stored image files are accepted. Run Nano first; add --variant s
with a different output directory to test S. Official checkpoints are downloaded
on demand. No input images are uploaded. Source URL and license for public data
must be supplied explicitly if applicable; personal images remain local.
"""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

SOURCE_SHA = "6ddff4824372906469a7fae2dc3206c7aa4bbaee"
SOURCE_URL = "https://github.com/Megvii-BaseDetection/YOLOX"
WEIGHTS = SOURCE_URL + "/releases/download/0.1.1rc0/yolox_{}.pth"
SIZES = {"nano": 416, "s": 640}
EXTS = {".jpg", ".jpeg", ".png"}
LABELS = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck", 9: "traffic light", 11: "stop sign"}


def sha256(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def preproc(img, size):
    import cv2
    h, w = img.shape[:2]
    ratio = min(size / h, size / w)
    rh, rw = max(1, int(h * ratio)), max(1, int(w * ratio))
    pad = np.full((size, size, 3), 114, dtype=np.uint8)
    pad[:rh, :rw] = cv2.resize(img, (rw, rh))
    return np.ascontiguousarray(pad.transpose(2, 0, 1)[None], dtype=np.float32), ratio


def iou(box, boxes):
    tl = np.maximum(box[:2], boxes[:, :2])
    br = np.minimum(box[2:], boxes[:, 2:])
    intersection = np.prod(np.maximum(br - tl, 0), axis=1)
    area = np.prod(np.maximum(box[2:] - box[:2], 0))
    areas = np.prod(np.maximum(boxes[:, 2:] - boxes[:, :2], 0), axis=1)
    return intersection / np.maximum(area + areas - intersection, 1e-9)


def decode(raw, size, ratio, shape, conf=.30, nms=.45):
    # Official export head: undecoded xy/wh, sigmoid object/class probabilities.
    raw = np.asarray(raw, dtype=np.float32)
    grids, strides = [], []
    for s in (8, 16, 32):
        yy, xx = np.mgrid[:size // s, :size // s]
        grids.append(np.stack((xx, yy), -1).reshape(-1, 2))
        strides.append(np.full((xx.size, 1), s))
    grid, stride = np.concatenate(grids), np.concatenate(strides)
    if raw.shape != (1, len(grid), 85) or not np.isfinite(raw).all():
        raise ValueError(f"invalid YOLOX output {raw.shape}")
    p = raw[0]
    if np.any(p[:, 4:] < -.001) or np.any(p[:, 4:] > 1.001):
        raise ValueError("expected sigmoid probabilities")
    classes = p[:, 5:].argmax(axis=1)
    scores = p[:, 4] * p[np.arange(len(p)), classes + 5]
    keep = scores >= conf
    xy = (p[keep, :2] + grid[keep]) * stride[keep]
    with np.errstate(over="ignore"):
        wh = np.exp(p[keep, 2:4]) * stride[keep]
    boxes = np.concatenate((xy - wh / 2, xy + wh / 2), axis=1) / ratio
    if not np.isfinite(boxes).all():
        raise ValueError("non-finite decoded boxes")
    h, w = shape[:2]
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w)
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h)
    classes, scores = classes[keep], scores[keep]
    result = []
    for cls in np.unique(classes):
        ids = np.flatnonzero((classes == cls) & (boxes[:, 2] > boxes[:, 0]) & (boxes[:, 3] > boxes[:, 1]))
        ids = ids[np.argsort(-scores[ids], kind="stable")]
        while len(ids):
            j = ids[0]
            result.append({"class": int(cls), "score": float(scores[j]), "box": boxes[j].tolist()})
            ids = ids[1:][iou(boxes[j], boxes[ids[1:]]) <= nms]
    return sorted(result, key=lambda r: -r["score"])


def parity(ref, other):
    remaining = set(range(len(other)))
    matches = []
    for a in ref:
        ids = sorted(i for i in remaining if other[i]["class"] == a["class"])
        if not ids:
            continue
        overlaps = iou(np.array(a["box"]), np.array([other[i]["box"] for i in ids]))
        j = int(overlaps.argmax())
        if overlaps[j] >= .5:
            b = other[ids[j]]
            remaining.remove(ids[j])
            matches.append((float(overlaps[j]), abs(a["score"] - b["score"])))
    return {"reference_count": len(ref), "candidate_count": len(other),
            "matched": len(matches),
            "min_iou": min((x[0] for x in matches), default=None),
            "max_score_error": max((x[1] for x in matches), default=None),
            "pass": len(matches) == len(ref) == len(other) and all(x[0] >= .95 and x[1] <= .03 for x in matches)}


def self_test():
    n = sum((416 // s) ** 2 for s in (8, 16, 32))
    x = np.zeros((1, n, 85), dtype=np.float32)
    x[0, 53, 4] = 1
    x[0, 53, 7] = .9
    d = decode(x, 416, 1, (416, 416))
    assert len(d) == 1 and d[0]["class"] == 2 and d[0]["box"] == [4., 4., 12., 12.]
    assert parity(d, d)["pass"]
    assert not parity(d, [])["pass"]
    assert decode(np.zeros_like(x), 416, 1, (416, 416)) == []
    assert np.allclose(iou(np.array([0,0,10,10]),np.array([[0,0,10,10],[20,20,30,30]])),[1,0])
    print("PASS: offline decoder, IoU, empty output and parity checks; synthetic only")


def stats(samples):
    return {"samples": len(samples), "median_ms": float(np.median(samples)),
            "p95_ms": float(np.percentile(samples, 95)), "max_ms": max(samples)}


def measure(fn, x, repeat):
    fn(x)
    samples = []
    for _ in range(repeat):
        t = time.perf_counter()
        y = fn(x)
        samples.append((time.perf_counter() - t) * 1000)
    return y, samples


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--confirm-offline", action="store_true")
    ap.add_argument("--source", type=Path)
    ap.add_argument("--images", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--variant", choices=SIZES, default="nano")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--data-url", default="local private images")
    ap.add_argument("--data-license", default="local evaluation only; no redistribution")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    if not a.confirm_offline or platform.system() != "Darwin" or platform.machine() != "arm64":
        ap.error("Apple Silicon Mac only; quit Jetlink/HUD, disconnect C4, and confirm offline")
    if not all((a.source, a.images, a.out)) or not 1 <= a.repeat <= 100:
        ap.error("source, images, new out directory and repeat 1..100 required")
    source = a.source.resolve()
    images = a.images.resolve()
    out = a.out.resolve()
    if not images.is_dir() or out == images or images in out.parents or source == out or source in out.parents:
        ap.error("separate existing image directory and new output directory required")
    if subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip() != SOURCE_SHA:
        ap.error("YOLOX checkout SHA mismatch")
    if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
        ap.error("YOLOX checkout must be clean")
    files = sorted(p for p in images.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in EXTS)
    if not files:
        ap.error("no local still images")
    out.mkdir(parents=True, exist_ok=False)
    import cv2
    import torch
    import coremltools as ct
    sys.path.insert(0, str(source))
    from yolox.exp import get_exp
    torch.set_num_threads(4)
    size = SIZES[a.variant]
    url = WEIGHTS.format(a.variant)
    checkpoint = out / ("yolox_" + a.variant + ".pth")
    urllib.request.urlretrieve(url, checkpoint)
    weights = torch.load(checkpoint, map_location="cpu", weights_only=True)
    model = get_exp(None, "yolox-" + a.variant).get_model().eval()
    model.load_state_dict(weights["model"], strict=True)
    model.head.decode_in_inference = False
    dummy = torch.zeros((1, 3, size, size), dtype=torch.float32)
    with torch.no_grad():
        trace = torch.jit.trace(model, dummy)
    ml = ct.convert(trace, inputs=[ct.TensorType(name="image", shape=dummy.shape)],
                    convert_to="mlprogram", minimum_deployment_target=ct.target.macOS13,
                    compute_precision=ct.precision.FLOAT16, compute_units=ct.ComputeUnit.ALL)
    package = out / "model.mlpackage"
    ml.save(str(package))
    output_name = ml.get_spec().description.output[0].name
    def torch_predict(x):
        with torch.no_grad():
            return model(torch.from_numpy(x)).numpy()
    def coreml_predict(x):
        return ml.predict({"image": x})[output_name]
    report = {"scope": "offline single-camera still-image inference only; no HUD or vehicle integration",
              "source": SOURCE_URL, "source_sha": SOURCE_SHA,
              "checkpoint_url": url, "checkpoint_sha256": sha256(checkpoint),
              "model_files_sha256": {str(p.relative_to(package)): sha256(p) for p in sorted(package.rglob("*")) if p.is_file()},
              "data_url": a.data_url, "data_license_user_declared": a.data_license,
              "variant": a.variant, "input_size": size, "platform": platform.platform(),
              "hardware": subprocess.check_output(["sysctl","-n","machdep.cpu.brand_string"], text=True).strip(),
              "torch": torch.__version__, "coremltools": ct.__version__, "numpy": np.__version__,
              "compute_units_requested": "ALL (actual ANE placement not measured)",
              "thresholds": {"score": .30, "nms": .45, "parity_min_iou": .95, "parity_max_score_error": .03},
              "frames": []}
    pt, cm = [], []
    for i, f in enumerate(files):
        img = cv2.imread(str(f))
        if img is None:
            raise ValueError("cannot read " + f.name)
        x, ratio = preproc(img, size)
        ref, times = measure(torch_predict, x, a.repeat)
        pt += times
        candidate, times = measure(coreml_predict, x, a.repeat)
        cm += times
        rd, cd = decode(ref, size, ratio, img.shape), decode(candidate, size, ratio, img.shape)
        check = parity(rd, cd)
        report["frames"].append({"name": f.name, "sha256": sha256(f), "parity": check,
                                 "torch_detections": rd, "coreml_detections": cd})
        preview = img.copy()
        for d in cd:
            x1,y1,x2,y2 = map(int,d["box"])
            cv2.rectangle(preview,(x1,y1),(x2,y2),(0,200,255),2)
            label = LABELS.get(d["class"], "COCO#" + str(d["class"]))
            cv2.putText(preview,f"{label} {d['score']:.2f}",(x1,max(15,y1-4)),cv2.FONT_HERSHEY_SIMPLEX,.5,(0,200,255),1)
        if not cv2.imwrite(str(out / f"preview-{i:04d}.jpg"), preview):
            raise RuntimeError("preview write failed")
    report["torch_inference_only"] = stats(pt)
    report["coreml_inference_only"] = stats(cm)
    report["parity_pass"] = all(f["parity"]["pass"] for f in report["frames"]) and any(f["parity"]["reference_count"] for f in report["frames"])
    report["limitations"] = ["no ground truth accuracy measurement", "no cone class in COCO", "no ONNX comparison yet", "no tracking, depth, synchronization, live camera, Jetlink concurrency, or HUD FPS", "not evidence of ANE use or road readiness"]
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(out / "report.json")
    raise SystemExit(0 if report["parity_pass"] else 2)


if __name__ == "__main__":
    main()
