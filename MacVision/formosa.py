"""Optional M4 display inference. Based on FormosaPilot cb020100, see FORMOSA-NOTICE.md."""
import base64
import hashlib
import json
import math
from pathlib import Path
import time
import numpy as np

from scene_cells import pack_surface

STATE = Path.home() / "Library/Application Support/CarrotMacVision"
MODEL = "formosa-front-occupancy-v1.onnx"
SHA = "d477bac0f82ace6c8663b222d2c0c00987906a6939f545a5fdf60ef81138b787"
OPTIONS = dict(gpu=True, objects=True, dual=False, occupancy=False, mac=True, c4=True)


def settings():
    try:
        cfg = json.loads((STATE/"vision-web-v1.json").read_text())
        return {k: cfg[k] if type(cfg.get(k)) is bool else v for k, v in OPTIONS.items()}
    except (OSError, ValueError, AttributeError):
        return OPTIONS.copy()


def session(path, gpu, log):
    import onnxruntime as ort
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    cpu = "CPUExecutionProvider"
    if gpu and "CoreMLExecutionProvider" in ort.get_available_providers():
        try:
            model = ort.InferenceSession(str(path), options, providers=[
                ("CoreMLExecutionProvider", {"MLComputeUnits":"CPUAndGPU", "ModelFormat":"MLProgram",
                                             "RequireStaticInputShapes":"1"}), cpu])
            log(f"{Path(path).name} providers={model.get_providers()} (CPU fallback allowed)")
            return model
        except Exception as error:
            log(f"CoreML unavailable: {error}")
    log(f"{Path(path).name} CPU")
    return ort.InferenceSession(str(path), options, providers=[cpu])


def rotation(angles):
    r, p, h = angles
    cr, cp, ch = map(math.cos, angles)
    sr, sp, sh = map(math.sin, angles)
    return np.array([[ch*cp, ch*sp*sr-sh*cr, ch*sp*cr+sh*sr],
                     [sh*cp, sh*sp*sr+ch*cr, sh*sp*cr-ch*sr], [-sp,cp*sr,cp*cr]])


def lens(values, wide=False):
    if not isinstance(values, list) or len(values) != (10 if wide else 7):
        raise ValueError("missing calibration")
    if not all(type(x) in (int,float) and math.isfinite(x) for x in values):
        raise ValueError("invalid camera")
    w, h, f, height, *angles = values
    if not (0 < min(w,h,f) and max(w,h,f) <= 10000 and .5 <= height <= 3 and max(map(abs,angles)) <= 1):
        raise ValueError("invalid calibration")
    matrix = rotation(angles[:3])
    if wide:
        matrix = rotation(angles[3:]) @ matrix
    return w, h, f, height, matrix


def wide_frame(cameras, key, sent, geometry):
    wide = cameras.get("wide")
    if not wide or key[2] != "capture" or not geometry.get("wide") or not geometry.get("road"):
        return None
    stamp = wide.get("capture_time")
    if type(stamp) not in (float,int) or not (0 <= sent-stamp < .4 and abs(stamp-key[1]) <= .080000001):
        return None
    try:
        return base64.b64decode(wide["jpeg"], validate=True), stamp-key[1]
    except (TypeError, ValueError, KeyError):
        return None


def project_wide(objects, values):
    w,h,f,height,matrix = lens(values, True)
    result = []
    for kind,u,v,bw,bh in objects[:32]:
        x, y = (u-.5)*w/f, (v-.5)*h/f
        if math.hypot(x,y) > .6 or not (bw/2 < u < 1-bw/2 and .02 < v < .98):
            continue
        front, right, down = matrix.T @ [1,x,y]
        if down <= .01:
            continue
        forward, lateral = float(height*front/down), float(height*right/down)
        if 1 < forward < 60 and abs(lateral) < 12:
            result.append([kind, lateral, forward])
    return result


