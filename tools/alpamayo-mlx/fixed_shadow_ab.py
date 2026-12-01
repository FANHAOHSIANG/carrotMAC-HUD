"""Fixed non-road synthetic A/B of existing upstream shadow decoder.
Reports aggregate numerical differences only; no real camera data, live interface,
trajectory export, or saved weights. Not a driving qualification.
"""
import gc
import time
import numpy as np
from replay import offline_guard, synthetic_input, sampler_options, result_xyz
from coreml_vision_probe import error_metrics

def run_fixed_ab(model, processor, converted, grid_shape, mx, checkpoint):
    offline_guard()
    results={"scope":"fixed_synthetic_inputs_cached_features_only",
        "real_driving_samples":0,"driving_accuracy_validated":False,
        "control_validated":False,"live_integration":False,
        "native_fp8_execution_verified":False,"prefill_step_size":1024,
        "decode_scope":"upstream shadow language model; all eligible linear/embedding layers, not MLP-only",
        "fusion_scope":"no new fusion override; earlier isolated fusion test is separate",
        "vision_features":[],"variants":{}}
    prepared=[]
    for pattern in range(2):
        offline_guard()
        sample=synthetic_input()
        if pattern:
            sample["image_frames"]=np.ascontiguousarray(255-sample["image_frames"])
        model.clear_vision_cache(); model.clear_cot_history()
        data=model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=False)
        td=data["tokenized_data"]
        grids=np.asarray(td["image_grid_thw"],dtype=np.int64)
        pixels=np.asarray(td["pixel_values"],dtype=np.float32)
        n=int(np.prod(grid_shape))
        if grids.shape!=(10,3) or any(tuple(g)!=grid_shape for g in grids) or len(pixels)!=10*n:
            raise ValueError("Unexpected synthetic grid")
        times={}
        t=time.perf_counter()
        f1=model.encode_vision(mx.array(pixels),mx.array(grids))
        mx.eval(f1);mx.synchronize()
        times["mlx_ms"]=(time.perf_counter()-t)*1000
        t=time.perf_counter()
        vals=np.concatenate([converted.predict({"patches":np.ascontiguousarray(pixels[i*n:(i+1)*n])})["features"] for i in range(10)],axis=0)
        f2=mx.array(vals).astype(f1.dtype)
        mx.eval(f2);mx.synchronize()
        times["coreml_ms"]=(time.perf_counter()-t)*1000
        results["vision_features"].append(dict(pattern=pattern,**times,
            feature_error=error_metrics(np.array(f1.astype(mx.float32)),np.array(f2.astype(mx.float32)))))
        prepared.append((sample,f1,f2))
    checkpoint(results)
    refs={}
    # Fixed ordering; report first run separately because compilation and memory
    # pressure may differ. Do not count feature generation or shadow setup in
    # cached-feature model timings.
    for label,bits,backend in (("mlx_bf16",0,"mlx"),("coreml_bf16",0,"coreml"),
                               ("coreml_shadow_int8",8,"coreml"),("coreml_shadow_int4",4,"coreml")):
        offline_guard()
        row={"status":"running","shadow_bits":bits or None,"vision_backend":backend,"patterns":[]}
        results["variants"][label]=row
        checkpoint(results)
        try:
            model.disable_hybrid_q4_decode()
            gc.collect();mx.clear_cache()
            mx.reset_peak_memory()
            start=time.perf_counter()
            if bits:
                model.enable_hybrid_q4_decode(bits=bits,group_size=64)
                mx.synchronize()
                import mlx.nn as nn
                shadow=model._decode_language_model
                modules=[m for _,m in shadow.named_modules() if isinstance(m,(nn.QuantizedLinear,nn.QuantizedEmbedding))]
                if not modules or any(m.bits!=bits for m in modules):
                    raise RuntimeError("Unexpected shadow precision")
                row["quantized_shadow_modules"]=len(modules)
            row["setup_ms"]=(time.perf_counter()-start)*1000
            row["setup_peak_metal_bytes"]=int(mx.get_peak_memory())
            mx.reset_peak_memory()
            for index,(sample,f1,f2) in enumerate(prepared):
                times=[]; differences=[]
                for i in range(4):
                    offline_guard()
                    model.clear_vision_cache(); model.clear_cot_history()
                    data=model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=False)
                    data["tokenized_data"]["cached_image_features"]=f1 if backend=="mlx" else f2
                    mx.synchronize()
                    t=time.perf_counter()
                    pred,rot,_,extra=model.sample_trajectories(data,tokenizer=processor.tokenizer,
                        num_traj_sets=1,num_traj_samples=1,prefill_step_size=1024,**sampler_options(True))
                    mx.synchronize()
                    times.append((time.perf_counter()-t)*1000)
                    xyz=np.asarray(result_xyz(pred)).copy()
                    rotation=np.asarray(rot).copy()
                    if not np.isfinite(rotation).all() or extra.get("generated_ids") is None:
                        raise ValueError("Invalid synthetic model result")
                    ids=np.asarray(extra["generated_ids"]).copy()
                    if label=="mlx_bf16" and i==0: refs[index]=(xyz,rotation,ids)
                    ref=refs[index]
                    differences.append(dict(position_error=error_metrics(ref[0],xyz),
                        rotation_error=error_metrics(ref[1],rotation),
                        generated_ids_equal=bool(np.array_equal(ref[2],ids))))
                row["patterns"].append(dict(pattern=index,cold_ms=times[0],warm_ms=times[1:],
                    warm_p50_ms=float(np.median(times[1:])),warm_p95_ms=float(np.percentile(times[1:],95)),
                    differences=differences))
                checkpoint(results)
            row["peak_metal_bytes"]=int(mx.get_peak_memory())
            row["status"]="completed"
        except Exception as e:
            row.update(status="failed",error=f"{type(e).__name__}: {e}")
        finally:
            model.disable_hybrid_q4_decode()
            gc.collect();mx.clear_cache()
            checkpoint(results)
        if label=="mlx_bf16" and row["status"]!="completed":
            break
    results["status"]="completed" if len(results["variants"])==4 and all(v["status"]=="completed" for v in results["variants"].values()) else "partial"
    results["recorded_replay"]="not_run_no_recorded_samples_in_this_probe"
    checkpoint(results)
    return results
