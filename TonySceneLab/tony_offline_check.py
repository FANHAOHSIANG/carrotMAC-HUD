"""Offline YOLOX pair benchmark. No vehicle, live cache, network or control access."""
import argparse, hashlib, json, platform, time
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image

CLASSES = {0:'person',1:'bicycle',2:'car',3:'motorcycle',5:'bus',7:'truck'}
def iou(a,b):
    wh=np.maximum(0,np.minimum(a[2:],b[2:])-np.maximum(a[:2],b[:2]))
    inter=float(np.prod(wh)); union=float(np.prod(a[2:]-a[:2])+np.prod(b[2:]-b[:2])-inter)
    return inter/union if union>0 else 0.
def nms(rows):
    out=[]
    for r in sorted(rows,key=lambda r:-r[1]):
        if not any(r[0]==s[0] and iou(r[2],s[2])>.45 for s in out): out.append(r)
    return out

def prepare(path,size):
    im=Image.open(path).convert('RGB'); w,h=im.size; scale=min(size/w,size/h)
    p=np.full((size,size,3),114,dtype=np.uint8)
    rw,rh=max(1,int(w*scale)),max(1,int(h*scale))
    p[:rh,:rw]=np.asarray(im.resize((rw,rh),Image.Resampling.BILINEAR))[:,:,::-1]
    return np.ascontiguousarray(p.transpose(2,0,1)[None],dtype=np.float32),(w,h,scale)

