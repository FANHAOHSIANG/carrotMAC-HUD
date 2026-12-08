"""Offline encoder comparison from uncompressed native frames; no device I/O."""
import json
import math
from pathlib import Path
import subprocess
import time
import numpy as np
from PIL import Image


def benchmark(frames, out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    assert frames and all(f.size==frames[0].size for f in frames)
    # Same portrait upload and GOP=1 baseline family used by the Mac helper.
    width,height=frames[0].size
    assert width%2==height%2==0
    rotated=[f.convert("RGB").transpose(Image.Transpose.ROTATE_270) for f in frames]
    raw=b"".join(f.tobytes() for f in rotated)
    expected=np.frombuffer(raw,dtype=np.uint8).reshape(len(frames),width,height,3)
    results=[]
    for label,preset,bitrate in (("current","ultrafast","2333k"),("4m","veryfast","4M"),("6m","veryfast","6M")):
        path=out/f"ar-encoder-{label}.h264"
        cmd=["ffmpeg","-y","-hide_banner","-loglevel","error","-f","rawvideo",
             "-pix_fmt","rgb24","-s:v",f"{height}x{width}","-framerate","10","-i","pipe:0",
             "-an","-c:v","libx264","-b:v",bitrate,"-maxrate",bitrate,"-bufsize",bitrate,
             "-g","1","-bf","0","-flags","+low_delay","-preset",preset,"-tune","zerolatency",
             "-profile:v","baseline","-pix_fmt","yuv420p",
             "-x264-params","keyint=1:min-keyint=1:scenecut=0:repeat-headers=1",
             "-f","h264",str(path)]
        start=time.perf_counter()
        subprocess.run(cmd,input=raw,check=True,timeout=75)
        encode_s=time.perf_counter()-start
        decoded=subprocess.check_output(["ffmpeg","-hide_banner","-loglevel","error","-i",str(path),
                                         "-f","rawvideo","-pix_fmt","rgb24","pipe:1"],timeout=75)
        assert len(decoded)==len(raw),(label,len(decoded),len(raw))
        actual=np.frombuffer(decoded,dtype=np.uint8).reshape(expected.shape)
        # Per-frame calculation avoids a large all-frames float allocation.
        mse=[]
        for a,b in zip(actual,expected):
            diff=a.astype(np.float32)-b
            mse.append(float(np.mean(diff*diff)))
        psnr=10*math.log10(255.**2/max(1e-12,float(np.mean(mse))))
        sample=Image.fromarray(actual[min(14,len(frames)-1)]).transpose(Image.Transpose.ROTATE_90)
        sample.save(out/f"ar-encoder-{label}-decoded.png")
        packets=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_packets",
             "-select_streams","v:0","-show_entries","packet=size","-of","json",str(path)],timeout=20))
        sizes=[int(p["size"]) for p in packets["packets"]]
        assert sizes
        results.append({"profile":label,"preset":preset,"target_bitrate":bitrate,"frames":len(frames),
             "psnr_db":round(psnr,3),"max_access_unit_bytes":max(sizes),
             "encoded_bytes":path.stat().st_size,"linux_encode_ms_per_frame":round(1000*encode_s/len(frames),3)})
    frames[min(14,len(frames)-1)].save(out/"ar-encoder-source.png")
    return {"scope":"uncompressed synthetic native HUD, portrait GOP1, Linux encoding only",
            "size":[height,width],"fps":10,"results":results}
