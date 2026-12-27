"""Read-only Tony lat2v-3 R3 audit. No downloads, pickle, model execution, or vehicle IPC."""
import argparse
import hashlib
import json
from pathlib import Path

# TonyBinheWu/sunnypilot @ 33d702fa97e0cbd512472ab5ec85f1be66694592
# tools/dual_track/etcw_tw/lat2v3_precision.py and openpilot/common/sunny_models.py
SOURCE = "346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2"
CANDIDATE = "94308ffdee00b70e895746592c00e0c93a1d5d9e75334b0a53d292e3c9065d65"
AMD = "2336818213d513204a8f3389b6fa7f405fc2f8fca97835f73529bf95c881af0e"
IDS = {SOURCE:"R3 source ONNX", CANDIDATE:"R3 FP32 compute ONNX", AMD:"AMD gfx1200 SPTGPLN1"}
OUTPUTS = {
    "outputs": ([1,18452], "float32"),
    "next_state_img_q": ([2,5,6,128,256], "uint8"),
    "next_state_desire_q": ([132,1,8], "float32"),
    "next_state_feat_q": ([128,1,16384], "float32"),
}
SHAPES = {key: shape for key,(shape,_) in OUTPUTS.items()}


def audit_catalog(path, official=False):
    rows = json.loads(path.read_text())["models"]
    if not isinstance(rows,list) or not rows:
        raise ValueError("Empty index")
    matches, similar = [], []
    for row in rows:
        identity = row["oid" if official else "sha256"]
        if identity in IDS:
            matches.append([row["name"],IDS[identity]])
        if official or row.get("status") != "reviewed":
            continue
        spec = row.get("spec")
        if spec is None and identity == "404a18cfd86d29637d20c697dfde245bb47c666ae016730ab674c65f4d1e1aa4":
            spec = json.loads(path.with_name("cinque-v3-jetlink.json").read_text())
        if not spec or (spec["sha256"],spec["nbytes"]) != (identity,row["nbytes"]):
            raise ValueError(f"Missing or inconsistent spec for {row['name']}")
        if spec["output_shapes"] == SHAPES:
            similar.append(row["name"])
    report = {"entries":len(rows), "exact_artifacts":matches}
    if not official:
        report["same_output_shapes_only"] = similar
    return report


def audit_file(path):
    with path.open("rb") as f:
        header = f.read(8)
        f.seek(0)
        digest = hashlib.file_digest(f,"sha256").hexdigest()
        if digest not in IDS:
            raise ValueError(f"Unrecognized model SHA-256 {digest}")
        info = {"sha256":digest, "artifact":IDS[digest]}
        if digest == AMD:
            if path.stat().st_size != 798321283 or header != b"SPTGPLN1":
                raise ValueError("Invalid AMD bundle")
            return dict(info, mac_loadable=False)
        import onnx
        f.seek(0)
        graph = onnx.load_model_from_string(f.read()).graph
    def describe(value):
        tensor = value.type.tensor_type
        return ([d.dim_value for d in tensor.shape.dim],
                "float32" if tensor.elem_type == onnx.TensorProto.FLOAT else onnx.TensorProto.DataType.Name(tensor.elem_type).lower())
    outputs = [(v.name,describe(v)) for v in graph.output]
    if outputs != list(OUTPUTS.items()):
        raise ValueError("Unexpected R3 output order, shape or dtype")
    return dict(info, inputs={v.name:describe(v) for v in graph.input}, outputs=dict(outputs))


def compare(reference, actual):
    """One full raw frame. Use independent history on each side for replay."""
    import numpy as np
    if list(reference) != list(OUTPUTS) or list(actual) != list(OUTPUTS):
        raise ValueError("Expected all four ordered raw outputs")
    peaks = {}
    for name,(shape,dtype) in OUTPUTS.items():
        ref, trial = reference[name], actual[name]
        for arr in (ref,trial):
            if arr.shape != tuple(shape) or arr.dtype != np.dtype(dtype) or not np.isfinite(arr).all():
                raise ValueError(f"Invalid {name}")
        if dtype == "uint8":
            if not np.array_equal(trial,ref):
                raise ValueError("Image history mismatch")
            peaks[name] = 0
        else:
            if not np.allclose(trial,ref,rtol=.001,atol=.001):
                raise ValueError(f"Outside tolerance for {name}")
            peaks[name] = float(np.abs(trial-ref).max())
    return peaks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, help="1221 jetlink-models-reviewed.json")
    parser.add_argument("--index", type=Path, help="Official JetLink index/v1.json")
    parser.add_argument("--model", type=Path, help="Authorized R3 ONNX or AMD release")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("REFERENCE_NPZ","TEST_NPZ"))
    args = parser.parse_args()
    if not any(vars(args).values()):
        parser.error("Specify at least one input")
    report = {"offline_only":True, "inference_run":False, "vehicle_qualified":False}
    try:
        if args.catalog:
            report["catalog"] = audit_catalog(args.catalog)
        if args.index:
            report["index"] = audit_catalog(args.index,True)
        if args.model:
            report["model"] = audit_file(args.model)
        if args.compare:
            import numpy as np
            with np.load(args.compare[0], allow_pickle=False) as ref, np.load(args.compare[1], allow_pickle=False) as test:
                report["one_frame_max_abs_diff"] = compare(ref,test)
    except (OSError, ImportError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
