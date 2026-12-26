"""Paired BF16 audit. Non-road inputs, diagnostics only. No trajectory export."""
import json
import time
import numpy as np


def window(factory, step_us, index):
    # Each camera/exposure identity always gets the same pattern, regardless of
    # its slot in the five-frame input. Do not invent 8/10 overlap by shifting slots.
    sample = factory()
    sample["absolute_timestamps"] += step_us * index
    for image,camera,t in zip(sample["image_frames"], sample["camera_indices"],sample["absolute_timestamps"]):
        code = int(t)//1000 + int(camera)*16384
        for channel,plane in enumerate(image):
            offset = (code >> (8*channel)) & 255
            if channel == 0:
                plane[:] = (np.arange(plane.shape[1],dtype=np.uint16)+offset)%256
            elif channel == 1:
                plane[:] = (np.arange(plane.shape[0],dtype=np.uint16)[:,None]+offset)%256
            else:
                plane[:] = offset
    return sample


def identities(sample):
    return set(zip(map(int,sample["camera_indices"]), map(int,sample["absolute_timestamps"])))


def compare(a,b):
    def difference(x,y):
        if x.shape != y.shape or not x.size or not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("incompatible outputs")
        return float(np.max(np.abs(x.astype(np.float64)-y.astype(np.float64))))
    xyz = difference(a["xyz"],b["xyz"])
    rot = difference(a["rot"],b["rot"])
    ia, ib = a["ids"],b["ids"]
    first = None
    tokens = None
    if ia is not None and ib is not None:
        n = min(len(ia),len(ib))
        indices = np.flatnonzero(ia[:n]!=ib[:n])
        first = int(indices[0]) if indices.size else (n if len(ia)!=len(ib) else None)
        tokens = first is None
    return dict(max_abs_xyz_m=xyz, max_abs_rotation=rot, tokens_equal=tokens, first_token_difference=first,
                exact=xyz==0 and rot==0 and tokens is True)


def run(model, processor, mx, factory, sampler, validate, guard, output, metadata):
    def infer(sample,cached,speculative):
        guard()
        mx.synchronize()
        mx.reset_peak_memory()
        start = time.perf_counter()
        inputs = model.prepare_driving_inputs(sample,processor,nav_text="",use_vision_cache=cached)
        misses = inputs["tokenized_data"].get("image_cache_miss_indices")
        mx.synchronize()
        middle = time.perf_counter()
        pred, rot, _, extra = model.sample_trajectories(inputs,tokenizer=processor.tokenizer,
            num_traj_sets=1,num_traj_samples=1,prefill_step_size=512,
            speculative_cot=speculative, **sampler(True))
        mx.eval(pred,rot)
        mx.synchronize()
        end = time.perf_counter()
        xyz = validate(pred).astype(np.float32,copy=True)
        rotation = np.asarray(rot,dtype=np.float32).copy()
        if not np.isfinite(rotation).all():
            raise ValueError("nonfinite rotation")
        tokens = extra.get("generated_ids")
        ids = np.asarray(tokens).flatten() if tokens is not None else None
        if ids is not None:
            ids = ids[ids>=0]
            if not ids.size:
                ids = None
        stats = dict(total_ms=round((end-start)*1000,3),prepare_ms=round((middle-start)*1000,3),
                     sample_ms=round((end-middle)*1000,3),metal_peak=int(mx.get_peak_memory()),
                     cache_misses=len(misses) if misses is not None else None)
        return dict(xyz=xyz,rot=rotation,ids=ids,stats=stats)

    report = dict(**metadata, offline_only=True, synthetic=True, driving_qualified=False, intervals=[])
    for step_us in (100000,500000,1000000):
        modes = [("reference",False,False),("cached",True,False),("speculative",True,True)]
        results = {}
        for name,cache,spec in modes:
            model.clear_vision_cache()
            results[name] = [infer(window(factory,step_us,i),cache,spec) for i in range(4)]
        records = []
        for i in range(1,4):
            shared = len(identities(window(factory,step_us,i-1)) & identities(window(factory,step_us,i)))
            ref,cached,spec = [results[name][i] for name,_,_ in modes]
            record = dict(index=i, shared_with_previous=shared,
                          timings={k:v[i]["stats"] for k,v in results.items()},
                          cache_delta=compare(ref,cached), speculative_delta=compare(cached,spec))
            records.append(record)
        report["intervals"].append(dict(step_us=step_us, records=records,
            median_ms={k:float(np.median([v[i]["stats"]["total_ms"] for i in range(1,4)])) for k,v in results.items()}))
        print(step_us,report["intervals"][-1]["median_ms"],flush=True)
        (output/"rolling-audit.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    return report
