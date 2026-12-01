"""Generic Metal arithmetic microbenchmark, with randomly generated tensors only.
No model weights, camera data, vehicle interfaces, or exported kernels.
"""
import argparse
import importlib.metadata
import json
import platform
import time
from pathlib import Path
import numpy as np

def error(a,b):
    a=np.asarray(a,dtype=np.float64)
    b=np.asarray(b,dtype=np.float64)
    if a.shape!=b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Invalid benchmark output")
    d=b-a
    return {"rmse":float(np.sqrt(np.mean(d*d))),
            "relative_l2":float(np.linalg.norm(d)/max(np.linalg.norm(a),1e-12)),
            "max_abs":float(np.max(np.abs(d)))}

def measure(mx,fn):
    start=time.perf_counter()
    out=fn(); mx.eval(out); mx.synchronize()
    cold=(time.perf_counter()-start)*1000
    times=[]
    for _ in range(7):
        mx.synchronize()
        start=time.perf_counter()
        out=fn(); mx.eval(out); mx.synchronize()
        times.append((time.perf_counter()-start)*1000)
    return out,{"cold_ms":cold,"warm_ms":times,
        "p50_ms":float(np.median(times)),"p95_ms":float(np.percentile(times,95))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    from replay import offline_guard
    offline_guard()
    import mlx.core as mx
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    a.output.mkdir(parents=True,exist_ok=False)
    report={"status":"running","scope":"generic_random_tensors_no_model",
        "mlx_version":importlib.metadata.version("mlx"),
        "machine":platform.machine(),"macos":platform.mac_ver()[0],
        "native_fp8_execution_verified":False,"matrices":[],"elementwise":[]}
    def save():
        (a.output/"metal-arithmetic-summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    save()
    rng=np.random.default_rng(42)
    def arr(shape,scale=1.0):
        return mx.array((rng.standard_normal(shape,dtype=np.float32)*scale).astype(np.float32))
    def to_np(x): return np.array(x.astype(mx.float32))
    def case(fn,ref,baseline):
        try:
            y,t=measure(mx,fn)
            return {"status":"completed",**t,"error":error(ref,to_np(y)),
                    "speedup_vs_baseline":baseline/max(t["p50_ms"],1e-9)}
        except Exception as e:
            return {"status":"unsupported_or_failed","error":f"{type(e).__name__}: {e}"}
    try:
        for k,n in ((2048,9216),(9216,2048)):
            offline_guard()
            w=arr((n,k),k**-0.5).astype(mx.bfloat16); mx.eval(w)
            for m in (1,128,512,1024):
                offline_guard()
                x=arr((m,k),0.1).astype(mx.bfloat16); mx.eval(x)
                ref,t=measure(mx,lambda:x@w.T)
                ref=to_np(ref)
                row={"shape_mkn":[m,k,n],"bf16":t,"variants":{}}
                report["matrices"].append(row)
                base=t["p50_ms"]
                xf=x.astype(mx.float16); wf=w.astype(mx.float16); mx.eval(xf,wf)
                row["variants"]["fp16"]=case(lambda:xf@wf.T,ref,base)
                for label,mode,bits,group in (("int8_affine","affine",8,64),("int4_affine","affine",4,64),
                                             ("mxfp8","mxfp8",8,32),("mxfp4","mxfp4",4,32)):
                    try:
                        q=mx.quantize(w,group_size=group,bits=bits,mode=mode)
                        mx.eval(*q); mx.synchronize()
                        result=case(lambda:mx.quantized_matmul(x,*q,transpose=True,group_size=group,bits=bits,mode=mode),ref,base)
                        result["packed_bytes"]=sum(int(z.nbytes) for z in q)
                        result["dense_bytes"]=int(w.nbytes)
                        row["variants"][label]=result
                    except Exception as e:
                        row["variants"][label]={"status":"unsupported_or_failed","error":f"{type(e).__name__}: {e}"}
                save()
        for m in (128,512,1024):
            offline_guard()
            x=arr((m,9216),0.1).astype(mx.bfloat16); mx.eval(x)
            def normal(a):
                r=mx.maximum(a,0)
                return r*r
            ref,t=measure(mx,lambda:normal(x)); ref=to_np(ref)
            row={"shape":[m,9216],"mlx_eager":t,"variants":{}}
            report["elementwise"].append(row)
            base=t["p50_ms"]
            try:
                compiled=mx.compile(normal)
                row["variants"]["mlx_compile"]=case(lambda:compiled(x),ref,base)
            except Exception as e:
                row["variants"]["mlx_compile"]={"status":"unsupported_or_failed","error":str(e)}
            try:
                kernel=mx.fast.metal_kernel(name="random_relu2_probe",
                    input_names=["x"],output_names=["out"],
                    source="""
                    uint i = thread_position_in_grid.x;
                    if (i < x_shape[0]) {
                        float r = max(float(x[i]), 0.0f);
                        out[i] = T(r * r);
                    }
                    """)
                flat=x.reshape(-1); mx.eval(flat)
                def custom():
                    return kernel(inputs=[flat],template=[("T",mx.bfloat16)],
                        grid=(flat.size,1,1),threadgroup=(256,1,1),
                        output_shapes=[flat.shape],output_dtypes=[flat.dtype])[0].reshape(x.shape)
                row["variants"]["metal_custom"]=case(custom,ref,base)
            except Exception as e:
                row["variants"]["metal_custom"]={"status":"unsupported_or_failed","error":str(e)}
            save()
        report["status"]="completed_with_variant_results"
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
    finally:
        save()
        print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]=="failed": raise SystemExit(1)

if __name__=="__main__": main()
