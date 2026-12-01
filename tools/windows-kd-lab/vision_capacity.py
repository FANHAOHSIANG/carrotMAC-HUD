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


def train_and_evaluate(a, report, save):
    torch.manual_seed(42)
    d = torch.device("cuda")
    tf = transforms.Compose([transforms.ToTensor(), transforms.Normalize(
        (0.4914,0.4822,0.4465),(0.2470,0.2435,0.2616))])
    full = datasets.CIFAR10(a.output/"data", train=True, download=True, transform=tf)
    test = datasets.CIFAR10(a.output/"data", train=False, download=True, transform=tf)
    perm = torch.randperm(len(full), generator=torch.Generator().manual_seed(42)).tolist()
    train, val = Subset(full,perm[5000:]), Subset(full,perm[:5000])
    val_loader = DataLoader(val,batch_size=a.batch,num_workers=0)
    test_loader = DataLoader(test,batch_size=a.batch,num_workers=0)

    @torch.inference_mode()
    def accuracy(model, loader):
        model.eval()
        ok = torch.zeros((),dtype=torch.int64,device=d)
        count = 0
        for x,y in loader:
            x,y=x.to(d),y.to(d)
            ok += (model(x).argmax(1)==y).sum()
            count += len(y)
        return int(ok.item())/count

    @torch.inference_mode()
    def latency(model):
        model.eval()
        out={}
        for batch in (1,32):
            x=torch.zeros(batch,3,32,32,device=d)
            for _ in range(20): model(x)
            torch.cuda.synchronize()
            ms=[]
            for _ in range(50):
                torch.cuda.synchronize()
                t=time.perf_counter()
                model(x)
                torch.cuda.synchronize()
                ms.append((time.perf_counter()-t)*1000)
            out[str(batch)]={"p50_ms":statistics.median(ms),
                             "p95_ms":sorted(ms)[47]}
        return out

    variants=[("teacher",64,0.0,1.0),("student_baseline",24,0.0,1.0),
              ("student_t2_a025",24,0.25,2.0),("student_t4_a050",24,0.5,4.0)]
    teacher=None
    for name,width,alpha,temp in variants:
        torch.manual_seed(42)
        model=classifier(width).to(d)
        opt=torch.optim.AdamW(model.parameters(),lr=0.001)
        row=report["models"].setdefault(name,dict(parameters=sum(p.numel() for p in model.parameters()),
            soft_weight=alpha,temperature=temp,epochs=[]))
        ck=a.output/(name+".pt")
        start=0
        if ck.exists():
            if not a.resume: raise RuntimeError("Checkpoint exists; use --resume.")
            state=torch.load(ck,map_location="cpu",weights_only=True)
            if state["config"]!=report["config"] or state["name"]!=name:
                raise RuntimeError("Checkpoint configuration differs.")
            model.load_state_dict(state["model"])
            opt.load_state_dict(state["optimizer"])
            start=state["epoch"]
            row["epochs"]=state["history"]
            del state
        elif row["epochs"]:
            raise RuntimeError("Missing checkpoint; preserve results and use a new folder.")
        if alpha and teacher is None: raise RuntimeError("Missing teacher.")
        for epoch in range(start,a.epochs):
            loader=DataLoader(train,batch_size=a.batch,shuffle=True,num_workers=0,
                generator=torch.Generator().manual_seed(4200+epoch))
            model.train()
            torch.cuda.reset_peak_memory_stats()
            torch.cuda.synchronize()
            t=time.perf_counter()
            total=torch.zeros((),device=d)
            count=0
            for x,y in loader:
                x,y=x.to(d),y.to(d)
                opt.zero_grad(set_to_none=True)
                pred=model(x)
                loss=F.cross_entropy(pred,y)
                if alpha:
                    with torch.no_grad(): target=teacher(x)
                    kd=F.kl_div(F.log_softmax(pred/temp,dim=-1),
                        F.softmax(target/temp,dim=-1),reduction="batchmean")*(temp**2)
                    loss=(1-alpha)*loss+alpha*kd
                loss.backward()
                opt.step()
                total += loss.detach()*len(y)
                count += len(y)
            torch.cuda.synchronize()
            elapsed=time.perf_counter()-t
            entry=dict(epoch=epoch+1,loss=float(total.item()/count),seconds=elapsed,
                peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                validation_accuracy=accuracy(model,val_loader))
            row["epochs"].append(entry)
            atomic_torch(ck,dict(config=report["config"],name=name,model=model.state_dict(),
                 optimizer=opt.state_dict(),epoch=epoch+1,history=row["epochs"]))
            save()
            print(name,entry,flush=True)
        row["validation_accuracy"]=accuracy(model,val_loader)
        row["test_accuracy"]=accuracy(model,test_loader)
        row["latency"]=latency(model)
        if name=="teacher":
            teacher=model.eval().requires_grad_(False)
        del opt,model
        gc.collect()
        torch.cuda.empty_cache()
        save()
    students=[name for name,_,alpha,_ in variants if alpha]
    report["best_distilled_by_validation"]=max(students,key=lambda n:report["models"][n]["validation_accuracy"])
    del teacher
    gc.collect()
    torch.cuda.empty_cache()


