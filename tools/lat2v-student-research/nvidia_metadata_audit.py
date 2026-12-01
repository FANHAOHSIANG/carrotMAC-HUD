"""Bounded NVIDIA dataset metadata inventory. No video, training, or vehicle interface."""
import argparse
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

REPO = "nvidia/PhysicalAI-Autonomous-Vehicles"
FILES = ("clip_index.parquet", "metadata/feature_presence.parquet",
         "metadata/data_collection.parquet", "splits/alpamayo_aligned.parquet",
         "splits/challenging_scenarios.parquet")
CAP = 128 * 1024 * 1024

def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()

def save(path,obj):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding="utf-8")
    os.replace(temp,path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--accept-local-license",action="store_true",
                   help="Confirm you have accepted and will follow NVIDIA dataset terms")
    p.add_argument("--plan-only",action="store_true")
    a=p.parse_args()
    if os.name!="nt":p.error("This audit is restricted to the Windows NVIDIA research machine.")
    if not a.accept_local_license:p.error("Read NVIDIA dataset terms first.")
    import torch
    from huggingface_hub import HfApi,hf_hub_download,get_token,login
    if not torch.cuda.is_available() or "NVIDIA" not in torch.cuda.get_device_name(0).upper() and "RTX" not in torch.cuda.get_device_name(0).upper():
        raise RuntimeError("Expected the existing NVIDIA CUDA environment")
    if not get_token():login(add_to_git_credential=False)
    api=HfApi()
    api.whoami()
    # Resolve one immutable commit; no fallback to another dataset.
    rev=api.dataset_info(REPO,token=True).sha
    if not isinstance(rev,str) or not re.fullmatch("[0-9a-f]{40}",rev):
        raise ValueError("Dataset revision could not be resolved")
    items=api.get_paths_info(REPO,list(FILES),repo_type="dataset",revision=rev,token=True)
    sizes={x.path:getattr(x,"size",None) for x in items}
    if set(sizes)!=set(FILES) or any(not isinstance(v,int) or v<=0 for v in sizes.values()):
        raise RuntimeError("Expected metadata files unavailable or unknown sizes; no download")
    total=sum(sizes.values())
    plan=dict(dataset=REPO,revision=rev,files=sizes,planned_bytes=total,limit_bytes=CAP,
              scope="metadata_only",videos_downloaded=0,training_started=False,
              vehicle_integration=False)
    print(json.dumps(plan,indent=2),flush=True)
    if total>CAP:raise RuntimeError("Metadata exceeds 128 MiB cap; no download")
    if a.plan_only:return
    root=Path(os.environ["LOCALAPPDATA"])/"Lat2VResearch"/"nvidia-private"/rev
    root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<max(total*3,256*1024*1024):
        raise RuntimeError("Insufficient local disk space")
    import pyarrow.parquet as pq
    report=dict(plan,status="running",inventory=[])
    dest=root/"private-metadata-audit.json"
    save(dest,report)
    try:
        for name in FILES:
            file=Path(hf_hub_download(REPO,name,repo_type="dataset",revision=rev,
                                     token=True,local_dir=root/"metadata"))
            if file.stat().st_size!=sizes[name]:
                raise RuntimeError("Downloaded metadata size disagrees with plan")
            pf=pq.ParquetFile(file)
            # Read footer only. Never extract clip IDs, images, trajectories or labels.
            row=dict(path=name,bytes=file.stat().st_size,sha256=sha_file(file),
                     rows=pf.metadata.num_rows,columns=pf.schema_arrow.names)
            report["inventory"].append(row)
            save(dest,report)
            print("Verified:",name,flush=True)
        report["status"]="completed"
    except Exception:
        report["status"]="failed"
        raise
    finally:
        save(dest,report)
    print("METADATA AUDIT OK. Private report:",dest)
    print("Do not upload metadata, reports or derivatives to NAS, GitHub or chat.")

if __name__=="__main__":main()
