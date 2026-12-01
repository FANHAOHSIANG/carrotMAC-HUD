"""Single offline research audit; no vehicle connection or deployment."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import platform
import numpy as np
from replay import offline_guard, LAT2V_MODEL, LAT2V_REV, MLX_REV

ROOT=Path(__file__).resolve().parent
TONY="980a186d4b63d6f0a62ab2b487dbdfe3f2939127"
REFERENCE={
    "commit":TONY,"configured_slot_ms":100,
    "reported_asius_road_plans_per_second":3.4,
    "reported_asius_inference_median_ms":115,
    "reported_asius_camera_to_plan_ms":258,
    "reported_asius_power_w":100,
    "hardware":"Chestnut gfx1200 8 GiB, tinygrad USB AMD, LLVM22",
    "arithmetic":"FP8/BF16, signed four-bit serial language MLP",
    "source":"https://github.com/TonyBinheWu/sunnypilot/blob/"+TONY+"/openpilot/selfdrive/alpamayo/README.md",
    "release":"https://github.com/TonyBinheWu/sunnypilot/blob/"+TONY+"/openpilot/selfdrive/alpamayo/release.json",
    "selected":"https://github.com/TonyBinheWu/sunnypilot/blob/"+TONY+"/openpilot/selfdrive/alpamayo/selected/README.md",
    "note":"Source-reported Asius measurements, not measured on this Mac or this user's C4."
}

def stack_probe(output):
    import mlx.core as mx
    from mlx_vlm import load
    from huggingface_hub import snapshot_download
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    weights=Path(snapshot_download(LAT2V_MODEL,revision=LAT2V_REV,
        allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"],
        ignore_patterns=["openpilot/**"]))
    if {p.name for p in weights.glob("*.safetensors")}!={"00000.safetensors","00001.safetensors"}:
        raise ValueError("Unexpected checkpoint shards")
    cfg=json.loads((weights/"config.json").read_text())
    if cfg.get("model_type")!="alpamayo2_edge" or cfg.get("quantization"):
        raise ValueError("Unexpected checkpoint config")
    model,_=load(str(weights),strict=True,trust_remote_code=False)
    mx.eval(model.parameters()); mx.synchronize()
    stack=model.language_model.model
    dim=int(stack.layers[0].mlp.fc1.weight.shape[1])
    dtype=stack.layers[0].mlp.fc1.weight.dtype
    rng=np.random.default_rng(42)
    report={"status":"completed","scope":"isolated_full_language_stack_random_hidden_states_no_kv_cache",
        "layer_count":len(stack.layers),"hidden_size":dim,"runs":[]}
    for n in (128,512,1024):
        x=mx.array(rng.normal(0,0.1,(1,n,dim)).astype(np.float32)).astype(dtype)
        pos=mx.broadcast_to(mx.arange(n,dtype=mx.int32)[None,None,:],(3,1,n))
        mask=mx.where(mx.arange(n)[None,:]<=mx.arange(n)[:,None],0.0,-float("inf")).astype(dtype)[None,None,:,:]
        mx.eval(x,pos,mask)
        elapsed=[]
        for i in range(4):
            offline_guard(); mx.synchronize()
            t=time.perf_counter()
            z=stack(inputs_embeds=x,mask=mask,position_ids=pos,cache=None)
            mx.eval(z); mx.synchronize()
            elapsed.append((time.perf_counter()-t)*1000)
            if not np.isfinite(np.array(z.astype(mx.float32))).all():
                raise ValueError("Nonfinite hidden state")
        report["runs"].append({"tokens":n,"cold_ms":elapsed[0],"warm_ms":elapsed[1:],
            "warm_p50_ms":float(np.median(elapsed[1:]))})
    output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--segment",type=Path)
    p.add_argument("--stack-only",action="store_true")
    a=p.parse_args()
    offline_guard()
    if a.stack_only:
        stack_probe(a.output)
        return
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(status="running",offline_only=True,control_validated=False,
        live_integration=False,model=LAT2V_MODEL,revision=LAT2V_REV,
        mlx_source=MLX_REV,device=platform.machine(),reference=REFERENCE,checks={})
    def save():
        (a.output/"final-audit.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    def run(name,cmd,summary):
        offline_guard()
        print("\n== "+name+" ==",flush=True)
        with (a.output/(name+".log")).open("w") as f:
            proc=subprocess.run([sys.executable,*map(str,cmd)],stdout=f,stderr=subprocess.STDOUT)
        row={"status":"completed" if proc.returncode==0 else "failed","exit_code":proc.returncode,
             "log":name+".log"}
        if summary.is_file():
            try: row["result"]=json.loads(summary.read_text())
            except (ValueError,OSError): row["status"]="invalid_summary"
        elif proc.returncode==0:
            row["status"]="missing_summary"
        report["checks"][name]=row
        save()
    save()
    stack=a.output/"stack.json"
    run("language_stack",[ROOT/"final_audit.py","--stack-only","--output",stack],stack)
    core=a.output/"coreml"
    run("hybrid_synthetic",[ROOT/"coreml_vision_probe.py","--offline-bench",
        "--compare-synthetic-outputs","--rolling-overlap","--output",core],
        core/"coreml-vision-summary.json")
    if a.segment is None:
        report["checks"]["recorded_replay"]={"status":"not_run_no_local_segment",
            "required_files":["rlog.zst","fcamera.hevc","ecamera.hevc"]}
    elif not all((a.segment/f).is_file() for f in ("rlog.zst","fcamera.hevc","ecamera.hevc")):
        report["checks"]["recorded_replay"]={"status":"not_run_incomplete_segment"}
    else:
        # Use the existing offline exporter and replay wrapper without live inputs.
        print("\n== recorded_replay ==",flush=True)
        with (a.output/"recorded-replay.log").open("w") as f:
            env=dict(__import__("os").environ)
            env["LAT2V_AUDIT_REPLAY_OUTPUT"]=str(a.output/"recorded")
            proc=subprocess.run(["/bin/bash",str(ROOT/"Run-Alpamayo-Offline.command"),str(a.segment.resolve())],
                input="OFFLINE\n",text=True,stdout=f,stderr=subprocess.STDOUT,env=env)
        result=a.output/"recorded"/"results"/"summary.json"
        row={"status":"completed" if proc.returncode==0 and result.is_file() else "failed",
             "exit_code":proc.returncode,"log":"recorded-replay.log"}
        if result.is_file(): row["result"]=json.loads(result.read_text())
        report["checks"]["recorded_replay"]=row
    statuses=[x["status"] for x in report["checks"].values()]
    report["status"]="offline_checks_completed" if all(s=="completed" for s in statuses) else "offline_checks_partial"
    report["driving_accuracy_validated"]=False
    save()
    print(json.dumps({k:v["status"] for k,v in report["checks"].items()},indent=2),flush=True)
    print("Report:",a.output/"final-audit.json",flush=True)

if __name__=="__main__": main()
