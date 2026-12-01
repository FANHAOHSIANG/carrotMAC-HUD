"""Generic CIFAR-10 classification KD and synthetic CUDA memory capacity audit.
No vehicle data, driving models, trajectory outputs, or deployment.
"""
import argparse
import gc
import json
import statistics
import time
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, transforms


def classifier(width):
    return nn.Sequential(
        nn.Conv2d(3, width, 3, padding=1), nn.BatchNorm2d(width), nn.ReLU(),
        nn.Conv2d(width, width, 3, padding=1), nn.BatchNorm2d(width), nn.ReLU(), nn.MaxPool2d(2),
        nn.Conv2d(width, width*2, 3, padding=1), nn.BatchNorm2d(width*2), nn.ReLU(),
        nn.Conv2d(width*2, width*2, 3, padding=1), nn.BatchNorm2d(width*2), nn.ReLU(), nn.MaxPool2d(2),
        nn.Conv2d(width*2, width*4, 3, padding=1), nn.BatchNorm2d(width*4), nn.ReLU(),
        nn.Conv2d(width*4, width*4, 3, padding=1), nn.BatchNorm2d(width*4), nn.ReLU(),
        nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(width*4, 10))


def atomic_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def atomic_torch(path, obj):
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    tmp.replace(path)


class Indexed(torch.utils.data.Dataset):
    def __init__(self, ds): self.ds=ds
    def __len__(self): return len(self.ds)
    def __getitem__(self,i):
        x,y=self.ds[i]
        return x,y,i


def fit(a, seed, report, save):
    d=torch.device("cuda")
    tf=transforms.Compose([transforms.ToTensor(),transforms.Normalize(
        (0.4914,0.4822,0.4465),(0.2470,0.2435,0.2616))])
    data_root=a.output.parent/"vision-results"/"data"
    if not data_root.is_dir(): data_root=a.output/"data"
    full=datasets.CIFAR10(data_root,train=True,download=True,transform=tf)
    test=datasets.CIFAR10(data_root,train=False,download=True,transform=tf)
    perm=torch.randperm(len(full),generator=torch.Generator().manual_seed(42)).tolist()
    train=Indexed(Subset(full,perm[5000:]))
    val=Subset(full,perm[:5000])
    def loader(ds): return DataLoader(ds,batch_size=a.batch,num_workers=0)
    @torch.inference_mode()
    def accuracy(model, ds):
        model.eval()
        correct=torch.zeros((),dtype=torch.long,device=d)
        for x,y in loader(ds):
            correct+=(model(x.to(d)).argmax(-1)==y.to(d)).sum()
        return int(correct.item())/len(ds)
    variants=[("teacher",64,0.,1.),("baseline",24,0.,1.),
        ("t2_a025",24,.25,2.),("t2_a050",24,.50,2.),
        ("t4_a025",24,.25,4.),("t4_a050",24,.50,4.)]
    folder=a.output/f"seed-{seed}"
    folder.mkdir(exist_ok=True)
    rows=report["seeds"].setdefault(str(seed),{})
    targets=None
    for name,width,alpha,temp in variants:
        torch.manual_seed(seed)
        model=classifier(width).to(d)
        opt=torch.optim.AdamW(model.parameters(),lr=.001)
        ck=folder/(name+".pt")
        row=rows.setdefault(name,dict(epochs=[],parameters=sum(p.numel() for p in model.parameters()),
                                      temperature=temp,soft_weight=alpha))
        start=0; best=-1.; best_epoch=0; best_state=None
        if ck.exists():
            state=torch.load(ck,map_location="cpu",weights_only=True)
            if state["config"]!=report["config"] or state["seed"]!=seed or state["name"]!=name:
                raise ValueError("Checkpoint configuration differs.")
            model.load_state_dict(state["model"]);opt.load_state_dict(state["optimizer"])
            start=state["epoch"]; row["epochs"]=state["history"]
            best=state["best_accuracy"];best_epoch=state["best_epoch"];best_state=state["best_state"]
            del state
        elif row["epochs"]: raise RuntimeError("Checkpoint missing")
        if alpha and targets is None: raise RuntimeError("Teacher targets missing")
        for ep in range(start,a.epochs):
            batches=DataLoader(train,batch_size=a.batch,num_workers=0,shuffle=True,
                generator=torch.Generator().manual_seed(seed*1000+ep))
            model.train(); torch.cuda.reset_peak_memory_stats();torch.cuda.synchronize()
            t=time.perf_counter();total=torch.zeros((),device=d)
            for x,y,i in batches:
                x,y=x.to(d),y.to(d)
                opt.zero_grad(set_to_none=True)
                pred=model(x);loss=F.cross_entropy(pred,y)
                if alpha:
                    target=targets[i].to(d)
                    kd=F.kl_div(F.log_softmax(pred/temp,dim=1),F.softmax(target/temp,dim=1),
                                reduction="batchmean")*temp**2
                    loss=(1-alpha)*loss+alpha*kd
                loss.backward();opt.step();total+=loss.detach()*len(y)
            torch.cuda.synchronize()
            elapsed=time.perf_counter()-t
            acc=accuracy(model,val)
            row["epochs"].append(dict(epoch=ep+1,loss=float(total.item()/len(train)),
                validation_accuracy=acc,seconds=elapsed,peak_allocated_bytes=torch.cuda.max_memory_allocated()))
            if acc>best:
                best=acc;best_epoch=ep+1
                best_state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
            atomic_torch(ck,dict(config=report["config"],seed=seed,name=name,
                model=model.state_dict(),optimizer=opt.state_dict(),epoch=ep+1,history=row["epochs"],
                best_state=best_state,best_epoch=best_epoch,best_accuracy=best))
            save()
            print(seed,name,row["epochs"][-1],flush=True)
        model.load_state_dict(best_state);model.eval()
        row.update(best_epoch=best_epoch,validation_accuracy=best,test_accuracy=accuracy(model,test))
        with torch.inference_mode():
            x=torch.zeros(1,3,32,32,device=d)
            for _ in range(30):model(x)
            torch.cuda.synchronize()
            ms=[]
            for _ in range(100):
                t=time.perf_counter();model(x);torch.cuda.synchronize()
                ms.append((time.perf_counter()-t)*1000)
            row["single_image_p50_ms"]=statistics.median(ms)
        if name=="teacher":
            targets=torch.empty(len(train),10)
            with torch.inference_mode():
                for x,_,i in loader(train):targets[i]=model(x.to(d)).cpu()
        del opt,model,best_state
        gc.collect();torch.cuda.empty_cache();save()
    del targets


