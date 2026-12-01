"""Instrumentation for disconnected synthetic benchmarks only."""
from contextlib import ExitStack, contextmanager
from functools import wraps
from time import perf_counter
from unittest.mock import patch

@contextmanager
def stage_timers(model, mx, records):
    def install(stack, obj, name, label, evaluate=None):
        cls = type(obj)
        original = getattr(cls,name)
        @wraps(original)
        def wrapped(self,*args,**kwargs):
            if self is not obj:
                return original(self,*args,**kwargs)
            mx.synchronize()
            start = perf_counter()
            out = original(self,*args,**kwargs)
            if evaluate is not None:
                evaluate(out)
            mx.synchronize()
            records.setdefault(label,[]).append((perf_counter()-start)*1000)
            return out
        stack.enter_context(patch.object(cls,name,wrapped))
    with ExitStack() as stack:
        install(stack,model,"get_input_embeddings","multimodal_embeddings",
                lambda out: mx.eval(out.inputs_embeds,out.position_ids,out.rope_deltas))
        install(stack,model,"_encode_vision_with_cache","cached_vision",mx.eval)
        install(stack,model,"_chunked_prefill","language_prefill")
        install(stack,model,"_decode_and_diffuse_on_cache","decode_plus_expert")
        install(stack,model.expert,"sample_actions","expert",mx.eval)
        install(stack,model.expert.action_space,"action_to_traj","trajectory_conversion")
        yield

def summarize_stages(records):
    sums = {k:round(sum(v),2) for k,v in records.items()}
    if "decode_plus_expert" in sums and "expert" in sums:
        sums["decode_excluding_expert_estimate"] = round(max(0,sums["decode_plus_expert"]-sums["expert"]),2)
    return sums
