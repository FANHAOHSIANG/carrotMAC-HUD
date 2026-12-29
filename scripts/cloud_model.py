"""Offline openpilot image-to-plan benchmark. No vehicle, controller, or external telemetry."""
import base64
import hashlib
import io
import json
import math
import os
import pickle
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from opgta6.sim import Course, Renderer, SimWorld, WorldConfig

variant, backend = sys.argv[1:]
out = Path('../results')
out.mkdir(exist_ok=True)
model = Path('drive.onnx')
expected = {'small':'962396e7909556af6a9c7bfb7ad6db01a8d2c8da0760379eb71efda004cb3548',
            'springbok':'833d8f965c5db6dcfdf4ef6a5ac29e1470283b3e10bb6c0fd9094c3cca5b6432'}
with model.open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest() == expected[variant]
print('Verified',variant,expected[variant],backend,flush=True)

class Slices(pickle.Unpickler):
    def find_class(self, module, name):
        if (module,name) in (('builtins','slice'),('__builtin__','slice')):
            return slice
        raise ValueError((module,name))

def get_plan(meta):
    slices = Slices(io.BytesIO(base64.b64decode(meta['output_slices']))).load()
    print('plan layout',slices['plan'], flush=True)
    return slices['plan']

if backend == 'cpu':
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider'])
    print(ort.__version__,session.get_providers(),flush=True)
    names = [n.name for n in session.get_outputs()]
    print('Inputs',[(n.name,n.shape,n.type) for n in session.get_inputs()], 'Outputs',names,flush=True)
    types = {'float':'float32','double':'float64'}
    specs = {n.name:(n.shape,types.get(n.type[7:-1],n.type[7:-1])) for n in session.get_inputs()}
    plan = get_plan(session.get_modelmeta().custom_metadata_map)
    def run(feed):
        return dict(zip(names,session.run(None,feed)))
else:
    from tinygrad import Tensor, TinyJit, Device
    from tinygrad.dtype import _to_np_dtype
    from tinygrad.nn.onnx import OnnxRunner
    from examples.openpilot.compile_onnx import onnx_metadata
    assert Device.DEFAULT == 'METAL'
    runner = OnnxRunner(model)
    meta, outputs = onnx_metadata(model)
    names = list(outputs)
    specs = {k:(v.shape,np.dtype(_to_np_dtype(v.dtype))) for k,v in runner.graph_inputs.items()}
    print('METAL inputs',specs,'outputs',names,flush=True)
    plan = get_plan(meta)
    @TinyJit
    def jit(**args):
        result = runner(args)
        Tensor.realize(*result.values())
        return tuple(result[k] for k in names)
    def run(feed):
        inputs = {k:Tensor(v.copy(),device='METAL').realize() for k,v in feed.items()}
        return {k:t.numpy().copy() for k,t in zip(names,jit(**inputs))}

pairs = {k:'next_'+k for k in specs if 'next_'+k in names}
assert pairs and {'new_img','desire','action_t','traffic_convention'} == set(specs)-set(pairs), specs
course = Course.default()
camera = 'hood:h=1.22,hfov=86'
render = Renderer(course,1280,720,camera,seed=42)
f = 640/math.tan(math.radians(43))
def view(image,fx,cy):
    matrix = np.array([[fx/f,0,256-640*fx/f],[0,fx/f,cy-360*fx/f]],np.float32)
    rgb = cv2.warpAffine(image,matrix,(512,256))
    yuv = cv2.cvtColor(rgb,cv2.COLOR_BGR2YUV_I420)
    y = yuv[:256]
    u,v = yuv[256:].reshape(2,128,256)
    return np.stack((y[::2,::2],y[1::2,::2],y[::2,1::2],y[1::2,1::2],u,v))

times, report = [], {}
for label,curvature in [('straight',0.),('left',1/300),('right',-1/300)]:
    seg = next(s for s in course.segments if math.isclose(s.curvature,curvature) and s.length>70)
    world = SimWorld(course,config=WorldConfig(seed=42,npc_count=6,start_s=seg.s0+5,start_speed=12.,camera=camera))
    feed = {k:np.zeros(shape,dtype) for k,(shape,dtype) in specs.items()}
    feed['traffic_convention'].flat[:]=[1,0]
    feed['action_t'].flat[:]=[.25,.35]
    paths = []
    for i in range(40):
        if i:
            for tick in range(6):
                world.step(1/120,0.,0.,0.)
        image = render.render(world.render_view())
        if i in (0,39):
            assert cv2.imwrite(str(out/f'{label}-{i}.png'), image)
        frame = np.stack((view(image,910,47.6),view(image,455,151.8)))
        feed['new_img'][...] = frame.reshape(feed['new_img'].shape)
        t = time.perf_counter()
        pred = run(feed)
        elapsed = 1000*(time.perf_counter()-t)
        if i>=8:
            times.append(elapsed)
        if i==0:
            print('First frame',label,elapsed,flush=True)
        for k,v in pairs.items():
            feed[k]=pred[v]
        raw = pred['outputs'].reshape(-1)[plan]
        assert raw.size==990 and np.isfinite(raw).all()
        paths.append(raw[:495].reshape(33,15)[:,:3].tolist())
    assert not np.allclose(paths[0],paths[-1])
    np.save(out/f'{label}.npy',np.array(paths,dtype=np.float32))
    x,y,z=np.array(paths[-1]).T
    report[label]=dict(x3_m=float(np.interp(3,10*(np.arange(33)/32)**2,x)),
                       y3_m=float(np.interp(3,10*(np.arange(33)/32)**2,y)))
    print('SCENE',label,report[label],flush=True)
stats=dict(model=variant,sha256=expected[variant],backend=backend,frames=120,sampled=len(times),
           p50_ms=float(np.median(times)),p95_ms=float(np.percentile(times,95)),
           mean_ms=float(np.mean(times)),under_50ms=sum(t<=50 for t in times),scenes=report)
print('MODEL_RESULT',json.dumps(stats,allow_nan=False),flush=True)
(out/'metrics.json').write_text(json.dumps(stats,indent=2,allow_nan=False))
with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
    print(f'### {variant} / {backend} • synthetic open-loop\n',file=f)
    print(f"120 frames, 96 timed, median {stats['p50_ms']:.2f} ms, p95 {stats['p95_ms']:.2f} ms, {stats['under_50ms']}/96 within 50 ms.",file=f)
    print('Includes host state transfers. Excludes rendering and camera warp. No controller or real vehicle.',file=f)
