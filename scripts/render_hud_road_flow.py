"""Native road-flow captures with explicit synthetic fresh-snapshot fixtures.
All effects go through installed ClusterUiRenderer; no postprocessed light.
"""
from pathlib import Path
import io,json,sys,time,statistics
from dataclasses import replace
from types import SimpleNamespace as NS
from PIL import Image, ImageChops

root,out=map(lambda p:Path(p).resolve(),sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
source=Path(__file__).with_name('render_hud_signatures.py').read_text()
cut=source.index('\ntry:\n    assert glyphs_valid')
sys.argv=['native-road-flow',str(root),str(out)]
ns={};exec(compile(source[:cut],'<existing synthetic fixture>','exec'),ns)
r=ns['renderer'];style=ns['style'];capture=ns['capture'];motion=ns['motion']
import hud_road_flow as flow
from cluster_models import ClusterAlert,NaviItemMeta,NaviGuidanceInfo,NaviLiveState,NaviStatusInfo,NaviRouteInfo
from cluster_config import CLUSTER_SCREEN_MODE_DEBUG_SYSTEM as MONITOR
# Existing live-state gates are simulated explicitly; never represent vehicle proof.
state=replace(ns['state'],gear_valid=True,road_edge_filter_active=True,accel_mps2=1.6)
import cluster_renderer as native
native_time=native.time
nav_time=time.monotonic()
class FixedClock:
    def monotonic(self): return nav_time
    def __getattr__(self,name): return getattr(native_time,name)
native.time=FixedClock()
draw=flow.draw;clock=10.95;enabled=True
flow.draw=lambda rl,strip,s,now,**kw: draw(rl,strip,s,clock,**kw) if enabled else 0
motion.time=NS(monotonic=lambda:clock)
report={'synthetic':True,'native_renderer':True,'postprocessing_effects':False,'size':[1920,462],
        'scope':'Linux native renderer plus PNG readback/decode; NOT Mac/USB/Wi-Fi concurrent inference','themes':{},'guards':[]}

def nav():
    m=NaviItemMeta(1,round(time.time()*1000),nav_time)
    return NaviLiveState(1,'synthetic-flow',current=NaviGuidanceInfo(m,800,45,13,'縣道120','右轉'),
       status=NaviStatusInfo(m,'navigation',True,False,True),
       route=NaviRouteInfo(m,12300,900,2000,120,14300,()))

try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.PHOTO_ENABLED=False
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['names']:
        style.HUD_THEME=theme;style.HUD_PANEL='auto'
        s=replace(state,navi_live=nav())
        enabled=False;capture(s);capture(s);before=capture(s);before.save(out/f'{theme}-flow-before.png',optimize=True)
        enabled=True;after=capture(s);after.save(out/f'{theme}-flow-after.png',optimize=True)
        diff=ImageChops.difference(before,after)
        bbox=diff.getbbox();assert bbox,('missing effect',theme)
        # Readable speed/limit/left alerts and full navigation panel untouched by FLOW.
        assert ImageChops.difference(before.crop((0,0,360,462)),after.crop((0,0,360,462))).getbbox() is None
        assert ImageChops.difference(before.crop((1375,0,1920,462)),after.crop((1375,0,1920,462))).getbbox() is None
        count=sum(v!=(0,0,0) for v in diff.getdata())
        seq=[]
        for accel in (1.6,-1.6):
            for j in range(24):
                clock=10.95+j*.085
                ss=replace(s,accel_mps2=accel)
                im=capture(ss)
                if j==8:im.save(out/f'{theme}-flow-{"accel" if accel>0 else "decel"}.png',optimize=True)
                seq.append(im.resize((1280,308),Image.Resampling.LANCZOS))
        seq[0].save(out/f'{theme}-native-road-flow.gif',save_all=True,append_images=seq[1:],duration=85,loop=0,disposal=2)
        style.HUD_PANEL='monitor';clock=10.23
        capture(state).save(out/f'{theme}-flow-monitor.png',optimize=True)
        style.HUD_PANEL='auto'
        curved=lambda pts:tuple(replace(p,lateral_m=p.lateral_m+.0018*p.forward_m*p.forward_m) for p in pts)
        ss=replace(s,left_road_edge_points=curved(s.left_road_edge_points),right_road_edge_points=curved(s.right_road_edge_points),
                   model_path=curved(s.model_path),lanes=tuple(replace(l,model_points=curved(l.model_points)) for l in s.lanes))
        capture(ss).save(out/f'{theme}-flow-curved.png',optimize=True)
        samples={'off':[],'on':[]}
        for _ in range(2):capture(s)
        for j in range(12):
            for mode in (('off','on') if j%2==0 else ('on','off')):
                enabled=mode=='on';start=time.perf_counter();capture(s)
                samples[mode].append((time.perf_counter()-start)*1000.)
        enabled=True
        guards={'parking':dict(gear_text='P'),'reverse':dict(gear_text='R'),
                'warning':dict(alert=ClusterAlert('離線警示','請注意前方',size=2,status=2)),
                'stale-model':dict(road_edge_filter_active=False),'stale-car':dict(gear_valid=False),
                'missing-edge':dict(left_road_edge_points=()),'low-confidence':dict(right_road_edge_confidence=.4),
                'turn':dict(left_signal=True),'hazard':dict(left_signal=True,right_signal=True),
                'surround':dict(surround_view_active=True),'camera':dict(camera_view_mode=2)}
        for key,changes in guards.items():
            g=replace(s,**changes)
            assert not flow.ready(g,clock,theme,'medium',True),(theme,key)
            enabled=False;capture(g);capture(g);a=capture(g);enabled=True;b=capture(g)
            # Some native countdown/monitor values depend on walltime; use road ROI only.
            assert not ImageChops.difference(a.crop((380,120,1080,462)),b.crop((380,120,1080,462))).getbbox(),(theme,key)
            report['guards'].append([theme,key,'road-flow-suppressed'])
        report['themes'][theme]={'changed_pixels':count,'bbox':bbox,
          **{k:{'median_ms':statistics.median(v),'samples_ms':v} for k,v in samples.items()}}
        print(theme,count,{k:round(statistics.median(v),2) for k,v in samples.items()},flush=True)
    (out/'road-flow-verification.json').write_text(json.dumps(report,indent=2))
finally:
    flow.draw=draw;native.time=native_time;motion.time=ns['saved_time'];r.close()
