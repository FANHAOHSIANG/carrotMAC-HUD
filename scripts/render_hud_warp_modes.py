"""Native selectable classic/sweep audit. Synthetic vehicle data; no added art."""
from pathlib import Path
from dataclasses import replace
from PIL import Image, ImageChops
import json, statistics, sys, time
root,out=map(lambda p:Path(p).resolve(),sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
source=Path(__file__).with_name('render_hud_warp.py').read_text()
ns={'__file__':str(Path(__file__).with_name('render_hud_warp.py'))};exec(compile(source[:source.index('\ntry:\n    assert ns[')],'<existing warp fixture>','exec'),ns)
r=ns['r'];style=ns['style'];warp=ns['warp'];capture=ns['capture'];state=ns['state'];clock=ns['clock']
base=ns['base_t'];draw=warp.draw_background
saved_mode=warp.WARP_STYLE;saved_enabled=warp.WARP_ENABLED
report={'synthetic':True,'native_renderer':True,'source':'mode selector, not image effects',
        'size':[1920,462],'scope':'Linux native rendering + PNG readback/decode; not Mac/JetLink latency',
        'modes':{},'guards':[],'default_style':warp.warp_style_choice({})}
boxes=((0,0,370,462),(1375,0,1920,462),(750,150,900,462),(1140,30,1280,210),(1230,350,1370,462))
try:
    assert ns['ns']['glyphs_valid'](ns['ns']['rl'],r._font_for_text(ns['ns']['PROBE']),tuple(sorted(set(map(ord,ns['ns']['PROBE'])))))
    style.HUD_PANEL='auto';style.PHOTO_ENABLED=False;warp.WARP_ENABLED=True
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['ns']['names']:
        style.HUD_THEME=theme
        samples_by_mode={}
        for mode in warp.WARP_STYLES:
            warp.WARP_STYLE=mode;r._mac_warp_gate=warp.WarpGate()
            frames=[];amounts=[];speed=72.
            for i in range(96):
                clock.now=base+i*.04
                accel=.6 if i<16 else 2.4 if i<72 else .8
                speed+=accel*.04*3.6
                fixture=replace(state,speed_kph=speed,display_speed_kph=speed,accel_mps2=accel)
                im=capture(fixture);amounts.append(r._mac_warp_gate.amount)
                if i in (10,48,94):
                    tag={10:'gentle',48:'strong',94:'released'}[i]
                    im.save(out/f'{theme}-{mode}-{tag}.png',optimize=True)
                frames.append(im.resize((1280,308),Image.Resampling.LANCZOS))
            assert not any(amounts[:25]) and amounts[32]>.5 and not any(amounts[80:]),(theme,mode)
            frames[0].save(out/f'{theme}-{mode}-selectable.gif',save_all=True,append_images=frames[1:],duration=40,loop=0,disposal=2)
            r._mac_warp_gate=warp.WarpGate()
            for i in range(14):
                clock.now=base+i*.06;capture(replace(state,accel_mps2=2.4))
            fixture=replace(state,accel_mps2=2.4)
            warp.draw_background=lambda *a,**k:None
            capture(fixture);off=capture(fixture)
            warp.draw_background=draw;on=capture(fixture)
            assert ImageChops.difference(off,on).getbbox(),(theme,mode,'missing art')
            for box in boxes:
                assert ImageChops.difference(off.crop(box),on.crop(box)).getbbox() is None,(theme,mode,box)
            samples_by_mode[mode]=on.copy()
            r._mac_warp_gate=warp.WarpGate();clock.now=base+1.
            gentle=replace(state,accel_mps2=.6)
            capture(gentle);a=capture(gentle)
            warp.draw_background=lambda *a,**k:None;b=capture(gentle)
            assert ImageChops.difference(a,b).getbbox() is None,(theme,mode,'gentle')
            warp.draw_background=draw
            from cluster_models import ClusterAlert
            for changes in ({'gear_text':'P'},{'gear_text':'R'},{'gear_valid':False},
                            {'road_edge_filter_active':False},{'left_signal':True},{'right_signal':True},
                            {'surround_view_active':True},{'camera_view_mode':2},
                            {'alert':ClusterAlert('離線警示','請注意前方',size=2,status=2)}):
                r._mac_warp_gate=warp.WarpGate();r._mac_warp_gate.active=True;r._mac_warp_gate.amount=1.
                clock.now+=.04;capture(replace(fixture,**changes))
                assert r._mac_warp_gate.amount==0.,(theme,mode,changes)
                report['guards'].append([theme,mode,next(iter(changes))])
            r._mac_warp_gate=warp.WarpGate()
            for i in range(14):
                clock.now=base+i*.06;capture(replace(state,accel_mps2=2.4))
            timing={'off':[],'on':[]}
            for i in range(8):
                for opt in (('off','on') if i%2==0 else ('on','off')):
                    warp.draw_background=draw if opt=='on' else lambda *a,**k:None
                    start=time.perf_counter();capture(fixture)
                    timing[opt].append((time.perf_counter()-start)*1000.)
            warp.draw_background=draw
            report['modes'][theme+'/'+mode]={'gate_amounts':amounts,'gentle_pixel_equal':True,
                'protected_regions_pixel_equal':True,**{k:{'samples_ms':v,'median_ms':statistics.median(v)} for k,v in timing.items()}}
            print(theme,mode,'GENTLE_OFF STRONG_ON RELEASE_OFF PROTECTED_PASS',flush=True)
        assert ImageChops.difference(samples_by_mode['classic'],samples_by_mode['sweep']).getbbox(),theme
    (out/'warp-modes-verification.json').write_text(json.dumps(report,indent=2))
finally:
    warp.draw_background=draw;warp.WARP_STYLE=saved_mode;warp.WARP_ENABLED=saved_enabled
    ns['native'].time=ns['original_time'];ns['ns']['motion'].time=ns['ns']['saved_time'];r.close()
