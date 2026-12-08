"""Capture complete native AR frames, test motion/guard handoff, and encode them.
The fixture is synthetic. No vehicle, inference model, or USB panel is opened.
"""
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from PIL import ImageChops, Image
import json
import sys
import time
import numpy as np

root, output = map(lambda p: Path(p).resolve(), sys.argv[1:3])
out = output / "ar-review"
out.mkdir(parents=True, exist_ok=True)
# The existing fixture expects root and an output directory in argv[1:3].
sys.argv[1:3] = [str(root), str(out)]
source = Path(__file__).with_name("render_hud_signatures.py").read_text()
ns = {}
exec(compile(source[:source.index("\ntry:\n    assert glyphs_valid")], "<native fixture>", "exec"), ns)
r, style, capture, state = ns["renderer"], ns["style"], ns["capture"], ns["state"]
import hud_warp as warp
import cluster_renderer as native
from cluster_models import NaviItemMeta, NaviLiveState, NaviGuidanceInfo, NaviStatusInfo, NaviRouteInfo, ClusterAlert
from cluster_system_monitor import SystemStats
from encode_hud_review import benchmark

real_time = native.time

class Clock:
    now = time.monotonic()
    def monotonic(self):
        return self.now
    def __getattr__(self, name):
        return getattr(real_time, name)

clock = Clock()
native.time = clock
ns["motion"].time = clock
state = replace(state, gear_valid=True, road_edge_filter_active=True, accel_mps2=0.,
                live_brake_lamps=False)
report = {"synthetic": True, "size": [1920,462], "motion": {}, "scope": "Linux native renderer + offline H264, not Mac or USB latency"}

def sample(speed, nav, accel=0., **kw):
    meta = NaviItemMeta(1,0,clock.now)
    route = NaviLiveState(1,"synthetic-ar",current=NaviGuidanceInfo(meta,800,45,13,"縣道120","右轉"),
                          status=NaviStatusInfo(meta,"navigation",True,False,True),
                          route=NaviRouteInfo(meta,12300,900,2000,120,14300,())) if nav else None
    return replace(state, speed_kph=speed, display_speed_kph=speed, accel_mps2=accel,
                   hud_motion_received=clock.now,hud_motion_deadline=clock.now+.25,navi_live=route,**kw)

def pixels(a,b):
    diff=np.abs(np.asarray(a,dtype=np.int16)-np.asarray(b,dtype=np.int16))
    return int(np.count_nonzero(diff.max(axis=2)>16))

try:
    assert ns["glyphs_valid"](ns["rl"],r._font_for_text(ns["PROBE"]),tuple(sorted(set(map(ord,ns["PROBE"])))))
    style.HUD_THEME="ar"
    style.HUD_PANEL="auto"
    style.PHOTO_ENABLED=False
    warp.WARP_ENABLED=True
    warp.WARP_STYLE="sweep"
    warp.REMOTE_WARP_STATUS="local"
    warp.WARP_THRESHOLDS=warp.DEFAULT_THRESHOLDS
    style.MOTION_OPTIONS.update(level="medium",motion=True,turn=True,hazard=True,night=True)
    with patch.object(style,"refresh_remote",lambda *_:None), patch.object(r._system_stats,"sample",return_value=SystemStats()):
        for nav in (False,True):
            panel="navigation" if nav else "monitor"
            for speed in (0.,30.,60.,100.):
                frames=[]
                for i in range(15):
                    clock.now+=.1
                    s=sample(speed,nav)
                    frames.append(capture(s))
                    assert r._mac_warp_gate.amount==0.
                    assert bool(r._mac_cruise_gate.amount)==bool(speed)
                on=frames[-1]
                on.save(out/f"mac-ar-{panel}-{int(speed)}.png")
                if speed:
                    assert r._mac_cruise_drawn,(panel,speed)
                    # Disable the ordinary and strong decoration together at
                    # the same clock/data sample; no synthetic telemetry change.
                    style.MOTION_OPTIONS["motion"]=False
                    off=capture(s)
                    style.MOTION_OPTIONS["motion"]=True
                    count=pixels(on,off)
                    assert count>100,(panel,speed,count)
                    for box in ((0,0,370,462),(0,0,1920,115),(1375,0,1920,462)):
                        assert ImageChops.difference(on.crop(box),off.crop(box)).getbbox() is None,(panel,speed,box)
                    assert ImageChops.difference(frames[-2],on).getbbox()
                    report["motion"][f"{panel}-{int(speed)}"]=count
                    frames[0].save(out/f"mac-ar-{panel}-{int(speed)}.gif",save_all=True,append_images=frames[1:],duration=100,loop=0)
                    if speed==60.:
                        off.save(out/f"mac-ar-{panel}-60-off.png")
                clock.now+=.1
                capture(sample(speed,nav,alert=ClusterAlert("離線警示","請注意前方",size=2)))
                assert r._mac_cruise_gate.amount==r._mac_warp_gate.amount==0.
        # Use actual native, uncompressed full frames for a portrait encoder
        # trial. Positive accel, not a commanded or real vehicle acceleration.
        frames=[]
        for i in range(24):
            clock.now+=.1
            accel=0. if i<6 else 2.4 if i<17 else 0.
            frames.append(capture(sample(72.,True,accel)))
            if i==14:
                assert r._mac_warp_drawn and not r._mac_cruise_drawn
        assert r._mac_warp_gate.amount==0. and r._mac_cruise_drawn
        frames[14].save(out/"mac-ar-strong.png")
        clock.now+=.1
        capture(sample(72.,True,left_signal=True))
        assert r._mac_cruise_gate.amount==r._mac_warp_gate.amount==0.
        clock.now+=.3
        stale=replace(sample(72.,True),hud_motion_received=clock.now-.4,hud_motion_deadline=clock.now-.1)
        capture(stale)
        assert r._mac_cruise_gate.amount==0.
        report["encoding"]=benchmark(frames,out)
finally:
    native.time=real_time
    ns["motion"].time=ns["saved_time"]
    r.close()
(out/"ar-native-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False))