def capacity(a, report, save):
    # Deliberately generic dense networks, not a VLM, no stored weights.
    # FP32 parameters, gradients, AdamW moments, conservative allocator margin.
    dim=2048
    for requested in (25,50,100,250,500):
        gc.collect()
        torch.cuda.empty_cache()
        free,total=torch.cuda.mem_get_info()
        depth=max(1,round(requested*1_000_000/(dim*dim+dim)))
        n=depth*(dim*dim+dim)
        estimate=n*20+512*1024**2
        row=dict(target_millions=requested,actual_parameters=n,free_before_bytes=free,
            conservative_required_bytes=estimate,precision="FP32",optimizer="AdamW",
            batch=8,scope="synthetic_dense_network_three_steps")
        report["capacity"].append(row)
        if estimate>free*0.85:
            row["status"]="skipped_memory_budget"
            save()
            print(row,flush=True)
            continue
        net=opt=x=loss=None
        try:
            torch.manual_seed(42)
            torch.cuda.reset_peak_memory_stats()
            net=nn.Sequential(*[layer for _ in range(depth)
                 for layer in (nn.Linear(dim,dim),nn.ReLU())]).cuda()
            opt=torch.optim.AdamW(net.parameters(),lr=1e-4,foreach=False)
            x=torch.randn(8,dim,device="cuda")*.1
            durations=[]
            for _ in range(3):
                torch.cuda.synchronize()
                t=time.perf_counter()
                opt.zero_grad(set_to_none=True)
                loss=net(x).square().mean()
                loss.backward()
                opt.step()
                torch.cuda.synchronize()
                durations.append((time.perf_counter()-t)*1000)
                if not torch.isfinite(loss).item():
                    raise RuntimeError("Nonfinite training loss")
            row.update(status="completed",step_ms=durations,
                peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                peak_reserved_bytes=torch.cuda.max_memory_reserved())
        except torch.cuda.OutOfMemoryError:
            row["status"]="out_of_memory"
        except Exception as e:
            row.update(status="failed",error=f"{type(e).__name__}: {e}")
        finally:
            del net,opt,x,loss
            gc.collect()
            torch.cuda.empty_cache()
            save()
            print(row,flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--epochs",type=int,default=8)
    p.add_argument("--batch",type=int,default=64)
    p.add_argument("--resume",action="store_true")
    a=p.parse_args()
    if not 1<=a.epochs<=100 or not 1<=a.batch<=128: p.error("Invalid training parameters")
    if not torch.cuda.is_available(): raise SystemExit("CUDA unavailable.")
    a.output.mkdir(parents=True,exist_ok=True)
    path=a.output/"vision-capacity-summary.json"
    cfg=dict(epochs=a.epochs,batch=a.batch,seed=42,dataset="CIFAR10",train_samples=45000,
             validation_samples=5000,test_samples=10000)
    if path.exists():
        if not a.resume: raise SystemExit("Existing results; use --resume.")
        report=json.loads(path.read_text(encoding="utf-8"))
        if report["config"]!=cfg: raise SystemExit("Resume configuration differs.")
    else:
        report=dict(scope="generic_image_classification_and_synthetic_dense_training_only",
           status="running",config=cfg,gpu=torch.cuda.get_device_name(),torch=torch.__version__,
           cuda=torch.version.cuda,vram_bytes=torch.cuda.get_device_properties(0).total_memory,
           models={},capacity=[],driving_model_trained=False)
    def save(): atomic_json(path,report)
    report["status"]="running"
    save()
    try:
        train_and_evaluate(a,report,save)
        report["capacity"]=[]
        capacity(a,report,save)
        report["status"]="completed_with_capacity_results"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
        raise
    finally:
        save()
        print("Report:",path,flush=True)

if __name__=="__main__":
    main()
