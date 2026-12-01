"""Fixed two-host research queue for the existing non-driving pooled student.

No arbitrary task execution, remote shell, downloads, automatic git updates,
camera input, driving outputs, or vehicle interfaces.
"""
import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

from language_study import CONFIG, SCOPE, TRAIN, VAL, student, data
from vision_study import publish, write_json, read_json, sha_file

VERSION=1
ROOT=Path(__file__).resolve().parent


def identity(w):
    teacher=read_json(w/"teacher-ready.json")
    trained=read_json(w/"student-ready.json")
    if teacher["config"]!=CONFIG or trained["config"]!=CONFIG:
        raise ValueError("Expected the existing pooled language study")
    if teacher.get("driving_model") is not False or trained.get("driving_model") is not False:
        raise ValueError("Only the isolated non-driving research scope is supported")
    for name,expected in (("features.npz",teacher["sha256"]),
                          ("research-student.pt",trained["sha256"])):
        if sha_file(w/name)!=expected:raise ValueError("Source hash mismatch: "+name)
    return dict(version=VERSION,scope=SCOPE,teacher_sha=teacher["sha256"],
                student_sha=trained["sha256"],driving_model=False)


def errors(np,p,y):
    if p.shape!=y.shape or not np.isfinite(p).all():raise ValueError("Invalid predictions")
    rel=np.linalg.norm(p-y,axis=1)/np.maximum(np.linalg.norm(y,axis=1),1e-8)
    cos=(p*y).sum(1)/np.maximum(np.linalg.norm(p,axis=1)*np.linalg.norm(y,axis=1),1e-8)
    return dict(relative_l2_mean=float(rel.mean()),relative_l2_median=float(np.median(rel)),
        relative_l2_p95=float(np.percentile(rel,95)),cosine_mean=float(cos.mean()),samples=len(y))


def cache_read(path,key):
    if not path.exists():return None
    obj=read_json(path)
    if obj.get("identity")!=key:raise ValueError("Research cache identity mismatch")
    return obj


def baseline(w,run,key):
    import numpy as np
    path=run/"baseline-ready.json"
    existing=cache_read(path,key)
    coeff=run/"baseline-coefficients.npz"
    if existing is not None:
        if sha_file(coeff)!=existing["sha256"]:raise ValueError("Baseline file hash mismatch")
        return existing
    # Fit only on the existing training split. The low-dimensional synthetic
    # output is intentionally incompatible with any driving-model interface.
    x,y=data(w)
    xx=x.numpy().astype(np.float64).mean(1)
    yy=y.numpy().astype(np.float64)
    a,b=xx[:TRAIN],yy[:TRAIN]
    mu=a.mean(0); target=b.mean(0)
    z=a-mu; centered=b-target
    gram=z@z.T
    alpha=max(float(np.trace(gram))/len(z)*0.1,1e-8)
    dual=np.linalg.solve(gram+alpha*np.eye(len(z)),centered)
    coef=z.T@dual
    publish(coeff,lambda f:np.savez(f,coef=coef,mu=mu,target=target))
    pred=(xx[TRAIN:]-mu)@coef+target
    constant=np.broadcast_to(target,yy[TRAIN:].shape)
    report=dict(identity=key,sha256=sha_file(coeff),alpha=alpha,
       constant=errors(np,constant,yy[TRAIN:]),ridge=errors(np,pred,yy[TRAIN:]),
       train_samples=TRAIN,validation_samples=VAL,
       note="Synthetic pooled representation only; no independent test set.")
    write_json(path,report)
    return report


def evaluate_student(w,run,key,role):
    import numpy as np
    import torch
    path=run/(role+"-student-audit.json")
    predfile=run/(role+"-predictions.npz")
    old=cache_read(path,key)
    if old is not None:
        if sha_file(predfile)!=old["prediction_sha256"]:raise ValueError("Prediction hash mismatch")
        return old
    if role=="windows":
        if not torch.cuda.is_available():raise RuntimeError("CUDA required")
        d=torch.device("cuda")
    else:
        d=torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    x,y=data(w)
    s=torch.load(w/"research-student.pt",map_location="cpu",weights_only=True)
    if s["config"]!=CONFIG:raise ValueError("Checkpoint configuration mismatch")
    m=student(torch);m.load_state_dict(s["best_state"]);m.to(d).eval()
    del s
    def sync():
        if d.type=="cuda":torch.cuda.synchronize()
        elif d.type=="mps":torch.mps.synchronize()
    pred=[];times=[]
    with torch.inference_mode():
        example=x[TRAIN:TRAIN+1].to(d)
        for _ in range(10):m(example)
        sync()
        for a in x[TRAIN:]:
            inp=a[None].to(d);sync();t=time.perf_counter()
            out=m(inp);sync();times.append((time.perf_counter()-t)*1000)
            pred.append(out.cpu().numpy()[0])
    p=np.stack(pred)
    report=dict(identity=key,role=role,device=str(d),torch=str(torch.__version__),
       evaluation=errors(np,p,y[TRAIN:].numpy()),p50_ms=statistics.median(times),
       p95_ms=float(np.percentile(times,95)),warmups=10,parameters=sum(v.numel() for v in m.parameters()))
    publish(predfile,lambda f:np.savez(f,predictions=p))
    report["prediction_sha256"]=sha_file(predfile)
    write_json(path,report)
    return report


