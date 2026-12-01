"""Standalone MNIST knowledge distillation lab. No driving data or model integration."""
import argparse, json, time, subprocess
from pathlib import Path
import torch
from torch import nn
from torch.nn import functional as F
from torchvision import datasets, transforms
from torch.utils.data import DataLoader

def network(width):
    return nn.Sequential(nn.Flatten(),nn.Linear(784,width),nn.ReLU(),
        nn.Linear(width,width),nn.ReLU(),nn.Linear(width,10))

def telemetry():
    try:
        return subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total","--format=csv,noheader,nounits"],text=True,timeout=5).strip()
    except (OSError,subprocess.SubprocessError):
        return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--epochs",type=int,default=5)
    p.add_argument("--batch",type=int,default=128)
    p.add_argument("--resume",action="store_true")
    p.add_argument("--device",choices=["cuda","cpu"],default="cuda")
    a=p.parse_args()
    if not 1<=a.epochs<=100 or not 1<=a.batch<=512: p.error("Invalid epochs or batch")
    if a.device=="cuda" and not torch.cuda.is_available(): raise SystemExit("CUDA unavailable; check NVIDIA driver and PyTorch CUDA installation.")
    d=torch.device(a.device)
    sync=lambda: torch.cuda.synchronize(d) if d.type=="cuda" else None
    a.output.mkdir(parents=True,exist_ok=True)
    config={"epochs":a.epochs,"batch":a.batch,"device":a.device,"seed":42,"dataset":"MNIST","temperature":2.0,"soft_weight":0.5}
    path=a.output/"summary.json"
    if path.exists():
        if not a.resume: raise SystemExit("Existing results; use --resume or a new output folder.")
        report=json.loads(path.read_text())
        if report["config"]!=config: raise SystemExit("Resume configuration differs.")
    else:
        report={"status":"running","scope":"generic_handwritten_digit_classification_only","config":config,
          "torch":torch.__version__,"cuda":torch.version.cuda,
          "gpu":torch.cuda.get_device_name(d) if d.type=="cuda" else None,
          "vram_bytes":torch.cuda.get_device_properties(d).total_memory if d.type=="cuda" else None,"models":{}}
    def save():
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(report,indent=2,allow_nan=False))
        tmp.replace(path)
    save()
    train=datasets.MNIST(a.output/"data",train=True,download=True,transform=transforms.ToTensor())
    test=datasets.MNIST(a.output/"data",train=False,download=True,transform=transforms.ToTensor())
    test_loader=DataLoader(test,batch_size=a.batch,num_workers=0)
    teacher=None
    for name,width in [("teacher",512),("student_baseline",64),("student_distilled",64)]:
        torch.manual_seed(42)
        model=network(width).to(d)
        opt=torch.optim.AdamW(model.parameters(),lr=0.001)
        row=report["models"].setdefault(name,{"parameters":sum(x.numel() for x in model.parameters()),"epochs":[]})
        ck=a.output/(name+".pt")
        start=0
        if ck.exists():
            if not a.resume: raise SystemExit("Existing checkpoint; use --resume.")
            state=torch.load(ck,map_location=d,weights_only=True)
            if state["config"]!=config: raise SystemExit("Checkpoint configuration differs.")
            model.load_state_dict(state["model"])
            opt.load_state_dict(state["optimizer"])
            start=state["epoch"]
            row["epochs"]=state["history"]
        elif row["epochs"]:
            raise SystemExit("Missing checkpoint; use a new output folder.")
        if name=="student_distilled" and teacher is None: raise RuntimeError("Teacher missing")
        for epoch in range(start,a.epochs):
            loader=DataLoader(train,batch_size=a.batch,shuffle=True,num_workers=0,
                generator=torch.Generator().manual_seed(4200+epoch))
            model.train()
            if d.type=="cuda": torch.cuda.reset_peak_memory_stats(d)
            sync(); t=time.perf_counter(); total=0.; n=0
            for x,y in loader:
                x,y=x.to(d),y.to(d)
                opt.zero_grad(set_to_none=True)
                logits=model(x)
                loss=F.cross_entropy(logits,y)
                if name=="student_distilled":
                    with torch.no_grad(): target=teacher(x)
                    kd=F.kl_div(F.log_softmax(logits/2,dim=1),F.softmax(target/2,dim=1),reduction="batchmean")*4
                    loss=0.5*loss+0.5*kd
                loss.backward(); opt.step()
                total+=float(loss.detach())*len(y); n+=len(y)
            sync()
            entry={"epoch":epoch+1,"loss":total/n,"seconds":time.perf_counter()-t,
                   "peak_allocated_bytes":torch.cuda.max_memory_allocated(d) if d.type=="cuda" else None,
                   "nvidia_smi_gpu_util_temp_used_total":telemetry() if d.type=="cuda" else None}
            row["epochs"].append(entry)
            tmp=ck.with_suffix(".tmp")
            torch.save({"config":config,"model":model.state_dict(),"optimizer":opt.state_dict(),
                        "epoch":epoch+1,"history":row["epochs"]},tmp)
            tmp.replace(ck);save()
            print(name,entry,flush=True)
        model.eval(); correct=0; count=0
        with torch.inference_mode():
            for x,y in test_loader:
                x,y=x.to(d),y.to(d)
                correct+=int((model(x).argmax(1)==y).sum()); count+=len(y)
            row["test_accuracy"]=correct/count
            x=torch.zeros(1,1,28,28,device=d)
            for _ in range(30): model(x)
            sync()
            samples=[]
            for _ in range(100):
                sync();t=time.perf_counter();model(x);sync();samples.append((time.perf_counter()-t)*1000)
            row["single_image_p50_ms"]=sorted(samples)[len(samples)//2]
        if name=="teacher":
            teacher=model.requires_grad_(False)
        save()
    report["status"]="completed"
    save()
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":
    main()
