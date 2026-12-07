"""Native rendering of reviewed, anonymous recorded guard traces; no vehicle I/O.
Speed/acceleration and sensor flags are recorded. Display mode/theme are chosen
for the offline test. No original images, GPS, identities, routes or fake targets.
"""
import argparse
import importlib.util
import io
import json
import os
from pathlib import Path
import statistics
import sys
import time
from dataclasses import replace
from PIL import Image, ImageChops
import gc


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--baseline',type=Path,required=True)
    p.add_argument('--case',choices=('case-1','case-2','case-3'))
    a=p.parse_args();root=a.root.resolve();out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    os.environ['CARROT_HUD_DIR']=str(out/'.offline-empty')
    sys.path[:0]=[str(root),str(root/'openpilot/selfdrive/carrot/cluster')]
    import pyray as rl
    import cluster_renderer as native
    from cluster_renderer import ClusterUiRenderer
    from cluster_models import ClusterUiState,ClusterAlert
    from hud_cjk_font import glyphs_valid,PROBE
    import hud_style as style
    import hud_motion_art as motion
    import hud_warp as candidate
    spec=importlib.util.spec_from_file_location('hud_warp_baseline',a.baseline)
    baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)
    data=json.loads((Path(__file__).parent/'fixtures/hud-anonymous-guard-traces.json').read_text())
    blank=ClusterUiState(speed_kph=0.,accel_mps2=0.,steering=0.,
        speed_limit_kph=None,speed_limit_source=None,cruise_kph=None,cruise_display_state='off',
        gear_text=None,cruise_gap=None,lfa_active=None,left_signal=False,right_signal=False,
        left_blindspot=False,right_blindspot=False,lane_change=None,lane_change_phase='off',
        lane_change_progress=0.,highlight_lane=None,highlight_lane_offset=None,ego_lane_offset=0.,
        road_view_lane_position=0.,camera_lane_center_offset_m=None,lane_width_m=3.6,
        steering_angle_deg=None,surround_yaw_deg=0.,surround_pitch_deg=0.,surround_view_active=False,
        lanes=())
    renderer=ClusterUiRenderer(width=1920,height=462,theme_mode='dark',screen_mode=0,language='zh-TW')
    renderer.open(hidden=True)
    # Freeze one actual offline Linux host sample; never interpret it as Mac/vehicle telemetry.
    fixed_host_stats=renderer._system_stats.sample()
    renderer._system_stats.sample=lambda:fixed_host_stats
    assert glyphs_valid(rl,renderer._font_for_text(PROBE),tuple(sorted(set(map(ord,PROBE)))))
    savedtime=native.time
    class Clock:
        now=time.monotonic()
        def monotonic(self):return self.now
        def perf_counter(self):return self.now
        def __getattr__(self,key):return getattr(savedtime,key)
    clock=Clock();base=clock.now;native.time=clock;motion.time=clock
    style.HUD_THEME='hyundai';style.HUD_PANEL='monitor';style.PHOTO_ENABLED=False
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    # Replay is deliberately disconnected from live snapshot preferences.
    style.refresh_remote=lambda *args,**kwargs:None
    reports=[]
    # This run explicitly selects the monitor layout, not the navigation layout.
    # Use the renderer's own panel/gauge anchors rather than NAV-mode rectangles.
    protected=None
    def capture(s):
        im=Image.open(io.BytesIO(renderer.render_to_png_bytes(s))).convert('RGB');im.load()
        assert im.size==(1920,462)
        return im
    try:
        for clip in data['clips']:
            if a.case and clip['id'] != a.case:continue
            for mode in ('classic','sweep'):
                metrics={}
                for label,module in (('before',baseline),('after',candidate)):
                    sys.modules['hud_warp']=module
                    module.WARP_ENABLED=True;module.WARP_STYLE=mode
                    module.REMOTE_WARP_STATUS='local';module.WARP_THRESHOLDS=(1.8,1.2,.35)
                    renderer._mac_warp_gate=module.WarpGate()
                    frames=[];states=[];cost=[];comparisons=0;violations=[]
                    for i,(v,aego,bits) in enumerate(clip['rows']):
                        f={k:bool(bits&(1<<j)) for j,k in enumerate(data['bit_names'])}
                        clock.now=base+i*clip['step']
                        sample=replace(blank,speed_kph=v*3.6,display_speed_kph=v*3.6,accel_mps2=aego,
                            onroad=f['onroad'],gear_valid=f['fresh_all'] and f['can_valid'],
                            gear_text='D' if f['drive'] else None,road_edge_filter_active=f['fresh_all'],
                            left_signal=f['left_signal'],right_signal=f['right_signal'],
                            left_blindspot=f['left_blindspot'],right_blindspot=f['right_blindspot'],
                            live_brake_lamps=f['brake_lamps'],longitudinal_plan_fcw=f['plan_fcw'],
                            longitudinal_plan_should_stop=f['plan_stop'],hard_brake_predicted=f['hard_brake'],
                            should_stop=f['model_stop'],lane_change_phase='active' if f['lane_change'] else 'off',
                            alert=ClusterAlert('離線警示','請注意前方',size=2) if f['visible_alert'] else None)
                        if i == 0:
                            center=960-renderer._world_view_shift_x(sample)
                            panel=native.NAVI_LIVE_PANEL_X
                            gx=native.SIDE_GAUGE_LEFT_CENTER_X
                            tx=native.TPMS_STATUS_CENTER_X
                            protected=((0,0,370,462),(panel,0,1920,462),
                                       (round(center-75),150,round(center+75),462),
                                       (gx-45,44,gx+native.SIDE_GAUGE_COLUMN_GAP+45,375),(tx-59,350,tx+59,462))
                            capture(sample);capture(sample)
                            renderer._mac_warp_gate=module.WarpGate()
                        started=time.perf_counter();im=capture(sample);cost.append((time.perf_counter()-started)*1000.)
                        g=renderer._mac_warp_gate
                        d=g.diagnostics() if hasattr(g,'diagnostics') else dict(active=g.active,amount=g.amount)
                        states.append(dict(t=round(i*clip['step'],4),**d))
                        if i%25==0 or (g.active and comparisons<8):
                            drawing=module.draw_background
                            try:
                                module.draw_background=lambda *args,**kwargs:None
                                without=capture(sample)
                            finally:module.draw_background=drawing
                            for box in protected:
                                difference=ImageChops.difference(im.crop(box),without.crop(box))
                                if difference.getbbox() is not None:
                                    violations.append({'frame':i,'region':box,'bbox':difference.getbbox()})
                                    if len(violations)==1:
                                        im.save(out/f'{clip["id"]}-{mode}-{label}-overlap.png')
                                        without.save(out/f'{clip["id"]}-{mode}-{label}-without-art.png')
                                if label=='after':
                                    assert difference.getbbox() is None,(clip['id'],mode,label,box)
                            if g.amount==0:assert ImageChops.difference(im,without).getbbox() is None
                            comparisons+=1
                        if i==max(range(len(clip['rows'])),key=lambda j:clip['rows'][j][1]):
                            im.save(out/f"{clip['id']}-{mode}-{label}.png")
                        frames.append(im.resize((1280,308),Image.Resampling.LANCZOS))
                    frames[0].save(out/f"{clip['id']}-{mode}-{label}.gif",save_all=True,append_images=frames[1:],
                                   duration=40,loop=0,disposal=2)
                    frames.clear();gc.collect()
                    metrics[label]={'states':states,'protected_comparisons':comparisons,'protected_violations':violations,
                        'median_render_readback_ms':statistics.median(cost),'samples':len(cost)}
                assert [s['active'] for s in metrics['before']['states']]==[s['active'] for s in metrics['after']['states']]
                active=[s['active'] for s in metrics['after']['states']]
                starts=sum(v and (i==0 or not active[i-1]) for i,v in enumerate(active))
                assert starts==(1 if clip['id']=='case-3' else 0),(clip['id'],mode,starts)
                if clip['id']=='case-3':
                    pairs=[]
                    with Image.open(out/f'{clip["id"]}-{mode}-before.gif') as b, Image.open(out/f'{clip["id"]}-{mode}-after.gif') as n:
                        assert b.n_frames==n.n_frames
                        for frame_index in range(b.n_frames):
                            b.seek(frame_index);n.seek(frame_index)
                            canvas=Image.new('RGB',(960,462))
                            canvas.paste(b.convert('RGB').resize((960,231)),(0,0))
                            canvas.paste(n.convert('RGB').resize((960,231)),(0,231))
                            pairs.append(canvas)
                    pairs[0].save(out/f'{clip["id"]}-{mode}-comparison.gif',save_all=True,append_images=pairs[1:],duration=40,loop=0,disposal=2)
                    pairs.clear();gc.collect()
                reports.append({'case':clip['id'],'style':mode,'activation_starts':starts,'versions':metrics})
                print(clip['id'],mode,'PASS','starts',starts,flush=True)
        report={'native_renderer':True,'recorded_guard_trace':True,'source_commit':data['source_commit'],
            'original_video':False,'scene':'abstract test view; no sensed road geometry, navigation or detected targets supplied',
            'monitor_panel':'one frozen offline Linux host statistics sample, not historical Mac performance',
            'display_profile':data['display_profile'],'sample_policy':'25Hz causal hold of recorded data, no live C4-to-Mac latency',
            'scope':'sensor-guard replay under explicit offline display settings; not complete historical Mac UI reconstruction',
            'cost_scope':'Linux renderer plus PNG readback and decoding, not Mac GPU/JetLink delay','cases':reports}
        (out/'native-guard-replay.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    finally:
        sys.modules['hud_warp']=candidate;native.time=savedtime;motion.time=savedtime;renderer.close()


if __name__=='__main__':main()
