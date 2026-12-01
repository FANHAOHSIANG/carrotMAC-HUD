"""Lat2V teacher vision-feature research on explicitly supplied non-road images.
No action expert, trajectories, vehicle interface, or model replacement.
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
import uuid
from pathlib import Path

PIN="34c8c070b1557c8df79ebf3688ed0ff840f339a0"
MLX_PIN="43893667449fd5cdc621a8c8da3624ce014f202f"
SCOPE="lat2v_vision_only_nonroad_research_v1"
ROOT=Path(__file__).resolve().parent
MAX_FILE=32*1024*1024


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()


def read_json(path):
    if path.stat().st_size>MAX_FILE: raise ValueError("Oversized JSON")
    return json.loads(path.read_text(encoding="utf-8"))


def publish(path,writer):
    tmp=path.parent/("."+path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("xb") as f:
            writer(f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp.exists():tmp.unlink()


def write_json(path,obj):
    publish(path,lambda f:f.write(json.dumps(obj,indent=2,allow_nan=False).encode()))


def wait_for(path,minutes,failed=None):
    deadline=time.monotonic()+minutes*60
    print("Waiting for",path,flush=True)
    while not path.is_file():
        if failed is not None and failed.is_file():
            raise RuntimeError("Other host stopped: "+str(read_json(failed)))
        if time.monotonic()>=deadline:raise TimeoutError(str(path))
        time.sleep(5)
    return read_json(path)


def scan_images(folder):
    result=[]
    seen=set()
    for split,minimum in (("train",32),("validation",16)):
        path=folder/split
        path.mkdir(parents=True,exist_ok=True)
        files=sorted(p for p in path.iterdir() if p.is_file() and not p.is_symlink()
                     and p.suffix.lower() in {".jpg",".jpeg",".png",".webp"})
        if len(files)<minimum:
            raise ValueError(f"{path}: need at least {minimum} explicitly approved non-road images")
        if len(files)>256:raise ValueError(f"{path}: maximum 256 images per split")
        for p in files:
            if not 0<p.stat().st_size<=MAX_FILE:raise ValueError("Image size out of bounds")
            h=sha_file(p)
            if h in seen:raise ValueError("Duplicate image bytes across or within splits")
            seen.add(h)
            result.append(dict(split=split,file=p.name,sha256=h))
    return result


def teacher(a,w):
    import numpy as np
    from PIL import Image, ImageOps
    sys.path.insert(0,str(ROOT.parent/"alpamayo-mlx"))
    from replay import offline_guard, synthetic_input
    import mlx.core as mx
    from mlx_vlm import load
    from huggingface_hub import snapshot_download
    offline_guard()
    if not a.confirm_nonroad:raise ValueError("Require --confirm-nonroad after reviewing image rights and contents")
    images=scan_images(w/"approved_nonroad_images")
    plan=dict(scope=SCOPE,revision=PIN,mlx_source=MLX_PIN,images=images)
    key=sha_bytes(canonical(plan))
    run=w/key
    run.mkdir(exist_ok=True)
    write_json(w/"active.json",dict(scope=SCOPE,job=key))
    ready=run/"teacher-ready.json"
    if ready.exists():
        manifest=read_json(ready)
        if manifest.get("plan")!=plan:raise ValueError("Teacher manifest plan mismatch")
        print("Teacher report already published",flush=True)
        return run
    weights=Path(snapshot_download("karelnagel/alpamayo2-edge-lat2v",revision=PIN,local_files_only=True))
    if weights.name!=PIN:raise ValueError("Unexpected local revision")
    config=read_json(weights/"config.json")
    if config.get("model_type")!="alpamayo2_edge" or config.get("quantization"):
        raise ValueError("Expected original unquantized checkpoint")
    model,processor=load(str(weights),strict=True,trust_remote_code=False)
    mx.eval(model.parameters())
    mx.synchronize()
    rows=[];shape=None
    # Use the existing, locally validated preprocessing API. Only visual
    # features are evaluated; no trajectory sampling or action expert call.
    for i in range(0,len(images),10):
        offline_guard()
        part=images[i:i+10]
        sample=synthetic_input()
        for j in range(10):
            obj=part[min(j,len(part)-1)]
            p=w/"approved_nonroad_images"/obj["split"]/obj["file"]
            if sha_file(p)!=obj["sha256"]:raise ValueError("Input changed")
            with Image.open(p) as im:
                if im.width*im.height>24_000_000:raise ValueError("Oversized decoded image")
                frame=ImageOps.exif_transpose(im).convert("RGB").resize((768,432))
                sample["image_frames"][j]=np.asarray(frame).transpose(2,0,1)
        td=model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=False)["tokenized_data"]
        grids=np.asarray(td["image_grid_thw"],dtype=np.int64)
        pixels=np.asarray(td["pixel_values"],dtype=np.float32)
        if grids.shape!=(10,3) or np.any(grids[:,0]!=1):raise ValueError("Unexpected grid")
        counts=np.prod(grids,axis=1)
        offsets=np.concatenate(([0],np.cumsum(counts)))
        if offsets[-1]!=len(pixels):raise ValueError("Patch count mismatch")
        for j,obj in enumerate(part):
            offline_guard()
            x=np.ascontiguousarray(pixels[offsets[j]:offsets[j+1]])
            grid=mx.array(grids[j:j+1])
            t=time.perf_counter()
            f=model.encode_vision(mx.array(x),grid)
            mx.eval(f);mx.synchronize()
            elapsed=(time.perf_counter()-t)*1000
            y=np.array(f.astype(mx.float32))
            spec=dict(x=list(x.shape),y=list(y.shape),grid=grids[j].tolist())
            if shape is None:shape=spec
            if shape!=spec or x.ndim!=2 or y.ndim!=2 or not np.isfinite(x).all() or not np.isfinite(y).all():
                raise ValueError("Unsupported feature shape")
            if x.shape[0]%y.shape[0]:raise ValueError("Nonintegral patch merge")
            out=run/f"feature-{i+j:04d}.npz"
            publish(out,lambda file:np.savez(file,patches=x,features=y))
            rows.append(dict(id=i+j,split=obj["split"],sha256=sha_file(out),
                             file=out.name,teacher_ms=elapsed))
            print("teacher",i+j+1,"/",len(images),flush=True)
    manifest=dict(plan=plan,job=key,shape=shape,records=rows,
        model_training_started=False,vehicle_integration=False)
    write_json(ready,manifest)
    del model,processor
    return run


def get_job(w,a):
    active=wait_for(w/"active.json",a.wait_minutes)
    key=active.get("job","")
    if active.get("scope")!=SCOPE or len(key)!=64 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("Invalid active job")
    run=w/key
    m=wait_for(run/"teacher-ready.json",a.wait_minutes,run/"teacher-failed.json")
    if m.get("job")!=key or sha_bytes(canonical(m["plan"]))!=key or m["plan"].get("scope")!=SCOPE or m["plan"].get("revision")!=PIN:
        raise ValueError("Invalid teacher manifest")
    return run,m


def student_class(torch,spec):
    nn=torch.nn
    n,d=spec["x"];k,out=spec["y"]
    if not (1<=n<=4096 and 1<=d<=4096 and 1<=k<=n and 1<=out<=4096 and n%k==0):
        raise ValueError("Unsupported feature dimensions")
    group=n//k
    class Student(nn.Module):
        def __init__(self):
            super().__init__()
            width=128
            self.input=nn.Linear(d,width)
            self.pos=nn.Parameter(torch.zeros(1,n,width))
            self.blocks=nn.Sequential(*[nn.TransformerEncoderLayer(width,4,512,
                dropout=0.,batch_first=True,norm_first=True) for _ in range(2)])
            self.head=nn.Linear(group*width,out)
        def forward(self,x):
            h=self.blocks(self.input(x)+self.pos)
            return self.head(h.reshape(x.shape[0],k,group*128))
    return Student()


def dataset(torch,run,m,split):
    import numpy as np
    spec=m["shape"]
    rows=[r for r in m["records"] if r["split"]==split]
    class Features(torch.utils.data.Dataset):
        def __len__(self):return len(rows)
        def __getitem__(self,i):
            r=rows[i]
            if r["file"]!=f"feature-{r['id']:04d}.npz":raise ValueError("Invalid feature filename")
            p=run/r["file"]
            if sha_file(p)!=r["sha256"]:raise ValueError("Feature hash mismatch")
            with np.load(p,allow_pickle=False) as z:
                x,y=z["patches"],z["features"]
            if list(x.shape)!=spec["x"] or list(y.shape)!=spec["y"] or x.dtype!=np.float32 or y.dtype!=np.float32 or not np.isfinite(x).all() or not np.isfinite(y).all():
                raise ValueError("Invalid feature contents")
            return torch.from_numpy(x),torch.from_numpy(y)
    return Features()


def metrics(torch,model,loader,device):
    import statistics
    model.eval()
    rel=[];cos=[];times=[]
    with torch.inference_mode():
        for x,y in loader:
            x,y=x.to(device),y.to(device)
            if device.type=="cuda":torch.cuda.synchronize()
            if device.type=="mps":torch.mps.synchronize()
            t=time.perf_counter()
            pred=model(x).float()
            if device.type=="cuda":torch.cuda.synchronize()
            if device.type=="mps":torch.mps.synchronize()
            times.append((time.perf_counter()-t)*1000)
            v=pred.flatten(1);target=y.flatten(1)
            rel.extend(((v-target).norm(dim=1)/target.norm(dim=1).clamp_min(1e-8)).cpu().tolist())
            cos.extend(torch.nn.functional.cosine_similarity(v,target,dim=1).cpu().tolist())
    return dict(relative_l2_mean=statistics.mean(rel),cosine_mean=statistics.mean(cos),
                single_sample_ms_median=statistics.median(times),samples=len(rel))


def windows(a,w):
    import torch
    if not torch.cuda.is_available():raise RuntimeError("CUDA required")
    run,m=get_job(w,a)
    cfg=dict(scope=SCOPE,job=m["job"],epochs=a.epochs,seed=42,batch=2)
    ck=run/"student-research-state.pt"
    final=run/"student-ready.json"
    if final.exists():
        old=read_json(final)
        if old.get("config")!=cfg or sha_file(ck)!=old.get("sha256"):raise ValueError("Existing result mismatch")
        print("Student research already completed",flush=True);return
    d=torch.device("cuda")
    train=dataset(torch,run,m,"train");val=dataset(torch,run,m,"validation")
    if len(train)<32 or len(val)<16:raise ValueError("Insufficient data")
    vl=torch.utils.data.DataLoader(val,batch_size=1,num_workers=0)
    torch.manual_seed(42)
    model=student_class(torch,m["shape"]).to(d)
    opt=torch.optim.AdamW(model.parameters(),lr=0.0005,foreach=False)
    best=float("inf");best_state=None;history=[];start=0
    if ck.exists():
        old=torch.load(ck,map_location="cpu",weights_only=True)
        if old["config"]!=cfg:raise ValueError("Resume settings mismatch")
        model.load_state_dict(old["model"]);opt.load_state_dict(old["optimizer"])
        start=old["epoch"];history=old["history"];best=old["best"];best_state=old["best_state"]
        initial=old["initial"]
        del old
    else:initial=metrics(torch,model,vl,d)
    for ep in range(start,a.epochs):
        model.train()
        loader=torch.utils.data.DataLoader(train,batch_size=2,shuffle=True,num_workers=0,
                 generator=torch.Generator().manual_seed(42+ep))
        total=0.;count=0
        torch.cuda.reset_peak_memory_stats()
        for x,y in loader:
            x,y=x.to(d),y.to(d)
            opt.zero_grad(set_to_none=True)
            pred=model(x)
            delta=(pred-y).flatten(1)
            denom=y.flatten(1).square().mean(1).clamp_min(1e-8)
            loss=(delta.square().mean(1)/denom).mean()
            if not torch.isfinite(loss).item():raise RuntimeError("Nonfinite loss")
            loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step();total+=loss.item()*len(x);count+=len(x)
        row=dict(epoch=ep+1,loss=total/count,validation=metrics(torch,model,vl,d),
                 peak_cuda_bytes=torch.cuda.max_memory_allocated())
        history.append(row)
        score=row["validation"]["relative_l2_mean"]
        if score<best:
            best=score
            best_state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
        state=dict(config=cfg,epoch=ep+1,history=history,best=best,best_state=best_state,
                   model=model.state_dict(),optimizer=opt.state_dict(),initial=initial)
        publish(ck,lambda f:torch.save(state,f))
        print("student",row,flush=True)
    model.load_state_dict(best_state)
    result=dict(config=cfg,scope=SCOPE,sha256=sha_file(ck),initial=initial,
                history=history,best_validation=metrics(torch,model,vl,d),
                parameters=sum(p.numel() for p in model.parameters()),
                driving_model_trained=False,vehicle_integration=False)
    write_json(final,result)


def mac_verify(a,run):
    import torch
    m=read_json(run/"teacher-ready.json")
    final=wait_for(run/"student-ready.json",a.wait_minutes,run/"student-failed.json")
    ck=run/"student-research-state.pt"
    if sha_file(ck)!=final.get("sha256"):raise ValueError("Student checkpoint hash mismatch")
    state=torch.load(ck,map_location="cpu",weights_only=True)
    if state["config"]!=final["config"] or state["config"]["job"]!=m["job"]:raise ValueError("Job mismatch")
    device=torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    model=student_class(torch,m["shape"])
    model.load_state_dict(state["best_state"]);model.to(device)
    val=dataset(torch,run,m,"validation")
    res=metrics(torch,model,torch.utils.data.DataLoader(val,batch_size=1),device)
    write_json(run/"mac-validation.json",dict(scope=SCOPE,job=m["job"],device=str(device),
        validation=res,student_parameters=final["parameters"],teacher_reference="original Lat2V vision features",
        driving_model_trained=False,vehicle_integration=False,mlx_student_verified=False))
    print("Mac vision research validation:",res,flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--share",type=Path,required=True)
    p.add_argument("--role",choices=["mac","windows"],required=True)
    p.add_argument("--confirm-nonroad",action="store_true")
    p.add_argument("--epochs",type=int,default=20)
    p.add_argument("--wait-minutes",type=int,default=480)
    a=p.parse_args()
    if not 1<=a.epochs<=100 or not 1<=a.wait_minutes<=1440:p.error("Invalid settings")
    if not a.share.is_dir():raise ValueError("Existing NAS share required")
    w=a.share/"lat2v-vision-research-v1"
    w.mkdir(exist_ok=True)
    if a.role=="mac":
        run=teacher(a,w)
        mac_verify(a,run)
    else:
        windows(a,w)

if __name__=="__main__":main()
