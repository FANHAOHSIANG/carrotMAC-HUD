"""Offline, isolated language-stack numerical and performance diagnostics.
Random hidden states only. No cameras, token generation, trajectories, model export,
vehicle communication, or changes to the loaded model's parameters.
"""
import argparse
import gc
import json
from pathlib import Path
import time
import numpy as np
from replay import offline_guard, LAT2V_MODEL, LAT2V_REV, MLX_REV
from coreml_vision_probe import error_metrics

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    offline_guard()
    import mlx.core as mx
    from mlx_vlm import load
    from mlx_vlm.models.cache import KVCache
    from huggingface_hub import snapshot_download
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(status="running",offline_only=True,random_hidden_states_only=True,
        real_driving_samples=0,driving_accuracy_validated=False,control_validated=False,
        live_integration=False,full_driving_model_inference=False,model=LAT2V_MODEL,
        revision=LAT2V_REV,mlx_source=MLX_REV,cases={})
    def save():
        (a.output/"mixed-language-summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    save()
    def sync():
        mx.synchronize()
    def to_np(x):
        return np.array(x.astype(mx.float32))
    def assess(fn,make_cache):
        times=[]
        for i in range(5):
            offline_guard()
            cache=make_cache()
            sync()
            t=time.perf_counter()
            z=fn(cache)
            mx.eval(z)
            if cache:
                mx.eval(*[v for c in cache for v in c.state])
            sync()
            times.append((time.perf_counter()-t)*1000)
            if not np.isfinite(to_np(z)).all(): raise ValueError("Nonfinite hidden state")
        return to_np(z),dict(cold_ms=times[0],warm_ms=times[1:],
            p50_ms=float(np.median(times[1:])),p95_ms=float(np.percentile(times[1:],95)))
    try:
        weights=Path(snapshot_download(LAT2V_MODEL,revision=LAT2V_REV,
            allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"],
            ignore_patterns=["openpilot/**"]))
        if {f.name for f in weights.glob("*.safetensors")}!={"00000.safetensors","00001.safetensors"}:
            raise ValueError("Unexpected checkpoint shards")
        cfg=json.loads((weights/"config.json").read_text())
        if cfg.get("model_type")!="alpamayo2_edge" or cfg.get("quantization"):
            raise ValueError("Unexpected checkpoint config")
        model,_=load(str(weights),strict=True,trust_remote_code=False)
        mx.eval(model.parameters()); sync()
        stack=model.language_model.model
        layers=stack.layers
        dim=int(layers[0].mlp.fc1.weight.shape[1])
        dtype=layers[0].mlp.fc1.weight.dtype
        if len(layers)!=28 or any(l.mlp.hidden_act!="relu2" for l in layers):
            raise ValueError("Unexpected language architecture")
        report.update(strict_load=True,layer_count=len(layers),hidden_size=dim,
                      activation="relu2",weight_dtype=str(dtype))
        rng=np.random.default_rng(42)
        def random_hidden(n):
            return mx.array(rng.normal(0,0.1,(1,n,dim)).astype(np.float32)).astype(dtype)
        def positions(n,offset=0):
            return mx.broadcast_to((mx.arange(n,dtype=mx.int32)+offset)[None,None,:],(3,1,n))
        def causal(n):
            r=mx.arange(n)
            return mx.where(r[None,:]<=r[:,None],0.0,-float("inf")).astype(dtype)[None,None,:,:]
        def relu2(x):
            r=mx.maximum(x,0)
            return r*r
        fused=mx.compile(relu2)
        def isolated(x,pos,mask,cache=None,compiled=False,packed=None,bits=8):
            cos,sin=stack.rotary_emb(x,pos)
            h=x
            for idx,l in enumerate(layers):
                c=cache[idx] if cache is not None else None
                h=h+l.self_attn(l.input_layernorm(h),cos,sin,mask=mask,cache=c)
                norm=l.post_attention_layernorm(h)
                if packed is None:
                    v=l.mlp.fc1(norm)
                    r=fused(v) if compiled else relu2(v)
                    y=l.mlp.fc2(r)
                else:
                    q1,q2=packed[idx]
                    v=mx.quantized_matmul(norm,*q1,transpose=True,group_size=64,bits=bits,mode="affine")
                    if getattr(l.mlp.fc1,"bias",None) is not None: v=v+l.mlp.fc1.bias
                    r=fused(v) if compiled else relu2(v)
                    y=mx.quantized_matmul(r,*q2,transpose=True,group_size=64,bits=bits,mode="affine")
                    if getattr(l.mlp.fc2,"bias",None) is not None: y=y+l.mlp.fc2.bias
                h=h+y
            return stack.norm(h)
        def variant(row,name,fn,cache_factory,ref,base):
            try:
                z,t=assess(fn,cache_factory)
                row[name]=dict(status="completed",**t,hidden_state_error=error_metrics(ref,z),
                    speedup_vs_bf16=base["p50_ms"]/max(t["p50_ms"],1e-9))
            except Exception as e:
                row[name]=dict(status="failed",error=f"{type(e).__name__}: {e}")
            save()
        for n in (128,512,1024):
            print("Prefill diagnostic",n,flush=True)
            x,pos,mask=random_hidden(n),positions(n),causal(n)
            mx.eval(x,pos,mask)
            ref,base=assess(lambda c:stack(inputs_embeds=x,position_ids=pos,mask=mask,cache=c),lambda:None)
            row=dict(tokens=n,scope="random_hidden_states_no_kv_cache",bf16=base)
            report["cases"][f"prefill_{n}"]=row
            variant(row,"manual_bf16",lambda c:isolated(x,pos,mask,c),lambda:None,ref,base)
            variant(row,"bf16_fused_relu2",lambda c:isolated(x,pos,mask,c,compiled=True),lambda:None,ref,base)
            del x,pos,mask,ref
            gc.collect(); mx.clear_cache()
        # Build one fixed prefix solely from random hidden states. Every
        # single-token trial starts from the same materialized prefix.
        print("Single-token hidden-state diagnostic",flush=True)
        prefix_n=1024
        x0,p0,m0=random_hidden(prefix_n),positions(prefix_n),causal(prefix_n)
        cache0=[KVCache() for _ in layers]
        z=stack(inputs_embeds=x0,position_ids=p0,mask=m0,cache=cache0)
        mx.eval(z,*[v for c in cache0 for v in c.state]); sync()
        prefix=[c.state for c in cache0]
        del z,x0,p0,m0,cache0
        def fresh_cache():
            cs=[KVCache() for _ in layers]
            for c,state in zip(cs,prefix):
                # Independent arrays with explicit capacity: no writes into
                # shared reference storage and no allocation in the timer.
                c.keys=mx.concatenate([state[0],mx.zeros((*state[0].shape[:2],256,state[0].shape[3]),dtype=state[0].dtype)],axis=2)
                c.values=mx.concatenate([state[1],mx.zeros((*state[1].shape[:2],256,state[1].shape[3]),dtype=state[1].dtype)],axis=2)
                c.offset=prefix_n
            mx.eval(*[v for c in cs for v in (c.keys,c.values)]); sync()
            return cs
        x,pos=random_hidden(1),positions(1,prefix_n)
        mx.eval(x,pos)
        ref,base=assess(lambda c:stack(inputs_embeds=x,position_ids=pos,mask=None,cache=c),fresh_cache)
        row=dict(tokens=1,prefix_tokens=prefix_n,scope="fixed_random_prefix_hidden_state_only",bf16=base)
        report["cases"]["single_token"]=row
        variant(row,"manual_bf16",lambda c:isolated(x,pos,None,c),fresh_cache,ref,base)
        variant(row,"bf16_fused_relu2",lambda c:isolated(x,pos,None,c,compiled=True),fresh_cache,ref,base)
        for bits in (8,4):
            offline_guard()
            name=f"int{bits}_mlp_fused"
            print("Isolated MLP weight format",bits,flush=True)
            packed=[]
            try:
                start=time.perf_counter()
                for l in layers:
                    q1=mx.quantize(l.mlp.fc1.weight,group_size=64,bits=bits,mode="affine")
                    q2=mx.quantize(l.mlp.fc2.weight,group_size=64,bits=bits,mode="affine")
                    mx.eval(*q1,*q2)
                    packed.append((q1,q2))
                sync()
                setup=(time.perf_counter()-start)*1000
                bytes_packed=sum(int(a.nbytes) for pair in packed for q in pair for a in q)
                variant(row,name,lambda c:isolated(x,pos,None,c,compiled=True,packed=packed,bits=bits),fresh_cache,ref,base)
                row[name]["temporary_packed_bytes"]=bytes_packed
                row[name]["setup_ms"]=setup
            except Exception as e:
                row[name]=dict(status="failed",error=f"{type(e).__name__}: {e}")
            finally:
                packed.clear()
                gc.collect(); mx.clear_cache()
                save()
        report["status"]="completed_with_variant_results"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
    finally:
        save()
        print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]=="failed": raise SystemExit(1)

if __name__=="__main__": main()