def decode(raw,size,geometry,decoded=False):
    a=np.array(raw[0],dtype=np.float64,copy=True)
    if a.ndim!=2 or a.shape[1]!=85 or not np.isfinite(a).all(): raise ValueError('invalid output')
    if not decoded:
        grids=[]; strides=[]
        for s in (8,16,32):
            yy,xx=np.meshgrid(np.arange(size//s),np.arange(size//s),indexing='ij')
            grids.append(np.stack([xx,yy],-1).reshape(-1,2)); strides.extend([s]*xx.size)
        grid=np.concatenate(grids); stride=np.asarray(strides)[:,None]
        if len(a)!=len(grid): raise ValueError('unexpected YOLOX grid')
        a[:,:2]=(a[:,:2]+grid)*stride; a[:,2:4]=np.exp(np.clip(a[:,2:4],-20,20))*stride
    w,h,scale=geometry; rows=[]
    ids=np.argmax(a[:,5:],axis=1); scores=a[:,4]*a[np.arange(len(a)),5+ids]
    for i in np.flatnonzero((scores>=.3)&(scores<=1.0001)&np.isin(ids,list(CLASSES))):
        r=a[i]; c=int(ids[i]); score=float(scores[i])
        if c not in CLASSES or not .3<=score<=1.0001 or min(r[2:4])<=0: continue
        b=np.r_[r[:2]-r[2:4]/2,r[:2]+r[2:4]/2]/scale
        b=np.clip(b,0,[w,h,w,h])
        if b[2]>b[0] and b[3]>b[1]: rows.append((c,score,b))
    return nms(rows)

def compare(cpu,ml):
    unmatched=set(range(len(ml))); matches=[]
    for c,score,b in cpu:
        options=[(iou(b,ml[j][2]),j) for j in unmatched if c==ml[j][0]]
        if options:
            overlap,j=max(options)
            if overlap>=.5: unmatched.remove(j); matches.append(overlap)
    return {'cpu':len(cpu),'coreml':len(ml),'matched':len(matches),'min_matched_iou':min(matches,default=None),'agreement':len(matches)==len(cpu)==len(ml),'nonempty':bool(cpu or ml)}

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def selftest():
    b=np.array([0.,0.,10.,10.]); c=np.array([1.,1.,9.,9.]); d=np.array([20.,20.,30.,30.])
    assert iou(b,b)==1 and iou(b,d)==0
    assert len(nms([(2,.9,b),(2,.8,c),(0,.8,c)]))==2
    assert compare([(2,.9,b)],[(2,.8,c)])['agreement']
    assert not compare([(2,.9,b)],[(0,.8,c)])['agreement']
    assert not compare([],[])['nonempty']
    raw=np.zeros((1,3549,85)); raw[0,0,:5]=[5,5,2,2,.9]; raw[0,0,7]=.9
    assert len(decode(raw,416,(416,416,1)))==1
    raw[0,0,0]=np.nan
    try: decode(raw,416,(416,416,1))
    except ValueError: pass
    else: raise AssertionError('nonfinite accepted')
    print('7 synthetic assertions passed; no model or hardware validated')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--base',type=Path,default=Path.home()/'CarrotYOLOX-Test'); p.add_argument('--manifest',type=Path); p.add_argument('--seconds',type=int,default=30); p.add_argument('--decoded',action='store_true'); p.add_argument('--self-test',action='store_true'); p.add_argument('--out',type=Path,default=Path('tony-offline-report.json')); a=p.parse_args(); selftest()
    if a.self_test:return
    if not 1<=a.seconds<=300:p.error('seconds must be 1..300')
    import onnxruntime as ort
    if 'CoreMLExecutionProvider' not in ort.get_available_providers(): raise RuntimeError('Core ML unavailable')
    specs=[('road','yolox_s.onnx',640),('wide','yolox_nano.onnx',416)]
    if a.manifest:
        data=json.loads(a.manifest.read_text()); pairs=data['pairs']; root=a.manifest.resolve().parent
        if not isinstance(pairs,list) or not 1<=len(pairs)<=300:raise ValueError('1..300 pairs required')
        if data.get('timestamp_basis')!='shared_capture_clock':raise ValueError('shared capture clock required')
        for pair in pairs:
            r,w=pair['road_time_s'],pair['wide_time_s']
            if not np.isfinite([r,w]).all() or abs(r-w)>.05:raise ValueError('capture skew exceeds 50 ms')
        label='user_supplied_pairs_unverified_provenance'
    else:
        pairs=[{'road':str(a.base.resolve()/'test.jpg'),'wide':str(a.base.resolve()/'test.jpg')}]; root=Path('/'); label='same_static_image_synthetic_pair'
    sessions={}; hashes={}; checks=[]; times=[]; providers={}
    for cam,name,size in specs:
        path=a.base/name; hashes[name]=digest(path)
        cpu=ort.InferenceSession(str(path),providers=['CPUExecutionProvider'])
        opt=ort.SessionOptions(); opt.enable_profiling=True; opt.profile_file_prefix=str(a.out.resolve().with_suffix(''))+'-'+cam
        ml=ort.InferenceSession(str(path),sess_options=opt,providers=[('CoreMLExecutionProvider',{'ModelFormat':'MLProgram','MLComputeUnits':'ALL'}),'CPUExecutionProvider'])
        if 'CoreMLExecutionProvider' not in ml.get_providers():raise RuntimeError('Core ML session unavailable')
        sessions[cam]=(cpu,ml,size)
    def infer(pair,parity=False):
        row={}; start=time.perf_counter()
        for cam,_,size in specs:
            path=root/pair[cam]; cpu,ml,_=sessions[cam]; x,g=prepare(path,size)
            pred=ml.run(None,{ml.get_inputs()[0].name:x})[0]; out=decode(pred,size,g,a.decoded)
            if parity:
                ref=decode(cpu.run(None,{cpu.get_inputs()[0].name:x})[0],size,g,a.decoded)
                row[cam]={'image_sha256':digest(path),**compare(ref,out)}
        return row,(time.perf_counter()-start)*1000
    for pair in pairs:checks.append(infer(pair,True)[0])
    for _ in range(3):infer(pairs[0])
    start=time.perf_counter(); i=0
    while time.perf_counter()-start<a.seconds:
        _,ms=infer(pairs[i%len(pairs)]); times.append(ms); i+=1
    for cam,(_,ml,_) in sessions.items():
        profile=Path(ml.end_profiling()); events=json.loads(profile.read_text()); providers[cam]=dict(Counter(e.get('args',{}).get('provider') for e in events if e.get('args',{}).get('provider')))
    report={'profiled_timing':True,'actual_provider_events':providers,'mode':label,'hardware':platform.platform(),'machine':platform.machine(),'ort':ort.__version__,'model_sha256':hashes,'decoded':a.decoded,'pair_count':len(pairs),'checks':checks,'timed_pairs':len(times),'mean_ms':float(np.mean(times)),'p95_ms':float(np.percentile(times,95)),'pairs_per_second':1000/float(np.mean(times)),'not_validated':['cross_camera_dedup','metric_depth','occupancy','world_motion','Jetlink_concurrent_load','actual_EP_device_assignment','live_HUD','detection_ground_truth']}
    a.out.write_text(json.dumps(report,indent=2,allow_nan=False)); print(a.out.resolve()); print(json.dumps({k:v for k,v in report.items() if k!='checks'},indent=2))
if __name__=='__main__':main()
