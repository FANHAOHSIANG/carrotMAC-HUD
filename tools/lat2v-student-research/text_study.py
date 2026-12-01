"""Isolated non-driving text representation study.
Self-authored short text, disjoint template groups, projected pooled targets.
No compatible token outputs, action expert, trajectory, driving or external data.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from vision_study import publish, write_json, read_json, sha_file
from language_study import PIN, wait_for_current

SCOPE="lat2v_nonroad_text_research_v2"
ROOT=Path(__file__).resolve().parent
D=512
OUT=128
TOPICS=[
    ("astronomy","telescope","nebula","spectrum","starlight"),
    ("botany","fern","moss","leaf","spore"),
    ("music","violin","flute","chord","rhythm"),
    ("cooking","bread","soup","flour","herbs"),
    ("geometry","triangle","circle","angle","radius"),
    ("textiles","cotton","wool","thread","weave"),
    ("marine biology","coral","kelp","plankton","reef"),
    ("bookbinding","paper","linen","cover","spine"),
]
TEMPLATES=[
    "A notebook about {t} mentions {a} and {b}.",
    "The {t} exhibit has a section on {a} with notes on {b}.",
    "In a lesson on {t}, students compare {a} with {b}.",
    "A glossary for {t} includes the words {a} and {b}.",
    "The museum labels {a} and {b} in its {t} collection.",
    "A library display on {t} features {a} alongside {b}.",
    "The teacher writes {a} and {b} in a discussion of {t}.",
    "A short article on {t} lists {a} and describes {b}.",
    "Two examples in a {t} worksheet are {a} and {b}.",
    "The headings {a} and {b} appear in a {t} textbook.",
    "For a {t} seminar, the reading list covers {a} and {b}.",
    "An introduction to {t} contains a paragraph on {a} and another on {b}.",
]
CONFIG=dict(scope=SCOPE,revision=PIN,seed=42,features=D,output=OUT,
    train=128,validation=32,test=32,epochs=40,driving_model=False)

def corpus():
    rows=[]
    for i,template in enumerate(TEMPLATES):
        split=0 if i<8 else 1 if i<10 else 2
        for t,a,b,c,d in TOPICS:
            for x,y in [(a,b),(c,d)]:
                rows.append((split,template.format(t=t,a=x,b=y)))
    if len(set(s for _,s in rows))!=192:raise ValueError("Duplicate corpus")
    return rows

def text_features(np,rows):
    out=np.zeros((len(rows),D),dtype=np.float32)
    for i,(_,s) in enumerate(rows):
        words=re.findall(r"[a-z]+",s.lower())
        for token in words+[" ".join(words[j:j+2]) for j in range(len(words)-1)]:
            h=hashlib.sha256(token.encode()).digest()
            idx=int.from_bytes(h[:4],"little")%D
            out[i,idx]+=1 if h[4]&1 else -1
        out[i]/=max(float(np.linalg.norm(out[i])),1e-8)
    return out

def teacher(w):
    import numpy as np
    import mlx.core as mx
    from mlx_vlm import load
    from inventory import resolve, inventory
    sys.path.insert(0,str(ROOT.parent/"alpamayo-mlx"))
    from replay import offline_guard
    offline_guard()
    ready=w/"teacher-ready.json"
    file=w/"text-features.npz"
    if ready.exists():
        m=read_json(ready)
        if m["config"]!=CONFIG or sha_file(file)!=m["sha256"]:raise ValueError("Teacher cache mismatch")
        return
    weights=resolve(None)
    info=inventory(weights)
    if (weights.name!=PIN or not info["index_checked"] or
        info["total_tensor_bytes"]!=5302326756 or
        set(info["shards"])!={"00000.safetensors","00001.safetensors"}):
        raise ValueError("Pinned local teacher checkpoint mismatch")
    model,processor=load(str(weights),strict=True,trust_remote_code=False)
    mx.eval(model.parameters());mx.synchronize()
    stack=model.language_model.model
    if len(stack.layers)!=28:raise ValueError("Unexpected teacher stack")
    tok=processor.tokenizer
    rows=corpus()
    x=text_features(np,rows)
    split=np.array([s for s,_ in rows],dtype=np.int32)
    projection=np.linalg.qr(np.random.default_rng(42).normal(size=(2048,OUT)))[0].astype(np.float32)
    targets=[];lengths=[]
    for i,(_,sentence) in enumerate(rows):
        offline_guard()
        ids=tok.encode(sentence,add_special_tokens=False)
        if not 1<=len(ids)<=128:raise ValueError("Unexpected text length")
        h=stack.embed_tokens(mx.array([ids],dtype=mx.int32))
        if h.shape[-1]!=2048:raise ValueError("Unexpected embedding dimension")
        n=len(ids)
        pos=mx.broadcast_to(mx.arange(n,dtype=mx.int32)[None,None,:],(3,1,n))
        rr=mx.arange(n)
        mask=mx.where(rr[None,:]<=rr[:,None],0.,-float("inf")).astype(h.dtype)[None,None,:,:]
        z=stack(inputs_embeds=h,position_ids=pos,mask=mask,cache=None)
        p=mx.mean(z.astype(mx.float32),axis=1);mx.eval(p);mx.synchronize()
        y=np.asarray(p)[0]@projection
        if not np.isfinite(y).all():raise ValueError("Nonfinite teacher target")
        targets.append(y.astype(np.float32));lengths.append(n)
        if (i+1)%16==0:print("Text teacher",i+1,"/192",flush=True)
    publish(file,lambda f:np.savez(f,x=x,y=np.stack(targets),split=split))
    write_json(ready,dict(config=CONFIG,sha256=sha_file(file),length_min=min(lengths),
        length_max=max(lengths),corpus="self-authored non-road text, disjoint template groups"))
    del model,stack
    mx.clear_cache()

def dataset(w):
    import numpy as np
    m=read_json(w/"teacher-ready.json");f=w/"text-features.npz"
    if m["config"]!=CONFIG or f.stat().st_size>2*1024**2 or sha_file(f)!=m["sha256"]:
        raise ValueError("Teacher feature verification failed")
    with np.load(f,allow_pickle=False) as z:x,y,s=z["x"],z["y"],z["split"]
    if (x.shape!=(192,D) or y.shape!=(192,OUT) or s.shape!=(192,) or
        not np.array_equal(s,np.array([v for v,_ in corpus()])) or
        x.dtype!=np.float32 or y.dtype!=np.float32 or
        not np.isfinite(x).all() or not np.isfinite(y).all() or
        not np.array_equal(x,text_features(np,corpus()))):raise ValueError("Invalid feature dataset")
    return x,y,s

def metrics(np,p,y):
    if p.shape!=y.shape or not np.isfinite(p).all():raise ValueError("Invalid prediction")
    r=np.linalg.norm(p-y,axis=1)/np.maximum(np.linalg.norm(y,axis=1),1e-8)
    c=(p*y).sum(1)/np.maximum(np.linalg.norm(p,axis=1)*np.linalg.norm(y,axis=1),1e-8)
    return dict(relative_l2_mean=float(r.mean()),cosine_mean=float(c.mean()),samples=len(y))

def model_for(torch):
    return torch.nn.Sequential(torch.nn.Linear(D,256),torch.nn.GELU(),
        torch.nn.Linear(256,OUT))

def train(w):
    import numpy as np
    import torch
    ck=w/"text-student.pt";ready=w/"student-ready.json"
    x,y,s=dataset(w)
    teacher_hash=sha_file(w/"text-features.npz")
    if ready.exists():
        m=read_json(ready)
        if m["config"]!=CONFIG or m["teacher_sha"]!=teacher_hash or sha_file(ck)!=m["sha256"]:
            raise ValueError("Existing result mismatch")
        return
    if not torch.cuda.is_available():raise RuntimeError("CUDA required")
    train_x=x[s==0];train_y=y[s==0];val_x=x[s==1];val_y=y[s==1]
    mean=train_y.mean(0)
    tx=train_x.astype(np.float64);ty=train_y.astype(np.float64)
    mu=tx.mean(0);z=tx-mu;g=z@z.T;target=ty.mean(0)
    candidates=[]
    for alpha in (.001,.01,.1,1.,10.):
        coef=z.T@np.linalg.solve(g+alpha*np.eye(len(z)),ty-target)
        score=metrics(np,(val_x-mu)@coef+target,val_y)
        candidates.append((score["relative_l2_mean"],alpha,coef,score))
    _,alpha,coef,ridgeval=min(candidates,key=lambda v:v[0])
    constantval=metrics(np,np.broadcast_to(mean,val_y.shape),val_y)
    torch.manual_seed(42)
    d=torch.device("cuda");m=model_for(torch).to(d)
    opt=torch.optim.AdamW(m.parameters(),lr=.002,weight_decay=.01)
    a=torch.from_numpy(train_x).to(d);b=torch.from_numpy(train_y-mean).to(d)
    vx=torch.from_numpy(val_x).to(d)
    best=float("inf");best_ep=None;best_state=None;history=[];stale=0
    for ep in range(40):
        m.train()
        order=torch.randperm(len(a),generator=torch.Generator().manual_seed(42+ep))
        for idx in order.split(16):
            opt.zero_grad(set_to_none=True)
            loss=torch.nn.functional.mse_loss(m(a[idx.to(d)]),b[idx.to(d)])
            if not torch.isfinite(loss).item():raise ValueError("Nonfinite training loss")
            loss.backward();opt.step()
        m.eval()
        with torch.inference_mode():p=m(vx).cpu().numpy()+mean
        v=metrics(np,p,val_y);history.append(v)
        if v["relative_l2_mean"]<best-1e-7:
            best=v["relative_l2_mean"];best_ep=ep+1;stale=0
            best_state={k:v.detach().cpu().clone() for k,v in m.state_dict().items()}
        else:stale+=1
        print("Epoch",ep+1,v,flush=True)
        if stale>=8:break
    # Test is used only after all selections are frozen.
    m.load_state_dict(best_state);m.eval()
    test_x=x[s==2];test_y=y[s==2]
    with torch.inference_mode():pred=m(torch.from_numpy(test_x).to(d)).cpu().numpy()+mean
    test=dict(constant=metrics(np,np.broadcast_to(mean,test_y.shape),test_y),
         ridge=metrics(np,(test_x-mu)@coef+target,test_y),student=metrics(np,pred,test_y))
    best_simple=min(test["constant"]["relative_l2_mean"],test["ridge"]["relative_l2_mean"])
    improvement=best_simple-test["student"]["relative_l2_mean"]
    # Also compare pairwise target variation against total uncentered energy.
    centered=test_y-mean
    variation=float(np.sum(centered.astype(np.float64)**2)/max(np.sum(test_y.astype(np.float64)**2),1e-12))
    publish(ck,lambda f:torch.save(dict(config=CONFIG,model=best_state,
        mean=torch.from_numpy(mean),teacher_sha=teacher_hash),f))
    write_json(ready,dict(config=CONFIG,teacher_sha=teacher_hash,sha256=sha_file(ck),
        parameters=sum(v.numel() for v in m.parameters()),best_epoch=best_ep,
        validation=dict(constant=constantval,ridge=ridgeval,ridge_alpha=alpha,student=history[best_ep-1]),
        test=test,target_variation_fraction=variation,
        improvement_over_best_simple=improvement,
        decision="student_beats_baselines_on_heldout_templates" if improvement>0 else "no_student_advantage",
        limitation="Self-authored short text; held-out templates share topic vocabulary; not independent real-world data."))

def verify(w):
    import numpy as np
    import torch
    x,y,s=dataset(w);r=read_json(w/"student-ready.json");ck=w/"text-student.pt"
    if r["config"]!=CONFIG or r["teacher_sha"]!=sha_file(w/"text-features.npz") or sha_file(ck)!=r["sha256"]:
        raise ValueError("Student integrity check failed")
    z=torch.load(ck,map_location="cpu",weights_only=True)
    if z["config"]!=CONFIG or z["teacher_sha"]!=r["teacher_sha"]:raise ValueError("Checkpoint metadata mismatch")
    d=torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    m=model_for(torch);m.load_state_dict(z["model"]);m.to(d).eval()
    times=[];pred=[]
    with torch.inference_mode():
        for i,a in enumerate(x[s==2]):
            inp=torch.from_numpy(a[None]).to(d)
            if i==0:
                for _ in range(10):m(inp)
            if d.type=="mps":torch.mps.synchronize()
            t=time.perf_counter();p=m(inp)
            if d.type=="mps":torch.mps.synchronize()
            times.append((time.perf_counter()-t)*1000)
            pred.append(p.cpu().numpy()[0]+z["mean"].numpy())
    result=dict(config=CONFIG,windows=r,mac=dict(device=str(d),test=metrics(np,np.stack(pred),y[s==2]),
        p50_ms=float(np.median(times)),p95_ms=float(np.percentile(times,95))),
        driving_model=False,mlx_student_verified=False)
    write_json(w/"text-research-summary.json",result)
    print("Report:",w/"text-research-summary.json",flush=True)
    print("Decision:",r["decision"],flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--role",choices=["mac","windows"],required=True)
    p.add_argument("--share",type=Path,required=True)
    p.add_argument("--wait-minutes",type=int,default=120)
    a=p.parse_args()
    if not a.share.is_dir() or not 1<=a.wait_minutes<=480:p.error("Invalid share or timeout")
    w=a.share/SCOPE;w.mkdir(exist_ok=True)
    f=w/(a.role+"-failed.json");started=time.time()
    if f.exists():f.unlink()
    try:
        if a.role=="mac":
            teacher(w)
            wait_for_current(w/"student-ready.json",a.wait_minutes,w/"windows-failed.json",started)
            verify(w)
        else:
            wait_for_current(w/"teacher-ready.json",a.wait_minutes,w/"mac-failed.json",started)
            train(w)
            print("Student complete; Mac will write final report",flush=True)
    except Exception as e:
        write_json(f,dict(scope=SCOPE,error=f"{type(e).__name__}: {e}"))
        raise
if __name__=="__main__":main()
