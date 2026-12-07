"""Actual installed native renderer fed by the C4 SnapshotBuilder's synthetic packet.
No real vehicle, no network I/O. Screenshot data is expressly synthetic.
"""
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace as NS
import sys,json,time,base64
from PIL import ImageChops
root,out=map(lambda p:Path(p).resolve(),sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
packet_path=Path(sys.argv[3]) if len(sys.argv)>3 else Path(__file__).with_name('fixtures')/'hud-web-synthetic-snapshot.json'
packet=json.loads(packet_path.read_text())
assert packet['version']==1 and not packet['events'] and not packet['cameras']
src=Path(__file__).with_name('render_hud_signatures.py').read_text()
ns={};exec(compile(src[:src.index('\ntry:\n    assert glyphs_valid')],'<native fixture>','exec'),ns)
r,style,capture=ns['renderer'],ns['style'],ns['capture']
import hud_warp as warp
import cluster_renderer as native
from cluster_models import NaviItemMeta,NaviLiveState,NaviGuidanceInfo,NaviStatusInfo,NaviRouteInfo
old_time=native.time;old_refresh=style.refresh_remote;old_protocol=sys.modules.get('hud_protocol');old_draw=warp.draw_background
class Clock:
    now=time.monotonic()
    def monotonic(self):return self.now
    def __getattr__(self,name):return getattr(old_time,name)
clock=Clock();base=clock.now;native.time=clock;ns['motion'].time=clock
# All native refresh paths use the same offline clock, not a bypass of validation.
style.refresh_remote=lambda now=None:old_refresh(clock.now if now is None else now)
record=[None];sys.modules['hud_protocol']=NS(read_snapshot=lambda:record[0])
m=NaviItemMeta(1,round(time.time()*1000),base)
nav=NaviLiveState(1,'synthetic-web-settings',current=NaviGuidanceInfo(m,800,45,13,'縣道120','右轉'),
                 status=NaviStatusInfo(m,'navigation',True,False,True),route=NaviRouteInfo(m,12300,900,2000,120,14300,()))
state=replace(ns['state'],gear_valid=True,road_edge_filter_active=True,navi_live=nav,accel_mps2=2.)
protected=((0,0,370,462),(1375,0,1920,462),(750,150,900,462),(1140,30,1280,210),(1230,350,1370,462))
report={'synthetic':True,'producer':'C4 SnapshotBuilder.packet, actual validated Web setter with in-memory Params',
        'native_renderer':True,'size':[1920,462],'accel_mps2':2.,'cases':[],
        'limitations':'Not physical Mac/Web device UI, USB/Wi-Fi or real driving; no private logs.'}
enc=lambda value:base64.b64encode(str(value).encode()).decode()
try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.PHOTO_ENABLED=False
    for theme in ns['names']:
        for effect in warp.WARP_STYLES:
            for on,off,expected in ((18,12,True),(28,18,False)):
                settings=dict(packet['params'])
                settings.update({k:enc(v) for k,v in {
                    'ClusterMacHudStyle':style.THEMES.index(theme)+1,'ClusterMacHudWarpStyle':1 if effect=='classic' else 2,
                    'ClusterMacHudWarpOnAccel':on,'ClusterMacHudWarpOffAccel':off}.items()})
                style._remote_next=0.;r._mac_warp_gate=warp.WarpGate()
                for i in range(17):
                    clock.now=base+i*.05;record[0]=(clock.now,{'version':1,'params':settings})
                    image=capture(replace(state))
                assert warp.WARP_STYLE==effect and style.HUD_THEME==theme
                assert (r._mac_warp_gate.on_accel,r._mac_warp_gate.off_accel,r._mac_warp_gate.dwell_s)==(on/10.,off/10.,.35)
                assert bool(r._mac_warp_gate.amount)==expected,(theme,effect,on)
                same=replace(state);a=capture(same);warp.draw_background=lambda *args,**kwargs:None
                b=capture(same);warp.draw_background=old_draw
                assert bool(ImageChops.difference(a,b).getbbox())==expected
                assert all(ImageChops.difference(a.crop(box),b.crop(box)).getbbox() is None for box in protected)
                name=f'web-{theme}-{effect}-on-{on}.png';a.save(out/name,optimize=True)
                report['cases'].append({'theme':theme,'effect':effect,'on_mps2':on/10.,'off_mps2':off/10.,
                    'active':expected,'protected_equal':True,'remote_status':warp.REMOTE_WARP_STATUS,'file':name})
        print(theme,'WEB_SNAPSHOT_TO_NATIVE_THRESHOLD_PASS',flush=True)
    (out/'web-accel-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
finally:
    native.time=old_time;style.refresh_remote=old_refresh;warp.draw_background=old_draw
    ns['motion'].time=ns['saved_time']
    if old_protocol is None:sys.modules.pop('hud_protocol',None)
    else:sys.modules['hud_protocol']=old_protocol
    r.close()
