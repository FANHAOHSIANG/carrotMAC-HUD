"""Native background-warp trial: gentle -> sustained strong -> gentle.
Explicit synthetic vehicle data, no image effects or real vehicle connection.
"""
from pathlib import Path
from types import SimpleNamespace as NS
from dataclasses import replace
import sys,json,time,statistics
from PIL import Image,ImageChops
root,out=map(lambda p:Path(p).resolve(),sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
src=Path(__file__).with_name('render_hud_signatures.py').read_text()
ns={};exec(compile(src[:src.index('\ntry:\n    assert glyphs_valid')],'<native fixture>','exec'),ns)
r=ns['renderer'];style=ns['style'];capture=ns['capture'];state=ns['state']
import hud_warp as warp
import cluster_renderer as native
from cluster_models import NaviItemMeta,NaviLiveState,NaviGuidanceInfo,NaviStatusInfo,NaviRouteInfo,ClusterAlert
original_time=native.time
class Clock:
    now=time.monotonic()
    def monotonic(self): return self.now
    def __getattr__(self,name): return getattr(original_time,name)
clock=Clock();native.time=clock
ns['motion'].time=clock
base_t=clock.now
m=NaviItemMeta(1,round(time.time()*1000),clock.now)
nav=NaviLiveState(1,'synthetic-warp',current=NaviGuidanceInfo(m,800,45,13,'縣道120','右轉'),
                 status=NaviStatusInfo(m,'navigation',True,False,True),
                 route=NaviRouteInfo(m,12300,900,2000,120,14300,()))
state=replace(state,gear_valid=True,road_edge_filter_active=True,navi_live=nav)
report={'synthetic':True,'renderer':'native Raylib, no added image effects','size':[1920,462],
        'thresholds':{'on_mps2':warp.ON_ACCEL,'dwell_s':warp.DWELL_S,'off_mps2':warp.OFF_ACCEL,'fade_s':warp.FADE_S},
        'themes':{},'scope':'Linux render+PNG readback/decode; not Mac/GPU or JetLink connection latency'}
original_draw=warp.draw_background
try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.HUD_PANEL='auto';style.PHOTO_ENABLED=False;warp.WARP_ENABLED=True
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['names']:
        style.HUD_THEME=theme;r._mac_warp_gate=warp.WarpGate();frames=[];levels=[];speed=72.
        for i in range(128):
            # Snapshot navigation metadata kept fresh in a controlled test clock.
            clock.now=base_t+i*.04
            accel=.6 if i<24 else 2.4 if i<88 else .8
            speed+=accel*.04*3.6
            sample=replace(state,speed_kph=speed,display_speed_kph=speed,accel_mps2=accel)
            image=capture(sample);level=r._mac_warp_gate.amount;levels.append(level)
            if i in (18,64,124):
                label={18:'gentle',64:'strong',124:'released'}[i]
                image.save(out/f'{theme}-warp-{label}.png',optimize=True)
            frames.append(image.resize((1280,308),Image.Resampling.LANCZOS))
        assert all(v==0 for v in levels[:32])
        assert levels[38]>.5 and all(v==0 for v in levels[96:])
        frames[0].save(out/f'{theme}-native-strong-accel.gif',save_all=True,append_images=frames[1:],duration=40,loop=0,disposal=2)
        # Strong background ON/OFF at the SAME state, camera and time.
        r._mac_warp_gate=warp.WarpGate()
        for i in range(14):
            clock.now=base_t+i*.06;capture(replace(state,accel_mps2=2.4))
        fixture=replace(state,accel_mps2=2.4)
        warp.draw_background=lambda *a,**kw:None
        capture(fixture);before=capture(fixture)
        warp.draw_background=original_draw;after=capture(fixture)
        assert ImageChops.difference(before,after).getbbox(),('no background',theme)
        for box in ((0,0,370,462),(1375,0,1920,462),(750,150,900,462),(1140,30,1280,210),(1230,350,1370,462)):
            assert ImageChops.difference(before.crop(box),after.crop(box)).getbbox() is None,(theme,box)
        before.save(out/f'{theme}-warp-off-same-state.png',optimize=True)
        after.save(out/f'{theme}-warp-on-same-state.png',optimize=True)
        # Gentle accel: compare against disabled background, not just a gate assertion.
        r._mac_warp_gate=warp.WarpGate();clock.now+=.05
        gentle=replace(state,accel_mps2=.6)
        capture(gentle);a=capture(gentle);warp.draw_background=lambda *a,**kw:None;b=capture(gentle)
        assert ImageChops.difference(a,b).getbbox() is None,(theme,'gentle pixels')
        warp.draw_background=original_draw
        guards=[]
        for kw in ({'gear_text':'P'},{'gear_text':'R'},{'gear_valid':False},{'road_edge_filter_active':False},
                   {'left_signal':True},{'right_signal':True},{'surround_view_active':True},
                   {'camera_view_mode':2},{'alert':ClusterAlert('離線警示','請注意前方',size=2,status=2)}):
            r._mac_warp_gate=warp.WarpGate();r._mac_warp_gate.amount=1.;r._mac_warp_gate.active=True
            clock.now+=.05;capture(replace(fixture,**kw))
            assert r._mac_warp_gate.amount==0.,(theme,kw)
            guards.append(next(iter(kw)))
        timings={'off':[],'on':[]};r._mac_warp_gate=warp.WarpGate()
        for i in range(14):
            clock.now=base_t+6+i*.06;capture(replace(state,accel_mps2=2.4))
        fixture=replace(state,accel_mps2=2.4)
        for j in range(10):
            for mode in (('off','on') if j%2==0 else ('on','off')):
                warp.draw_background=original_draw if mode=='on' else lambda *a,**kw:None
                start=time.perf_counter();capture(fixture);timings[mode].append((time.perf_counter()-start)*1000.)
        warp.draw_background=original_draw
        report['themes'][theme]={'gate_levels':levels,'gentle_pixel_equal':True,'protected_regions_pixel_equal':True,
            'guards':guards,**{k:{'median_ms':statistics.median(v),'samples_ms':v} for k,v in timings.items()}}
        print(theme,'GENTLE_OFF STRONG_ON RELEASE_OFF guards',len(guards),
              'delta_ms',round(statistics.median(timings['on'])-statistics.median(timings['off']),2),flush=True)
    (out/'warp-verification.json').write_text(json.dumps(report,indent=2))
finally:
    warp.draw_background=original_draw;native.time=original_time;ns['motion'].time=ns['saved_time'];r.close()
