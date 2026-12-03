"""Capture the installed HUD renderer with deterministic synthetic telemetry, never car I/O."""
import io, json, os, sys, time
from dataclasses import replace
from pathlib import Path
from PIL import Image, ImageChops

root=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
out.mkdir(parents=True,exist_ok=True)
sys.path[:0]=[str(root),str(root/'openpilot/selfdrive/carrot/cluster')]
from cluster_renderer import ClusterUiRenderer
from cluster_models import (SimulatorInput, NaviItemMeta, NaviLiveState, NaviSpeedInfo,
                            NaviTrafficLightInfo, NaviGuidanceInfo, NaviStatusInfo, NaviRouteInfo,
                            NaviVehicleInfo, DetectedVehicle, ModelPathPoint, LaneMarking)
from cluster_simulator import ClusterSimulator
import hud_style as style
from cluster_config import CLUSTER_SCREEN_MODE_DEBUG_SYSTEM as MONITOR, CLUSTER_SCREEN_MODE_MAP_CARD as MAP_CARD
import hashlib

sim=ClusterSimulator()
state=replace(sim.update(SimulatorInput(),.05),onroad=True,gear_text='D',
              speed_kph=58.,cruise_kph=65,speed_limit_kph=60,speed_limit_source='v',
              live_brake_lamps=False,detected_vehicles=(DetectedVehicle('L1',24.,0.,source='radarState',primary=True,absolute_speed_kph=54.),))
# Explicitly synthetic geometry exercises the material path, not inferred data.
# The same fixture is used across all eleven themes.
def line(offset):
    return tuple(ModelPathPoint(float(d),float(offset)) for d in range(0,81,4))
state=replace(state,speed_kph=72.,cruise_kph=80,speed_limit_kph=80,
              left_road_edge_points=line(-5.4),right_road_edge_points=line(5.4),
              left_road_edge_confidence=.95,right_road_edge_confidence=.95,
              lanes=tuple(LaneMarking(offset,color=(225,230,235),style="dashed",model_points=line(offset*3.6))
                          for offset in (-1.5,-.5,.5,1.5)),
              model_path=line(0.),
              detected_vehicles=(DetectedVehicle('L1',24.,0.,source='radarState',primary=True,absolute_speed_kph=68.),
                                 DetectedVehicle('L3',17.,3.6,source='radarState',absolute_speed_kph=74.),
                                 DetectedVehicle('L4',39.,-3.6,source='radarState',absolute_speed_kph=76.)))
renderer=ClusterUiRenderer(width=1920,height=462,theme_mode='dark',screen_mode=0,language='zh-TW')
renderer.open(hidden=True)
from hud_cjk_font import glyphs_valid,PROBE
import pyray as rl
probe_font=renderer._font_for_text(PROBE)
assert glyphs_valid(rl,probe_font,tuple(sorted(set(map(ord,PROBE))))), "CJK probe rendered with missing glyphs"

def capture(s,mode=0,signals=None):
    renderer.set_screen_mode(mode)
    # Signal phase is an explicit simulated input to the real renderer.
    original=renderer._turn_signal_lights
    if signals is not None: renderer._turn_signal_lights=lambda _: signals
    try:
        result=Image.open(io.BytesIO(renderer.render_to_png_bytes(s))).convert('RGB')
        result.load()
        if result.getbbox() is None or len(result.getcolors(maxcolors=256) or [])<=1 and result.getcolors(maxcolors=256) is not None:
            raise RuntimeError('blank HUD capture')
        return result
    finally: renderer._turn_signal_lights=original

def still(name,s,mode=0):
    capture(s,mode).save(out/name,optimize=True)
def gif(name,brake,left,right):
    s=replace(state,live_brake_lamps=brake,left_signal=left,right_signal=right)
    off=capture(s,signals=(False,False))
    on=capture(s,signals=(left,right))
    if not(left or right):
        off=capture(replace(s,live_brake_lamps=False),signals=(False,False))
    assert ImageChops.difference(off,on).getbbox() is not None,name
    off.save(out/name,save_all=True,append_images=[on],duration=[500,500],loop=0,disposal=2)

def nav(green=False,camera=True,exit=False):
    now=time.monotonic()
    meta=NaviItemMeta(1,round(time.time()*1000),now)
    speed=NaviSpeedInfo(meta,58.,road_limit_kph=60,sdi_type=0 if camera else None,sdi_distance_m=350 if camera else None,sdi_speed_limit_kph=50 if camera else None)
    traffic=NaviTrafficLightInfo(distance_m=180,red_on=not green,straight_on=green,red_s=24 if not green else None,straight_s=12 if green else None,meta=meta,counter_s=12 if green else 24,source='amap_auto')
    return NaviLiveState(1,'demo',vehicle=NaviVehicleInfo(meta,24.8,121.0,0.,58.,'台68線'),current=NaviGuidanceInfo(meta,800,45,13,'縣道120','右轉'),speed=speed,traffic_light=traffic,status=NaviStatusInfo(meta,'navigation',True,False,True),route=NaviRouteInfo(meta,12300,900,2000,120,14300,((24.8,121.),(24.802,121.),(24.804,121.001),(24.806,121.002))),amap_exit_name='竹北交流道' if exit else '',amap_exit_deadline_s=now+1.9 if exit else 0.,amap_exit_direction='右側' if exit else '',amap_route_remaining_text='12.3 km' if exit else '')

