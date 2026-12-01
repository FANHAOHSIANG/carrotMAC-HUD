"""Read-only synthetic prompt prefix audit. No trajectory or text generation,
cache reuse, real camera input, or vehicle communication.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from replay import offline_guard, synthetic_input, LAT2V_MODEL, LAT2V_REV, MLX_REV

def shared_prefix(a,b):
    a=np.asarray(a,dtype=bool); b=np.asarray(b,dtype=bool)
    if a.ndim!=1 or a.shape!=b.shape: raise ValueError("Expected equal-length masks")
    bad=np.flatnonzero(~(a & b))
    return int(bad[0]) if len(bad) else int(len(a))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    offline_guard()
    import mlx.core as mx
    from mlx_vlm import load
    from mlx_vlm.models.alpamayo2_edge.action_space import fuse_history_traj_tokens
    from huggingface_hub import snapshot_download
    if not mx.metal.is_available(): raise RuntimeError("Metal unavailable")
    mx.set_default_device(mx.gpu)
    args.output.mkdir(parents=True,exist_ok=False)
    report=dict(status="running",offline_only=True,real_driving_samples=0,
        model=LAT2V_MODEL,revision=LAT2V_REV,mlx_source=MLX_REV,
        scope="synthetic_prompt_input_identity_only",
        full_model_inference=False,cache_reused=False,
        driving_accuracy_validated=False,control_validated=False,live_integration=False,
        source_findings={
            "new_language_cache_per_sample_trajectories_call":True,
            "prefix_cache_reserve_is_capacity_not_persistent_reuse":True,
            "upstream_speculative_cot_exists":True,
            "speculative_decode_not_benchmarked_here":True,
            "no_vision_token_pruning_or_reasoning_bypass":True},
        comparisons=[])
    def save():
        (args.output/"prefix-scope-summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    save()
    try:
        root=Path(snapshot_download(LAT2V_MODEL,revision=LAT2V_REV,
            allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model","*.tiktoken"],
            ignore_patterns=["openpilot/**"]))
        if {x.name for x in root.glob("*.safetensors")}!={"00000.safetensors","00001.safetensors"}:
            raise ValueError("Unexpected checkpoint shards")
        cfg=json.loads((root/"config.json").read_text())
        if cfg.get("model_type")!="alpamayo2_edge" or cfg.get("quantization"):
            raise ValueError("Unexpected checkpoint config")
        model,processor=load(str(root),strict=True,trust_remote_code=False)
        mx.eval(model.parameters()); mx.synchronize()
        def prompt(sample,nav=""):
            offline_guard()
            model.clear_vision_cache()
            data=model.prepare_driving_inputs(sample,processor,nav_text=nav,use_vision_cache=False)
            td=data["tokenized_data"]
            raw=np.asarray(td["input_ids"],dtype=np.int64)
            if raw.ndim!=2 or raw.shape[0]!=1: raise ValueError("Expected one prompt")
            ids=raw
            if (raw==int(model.config.traj_ids["history_pad"])).any():
                xyz=np.asarray(data["ego_history_xyz"],dtype=np.float32)
                rot=np.asarray(data["ego_history_rot"],dtype=np.float32)
                if xyz.ndim==3: xyz=xyz[None,...]
                if rot.ndim==4: rot=rot[None,...]
                ids=np.asarray(fuse_history_traj_tokens(raw,xyz,rot,model.history_traj_tokenizer,model.config.traj_ids))
            mask=np.asarray(td.get("attention_mask") if td.get("attention_mask") is not None else np.ones_like(ids),dtype=np.int32)
            pixels=mx.array(np.asarray(td["pixel_values"]))
            grids=mx.array(np.asarray(td["image_grid_thw"],dtype=np.int64))
            emb=model.get_input_embeddings(mx.array(ids,dtype=mx.int32),pixel_values=pixels,
                image_grid_thw=grids,mask=mx.array(mask,dtype=mx.int32))
            mx.eval(emb.inputs_embeds,emb.position_ids);mx.synchronize()
            v=np.array(emb.inputs_embeds.astype(mx.float32))
            pos=np.array(emb.position_ids)
            if v.shape[:2]!=ids.shape or pos.shape[-1]!=ids.shape[1] or mask.shape!=ids.shape:
                raise ValueError("Unexpected prompt layout")
            if not np.isfinite(v).all(): raise ValueError("Nonfinite prompt features")
            return ids[0],mask[0],v[0],pos
        def compare(label,ref,other):
            n=min(len(ref[0]),len(other[0]))
            same_ids=ref[0][:n]==other[0][:n]
            same_mask=ref[1][:n]==other[1][:n]
            same_features=np.all(ref[2][:n]==other[2][:n],axis=-1)
            same_pos=np.all((ref[3][...,:n]==other[3][...,:n]).reshape(-1,n),axis=0)
            exact=shared_prefix(same_ids & same_mask,same_features & same_pos)
            report["comparisons"].append(dict(case=label,reference_tokens=len(ref[0]),
                comparison_tokens=len(other[0]),exact_contiguous_prefix_tokens=exact,
                exact_prefix_fraction_of_reference=exact/max(len(ref[0]),1),
                identical_token_ids_prefix=shared_prefix(same_ids,same_mask),
                identical_embedding_rows_total=int(same_features.sum()),
                caveat="Input equality is necessary, not proof of cache equivalence or latency improvement."))
            save()
        base=synthetic_input()
        ref=prompt(base)
        compare("identical_repeat",ref,prompt(base))
        modified=synthetic_input()
        modified["image_frames"]=np.ascontiguousarray(255-modified["image_frames"])
        compare("all_images_changed",ref,prompt(modified))
        shifted=synthetic_input()
        shifted["image_frames"][[4,9]]=255-shifted["image_frames"][[4,9]]
        compare("two_latest_images_changed",ref,prompt(shifted))
        compare("navigation_text_changed",ref,prompt(base,"Continue straight."))
        # Artificial slot shift: eight pixel arrays move to different positions.
        # This is not a physical 100 ms capture timeline (offsets are nonuniform).
        roll=synthetic_input()
        for start in (0,5):
            roll["image_frames"][start:start+4]=base["image_frames"][start+1:start+5]
            roll["image_frames"][start+4]=255-base["image_frames"][start+4]
        compare("eight_frames_shifted_to_other_slots",ref,prompt(roll))
        report.update(status="completed",strict_load=True)
    except Exception as e:
        report.update(status="failed",error=f"{type(e).__name__}: {e}")
    finally:
        save()
        print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]=="failed": raise SystemExit(1)

if __name__=="__main__": main()