def capacity(report, save):
    from torch.utils.checkpoint import checkpoint_sequential
    # Standard BF16 autocast with FP32 master weights and AdamW; separate
    # experimental BF16 parameter SGD, not equivalent to AdamW training.
    for mode in ("amp_adamw","bf16_sgd_momentum"):
        for requested in (250,500,750,1000):
            gc.collect();torch.cuda.empty_cache()
            free,total=torch.cuda.mem_get_info()
            dim=2048
            depth=max(1,round(requested*1e6/(dim*dim+dim)))
            count=depth*(dim*dim+dim)
            budget=count*(20 if mode=="amp_adamw" else 9)+512*1024**2
            row=dict(mode=mode,target_millions=requested,actual_parameters=count,
                     free_before_bytes=free,conservative_required_bytes=budget,
                     microbatch=2,accumulation=4,optimizer_steps=3)
            report["capacity"].append(row)
            if not torch.cuda.is_bf16_supported():
                row["status"]="skipped_bf16_unsupported";save();continue
            if budget>free*.85:
                row["status"]="skipped_memory_budget";save();print(row,flush=True);continue
            net=opt=x=y=loss=None
            try:
                dtype=torch.float32 if mode=="amp_adamw" else torch.bfloat16
                torch.cuda.reset_peak_memory_stats()
                net=nn.Sequential(*[l for _ in range(depth) for l in
                    (nn.Linear(dim,dim,device="cuda",dtype=dtype),nn.ReLU())])
                opt=(torch.optim.AdamW(net.parameters(),lr=1e-4,foreach=False) if mode=="amp_adamw"
                     else torch.optim.SGD(net.parameters(),lr=1e-3,momentum=.9,foreach=False))
                times=[]
                for _ in range(3):
                    opt.zero_grad(set_to_none=True)
                    torch.cuda.synchronize();t=time.perf_counter()
                    for _ in range(4):
                        x=torch.randn(2,dim,device="cuda",dtype=dtype)*.1
                        with torch.autocast("cuda",dtype=torch.bfloat16,enabled=mode=="amp_adamw"):
                            y=checkpoint_sequential(net,min(depth,8),x,use_reentrant=False)
                            loss=(y.float()-0.1).square().mean()/4
                        if not torch.isfinite(loss).item():raise ValueError("Nonfinite loss")
                        loss.backward()
                    opt.step();torch.cuda.synchronize()
                    times.append((time.perf_counter()-t)*1000)
                row.update(status="completed",step_ms=times,peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                    peak_reserved_bytes=torch.cuda.max_memory_reserved())
            except torch.cuda.OutOfMemoryError:row["status"]="out_of_memory"
            except Exception as e:row.update(status="failed",error=f"{type(e).__name__}: {e}")
            finally:
                del net,opt,x,y,loss
                gc.collect();torch.cuda.empty_cache();save();print(row,flush=True)


