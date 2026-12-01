"""Independent synthetic vision cache and hardware overlap diagnostics.
No live input, no transport, no exported trajectories or model artifacts.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import time
import numpy as np
from replay import offline_guard, synthetic_input, sampler_options, result_xyz

def frame_key(patches,grid):
    a=np.ascontiguousarray(patches)
    return (tuple(grid),a.shape,a.dtype.str,hashlib.sha256(a.tobytes()).hexdigest())

def cache_features(frames,grid,encode,cache,capacity=64):
    if capacity < 10: raise ValueError("Cache capacity too small")
    outputs=[]; misses=0
    for frame in frames:
        key=frame_key(frame,grid)
        if key in cache:
            cache.move_to_end(key)
            z=cache[key]
        else:
            z=np.asarray(encode(frame)).copy()
            if not np.isfinite(z).all(): raise ValueError("Nonfinite feature")
            cache[key]=z
            misses+=1
            if len(cache)>capacity: cache.popitem(last=False)
        outputs.append(z)
    return np.concatenate(outputs,axis=0),misses

def run_probe(model,processor,converted,grid,mx):
    from coreml_vision_probe import error_metrics
    sample=synthetic_input()
    # The same synthetic frame bytes move within the fixed ten-image pack.
    # This is deliberately NOT a camera cadence or recorded timeline simulation.
    def prepare(s):
        data=model.prepare_driving_inputs(s,processor,nav_text="",use_vision_cache=False)
        td=data["tokenized_data"]
        grids=np.asarray(td["image_grid_thw"],dtype=np.int64)
        pixels=np.asarray(td["pixel_values"],dtype=np.float32)
        n=int(np.prod(grid))
        if grids.shape!=(10,3) or any(tuple(g)!=grid for g in grids) or len(pixels)!=10*n:
            raise ValueError("Unexpected fixed synthetic grids")
        return data,[np.ascontiguousarray(pixels[i*n:(i+1)*n]) for i in range(10)]
    expected=(int(np.prod(grid))//model.config.vision_config.spatial_merge_size**2,model.config.text_config.hidden_size)
    def encode(frame):
        z=np.asarray(converted.predict({"patches":frame})["features"])
        if z.shape!=expected or not np.isfinite(z).all(): raise ValueError("Invalid synthetic feature")
        return z
    cache=OrderedDict()
    rolling=[]
    prepared=[]
    for i in range(4):
        offline_guard()
        if i:
            old=sample["image_frames"]
            new_a=np.ascontiguousarray(np.roll(old[4],i+3,axis=2))
            new_b=np.ascontiguousarray(np.roll(old[9],i+7,axis=1))
            sample["image_frames"]=np.concatenate((old[1:5],new_a[None],old[6:10],new_b[None]),axis=0)
        t=time.perf_counter()
        data,frames=prepare(sample)
        prep_ms=(time.perf_counter()-t)*1000
        t=time.perf_counter()
        cold=np.concatenate([encode(f) for f in frames],axis=0)
        cold_ms=(time.perf_counter()-t)*1000
        t=time.perf_counter()
        cached,misses=cache_features(frames,grid,encode,cache)
        cached_ms=(time.perf_counter()-t)*1000
        rolling.append(dict(pack=i,cache_misses=misses,cache_hits=10-misses,
            preparation_ms=prep_ms,uncached_vision_ms=cold_ms,cached_vision_ms=cached_ms,
            feature_error=error_metrics(cold,cached)))
        prepared.append((data,frames,cold))
    # Measure overlap of independent offline workloads; no next-frame output
    # feeds into the concurrent GPU workload.
    data,frames,features=prepared[0]
    data["tokenized_data"]["cached_image_features"]=mx.array(features).astype(model.vision_tower.post_layernorm.weight.dtype)
    mx.eval(data["tokenized_data"]["cached_image_features"]); mx.synchronize()
    def gpu_work():
        model.clear_cot_history()
        t=time.perf_counter()
        pred,rot,_,_=model.sample_trajectories(data,tokenizer=processor.tokenizer,
             num_traj_sets=1,num_traj_samples=1,**sampler_options(True))
        mx.synchronize()
        result_xyz(pred)
        if not np.isfinite(np.asarray(rot)).all(): raise ValueError("Nonfinite synthetic rotations")
        return (time.perf_counter()-t)*1000
    def vision_work():
        t=time.perf_counter()
        for f in prepared[1][1][4:10:5]: encode(f)
        return (time.perf_counter()-t)*1000
    gpu_work(); vision_work()
    overlap=[]
    with ThreadPoolExecutor(max_workers=1) as pool:
        for i in range(3):
            offline_guard()
            for concurrent in ((False,True) if i%2==0 else (True,False)):
                t=time.perf_counter()
                if concurrent:
                    future=pool.submit(vision_work)
                    g=gpu_work(); v=future.result()
                else:
                    v=vision_work(); g=gpu_work()
                overlap.append(dict(trial=i,concurrent=concurrent,gpu_ms=g,vision_ms=v,
                    wall_ms=(time.perf_counter()-t)*1000))
    serial=float(np.median([x["wall_ms"] for x in overlap if not x["concurrent"]]))
    parallel=float(np.median([x["wall_ms"] for x in overlap if x["concurrent"]]))
    return dict(rolling=rolling,overlap=overlap,serial_median_ms=serial,parallel_median_ms=parallel,
        independent_workload_speedup=serial/parallel,real_driving_samples=0,
        runtime_ane_execution_verified=False,control_validated=False,
        rolling_scope="synthetic_fixed_pack_reuse_not_camera_cadence",
        overlap_scope="independent_synthetic_workloads_not_live_pipeline")