try:
    checks = {}
    for theme in style.THEMES:
        style.HUD_THEME = theme
        style.HUD_PANEL = "legacy" if theme == "original" else "auto"
        s = replace(state,navi_live=None)
        if theme == "original":
            still(theme+"-monitor.png",s,MONITOR)
            still(theme+"-navigation.png",replace(s,navi_live=nav()),MAP_CARD)
            continue
        assert renderer._effective_screen_mode(s)==MONITOR
        still(theme+"-monitor.png",s)
        ns = replace(s,navi_live=nav())
        assert renderer._effective_screen_mode(ns)==MAP_CARD
        assert abs(renderer._world_view_shift_design_x(ns)-140.)<.01
        assert renderer._mac_reference_layout(ns)
        still(theme+"-navigation.png",ns)
        assert renderer._effective_screen_mode(s)==MONITOR
        still(theme+"-cancel.png",s)
        checks[theme] = {"monitor":MONITOR,"navigation":MAP_CARD,"cancel":MONITOR}
    # Curved synthetic geometry gives a second, visibly different offline
    # test fixture while retaining exactly the same source points per theme.
    def curved(offset):
        return tuple(ModelPathPoint(float(d),float(offset)+.0018*d*d) for d in range(0,81,4))
    curved_state=replace(state,model_path=curved(0.),
        left_road_edge_points=curved(-5.4),right_road_edge_points=curved(5.4),
        lanes=tuple(replace(lane,model_points=curved(offset*3.6))
                    for lane,offset in zip(state.lanes,(-1.5,-.5,.5,1.5))))
    for theme in style.PALETTES:
        style.HUD_THEME=theme
        style.HUD_PANEL="auto"
        still(theme+"-curved-road.png",replace(curved_state,navi_live=nav()))
    # Each style also captures the same scenario without measured road edges.
    for theme in style.PALETTES:
        style.HUD_THEME=theme
        style.HUD_PANEL="auto"
        empty=replace(state,left_road_edge_points=(),right_road_edge_points=())
        still(theme+"-missing-road.png",replace(empty,navi_live=nav()))
    style.HUD_THEME="ar"
    style.HUD_PANEL="auto"
    # Verify missing geometry is not filled in.
    missing=replace(state,left_road_edge_points=(),right_road_edge_points=())
    still("ar-no-road-edge.png",replace(missing,navi_live=nav()))
    n=nav()
    still("ar-camera.png",replace(state,navi_live=n))
    n=nav()
    n=replace(n,speed=replace(n.speed,section_active=True,section_speed_limit_kph=50,section_remaining_distance_m=1200.))
    still("ar-section.png",replace(state,navi_live=n))
    style.HUD_PANEL="navigation"
    still("ar-no-route.png",replace(state,navi_live=None))
    # Navigation without model path must not acquire decorative chevrons.
    for theme in ("ar","minimal"):
        style.HUD_THEME=theme
        style.HUD_PANEL="auto"
        still(theme+"-missing-model-path.png",replace(state,model_path=(),navi_live=nav()))
    # Guide spacing across explicit synthetic lead distances.
    style.HUD_THEME="ar"
    style.HUD_PANEL="auto"
    for distance in (9.,18.,48.):
        lead=DetectedVehicle('L1',distance,0.,source='radarState',primary=True,absolute_speed_kph=68.)
        still("ar-lead-"+str(int(distance))+".png",replace(state,detected_vehicles=(lead,),navi_live=nav()))
    # Local image fixture uses generated abstract color blocks, not a published
    # copy of the user's photograph; exercises texture compositing and cleanup.
    style.HUD_THEME="hyundai"
    style.PHOTO_PATH=out/"photo-fixture.png"
    Image.new("RGB",(1024,576),(140,170,190)).save(style.PHOTO_PATH)
    style.PHOTO_ENABLED=True
    style.PHOTO_OPACITY=14
    still("hyundai-photo-test.png",replace(state,navi_live=nav()))
    assert getattr(renderer,"_mac_photo_texture",None) is not None
    style.PHOTO_ENABLED=False
    style.PHOTO_PATH.unlink()
    style.HUD_THEME="ar"
    # Exercise real renderer through the same display-only web snapshot adapter.
    # Synthetic packet, no network or vehicle connection.
    import base64,types
    keys=("ClusterMacHudStyle","ClusterMacHudPanel","ClusterMacHudPhoto","ClusterMacHudPhotoOpacity")
    encoded=dict(zip(keys,(base64.b64encode(str(v).encode()).decode() for v in (7,2,0,0))))
    previous=sys.modules.get("hud_protocol")
    try:
        sys.modules["hud_protocol"]=types.SimpleNamespace(read_snapshot=lambda:(time.monotonic()-.01,{"params":encoded}))
        style._remote_next=0.
        ns=replace(state,navi_live=nav())
        assert renderer._effective_screen_mode(ns)==MAP_CARD
        assert style.HUD_THEME=="hyundai"
        assert renderer._effective_screen_mode(replace(ns,navi_live=None))==MONITOR
        still("web-hyundai-auto.png",ns)
        encoded[keys[0]]=base64.b64encode(b"2").decode()
        encoded[keys[1]]=base64.b64encode(b"3").decode()
        style._remote_next=0.
        assert renderer._effective_screen_mode(ns)==MONITOR
        assert style.HUD_THEME=="ar"
        still("web-ar-fixed-monitor.png",ns)
    finally:
        if previous is None:
            sys.modules.pop("hud_protocol",None)
        else:
            sys.modules["hud_protocol"]=previous
        style.HUD_THEME="ar"
        style.HUD_PANEL="auto"
        style.PHOTO_ENABLED=False
    # Native-rendered motion accents with synthetic telemetry; no car I/O.
    style.HUD_THEME="technology"
    style.HUD_PANEL="auto"
    saved_motion=dict(style.MOTION_OPTIONS)
    try:
        style.MOTION_OPTIONS.update(level="medium",motion=True,turn=True,hazard=True,night=False)
        for name,accel,left,right in (("accel",1.5,False,False),("decel",-1.5,False,False),
                                      ("left",0.,True,False),("right",0.,False,True),
                                      ("hazard",0.,True,True)):
            fixture=replace(state,accel_mps2=accel,left_signal=left,right_signal=right)
            capture(fixture,signals=(left,right)).save(out/("motion-"+name+".png"),optimize=True)
        style.MOTION_OPTIONS["level"]="off"
        still("motion-off.png",state)
    finally:
        style.MOTION_OPTIONS.clear()
        style.MOTION_OPTIONS.update(saved_motion)
    # Strong cinematic effects are isolated in an offline-only image exporter.
    from cinematic_hud_demo import export_cinematic
    style.HUD_THEME="technology"
    style.HUD_PANEL="auto"
    saved_motion=dict(style.MOTION_OPTIONS)
    try:
        style.MOTION_OPTIONS["level"]="off"
        export_cinematic(out,capture,state,replace)
    finally:
        style.MOTION_OPTIONS.clear()
        style.MOTION_OPTIONS.update(saved_motion)
    # Report actual runner wall time including PNG readback/encoding. Not device FPS.
    import statistics
    bench={}
    for theme in style.THEMES:
        style.HUD_THEME=theme
        style.HUD_PANEL="legacy" if theme=="original" else "auto"
        fixture=replace(state,navi_live=None)
        capture(fixture)
        times=[]
        for _ in range(3):
            started=time.perf_counter()
            capture(fixture)
            times.append((time.perf_counter()-started)*1000.)
        bench[theme]={"samples_ms":times,"median_ms":statistics.median(times),"max_ms":max(times)}
    (out/"render-benchmark.json").write_text(json.dumps({"scope":"Linux CI native render + PNG readback, encoding and decode; no real vehicle / Mac / C4 performance claim","size":[1920,462],"themes":bench},indent=2))
    # Every individual screenshot must match the physical target panel.
    for file in out.glob("*.png"):
        with Image.open(file) as im:
            assert im.size==(1920,462), (file.name,im.size)

    style.HUD_PANEL="navigation"
    assert renderer._effective_screen_mode(state)==MAP_CARD
    still("ar-no-route.png",replace(state,navi_live=None))
    style.HUD_PANEL="monitor"
    ns=replace(state,navi_live=nav())
    assert renderer._effective_screen_mode(ns)==MONITOR
    still("ar-fixed-monitor.png",ns)
    # Check actual screenshot diversity; no generated concept art.
    monitor_hashes = {hashlib.sha256((out/(theme+"-monitor.png")).read_bytes()).hexdigest() for theme in style.THEMES}
    assert len(monitor_hashes)==len(style.THEMES), "Theme captures identical"
    # Contact sheets are actual native renderer output, not concept images.
    for mode in ("monitor","navigation"):
        sheet=Image.new("RGB",(1920,462*len(style.THEMES)))
        for i,theme in enumerate(style.THEMES):
            with Image.open(out/(theme+"-"+mode+".png")) as im:
                sheet.paste(im,(0,462*i))
        sheet.save(out/("all-"+mode+".png"),optimize=True)
    # Side-by-side original pixel crops to compare the road artwork without
    # resizing or substituting concept images. Only after size checks.
    sheet=Image.new("RGB",(850,462*len(style.PALETTES)))
    for i,theme in enumerate(style.PALETTES):
        with Image.open(out/(theme+"-navigation.png")) as im:
            sheet.paste(im.crop((390,0,1240,462)),(0,462*i))
    sheet.save(out/"road-detail-all.png",optimize=True)
    (out/"verification.json").write_text(json.dumps({"offline":True,"size":[1920,462],"switch_checks":checks,
        "distinct_monitor_images":len(monitor_hashes),"images":sorted(p.name for p in out.glob("*.png")),
        "note":"synthetic navigation and car state; system monitor may show runner-local metrics; not Mac or vehicle validation"},indent=2))
finally:
    renderer.close()