def export_generic(a,report):
    # Export only the generic CIFAR classifier; compare CPU traced outputs
    # with eager outputs before transferring to a different computer.
    choices=[n for n in report["seeds"]["42"] if n.startswith("t")]
    means={n:statistics.mean(s[n]["validation_accuracy"] for s in report["seeds"].values()) for n in choices}
    name=max(means,key=means.get)
    seed=max(report["seeds"],key=lambda s:report["seeds"][s][name]["validation_accuracy"])
    state=torch.load(a.output/f"seed-{seed}"/(name+".pt"),map_location="cpu",weights_only=True)
    m=classifier(24);m.load_state_dict(state["best_state"]);m.eval()
    folder=a.output/"portable-cifar";folder.mkdir(exist_ok=True)
    g=torch.Generator().manual_seed(123)
    x=torch.randn(4,3,32,32,generator=g)
    with torch.inference_mode():
        ref=m(x)
        traced=torch.jit.trace(m,x[:1])
        traced.save(str(folder/"classifier.ts"))
        loaded=torch.jit.load(str(folder/"classifier.ts"),map_location="cpu").eval()
        pred=loaded(x)
    if not torch.allclose(ref,pred,atol=1e-5,rtol=1e-5):raise ValueError("CPU export parity failed")
    atomic_torch(folder/"reference.pt",dict(inputs=x,logits=ref))
    report["portable_export"]=dict(scope="CIFAR10_only",candidate=name,seed=seed,
        mean_validation_accuracy=means,cpu_export_parity=True,
        max_abs_error=float((ref-pred).abs().max()),mac_verified=False,
        files=["portable-cifar/classifier.ts","portable-cifar/reference.pt"])


def main():
    p=argparse.ArgumentParser(description="One-shot generic visual distillation research")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--epochs",type=int,default=12)
    p.add_argument("--batch",type=int,default=64)
    a=p.parse_args()
    if not 1<=a.epochs<=100 or not 1<=a.batch<=128:p.error("Invalid settings")
    if not torch.cuda.is_available():raise SystemExit("CUDA unavailable")
    a.output.mkdir(parents=True,exist_ok=True)
    path=a.output/"one-shot-summary.json"
    cfg=dict(epochs=a.epochs,batch=a.batch,seeds=[42,43],split_seed=42,dataset="CIFAR10",
             train=45000,validation=5000,test=10000,version=1)
    if path.exists():
        report=json.loads(path.read_text(encoding="utf-8"))
        if report["config"]!=cfg:raise ValueError("Existing run settings differ; choose new folder")
    else:
        report=dict(config=cfg,scope="generic_CIFAR10_and_synthetic_dense_capacity_only",
          gpu=torch.cuda.get_device_name(),torch=torch.__version__,cuda=torch.version.cuda,
          vram_bytes=torch.cuda.get_device_properties(0).total_memory,seeds={},capacity=[],
          lat2v_trained=False,driving_model_trained=False,mac_verified=False,
          limitations=["Two seeds only","Dense capacity is not VLM training capacity",
             "BF16 SGD is not equivalent to FP32 AdamW","8-bit AdamW not tested",
             "Portable export is generic CPU TorchScript, not MLX or Lat2V"])
    if report.get("status")=="completed_with_capacity_results":
        print("Already completed:",path);return
    report["status"]="running"
    def save():atomic_json(path,report)
    save()
    try:
        for seed in cfg["seeds"]:fit(a,seed,report,save)
        report["capacity"]=[];capacity(report,save)
        export_generic(a,report)
        report["status"]="completed_with_capacity_results"
    except KeyboardInterrupt:
        report["status"]="interrupted";raise
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}");raise
    finally:
        save();print("Report:",path,flush=True)

if __name__=="__main__":main()
