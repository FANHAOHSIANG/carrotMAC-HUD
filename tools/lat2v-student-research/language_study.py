"""Standalone Lat2V language representation compression research.
Synthetic hidden tensors only; output is a pooled low-dimensional representation,
not token logits, compatible hidden sequences, trajectories, or a driving model.
No vehicle or inference integration. No external dataset required.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from vision_study import publish, write_json, read_json, sha_file

SCOPE="lat2v_isolated_pooled_language_research_v1"
PIN="34c8c070b1557c8df79ebf3688ed0ff840f339a0"
ROOT=Path(__file__).resolve().parent
N=128
DIM=2048
OUT=128
TRAIN=128
VAL=32
CONFIG=dict(scope=SCOPE,revision=PIN,tokens=N,input_dim=DIM,output_dim=OUT,
            train=TRAIN,validation=VAL,seed=42,width=256,layers=4,epochs=30)


def teacher(w):
    import numpy as np
    import mlx.core as mx
    from mlx_vlm import load
    from inventory import resolve, inventory
    sys.path.insert(0,str(ROOT.parent/"alpamayo-mlx"))
    from replay import offline_guard
    offline_guard()
    ready=w/"teacher-ready.json"
    if ready.exists():
        m=read_json(ready)
        if m["config"]!=CONFIG or sha_file(w/"features.npz")!=m["sha256"]:
            raise ValueError("Existing teacher data mismatch")
        print("Teacher features already available",flush=True)
        return
    # The original offline runner downloaded only model-related files, not the
    # entire HF repository. Reuse its pinned local directory without requiring
    # README/LICENSE or calling snapshot_download on an intentionally partial cache.
    weights=resolve(None)
    if weights.name!=PIN:raise ValueError("Checkpoint revision mismatch")
    info=inventory(weights)
    if (not info["index_checked"] or info["total_tensor_bytes"]!=5302326756
        or set(info["shards"])!={"00000.safetensors","00001.safetensors"}):
        raise ValueError("Local teacher checkpoint inventory mismatch")
    print("Pinned local teacher weights verified against index; loading...",flush=True)
    cfg=read_json(weights/"config.json")
    if cfg.get("model_type")!="alpamayo2_edge" or cfg.get("quantization"):
        raise ValueError("Unexpected model")
    model,_=load(str(weights),strict=True,trust_remote_code=False)
    mx.eval(model.parameters());mx.synchronize()
    stack=model.language_model.model
    if len(stack.layers)!=28 or int(stack.layers[0].mlp.fc1.weight.shape[1])!=DIM:
        raise ValueError("Unexpected language stack")
    dtype=stack.layers[0].mlp.fc1.weight.dtype
    # A fixed projection makes this an independent representation experiment:
    # no compatible token sequence is returned or stored.
    rng=np.random.default_rng(42)
    projection=np.linalg.qr(rng.normal(size=(DIM,OUT)))[0].astype(np.float32)
    pos=mx.broadcast_to(mx.arange(N,dtype=mx.int32)[None,None,:],(3,1,N))
    r=mx.arange(N)
    mask=mx.where(r[None,:]<=r[:,None],0.,-float("inf")).astype(dtype)[None,None,:,:]
    xs=[];ys=[];times=[]
    for i in range(TRAIN+VAL):
        offline_guard()
        x=rng.normal(0,.1,(N,DIM)).astype(np.float32)
        # Match the teacher input dtype exactly.
        z=mx.array(x[None]).astype(dtype);mx.eval(z)
        t=time.perf_counter()
        h=stack(inputs_embeds=z,position_ids=pos,mask=mask,cache=None)
        pooled=mx.mean(h.astype(mx.float32),axis=1)
        mx.eval(pooled);mx.synchronize()
        times.append((time.perf_counter()-t)*1000)
        y=np.asarray(pooled)[0]@projection
        if y.shape!=(OUT,) or not np.isfinite(y).all():raise ValueError("Invalid teacher feature")
        xs.append(x);ys.append(y.astype(np.float32))
        if (i+1)%8==0:print("Teacher",i+1,"/",TRAIN+VAL,flush=True)
    publish(w/"features.npz",lambda f:np.savez(f,x=np.stack(xs),y=np.stack(ys)))
    write_json(ready,dict(config=CONFIG,sha256=sha_file(w/"features.npz"),
        teacher_stack_ms_median=statistics.median(times),driving_model=False))
    del model,stack
    mx.clear_cache()


def data(w):
    import numpy as np
    import torch
    m=read_json(w/"teacher-ready.json")
    p=w/"features.npz"
    if m["config"]!=CONFIG or p.stat().st_size>256*1024**2 or sha_file(p)!=m["sha256"]:
        raise ValueError("Teacher file verification failed")
    with np.load(p,allow_pickle=False) as z:x,y=z["x"],z["y"]
    if (x.shape!=(TRAIN+VAL,N,DIM) or y.shape!=(TRAIN+VAL,OUT)
        or x.dtype!=np.float32 or y.dtype!=np.float32
        or not np.isfinite(x).all() or not np.isfinite(y).all()):
        raise ValueError("Invalid data")
    return torch.from_numpy(x),torch.from_numpy(y)


def student(torch):
    nn=torch.nn
    class ResearchStudent(nn.Module):
        def __init__(self):
            super().__init__()
            self.input=nn.Linear(DIM,256)
            self.pos=nn.Parameter(torch.zeros(1,N,256))
            self.blocks=nn.Sequential(*[nn.TransformerEncoderLayer(
                256,4,1024,batch_first=True,norm_first=True,dropout=0.) for _ in range(4)])
            self.output=nn.Sequential(nn.LayerNorm(256),nn.Linear(256,OUT))
        def forward(self,x):
            h=self.blocks(self.input(x)+self.pos)
            return self.output(h.mean(dim=1))
    return ResearchStudent()


def evaluate(torch,model,x,y,d):
    model.eval()
    def sync():
        if d.type=="cuda":torch.cuda.synchronize()
        elif d.type=="mps":torch.mps.synchronize()
    errors=[];cos=[];ms=[]
    with torch.inference_mode():
        for a,b in zip(x,y):
            a,b=a[None].to(d),b[None].to(d)
            sync();t=time.perf_counter();p=model(a);sync()
            ms.append((time.perf_counter()-t)*1000)
            errors.append(float(((p-b).norm()/b.norm().clamp_min(1e-8)).cpu()))
            cos.append(float(torch.nn.functional.cosine_similarity(p,b).cpu()[0]))
    return dict(relative_l2_mean=statistics.mean(errors),cosine_mean=statistics.mean(cos),
                median_single_sample_ms=statistics.median(ms),samples=len(errors))


def train(w):
    import torch
    if not torch.cuda.is_available():raise RuntimeError("CUDA required")
    x,y=data(w)
    d=torch.device("cuda")
    torch.manual_seed(42)
    model=student(torch).to(d)
    opt=torch.optim.AdamW(model.parameters(),lr=0.0005,foreach=False)
    ck=w/"research-student.pt";ready=w/"student-ready.json"
    if ready.exists():
        m=read_json(ready)
        if m["config"]!=CONFIG or sha_file(ck)!=m["sha256"]:
            raise ValueError("Existing student result mismatch")
        print("Student already completed",flush=True);return
    start=0;history=[];best=float("inf");best_state=None
    if ck.exists():
        s=torch.load(ck,map_location="cpu",weights_only=True)
        if s["config"]!=CONFIG:raise ValueError("Resume mismatch")
        model.load_state_dict(s["model"]);opt.load_state_dict(s["optimizer"])
        start=s["epoch"];history=s["history"];best=s["best"];best_state=s["best_state"]
        initial=s["initial"];del s
    else:initial=evaluate(torch,model,x[TRAIN:],y[TRAIN:],d)
    for ep in range(start,CONFIG["epochs"]):
        model.train();torch.cuda.reset_peak_memory_stats()
        order=torch.randperm(TRAIN,generator=torch.Generator().manual_seed(42+ep))
        losses=[]
        for idx in order.split(4):
            a,b=x[idx].to(d),y[idx].to(d)
            opt.zero_grad(set_to_none=True)
            p=model(a)
            loss=((p-b).square().mean(1)/b.square().mean(1).clamp_min(1e-8)).mean()
            if not torch.isfinite(loss).item():raise RuntimeError("Nonfinite loss")
            loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step();losses.append(loss.item())
        val=evaluate(torch,model,x[TRAIN:],y[TRAIN:],d)
        row=dict(epoch=ep+1,loss=statistics.mean(losses),validation=val,
                 peak_cuda_bytes=torch.cuda.max_memory_allocated())
        history.append(row)
        if val["relative_l2_mean"]<best:
            best=val["relative_l2_mean"]
            best_state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
        state=dict(config=CONFIG,epoch=ep+1,model=model.state_dict(),
                   optimizer=opt.state_dict(),history=history,best=best,best_state=best_state,
                   initial=initial)
        publish(ck,lambda f:torch.save(state,f))
        print(row,flush=True)
    model.load_state_dict(best_state)
    write_json(ready,dict(config=CONFIG,sha256=sha_file(ck),initial=initial,history=history,
        final_best=evaluate(torch,model,x[TRAIN:],y[TRAIN:],d),
        parameters=sum(p.numel() for p in model.parameters()),driving_model=False))


def mac_verify(w):
    import torch
    x,y=data(w)
    m=read_json(w/"student-ready.json")
    ck=w/"research-student.pt"
    if m["config"]!=CONFIG or sha_file(ck)!=m["sha256"]:raise ValueError("Student verification failed")
    state=torch.load(ck,map_location="cpu",weights_only=True)
    if state["config"]!=CONFIG:raise ValueError("Student checkpoint configuration mismatch")
    d=torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    model=student(torch)
    model.load_state_dict(state["best_state"]);model.to(d)
    result=dict(config=CONFIG,device=str(d),validation=evaluate(torch,model,x[TRAIN:],y[TRAIN:],d),
        student_parameters=m["parameters"],driving_model=False,mlx_student_verified=False,
        limitation="Synthetic pooled representation only; not comparable end-to-end driving latency")
    write_json(w/"mac-validation.json",result)
    print(json.dumps(result,indent=2),flush=True)


def wait_for_current(path,minutes,failed,started):
    """Ignore failure markers left by an earlier invocation, not new failures."""
    deadline=time.monotonic()+minutes*60
    print("Waiting for",path,flush=True)
    while True:
        if path.is_file():return read_json(path)
        try:
            fresh=failed.stat().st_mtime>=started
        except FileNotFoundError:
            fresh=False
        if fresh:
            try: detail=read_json(failed)
            except FileNotFoundError: continue
            raise RuntimeError("Other host stopped: "+str(detail))
        if time.monotonic()>=deadline:raise TimeoutError(str(path))
        time.sleep(5)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--share",type=Path,required=True)
    p.add_argument("--role",choices=["mac","windows"],required=True)
    p.add_argument("--wait-minutes",type=int,default=480)
    a=p.parse_args()
    if not a.share.is_dir() or not 1<=a.wait_minutes<=1440:p.error("Invalid share or timeout")
    w=a.share/SCOPE;w.mkdir(exist_ok=True)
    started=time.time()
    failure=w/(a.role+"-failed.json")
    if failure.exists():failure.unlink()
    try:
        if a.role=="mac":
            teacher(w)
            wait_for_current(w/"student-ready.json",a.wait_minutes,w/"windows-failed.json",started)
            mac_verify(w)
        else:
            wait_for_current(w/"teacher-ready.json",a.wait_minutes,w/"mac-failed.json",started)
            train(w)
    except Exception as e:
        write_json(failure,dict(scope=SCOPE,error=f"{type(e).__name__}: {e}"))
        raise

if __name__=="__main__":main()
