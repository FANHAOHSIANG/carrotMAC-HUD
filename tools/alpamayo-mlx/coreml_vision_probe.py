"""Disconnected, synthetic-only Core ML vision feasibility probe.
No vehicle interface, no trajectory output, no saved deployable model.
"""
import argparse
import gc
import json
from pathlib import Path
import time
import numpy as np
from replay import offline_guard, synthetic_input, LAT2V_MODEL, LAT2V_REV, MLX_REV

def error_metrics(reference, candidate):
    a,b = np.asarray(reference,dtype=np.float64),np.asarray(candidate,dtype=np.float64)
    if a.shape != b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Invalid feature output")
    delta = b-a
    norm = float(np.linalg.norm(a))
    denom = norm*float(np.linalg.norm(b))
    return dict(shape=list(a.shape), max_abs=float(np.max(np.abs(delta))),
                rmse=float(np.sqrt(np.mean(delta**2))),
                relative_l2=float(np.linalg.norm(delta)/max(norm,1e-12)),
                cosine=float(np.dot(a.ravel(),b.ravel())/max(denom,1e-12)))

def build_torch_vision(model, grid, mx, torch):
    nn = torch.nn
    F = nn.functional
    vision, projector = model.vision_tower, model.projector
    config = vision.config
    def tensor(a):
        return torch.from_numpy(np.array(a.astype(mx.float32),copy=True))
    def linear(src):
        w = tensor(src.weight)
        layer = nn.Linear(w.shape[1],w.shape[0],bias=getattr(src,"bias",None) is not None)
        with torch.no_grad():
            layer.weight.copy_(w)
            if layer.bias is not None: layer.bias.copy_(tensor(src.bias))
        return layer
    def norm(src, eps):
        w = tensor(src.weight)
        layer = nn.LayerNorm(w.shape[0],eps=eps)
        with torch.no_grad():
            layer.weight.copy_(w)
            layer.bias.copy_(tensor(src.bias))
        return layer
    class Block(nn.Module):
        def __init__(self, src):
            super().__init__()
            self.norm1 = norm(src.layer_norm1,config.layer_norm_eps)
            self.norm2 = norm(src.layer_norm2,config.layer_norm_eps)
            att = src.self_attn
            self.q,self.k,self.v,self.o = (linear(x) for x in (att.q_proj,att.k_proj,att.v_proj,att.out_proj))
            self.fc1,self.fc2 = linear(src.mlp.fc1),linear(src.mlp.fc2)
            self.heads,self.head_dim = att.num_heads,att.head_dim
            self.scale = float(att.scale)
            self.approx = "tanh" if src.mlp.hidden_act in ("gelu_pytorch_tanh","gelu_fast","gelu_new") else "none"
        def forward(self,x):
            n = x.shape[0]
            h = self.norm1(x)
            q = self.q(h).reshape(n,self.heads,self.head_dim).transpose(0,1)
            k = self.k(h).reshape(n,self.heads,self.head_dim).transpose(0,1)
            v = self.v(h).reshape(n,self.heads,self.head_dim).transpose(0,1)
            y = torch.softmax(torch.matmul(q,k.transpose(-1,-2))*self.scale,dim=-1)
            y = torch.matmul(y,v).transpose(0,1).reshape(n,self.heads*self.head_dim)
            x = x+self.o(y)
            return x+self.fc2(F.gelu(self.fc1(self.norm2(x)),approximate=self.approx))
    class FixedVision(nn.Module):
        def __init__(self):
            super().__init__()
            self.patch = linear(vision.embeddings.patch_embedding)
            self.register_buffer("pos",tensor(vision.embeddings.resize_positional_embeddings(grid)))
            self.blocks = nn.ModuleList([Block(x) for x in vision.encoder.layers])
            self.post = norm(vision.post_layernorm,config.layer_norm_eps)
            self.merge_norm = norm(projector.norm,1e-6)
            self.merge1,self.merge2 = linear(projector.linear_fc1),linear(projector.linear_fc2)
            self.merge_sq = int(projector.spatial_merge_size)**2
            self.hidden = int(projector.input_hidden_size)
        def forward(self,patches):
            x = self.patch(patches)+self.pos
            for block in self.blocks: x = block(x)
            x = self.post(x).reshape(-1,self.merge_sq,self.hidden)
            x = self.merge_norm(x).reshape(-1,self.merge_sq*self.hidden)
            return self.merge2(F.gelu(self.merge1(x),approximate="none"))
    return FixedVision().eval().requires_grad_(False)

