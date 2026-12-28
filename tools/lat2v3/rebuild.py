"""Rebuild the two pinned Tony R3 graphs and the Jetlink image adapter. No model execution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile

import onnx
from onnx import TensorProto as T
from onnx import helper

BASE = "613f7910e59f3053c98a8656da8fe65b0a82d203f744e9926f2033b31c662d4a"
AMD = "2336818213d513204a8f3389b6fa7f405fc2f8fca97835f73529bf95c881af0e"
SOURCE = "346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2"
FP32 = "94308ffdee00b70e895746592c00e0c93a1d5d9e75334b0a53d292e3c9065d65"
ADAPTED = "eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c"
HEAD = "model.on_policy.residual_hydra.final_layer.residual_action.weight"
ARTIFACTS = (("Lat2V3-R3.onnx", SOURCE), ("Lat2V3-FP32.onnx", FP32),
             ("Lat2V3-JetLink.onnx", ADAPTED))


def require(ok, why):
    if not ok:
        raise ValueError(why)


def verify_file(f, digest):
    f.seek(0)
    require(hashlib.file_digest(f, "sha256").hexdigest() == digest, f"Expected SHA-256 {digest}")
    f.seek(0)


def rows(amd, original):
    # The only binary reads after the digest are the JSON header and candidate FP16
    # allocations at recorded locations. Do not deserialize extras or GPU code.
    with amd.open("rb") as f:
        verify_file(f, AMD)
        magic, length = struct.unpack("<8sQ", f.read(16))
        require((magic, length) == (b"SPTGPLN1", 410538), "Wrong package format")
        part, = json.loads(f.read(length))["parts"]
        require(part["key"] == "run" and part["blob"][0] == 0, "Unexpected graph")
        blob = (length + 16 + 255) // 256 * 256
        matches = []
        for entry in part["header"]["buffers"]:
            if entry["dtype"] != "dtypes.f16" or entry["nbytes"] != 2048 or "init" not in entry:
                continue
            a, b = entry["init"]
            require(0 <= a < b <= part["blob"][1] and b-a == 2048, "Bad tensor bounds")
            # Match the complete unmodified first row before reading the replacement.
            f.seek(blob + a)
            if f.read(1024) == original[:1024]:
                matches.append(f.read(1024))
        require(len(matches) == 1 and len(matches[0]) == 1024, "Ambiguous R3 action head")
        require(matches[0] != original[1024:], "Missing R3 coefficients")
        return original[:1024] + matches[0]


def checkpoint(model):
    prop, = [p for p in model.metadata_props if p.key == "model_checkpoint"]
    return prop


def source_model(base, amd):
    with base.open("rb") as f:
        verify_file(f, BASE)
        model = onnx.load_model_from_string(f.read())
    w, = [w for w in model.graph.initializer if w.name == HEAD]
    require(list(w.dims) == [2, 512] and w.data_type == T.FLOAT16 and len(w.raw_data) == 2048,
            "Wrong ETCW output layer")
    w.raw_data = rows(amd, w.raw_data)
    checkpoint(model).value += "-lat2v-3-edge-two-front-offline-r3"
    return model


def promote(model):
    # R3's published precision transformation keeps half-precision coefficient storage.
    graph = model.graph
    for info in graph.value_info:
        tensor = info.type.tensor_type
        if tensor.elem_type == T.FLOAT16:
            tensor.elem_type = T.FLOAT
    for op in graph.node:
        if op.op_type == "Cast":
            for attr in op.attribute:
                if attr.name == "to" and attr.i == T.FLOAT16:
                    attr.i = T.FLOAT
    count = 0
    for param in graph.initializer:
        if param.data_type != T.FLOAT16:
            continue
        old = param.name
        param.name += "_stored_f16"
        graph.node.insert(count, helper.make_node("Cast", [param.name], [old], name=f"expand_{count}", to=T.FLOAT))
        count += 1
    checkpoint(model).value += "-fp32compute"


def adapt(model):
    # Jetlink 0.11.2 retypes the uint8 input chain to FP16, dropping only
    # its first Cast. Keep the original second Cast for FP32 arithmetic.
    g = model.graph
    index, = [i for i, n in enumerate(g.node) if n.name == "node__to_copy_4"]
    op = g.node[index]
    require(op.op_type == "Cast" and list(op.input) == ["cat_2"] and list(op.output) == ["_to_copy_4"]
            and any(a.name == "to" and a.i == T.FLOAT for a in op.attribute), "Wrong pixel conversion")
    op.input[0] = "jetlink_pixels_f16"
    g.node.insert(index, helper.make_node("Cast", ["cat_2"], ["jetlink_pixels_f16"],
                                          name="jetlink_pixels", to=T.FLOAT16))
    checkpoint(model).value += "-jetlink-u8-v1"


def emit(model, directory, step):
    name, expected = ARTIFACTS[step]
    data = model.SerializeToString()
    require(hashlib.sha256(data).hexdigest() == expected, f"Non-canonical graph: {name}")
    path = directory / name
    if path.exists():
        with path.open("rb") as f:
            verify_file(f, expected)
    else:
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".onnx") as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            # Link the complete file without clobbering a concurrently created one.
            os.link(tmp.name, path)
    print(f"{expected}  {path}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("amd", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    model = source_model(args.base, args.amd)
    emit(model, args.output, 0)
    promote(model)
    emit(model, args.output, 1)
    adapt(model)
    emit(model, args.output, 2)


if __name__ == "__main__":
    main()