def await_report(run,name,key,minutes,role,started):
    deadline=time.monotonic()+minutes*60
    peer="windows" if role=="mac" else "mac"
    print("Waiting for",name,flush=True)
    while True:
        obj=cache_read(run/name,key)
        if obj is not None:return obj
        failure=run/(peer+"-queue-failed.json")
        if failure.exists():
            f=read_json(failure)
            if f.get("identity")==key and f.get("time",0)>=started-5:
                raise RuntimeError("Peer stopped: "+str(f.get("error")))
        if time.monotonic()>=deadline:raise TimeoutError(name)
        time.sleep(5)


def combine(w,run,key,role):
    import numpy as np
    b=cache_read(run/"baseline-ready.json",key)
    if sha_file(run/"baseline-coefficients.npz")!=b["sha256"]:
        raise ValueError("Baseline hash mismatch")
    reports={r:cache_read(run/(r+"-student-audit.json"),key) for r in ("mac","windows")}
    predictions={}
    for r,a in reports.items():
        f=run/(r+"-predictions.npz")
        if sha_file(f)!=a["prediction_sha256"]:raise ValueError("Prediction hash mismatch")
        with np.load(f,allow_pickle=False) as z:predictions[r]=z["predictions"]
    delta=predictions["mac"]-predictions["windows"]
    student_error=reports["windows"]["evaluation"]["relative_l2_mean"]
    baseline_error=min(b["constant"]["relative_l2_mean"],b["ridge"]["relative_l2_mean"])
    improvement=baseline_error-student_error
    result=dict(identity=key,status="completed",baseline=b,student=reports,
        cross_platform_max_abs=float(np.max(np.abs(delta))),
        cross_platform_rmse=float(np.sqrt(np.mean(delta.astype(np.float64)**2))),
        student_improvement_over_best_simple_baseline=improvement,
        decision="student_improves_on_baseline_on_this_split" if improvement>0 else "student_does_not_beat_simple_baseline_on_this_split",
        limitations=["Same small synthetic validation split previously used for checkpoint selection",
                     "No independent test set or statistical significance claim",
                     "Pooled representation only; not a driving model",
                     "No MLX compatibility or real driving latency established"])
    write_json(run/(role+"-queue-summary.json"),result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--share",type=Path,required=True)
    p.add_argument("--role",choices=["mac","windows"],required=True)
    p.add_argument("--wait-minutes",type=int,default=120)
    a=p.parse_args()
    if not 1<=a.wait_minutes<=480:p.error("Wait must be 1-480 minutes")
    if not a.share.is_dir():p.error("Existing mounted share required")
    if a.role=="mac":
        sys.path.insert(0,str(ROOT.parent/"alpamayo-mlx"))
        from replay import offline_guard
        offline_guard()
    w=a.share/SCOPE
    key=identity(w)
    ident=hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()[:24]
    run=w/("queue-v1-"+ident);run.mkdir(exist_ok=True)
    fail=run/(a.role+"-queue-failed.json")
    started=time.time()
    if fail.exists():fail.unlink()
    def state(stage):
        write_json(run/(a.role+"-queue-status.json"),dict(identity=key,stage=stage,time=time.time()))
        print(stage,flush=True)
    try:
        if a.role=="windows":
            state("1/3 fit and verify simple baselines")
            baseline(w,run,key)
        else:state("1/3 verify source files")
        state("2/3 evaluate existing student; no retraining")
        evaluate_student(w,run,key,a.role)
        peer="windows" if a.role=="mac" else "mac"
        state("3/3 await peer and combine evidence")
        await_report(run,"baseline-ready.json",key,a.wait_minutes,a.role,started)
        await_report(run,peer+"-student-audit.json",key,a.wait_minutes,a.role,started)
        result=combine(w,run,key,a.role)
        state("completed")
        print("Report:",run/(a.role+"-queue-summary.json"),flush=True)
        print("Decision:",result["decision"],flush=True)
    except Exception as e:
        write_json(fail,dict(identity=key,time=time.time(),error=f"{type(e).__name__}: {e}"))
        raise

if __name__=="__main__":main()
