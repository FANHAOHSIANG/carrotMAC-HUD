"""Capture native signature animations and bounded off/on workload, never car I/O.
Run after the ordinary renderer captures, before removing the installed overlay.
"""
import io
import json
import os
from pathlib import Path
import statistics
import sys
import time
from dataclasses import replace
from types import SimpleNamespace
from PIL import Image

root,out=map(lambda x:Path(x).resolve(),sys.argv[1:3])
out.mkdir(parents=True,exist_ok=True)
os.environ['CARROT_HUD_DIR']=str(out/'.offline-empty')
sys.path[:0]=[str(root),str(root/'openpilot/selfdrive/carrot/cluster')]
from cluster_renderer import ClusterUiRenderer
from cluster_models import SimulatorInput,ModelPathPoint,LaneMarking,DetectedVehicle
from cluster_simulator import ClusterSimulator
from hud_cjk_font import glyphs_valid,PROBE
import hud_style as style
import hud_motion_art as motion
import pyray as rl

names=('premium','technology','bmw','hyundai','tesla','fusion')
def line(offset):
    return tuple(ModelPathPoint(float(d),float(offset)) for d in range(0,81,4))
state=replace(ClusterSimulator().update(SimulatorInput(),.05),onroad=True,gear_text='D',
    speed_kph=72.,display_speed_kph=72.,cruise_kph=80,speed_limit_kph=80,speed_limit_source='v',
    live_brake_lamps=False,accel_mps2=0.,navi_live=None,
    left_road_edge_points=line(-5.4),right_road_edge_points=line(5.4),
    left_road_edge_confidence=.95,right_road_edge_confidence=.95,model_path=line(0.),
    lanes=tuple(LaneMarking(i,color=(225,230,235),style='dashed',model_points=line(i*3.6)) for i in (-1.5,-.5,.5,1.5)),
    detected_vehicles=(DetectedVehicle('L1',24.,0.,source='radarState',primary=True,absolute_speed_kph=68.),))
renderer=ClusterUiRenderer(width=1920,height=462,theme_mode='dark',screen_mode=0,language='zh-TW')
renderer.open(hidden=True)
saved_motion=dict(style.MOTION_OPTIONS)
saved_time=motion.time
saved_lights=renderer._turn_signal_lights
report={'scope':'synthetic native renderer; Linux software render + PNG readback/decode, not Mac/GPU/JetLink latency',
        'size':[1920,462],'themes':{},'postprocessed_bloom':False}
def capture(sample,lights=(False,False)):
    renderer._turn_signal_lights=lambda _:lights
    image=Image.open(io.BytesIO(renderer.render_to_png_bytes(sample))).convert('RGB')
    image.load()
    assert image.size==(1920,462)
    return image
try:
    assert glyphs_valid(rl,renderer._font_for_text(PROBE),tuple(sorted(set(map(ord,PROBE))))),'CJK glyph validation failed'
    style.HUD_PANEL='auto'
    style.PHOTO_ENABLED=False
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for name in names:
        style.HUD_THEME=name
        frames=[]
        for kind,count in (('cruise',2),('accel',4),('decel',4),('left',2),('right',2),('hazard',2)):
            for j in range(count):
                motion.time=SimpleNamespace(monotonic=lambda j=j:10.+j*.18)
                accel=1.6 if kind=='accel' else -1.6 if kind=='decel' else 0.
                speed=72.+j*3 if kind=='accel' else 81.-j*3 if kind=='decel' else 72.
                left,right=kind in ('left','hazard'),kind in ('right','hazard')
                # Native signal phase, no image overlay or synthetic brake semantics.
                sample=replace(state,speed_kph=speed,display_speed_kph=speed,accel_mps2=accel,left_signal=left,right_signal=right)
                image=capture(sample,(left and j%2==0,right and j%2==0))
                if j==0: image.save(out/f'native-{name}-{kind}.png',optimize=True)
                frames.append(image.resize((1280,308),Image.Resampling.LANCZOS))
        frames[0].save(out/f'native-{name}-motion.gif',save_all=True,append_images=frames[1:],duration=300,loop=0,disposal=2)
        # Interleave off/on to reduce time drift. Both include identical native data.
        motion.time=SimpleNamespace(monotonic=lambda:10.25)
        fixture=replace(state,accel_mps2=1.6)
        samples={'off':[],'medium':[]}
        for _ in range(2): capture(fixture)
        for i in range(12):
            for level in (('off','medium') if i%2==0 else ('medium','off')):
                style.MOTION_OPTIONS['level']=level
                started=time.perf_counter()
                capture(fixture)
                samples[level].append((time.perf_counter()-started)*1000.)
        report['themes'][name]={level:{'n':len(rows),'median_ms':statistics.median(rows),'p95_ms':sorted(rows)[-1],
                                     'samples_ms':rows} for level,rows in samples.items()}
        style.MOTION_OPTIONS['level']='medium'
    (out/'signature-workload.json').write_text(json.dumps(report,indent=2))
finally:
    motion.time=saved_time
    renderer._turn_signal_lights=saved_lights
    style.MOTION_OPTIONS.clear();style.MOTION_OPTIONS.update(saved_motion)
    renderer.close()

# The road-flow test uses the same native fixture, with explicit synthetic
# freshness flags and pixel-equal safety regions; no image-based effects.
if __name__ == '__main__':
    import subprocess
    subprocess.run([sys.executable, str(Path(__file__).with_name('render_hud_road_flow.py')),
                    str(root), str(out)], check=True)
