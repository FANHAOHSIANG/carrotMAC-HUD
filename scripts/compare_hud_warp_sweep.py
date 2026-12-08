"""Compare two native streak functions at identical telemetry and clock.
No image effects. Only contact-sheet composition and resizing happen after capture.
"""
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import importlib.util
import json
import statistics
import sys
import time
from PIL import Image, ImageChops

root,out,prior=map(lambda p:Path(p).resolve(),sys.argv[1:4])
out.mkdir(parents=True,exist_ok=True)
src=Path(__file__).with_name('render_hud_signatures.py').read_text()
ns={};exec(compile(src[:src.index('\ntry:\n    assert glyphs_valid')],'<native fixture>','exec'),ns)
r,style,capture=ns['renderer'],ns['style'],ns['capture']
import hud_warp as warp
import cluster_renderer as native
from cluster_models import NaviItemMeta,NaviLiveState,NaviGuidanceInfo,NaviStatusInfo,NaviRouteInfo
spec=importlib.util.spec_from_file_location('prior_warp',prior)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
original_time=native.time
class Clock:
    now=time.monotonic()
    def monotonic(self):return self.now
    def __getattr__(self,name):return getattr(original_time,name)
clock=Clock();base=clock.now;native.time=clock;ns['motion'].time=clock
m=NaviItemMeta(1,round(time.time()*1000),base)
nav=NaviLiveState(1,'synthetic-sweep',current=NaviGuidanceInfo(m,800,45,13,'縣道120','右轉'),
                 status=NaviStatusInfo(m,'navigation',True,False,True),
                 route=NaviRouteInfo(m,12300,900,2000,120,14300,()))
state=replace(ns['state'],gear_valid=True,road_edge_filter_active=True,navi_live=nav,accel_mps2=2.4)
new=warp.visible_geometry

def historical(cx,phase,amount,theme,level,night,right,style):
    return old.streaks(cx,phase,amount,theme,level,night,abs(cx-.5)<.12)
report={'base':'0a16623d8c0a0c7e840e5e69f70e820dea261c78','synthetic':True,
        'scope':'same native renderer / same fixture / interleaved Linux render+PNG readback; not Mac or JetLink latency',
        'themes':{}}
protected=((0,0,370,462),(1375,0,1920,462),(750,150,900,462),(1140,30,1280,210),(1230,350,1370,462))
try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.HUD_PANEL='auto';style.PHOTO_ENABLED=False;warp.WARP_ENABLED=True
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['names']:
        style.HUD_THEME=theme;r._mac_warp_gate=warp.WarpGate()
        for i in range(14):
            clock.now=base+i*.04;capture(replace(state))
        frames=[];changed=[]
        # Every phase has a fresh synthetic state; no stale-state guard bypass.
        for i in range(60):
            clock.now=base+.56+i*.04;s=replace(state)
            warp.visible_geometry=historical;a=capture(s)
            warp.visible_geometry=new;b=capture(s)
            for box in protected:
                assert ImageChops.difference(a.crop(box),b.crop(box)).getbbox() is None,(theme,i,box)
            changed.append(ImageChops.difference(a,b).getbbox() is not None)
            if i==24:
                a.save(out/f'{theme}-sweep-before.png',optimize=True)
                b.save(out/f'{theme}-sweep-after.png',optimize=True)
            if theme in ('hyundai','technology'):
                sheet=Image.new('RGB',(1920,924));sheet.paste(a,(0,0));sheet.paste(b,(0,462))
                frames.append(sheet.resize((1280,616),Image.Resampling.LANCZOS))
        if frames:frames[0].save(out/f'{theme}-native-sweep-comparison.gif',save_all=True,append_images=frames[1:],duration=40,loop=0,disposal=2)
        assert sum(changed)>=len(changed)*.8,(theme,'insufficient geometry changes')
        clock.now=base+3.1;s=replace(state);capture(s)
        timings={'before':[],'after':[]}
        for i in range(16):
            for label in (('before','after') if i%2==0 else ('after','before')):
                warp.visible_geometry=historical if label=='before' else new
                started=time.perf_counter();capture(s)
                timings[label].append((time.perf_counter()-started)*1000.)
        row={'protected_frames':60,'changed_frames':sum(changed),
             **{k:{'median_ms':statistics.median(v),'samples_ms':v} for k,v in timings.items()}}
        report['themes'][theme]=row
        print(theme,'60 PROTECTED_FRAMES','delta_ms',round(row['after']['median_ms']-row['before']['median_ms'],2),flush=True)
    (out/'sweep-comparison.json').write_text(json.dumps(report,indent=2))
finally:
    warp.visible_geometry=new;native.time=original_time;ns['motion'].time=ns['saved_time'];r.close()
