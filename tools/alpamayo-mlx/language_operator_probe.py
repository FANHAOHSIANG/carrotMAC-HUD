"""Isolated language operator diagnostics on random, non-road tensors.
No full model sampling, KV reuse, trajectory output, or deployable model export.
"""
import argparse
import json
from pathlib import Path
from time import perf_counter
import numpy as np
from replay import offline_guard, LAT2V_MODEL, LAT2V_REV, MLX_REV
from coreml_vision_probe import error_metrics, compute_plan_summary

def timings(fn, sync, repeats=5):
    fn(); sync()
    samples=[]
    for _ in range(repeats):
        offline_guard()
        sync()
        start=perf_counter()
        out=fn()
        sync()
        samples.append((perf_counter()-start)*1000)
    return out, {"samples_ms":samples,"p50_ms":float(np.median(samples)),
                 "p95_ms":float(np.percentile(samples,95))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--offline-bench",action="store_true",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    offline_guard()
    import mlx.core as mx
    import torch
    import coremltools as ct
    from mlx_vlm import load
    from huggingface_hub import snapshot_download
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    torch.set_num_threads(2)
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(status="running",offline_only=True,synthetic_random_tensors=True,
                full_model_inference=False,model=LAT2V_MODEL,revision=LAT2V_REV,
                mlx_source=MLX_REV,real_driving_samples=0,control_validated=False,
                runtime_ane_execution_verified=False)
    def save():
        (a.output/"language-probe-summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    save()
    try:
        weights=Path(snapshot_download(LAT2V_MODEL,revision=LAT2V_REV,
            allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"],
            ignore_patterns=["openpilot/**"]))
        if {x.name for x in weights.glob("*.safetensors")}!={"00000.safetensors","00001.safetensors"}:
            raise RuntimeError("Unexpected weight files")
        config=json.loads((weights/"config.json").read_text())
        if config.get("model_type")!="alpamayo2_edge" or config.get("quantization"):
            raise RuntimeError("Unexpected checkpoint config")
        model,_=load(str(weights),strict=True,trust_remote_code=False)
        mx.eval(model.parameters()); mx.synchronize()
        text=model.language_model.model
        layer=text.layers[0]
        dtype=layer.mlp.fc1.weight.dtype
        rng=np.random.default_rng(42)
        dim=int(layer.mlp.fc1.weight.shape[1])
        report.update(strict_load=True,layer_count=len(text.layers),
                      isolated_layer_index=0,hidden_size=dim,
                      activation=layer.mlp.hidden_act,operators=[])
        def evaluate(fn):
            z=fn(); mx.eval(z); return z
        for n in (128,512,1024):
            x=mx.array(rng.normal(0,0.1,(1,n,dim)).astype(np.float32)).astype(dtype)
            pos=mx.broadcast_to(mx.arange(n,dtype=mx.int32)[None,None,:],(3,1,n))
            cos,sin=text.rotary_emb(x,pos)
            # Single isolated causal attention, without KV cache or real prompts.
            mask=mx.where(mx.arange(n)[None,:]<=mx.arange(n)[:,None],0.0,-float("inf")).astype(dtype)[None,None,:,:]
            norm=layer.input_layernorm(x)
            mx.eval(x,cos,sin,mask,norm); mx.synchronize()
            funcs={"rmsnorm":lambda:layer.input_layernorm(x),
                   "attention_no_cache":lambda:layer.self_attn(norm,cos,sin,mask=mask,cache=None),
                   "mlp":lambda:layer.mlp(norm),
                   "whole_layer_no_cache":lambda:layer(x,cos,sin,mask=mask,cache=None)}
            row={"tokens":n}
            for name,fn in funcs.items():
                _,row[name]=timings(lambda:evaluate(fn),mx.synchronize)
            report["operators"].append(row)
            save()
        # Effective read+write bandwidth estimate for a simple elementwise array op.
        # This is not the physical DRAM bus bandwidth or hardware utilization.
        n=16*1024*1024
        arr=mx.ones((n,),dtype=mx.float32)
        mx.eval(arr); mx.synchronize()
        _,bw=timings(lambda:evaluate(lambda:arr+1),mx.synchronize)
        report["array_bandwidth_probe"]={**bw,"bytes_read_plus_written":n*4*2,
            "effective_gb_per_s":(n*4*2)/max(bw["p50_ms"],1e-9)/1e6}
        save()
        # Isolated MLP conversion only. Nothing is connected to the text stack.
        mlp=layer.mlp
        def linear(src):
            w=np.array(src.weight.astype(mx.float32),copy=True)
            l=torch.nn.Linear(w.shape[1],w.shape[0],bias=getattr(src,"bias",None) is not None)
            with torch.no_grad():
                l.weight.copy_(torch.from_numpy(w))
                if l.bias is not None:
                    l.bias.copy_(torch.from_numpy(np.array(src.bias.astype(mx.float32),copy=True)))
            return l
        class IsolatedMLP(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.fc1=linear(mlp.fc1); self.fc2=linear(mlp.fc2)
                self.act=mlp.hidden_act
            def forward(self,x):
                h=self.fc1(x)
                if self.act=="relu2": h=torch.relu(h).square()
                elif self.act=="silu": h=torch.nn.functional.silu(h)
                else: h=torch.nn.functional.gelu(h)
                return self.fc2(h)
        net=IsolatedMLP().eval().requires_grad_(False)
        example=rng.normal(0,0.1,(1,512,dim)).astype(np.float32)
        inp=mx.array(example).astype(dtype); mx.eval(inp)
        ref,mt=timings(lambda:evaluate(lambda:mlp(inp)),mx.synchronize)
        ref=np.array(ref.astype(mx.float32))
        with torch.no_grad():
            t=torch.from_numpy(example)
            torch_ref=net(t).numpy()
            traced=torch.jit.trace(net,t,check_trace=False)
        start=perf_counter()
        converted=ct.convert(traced,convert_to="mlprogram",
            inputs=[ct.TensorType(name="hidden",shape=example.shape,dtype=np.float32)],
            outputs=[ct.TensorType(name="features",dtype=np.float32)],
            minimum_deployment_target=ct.target.macOS13,
            compute_precision=ct.precision.FLOAT16,
            compute_units=ct.ComputeUnit.CPU_AND_NE)
        conversion_ms=(perf_counter()-start)*1000
        candidate,ctt=timings(lambda:converted.predict({"hidden":example})["features"],lambda:None)
        report["isolated_mlp_coreml"]={"tokens":512,"mlx":mt,"coreml":ctt,
            "conversion_ms":conversion_ms,"compute_units":"CPU_AND_NE",
            "torch_fp32_vs_mlx":error_metrics(ref,torch_ref),
            "coreml_fp16_vs_mlx":error_metrics(ref,candidate),
            "compute_plan":compute_plan_summary(converted,ct),
            "speedup":mt["p50_ms"]/max(ctt["p50_ms"],1e-9)}
        report["status"]="isolated_probe_completed"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
    finally:
        save()
        print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]!="isolated_probe_completed": raise SystemExit(1)

if __name__=="__main__": main()