def compute_plan_summary(converted,ct):
    from collections import Counter
    result = {"runtime_ane_execution_verified":False}
    try:
        result["available_devices"] = [type(d).__name__ for d in ct.models.MLModel.get_available_compute_devices()]
        plan = ct.models.compute_plan.MLComputePlan.load_from_path(
            path=converted.get_compiled_model_path(),compute_units=ct.ComputeUnit.CPU_AND_NE)
        preferred = Counter()
        supported = Counter()
        for op in plan.model_structure.program.functions["main"].block.operations:
            usage = plan.get_compute_device_usage_for_mlprogram_operation(op)
            if usage is None:
                preferred["unknown"] += 1
                continue
            preferred[type(usage.preferred_compute_device).__name__] += 1
            for d in usage.supported_compute_devices:
                supported[type(d).__name__] += 1
        result.update(status="estimated_plan",preferred_operation_counts=dict(preferred),
                      supported_operation_counts=dict(supported))
    except Exception as e:
        result.update(status="unavailable",error=f"{type(e).__name__}: {e}")
    return result

def compare_synthetic_outputs(model,processor,converted,grid_shape,mx):
    """Closed, synthetic-only A/B experiment; aggregate errors, not trajectory data."""
    from replay import sampler_options,result_xyz
    sample = synthetic_input()
    report = []
    for pattern in range(2):
        offline_guard()
        if pattern:
            sample["image_frames"] = np.ascontiguousarray(255-sample["image_frames"])
        outputs = {}
        for backend in ("mlx","coreml"):
            offline_guard()
            model.clear_vision_cache()
            model.clear_cot_history()
            start = time.perf_counter()
            data = model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=False)
            td = data["tokenized_data"]
            grids = np.asarray(td["image_grid_thw"],dtype=np.int64)
            pixels = np.asarray(td["pixel_values"],dtype=np.float32)
            if grids.shape != (10,3) or any(tuple(g)!=grid_shape for g in grids):
                raise ValueError("Unsupported synthetic grid; no fallback")
            n = int(np.prod(grid_shape))
            if len(pixels)!=len(grids)*n:
                raise ValueError("Unexpected patch count")
            if backend=="mlx":
                features = model.encode_vision(mx.array(pixels),mx.array(grids))
            else:
                vals = [converted.predict({"patches":np.ascontiguousarray(pixels[i*n:(i+1)*n])})["features"] for i in range(len(grids))]
                values = np.concatenate(vals,axis=0)
                expected=(len(grids)*n//(model.config.vision_config.spatial_merge_size**2),model.config.text_config.hidden_size)
                if values.shape!=expected or not np.isfinite(values).all():
                    raise ValueError("Invalid Core ML feature shape or values")
                features=mx.array(values).astype(model.vision_tower.post_layernorm.weight.dtype)
            mx.eval(features)
            mx.synchronize()
            vision_end = time.perf_counter()
            td["cached_image_features"] = features
            pred,rot,_,extra = model.sample_trajectories(data,tokenizer=processor.tokenizer,
                num_traj_sets=1,num_traj_samples=1,prefill_step_size=512,**sampler_options(True))
            mx.synchronize()
            xyz=result_xyz(pred)
            if not np.isfinite(np.asarray(rot)).all(): raise ValueError("Invalid rotation output")
            end=time.perf_counter()
            outputs[backend]=(np.asarray(xyz).copy(),np.asarray(rot).copy(),np.asarray(extra.get("generated_ids")).copy(),
                {"vision_and_preparation_ms":(vision_end-start)*1000,"remaining_ms":(end-vision_end)*1000,"total_ms":(end-start)*1000})
        ref,candidate=outputs["mlx"],outputs["coreml"]
        report.append(dict(pattern=pattern,mlx=ref[3],coreml=candidate[3],
            synthetic_position_error=error_metrics(ref[0],candidate[0]),
            synthetic_rotation_error=error_metrics(ref[1],candidate[1]),
            generated_ids_equal=bool(np.array_equal(ref[2],candidate[2]))))
    return report

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--offline-bench",action="store_true",required=True)
    p.add_argument("--compare-synthetic-outputs",action="store_true")
    p.add_argument("--rolling-overlap",action="store_true")
    p.add_argument("--fixed-shadow-ab",action="store_true")
    a = p.parse_args()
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
    weights = Path(snapshot_download(LAT2V_MODEL,revision=LAT2V_REV,
        allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"],
        ignore_patterns=["openpilot/**"]))
    if {p.name for p in weights.glob("*.safetensors")} != {"00000.safetensors","00001.safetensors"}:
        raise RuntimeError("Unexpected checkpoint shards")
    config = json.loads((weights/"config.json").read_text())
    if config.get("model_type") != "alpamayo2_edge" or config.get("quantization"):
        raise RuntimeError("Unexpected Lat2V configuration")
    model,processor = load(str(weights),strict=True,trust_remote_code=False)
    mx.eval(model.parameters())
    sample = synthetic_input()
    inputs = model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=False)["tokenized_data"]
    pixels = np.asarray(inputs["pixel_values"],dtype=np.float32)
    grids = np.asarray(inputs["image_grid_thw"],dtype=np.int64)
    if grids.shape != (10,3) or np.any(grids[:,0] != 1):
        raise RuntimeError("Unexpected per-frame grids")
    sizes = np.prod(grids,axis=1)
    if int(sizes.sum()) != len(pixels): raise RuntimeError("Patch count mismatch")
    offsets = np.concatenate(([0],np.cumsum(sizes)))
    report = dict(status="running",offline_only=True,synthetic_nonroad_input=True,
        model=LAT2V_MODEL,revision=LAT2V_REV,mlx_source=MLX_REV,
        torch_version=torch.__version__,coremltools_version=ct.__version__,
        real_driving_samples=0,driving_accuracy_tested=False,control_validated=False,
        ane_execution_verified=False,variants=[])
    def save():
        (a.output/"coreml-vision-summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    save()
    seen=set()
    for index in range(10):
        shape = tuple(int(x) for x in grids[index])
        if shape in seen: continue
        seen.add(shape)
        offline_guard()
        indices=[i for i in range(10) if tuple(grids[i])==shape][:2]
        grid=mx.array([list(shape)],dtype=mx.int64)
        row=dict(grid=list(shape),patches=int(sizes[index]),status="running")
        report["variants"].append(row)
        save()
        try:
            refs=[]; arrays=[]; mlx_times=[]
            for i in indices:
                x=np.ascontiguousarray(pixels[offsets[i]:offsets[i+1]])
                arrays.append(x)
                v=mx.array(x)
                model.encode_vision(v,grid); mx.synchronize()
                ts=[]
                for _ in range(3):
                    start=time.perf_counter()
                    z=model.encode_vision(v,grid); mx.eval(z); mx.synchronize()
                    ts.append((time.perf_counter()-start)*1000)
                refs.append(np.array(z.astype(mx.float32)))
                mlx_times.extend(ts)
            row["mlx_ms_median"]=float(np.median(mlx_times))
            print("Converting fixed vision grid",shape,flush=True)
            net=build_torch_vision(model,grid,mx,torch)
            example=torch.from_numpy(arrays[0])
            with torch.no_grad():
                row["torch_fp32_vs_mlx"]=[error_metrics(ref,net(torch.from_numpy(x)).numpy()) for ref,x in zip(refs,arrays)]
                traced=torch.jit.trace(net,example,check_trace=False)
            start=time.perf_counter()
            converted=ct.convert(traced,convert_to="mlprogram",
                inputs=[ct.TensorType(name="patches",shape=tuple(example.shape),dtype=np.float32)],
                outputs=[ct.TensorType(name="features",dtype=np.float32)],
                minimum_deployment_target=ct.target.macOS13,
                compute_precision=ct.precision.FLOAT16,
                compute_units=ct.ComputeUnit.CPU_AND_NE)
            row["conversion_ms"]=(time.perf_counter()-start)*1000
            times=[]; errors=[]
            for ref,x in zip(refs,arrays):
                offline_guard()
                converted.predict({"patches":x})
                for _ in range(3):
                    start=time.perf_counter()
                    out=converted.predict({"patches":x})["features"]
                    times.append((time.perf_counter()-start)*1000)
                errors.append(error_metrics(ref,out))
            row.update(status="feature_probe_passed",coreml_compute_units="CPU_AND_NE",
                coreml_ms_median=float(np.median(times)),coreml_fp16_vs_mlx=errors)
            row["feature_speedup"]=row["mlx_ms_median"]/max(row["coreml_ms_median"],1e-9)
            if a.compare_synthetic_outputs:
                row["compute_plan"]=compute_plan_summary(converted,ct)
                row["synthetic_output_comparison"]=compare_synthetic_outputs(model,processor,converted,shape,mx)
                row["synthetic_output_comparison_completed"]=True
            if a.rolling_overlap:
                from synthetic_overlap_probe import run_probe
                row["compute_plan"]=compute_plan_summary(converted,ct)
                row["rolling_overlap_probe"]=run_probe(model,processor,converted,shape,mx)
            if a.fixed_shadow_ab:
                from fixed_shadow_ab import run_fixed_ab
                def checkpoint(result):
                    row["fixed_shadow_ab"]=result
                    save()
                row["fixed_shadow_ab"]=run_fixed_ab(model,processor,converted,shape,mx,checkpoint)
                if row["fixed_shadow_ab"]["status"]!="completed":
                    raise RuntimeError("One or more fixed synthetic A/B variants failed; see report")
        except Exception as e:
            row.update(status="failed",error=f"{type(e).__name__}: {e}")
            print(row["error"],flush=True)
        finally:
            # No save/export of converted models. Scope objects to this probe.
            for name in ("converted","traced","net"):
                if name in locals():
                    if name=="converted": del converted
                    elif name=="traced": del traced
                    elif name=="net": del net
            gc.collect()
            mx.clear_cache()
            save()
    report["status"]="feature_probe_completed" if all(x["status"]=="feature_probe_passed" for x in report["variants"]) else "feature_probe_partial_or_failed"
    save()
    print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]!="feature_probe_completed": raise SystemExit(1)

if __name__=="__main__": main()
