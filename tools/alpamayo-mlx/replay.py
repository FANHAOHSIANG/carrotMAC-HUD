"""Recorded-only Alpamayo 2 Edge MLX benchmark. No vehicle or JetLink interface."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time
import numpy as np

MODEL = "Safman/Alpamayo2-Edge-MLX-q4"
LAT2V_MODEL = "karelnagel/alpamayo2-edge-lat2v"
LAT2V_REV = "34c8c070b1557c8df79ebf3688ed0ff840f339a0"

def sampler_options(lat2v):
    if lat2v:
        return dict(reasoning_mode="adaptive", temperature=0.0, diffusion_steps=2, diffusion_temperature=0.0, seed=42)
    return dict(reasoning_mode="adaptive", temperature=.6, diffusion_steps=10, seed=42)
MLX_REV = "43893667449fd5cdc621a8c8da3624ce014f202f"
TONY_REV = "980a186d4b63d6f0a62ab2b487dbdfe3f2939127"
OFFSETS_US = np.array([-2000000, -1000000, -500000, -100000, 0])
FIELDS = {"image_frames", "camera_indices", "absolute_timestamps", "ego_history_xyz",
          "ego_history_rot", "query_us", "nav_text", "source_revision"}

def offline_guard():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("Apple Silicon macOS required for inference")
    for name in ("Jetlink", "CarrotMacHUD"):
        if subprocess.run(["/usr/bin/pgrep", "-ix", name], stdout=subprocess.DEVNULL).returncode != 1:
            raise RuntimeError("Quit Jetlink and HUD, disconnect C4 before replay")

def read_sample(path):
    if path.stat().st_size > 40 * 1024 * 1024:
        raise ValueError("Oversized NPZ")
    with np.load(path, allow_pickle=False) as src:
        if not FIELDS <= set(src.files):
            raise ValueError("Incomplete recorded sample")
        a = {k: src[k] for k in FIELDS}
        ground = src["ground_xyz"] if "ground_xyz" in src.files else None
    frames, cams, ts = (a[k] for k in ("image_frames","camera_indices","absolute_timestamps"))
    if frames.shape == (10,1,3,432,768):
        frames = frames[:,0]
    if frames.shape != (10,3,432,768) or frames.dtype != np.uint8:
        raise ValueError("Require ten calibrated RGB frames, not qcamera")
    if cams.dtype.kind not in "iu" or cams.shape != (10,) or not np.array_equal(cams, [1]*5+[6]*5):
        raise ValueError("Require camera IDs 1 and 6, five frames each")
    if a["query_us"].shape != () or a["query_us"].dtype.kind not in "iu":
        raise ValueError("Invalid query timestamp")
    query = int(a["query_us"])
    if query <= 2000000 or ts.dtype.kind not in "iu" or ts.shape != (10,):
        raise ValueError("Invalid exposure timestamps")
    ts = ts.astype(np.int64)
    for group in (ts[:5], ts[5:]):
        delta = group - query - OFFSETS_US
        if (group <= 0).any() or (np.diff(group) <= 0).any() or (group > query).any() or (delta < -150000).any() or (delta > 10000).any():
            raise ValueError("Noncausal, repeated or stale exposure")
    if ts[-1] != query:
        raise ValueError("Telephoto query must be the recorded anchor")
    xyz, rot = a["ego_history_xyz"], a["ego_history_rot"]
    if xyz.shape == (1,20,3): xyz = xyz[None]
    if rot.shape == (1,20,3,3): rot = rot[None]
    if xyz.shape != (1,1,20,3) or rot.shape != (1,1,20,3,3) or xyz.dtype.kind != "f" or rot.dtype.kind != "f":
        raise ValueError("Require twenty measured poses")
    if not np.isfinite(xyz).all() or not np.isfinite(rot).all() or not np.allclose(xyz[0,0,-1],0,atol=.01):
        raise ValueError("Invalid ego history")
    if not np.allclose(rot @ rot.swapaxes(-1,-2), np.eye(3), atol=.005) or not np.allclose(np.linalg.det(rot),1,atol=.005) or not np.allclose(rot[0,0,-1],np.eye(3),atol=.005):
        raise ValueError("Invalid rotation history")
    for key in ("nav_text","source_revision"):
        if a[key].shape != () or a[key].dtype.kind != "U":
            raise ValueError("Invalid sample metadata")
    if str(a["source_revision"]) != TONY_REV or len(str(a["nav_text"])) > 512:
        raise ValueError("Unrecognized export source or navigation")
    if ground is not None and (ground.shape != (15,3) or ground.dtype.kind != "f" or not np.isfinite(ground).all()):
        raise ValueError("Invalid reference trajectory")
    return dict(image_frames=frames, camera_indices=cams, absolute_timestamps=ts,
                ego_history_xyz=xyz.astype(np.float32), ego_history_rot=rot.astype(np.float32)), query, str(a["nav_text"]), ground

def result_xyz(pred):
    xyz = np.asarray(pred)
    if xyz.shape != (1,1,1,64,3) or not np.isfinite(xyz).all():
        raise ValueError("Expected finite 64-waypoint trajectory")
    return xyz[0,0,0]

def score(xyz, ground):
    if ground is None: return None
    err = xyz[:15] - ground
    return dict(ade_1_5s_m=float(np.linalg.norm(err[:,:2],axis=1).mean()),
                max_forward_m=float(np.abs(err[:,0]).max()),
                max_lateral_m=float(np.abs(err[:,1]).max()))

def synthetic_input():
    """Non-road test pattern for tensor/API checks only."""
    frames = np.empty((10,3,432,768), dtype=np.uint8)
    y = np.arange(432, dtype=np.uint16)[:,None]
    x = np.arange(768, dtype=np.uint16)[None,:]
    for i in range(10):
        frames[i,0] = (x + 17*i) % 256
        frames[i,1] = (y + 11*i) % 256
        frames[i,2] = (x + y + 29*i) % 256
    return dict(image_frames=frames, camera_indices=np.array([1]*5+[6]*5,dtype=np.int64),
                absolute_timestamps=np.tile(3000000 + OFFSETS_US,2).astype(np.int64),
                ego_history_xyz=np.zeros((1,1,20,3),dtype=np.float32),
                ego_history_rot=np.broadcast_to(np.eye(3,dtype=np.float32),(1,1,20,3,3)).copy())

def quantize_for_synthetic_benchmark(model, bits, mx):
    """Ephemeral quantization for disconnected non-road benchmarks only."""
    import mlx.nn as nn
    if bits not in (4, 8):
        raise ValueError("Expected Q4 or Q8")
    predicate = getattr(model, "quant_predicate", None)
    if not callable(predicate):
        raise RuntimeError("Missing architecture quantization predicate")
    excluded = ("vision_tower", "projector", "expert.action_in_proj", "expert.action_out_proj")
    def eligible(path, module):
        return (not path.startswith(excluded)
                and isinstance(module, (nn.Linear, nn.Embedding))
                and hasattr(module, "to_quantized")
                and module.weight.shape[-1] % 64 == 0
                and predicate(path, module))
    nn.quantize(model, group_size=64, bits=bits, mode="affine", class_predicate=eligible)
    mx.eval(model.parameters())
    mx.synchronize()
    layers = [(p,m) for p,m in model.named_modules()
              if isinstance(m,(nn.QuantizedLinear,nn.QuantizedEmbedding))]
    if not layers or any(p.startswith(excluded) or m.bits != bits for p,m in layers):
        raise RuntimeError("Unexpected quantization coverage")
    return len(layers)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--samples", type=Path)
    p.add_argument("--load-only", action="store_true", help="Strictly load and evaluate weights, without any camera or trajectory input")
    p.add_argument("--synthetic-smoke", action="store_true", help="Offline non-road tensor/API check; no trajectory values exported")
    p.add_argument("--rolling-audit", action="store_true")
    p.add_argument("--profile-stages", action="store_true")
    p.add_argument("--prefill-step-size", type=int, choices=[256,512,1024,2048], default=512)
    p.add_argument("--repeat-cache-probe", action="store_true")
    p.add_argument("--synthetic-speculative-probe", action="store_true", help="Offline identical synthetic patterns only; no live use")
    p.add_argument("--precision", choices=["bf16","q8","q4"], default="bf16")
    p.add_argument("--smoke-runs", type=int, choices=range(2,7), default=2)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--lat2v", action="store_true", help="Try original merged Lat2V BF16 checkpoint using strict MLX loading")
    p.add_argument("--revision", help="Hugging Face exact commit; first run resolves and records current SHA")
    p.add_argument("--max-samples", type=int, default=6)
    p.add_argument("--offline-bench", action="store_true", required=True)
    a = p.parse_args()
    offline_guard()
    if not 1 <= a.max_samples <= 60: p.error("max-samples must be 1..60")
    if sum((a.load_only, a.synthetic_smoke, a.samples is not None)) != 1:
        p.error("Choose exactly one of --load-only, --synthetic-smoke or --samples")
    if a.rolling_audit and (not a.synthetic_smoke or not a.lat2v or a.precision != "bf16" or
                            a.repeat_cache_probe or a.synthetic_speculative_probe or a.profile_stages or a.prefill_step_size != 512):
        p.error("Rolling audit requires isolated BF16 Lat2V synthetic inputs")
    if a.synthetic_smoke and not a.lat2v:
        p.error("--synthetic-smoke requires --lat2v")
    if a.prefill_step_size != 512 and not a.synthetic_smoke:
        p.error("Prefill sweep is restricted to disconnected synthetic tests")
    if (a.profile_stages or a.repeat_cache_probe) and not a.synthetic_smoke:
        p.error("Profiling and cache probe require disconnected synthetic test")
    if a.synthetic_speculative_probe and not (a.synthetic_smoke and a.repeat_cache_probe and a.precision=="bf16"):
        p.error("Speculative probe requires BF16 synthetic smoke with identical-frame cache probe")
    if a.precision != "bf16" and not a.synthetic_smoke:
        p.error("Quantized variants are restricted to disconnected synthetic tests")
    paths = sorted(a.samples.glob("*.npz"))[:a.max_samples] if a.samples is not None else []
    if a.samples is not None and not paths: p.error("No exported NPZ samples")
    for path in paths: read_sample(path)
    from huggingface_hub import HfApi, snapshot_download
    from mlx_vlm import load
    import mlx.core as mx
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    model_id = LAT2V_MODEL if a.lat2v else MODEL
    revision = a.revision or (LAT2V_REV if a.lat2v else HfApi().model_info(model_id).sha)
    if a.lat2v and revision != LAT2V_REV:
        raise ValueError("Lat2V revision must match the audited candidate pin")
    if not re.fullmatch(r"[0-9a-f]{40}", revision): raise ValueError("Expected exact weight revision")
    patterns = ["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"]
    weights = snapshot_download(model_id, revision=revision, allow_patterns=patterns, ignore_patterns=["openpilot/**"])
    if a.lat2v:
        checkpoint = Path(weights)
        if {p.name for p in checkpoint.glob("*.safetensors")} != {"00000.safetensors", "00001.safetensors"}:
            raise RuntimeError("Expected original two Lat2V BF16 shards; no fallback")
        config = json.loads((checkpoint/"config.json").read_text())
        if config.get("model_type") != "alpamayo2_edge" or config.get("quantization"):
            raise RuntimeError("Unexpected Lat2V model configuration; conversion must be reviewed")
    offline_guard()
    a.output.mkdir(parents=True, exist_ok=False)
    mx.reset_peak_memory()
    t = time.perf_counter()
    model, processor = load(weights, strict=True, trust_remote_code=False)
    mx.eval(model.parameters())
    mx.synchronize()
    load_ms = (time.perf_counter()-t)*1000
    if not hasattr(model,"prepare_driving_inputs") or not hasattr(model,"sample_trajectories"):
        raise RuntimeError("Incompatible MLX-VLA model")
    if a.rolling_audit:
        from rolling_audit import run
        run(model, processor, mx, synthetic_input, sampler_options, result_xyz, offline_guard, a.output,
            dict(model=model_id, revision=revision, mlx_source=MLX_REV, load_ms=load_ms))
        return
    if a.load_only:
        summary = dict(model=model_id, revision=revision, mlx_source=MLX_REV,
            status="weights_loaded", strict_load=True, load_ms=round(load_ms,2),
            peak_metal_bytes=int(mx.get_peak_memory()), device=platform.machine(),
            offline_only=True, inference_tested=False, samples=0)
        (a.output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
        print(json.dumps(summary,indent=2), flush=True)
        return
    if a.synthetic_smoke:
        offline_guard()
        mx.reset_peak_memory()
        quant_ms = 0.0
        quantized_layers = 0
        if a.precision != "bf16":
            start = time.perf_counter()
            quantized_layers = quantize_for_synthetic_benchmark(model,int(a.precision[1:]),mx)
            quant_ms = round((time.perf_counter()-start)*1000,2)
        conversion_peak = int(mx.get_peak_memory())
        mx.clear_cache()
        mx.reset_peak_memory()
        from contextlib import nullcontext
        from profile_stages import stage_timers, summarize_stages
        timings, preparation_ms, sampling_ms = [], [], []
        stages, cache_misses, generated_token_counts = [], [], []
        output_hashes = []
        speculative_stats = []
        if a.repeat_cache_probe:
            model.clear_vision_cache()
        for i in range(a.smoke_runs):
            offline_guard()
            sample = synthetic_input()
            start = time.perf_counter()
            inputs = model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=a.repeat_cache_probe)
            misses = inputs["tokenized_data"].get("image_cache_miss_indices")
            cache_misses.append(len(misses) if misses is not None else None)
            mx.synchronize()
            prepared = time.perf_counter()
            records = {}
            with stage_timers(model,mx,records) if a.profile_stages else nullcontext():
                pred, rotations, _, extra = model.sample_trajectories(inputs,tokenizer=processor.tokenizer,
                    num_traj_sets=1,num_traj_samples=1,prefill_step_size=a.prefill_step_size,
                    speculative_cot=a.synthetic_speculative_probe, **sampler_options(True))
            stages.append(summarize_stages(records))
            ids = extra.get("generated_ids")
            stats=extra.get("spec_stats") or {}
            speculative_stats.append({k:int(stats[k]) for k in ("total_tokens","forward_passes","accepted_draft_tokens") if k in stats})
            generated_token_counts.append(int(np.sum(np.asarray(ids)>=0)) if ids is not None else None)
            mx.synchronize()
            result_xyz(pred)
            if not np.isfinite(np.asarray(rotations)).all():
                raise ValueError("Nonfinite rotations")
            end = time.perf_counter()
            # Exact hash only, not a road-accuracy or numerical-tolerance check.
            output_hashes.append(hashlib.sha256(np.asarray(pred,dtype="<f4").tobytes()+np.asarray(rotations,dtype="<f4").tobytes()).hexdigest())
            preparation_ms.append(round((prepared-start)*1000,2))
            sampling_ms.append(round((end-prepared)*1000,2))
            timings.append(round((end-start)*1000,2))
            print("Synthetic tensor check",i+1,timings[-1],"ms",flush=True)
        summary = dict(model=model_id,revision=revision,mlx_source=MLX_REV,
            status="synthetic_smoke_passed", strict_load=True, offline_only=True,
            synthetic_nonroad_input=True, inference_tested=True, real_driving_samples=0,
            driving_accuracy_tested=False, control_validated=False,
            output_shape=[1,1,1,64,3], load_ms=round(load_ms,2),
            precision=a.precision, quantized_layers=quantized_layers, quantization_ms=quant_ms,
            conversion_peak_metal_bytes=conversion_peak, vision_cache=a.repeat_cache_probe,
            cache_probe="identical_nonroad_frames_upper_bound_only" if a.repeat_cache_probe else None,
            cache_miss_counts=cache_misses, stage_profiling=a.profile_stages,
            stage_ms=stages, generated_token_counts=generated_token_counts,
            prefill_step_size=a.prefill_step_size, synthetic_output_sha256=output_hashes,
            speculative_cot=a.synthetic_speculative_probe, speculative_stats=speculative_stats,
            inference_ms=timings, preparation_ms=preparation_ms, sampling_ms=sampling_ms,
            warm_p50_ms=float(np.median(timings[1:])), warm_p95_ms=float(np.percentile(timings[1:],95)),
            peak_metal_bytes=int(mx.get_peak_memory()),device=platform.machine())
        (a.output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
        print(json.dumps(summary,indent=2),flush=True)
        return
    metrics = []
    with (a.output/"results.jsonl").open("x",encoding="utf-8") as f:
        for path in paths:
            offline_guard()
            sample, query, nav, ground = read_sample(path)
            mx.reset_peak_memory()
            start = time.perf_counter()
            # No pruning, nominal fast path, or altered diffusion in baseline.
            inputs = model.prepare_driving_inputs(sample,processor,nav_text=nav,use_vision_cache=True)
            pred, rotations, _, extra = model.sample_trajectories(inputs,tokenizer=processor.tokenizer,
                num_traj_sets=1,num_traj_samples=1, **sampler_options(a.lat2v))
            mx.synchronize()
            xyz = result_xyz(pred)
            elapsed = (time.perf_counter()-start)*1000
            record = dict(sample=path.name,query_us=query,model=model_id,revision=revision,mlx_source=MLX_REV,
                source_revision=TONY_REV,mode="offline_lat2v_bf16_candidate" if a.lat2v else "offline_public_q4_baseline",navigation=nav,
                sampler=sampler_options(a.lat2v),
                trajectory_xyz=xyz.tolist(),reasoning=str(extra["cot"][0,0,0]),
                inference_ms=round(elapsed,2),peak_metal_bytes=mx.get_peak_memory(),
                measured_reference=score(xyz,ground))
            f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n"); f.flush()
            metrics.append(elapsed)
            print(path.name, round(elapsed,2),"ms",flush=True)
    summary = dict(model=model_id,revision=revision,mlx_source=MLX_REV,samples=len(metrics),
        sampler=sampler_options(a.lat2v),strict_load=True,
        load_ms=round(load_ms,2),p50_ms=float(np.percentile(metrics,50)),p95_ms=float(np.percentile(metrics,95)),
        sequential_hz=1000/float(np.mean(metrics)),device=platform.machine(),offline_only=True)
    (a.output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))

if __name__ == "__main__":
    main()
