"""Read-only inventory of the existing pinned Lat2V checkpoint, no inference or training."""
import argparse
import collections
import json
import math
import os
import struct
from pathlib import Path

REV = "34c8c070b1557c8df79ebf3688ed0ff840f339a0"
REPO = "models--karelnagel--alpamayo2-edge-lat2v"
MAX_HEADER = 100 * 1024 * 1024


def resolve(explicit):
    if explicit:
        p = explicit.expanduser()
        if p.name != REV:
            raise ValueError("Expected the exact pinned snapshot directory: " + REV)
        return p
    home = Path.home()
    caches = []
    if os.environ.get("HF_HUB_CACHE"):
        caches.append(Path(os.environ["HF_HUB_CACHE"]))
    if os.environ.get("HUGGINGFACE_HUB_CACHE"):
        caches.append(Path(os.environ["HUGGINGFACE_HUB_CACHE"]))
    if os.environ.get("HF_HOME"):
        caches.append(Path(os.environ["HF_HOME"]) / "hub")
    caches += [home / ".cache/huggingface/hub",
               home / "Library/Application Support/CarrotMacHUD/Alpamayo-MLX-Offline/hub"]
    for cache in caches:
        p = cache / REPO / "snapshots" / REV
        if p.is_dir(): return p
    raise FileNotFoundError("Pinned snapshot not found. Pass --snapshot with its full path; no download performed.")


def inventory(path):
    index_path = path / "model.safetensors.index.json"
    if index_path.is_file():
        index = json.loads(index_path.read_text(encoding="utf-8"))
        expected = index["weight_map"]
        filenames = sorted(set(expected.values()))
    else:
        expected = None
        filenames = sorted(p.name for p in path.glob("*.safetensors"))
    if not filenames: raise ValueError("No local checkpoint shards")
    groups = collections.defaultdict(lambda: {"tensors":0,"elements":0,"stored_bytes":0,"dtypes":{}})
    seen = {}
    for filename in filenames:
        if Path(filename).name != filename or not filename.endswith(".safetensors"):
            raise ValueError("Unexpected shard name")
        shard = path / filename
        with shard.open("rb") as f:
            raw = f.read(8)
            if len(raw) != 8: raise ValueError("Truncated header")
            length = struct.unpack("<Q", raw)[0]
            if not 0 < length <= MAX_HEADER: raise ValueError("Invalid header size")
            header = json.loads(f.read(length))
            payload_size = shard.stat().st_size - 8 - length
        ranges = []
        for name, meta in header.items():
            if name == "__metadata__": continue
            if name in seen: raise ValueError("Duplicate tensor " + name)
            dims = meta["shape"]
            begin,end = meta["data_offsets"]
            if any(not isinstance(n,int) or n<0 for n in dims):
                raise ValueError("Invalid tensor shape")
            if not 0 <= begin <= end <= payload_size: raise ValueError("Invalid tensor offsets")
            ranges.append((begin,end))
            dtype = meta["dtype"]
            elements = math.prod(dims)
            size = end-begin
            bits = {"BF16":16,"F16":16,"F32":32,"F64":64,"I64":64,"U64":64,
                    "I32":32,"U32":32,"I16":16,"U16":16,"I8":8,"U8":8,"BOOL":8,
                    "F8_E4M3":8,"F8_E5M2":8}.get(dtype)
            if bits is not None and size != (elements*bits+7)//8:
                raise ValueError("Tensor size mismatch: "+name)
            parts = name.split(".")
            group = ".".join(parts[:min(3,len(parts))])
            g = groups[group]
            g["tensors"] += 1
            g["elements"] += elements
            g["stored_bytes"] += size
            g["dtypes"][dtype] = g["dtypes"].get(dtype,0)+elements
            seen[name] = filename
        cursor=0
        for begin,end in sorted(ranges):
            if begin!=cursor: raise ValueError("Overlapping or non-contiguous payload offsets")
            cursor=end
        if cursor != payload_size: raise ValueError("Unexpected payload length")
    if expected is not None and seen != expected:
        raise ValueError("Shard headers do not match checkpoint index")
    total=sum(g["stored_bytes"] for g in groups.values())
    if expected is not None and index.get("metadata",{}).get("total_size",total)!=total:
        raise ValueError("Total size disagrees with checkpoint index")
    return {"scope":"read_only_local_weight_inventory","model":"karelnagel/alpamayo2-edge-lat2v",
        "requested_snapshot_revision":REV,"snapshot_directory_name_matches_pin":path.name==REV,
        "payload_hashes_verified":False,"index_checked":expected is not None,
        "shards":filenames,"total_tensor_elements":sum(g["elements"] for g in groups.values()),
        "total_tensor_bytes":total,"groups_by_literal_prefix":dict(sorted(groups.items())),
        "inference_run":False,"student_trained":False,
        "notes":["Counts include stored tensors, not exact trainable parameter count.",
                 "Literal prefixes are not proof that a module can be detached.",
                 "Payload contents were not read or cryptographically verified."]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path)
    p.add_argument("--output",type=Path,default=Path("lat2v-inventory.json"))
    a=p.parse_args()
    result=inventory(resolve(a.snapshot))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(result,indent=2),encoding="utf-8")
    tmp.replace(a.output)
    print("Tensor bytes:",result["total_tensor_bytes"],"Report:",a.output.resolve())

if __name__=="__main__": main()