def prepare(image, values):
    from PIL import Image
    w,h,f,_,_ = lens(values)
    half_x, half_y = .34*f/w, .34*126/224*f/h
    if max(half_x,half_y) > .5:
        raise ValueError("unsupported ROAD crop")
    ih, iw = image.shape[:2]
    box = ((.5-half_x)*iw, (.5-half_y)*ih, (.5+half_x)*iw, (.5+half_y)*ih)
    pixels = Image.fromarray(image[:,:,::-1]).resize((224,126),Image.Resampling.BILINEAR,box=box)
    rgb = (np.asarray(pixels)/255 - [.485,.456,.406])/[.229,.224,.225]
    return np.ascontiguousarray(rgb.transpose(2,0,1)[None], dtype=np.float32)


def surfaces(occupied, free, values):
    _,_,_,height,matrix = lens(values)
    # The pinned graph subtracts two sigmoid outputs. ORT can emit -2**-23
    # for empty cells. Only accept one float32 epsilon at the boundaries.
    epsilon = float(np.finfo(np.float32).eps)
    for array in (occupied, free):
        if (array.shape != (1,43,36,64) or array.dtype != np.float32
                or not np.all((array >= -epsilon) & (array <= 1. + epsilon))):
            raise ValueError("invalid occupancy probabilities")
    occ, free = np.clip(occupied[0], 0., 1.), np.clip(free[0], 0., 1.)
    peak = occ.argmax(axis=0)
    weight = occ.max(axis=0)
    row,col = np.indices(peak.shape)
    x = ((col+.5)/32-1)*.34
    y = ((row+.5)/18-1)*.34*126/224
    rays = np.stack([np.ones_like(x),x,y],axis=-1) @ matrix
    points = rays*(peak+2.5)[...,None]
    points[:,:,2] = height-points[:,:,2]
    forward,right,z = points.transpose(2,0,1)
    visible = (forward>=2)&(forward<=45)&(abs(right)<=17)&(z>=-.65)&(z<=6)
    good = visible & (weight>=.22) & (z>=-.5)
    grid = np.floor(np.stack([right[good],forward[good],z[good]+.5],axis=1)).astype(int)
    # Limit overdraw and packet size. Retain raised surfaces and distribute ground samples.
    unique = sorted(set(map(tuple, grid.tolist())), key=lambda c:(c[2]==0,c[1],abs(c[0])))
    cells = unique[:72]
    if len(unique)>72:
        raised = [c for c in unique if c[2]][:56]
        ground = [c for c in unique if not c[2]]
        n = min(len(ground),72-len(raised))
        cells = raised + [ground[i*len(ground)//n] for i in range(n)]
    spans = []
    unsure = visible & (weight>=.065)&(weight<.22)&(z>=.5)&(col%4==2)&(row%4==2)&(free[0]>=.75)
    for r,c in np.argwhere(unsure):
        a,b = (np.flatnonzero(free[:,r,c]<=q) for q in (.75,.25))
        if not a.size or not b.size or not 0 <= b[0]-a[0] < 8:
            continue
        line = []
        for depth in (2+a[0],3+b[0]):
            d,l,h = rays[r,c]*depth
            if 2 <= d <= 45 and abs(l)<=17 and -.65<=height-h<=6:
                line.extend((l,d,height-h))
        if len(line)==6:
            spans.append(line)
        if len(spans)==8:
            break
    return pack_surface(cells,spans) if cells or spans else ""


class Occupancy:
    def __init__(self, gpu, log):
        path = STATE/MODEL
        if path.stat().st_size != 35939304 or hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
            raise ValueError("occupancy model hash")
        self.session = session(path,gpu,log)
        self.gpu, self.log = gpu, log

    def run(self, image, geometry):
        data = {"rgb":prepare(image,geometry)}
        try:
            outputs = self.session.run(["occupied","visible_free"],data)
        except Exception:
            if not self.gpu:
                raise
            self.gpu = False
            self.session = session(STATE/MODEL,False,self.log)
            outputs = self.session.run(["occupied","visible_free"],data)
        return surfaces(*outputs,geometry)
