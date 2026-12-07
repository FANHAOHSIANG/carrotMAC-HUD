"""Exercise saved-threshold semantics through the installed native renderer.
Synthetic states, no vehicle I/O. PNGs are native captures, not UI mockups.
"""
from pathlib import Path
from dataclasses import replace
import sys,json,time
from PIL import Image,ImageChops
root,out=map(lambda p:Path(p).resolve(),sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
src=Path(__file__).with_name('render_hud_signatures.py').read_text()
ns={};exec(compile(src[:src.index('\ntry:\n    assert glyphs_valid')],'<native fixture>','exec'),ns)
r,style,capture=ns['renderer'],ns['style'],ns['capture']
import hud_warp as warp
import cluster_renderer as native
from cluster_models import NaviItemMeta,NaviLiveState,NaviGuidanceInfo,NaviStatusInfo,NaviRouteInfo
original_time=native.time
original_draw=warp.draw_background
class Clock:
    now=time.monotonic()
    def monotonic(self):return self.now
    def __getattr__(self,name):return getattr(original_time,name)
clock=Clock();base=clock.now;native.time=clock;ns['motion'].time=clock
m=NaviItemMeta(1,round(time.time()*1000),base)
nav=NaviLiveState(1,'synthetic-threshold',current=NaviGuidanceInfo(m,800,45,13,'縣道120','右轉'),
                 status=NaviStatusInfo(m,'navigation',True,False,True),
                 route=NaviRouteInfo(m,12300,900,2000,120,14300,()))
state=replace(ns['state'],gear_valid=True,road_edge_filter_active=True,navi_live=nav,accel_mps2=2.)
protected=((0,0,370,462),(1375,0,1920,462),(750,150,900,462),(1140,30,1280,210),(1230,350,1370,462))
report={'synthetic':True,'native_renderer':True,'size':[1920,462],
        'accel_mps2':2.,'cases':[],
        'scope':'local settings, both styles, same-state PNG comparison; not physical macOS dialog or JetLink test'}
profiles=(('lower',(1.,.6,.35),True),('default',(1.8,1.2,.35),True),('higher',(2.8,1.8,.5),False))
try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.HUD_PANEL='auto';style.PHOTO_ENABLED=False;warp.WARP_ENABLED=True
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['names']:
        style.HUD_THEME=theme
        for effect in warp.WARP_STYLES:
            warp.WARP_STYLE=effect
            for label,values,expected in profiles:
                warp.WARP_THRESHOLDS = values
                config=dict(zip(warp.THRESHOLD_KEYS,values));r._mac_warp_gate=warp.WarpGate(config)
                levels=[]
                for i in range(18):
                    clock.now=base+i*.05
                    image=capture(replace(state));levels.append(r._mac_warp_gate.amount)
                assert bool(levels[-1])==expected,(theme,effect,label)
                fixture=replace(state)
                on=capture(fixture);warp.draw_background=lambda *a,**kw:None
                off=capture(fixture);warp.draw_background=original_draw
                changed=ImageChops.difference(on,off).getbbox() is not None
                assert changed==expected,(theme,effect,label,'native pixels')
                for box in protected:
                    assert ImageChops.difference(on.crop(box),off.crop(box)).getbbox() is None,(theme,effect,box)
                name=f'{theme}-{effect}-threshold-{label}.png';on.save(out/name,optimize=True)
                report['cases'].append({'theme':theme,'effect':effect,'settings':config,
                                       'active':bool(levels[-1]),'pixel_change':changed,
                                       'protected_equal':True,'gate_levels':levels,'file':name})
        print(theme,'CUSTOM_THRESHOLDS_BOTH_STYLES_PASS',flush=True)
    (out/'accel-settings-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
finally:
    warp.draw_background=original_draw;native.time=original_time;ns['motion'].time=ns['saved_time'];r.close()
