from pathlib import Path
import sys, json, statistics, importlib.util
from PIL import Image, ImageChops
root,out,prior=map(lambda p:Path(p).resolve(),sys.argv[1:4])
out.mkdir(parents=True,exist_ok=True)
source=Path(__file__).with_name('render_hud_signatures.py').read_text()
cut=source.index('\ntry:\n    assert glyphs_valid')
sys.argv=['compare.py',str(root),str(out)]
ns={}
exec(compile(source[:cut],'<native fixture>','exec'),ns)
r=ns['renderer']; state=ns['state']; style=ns['style']; motion=ns['motion'];cap=ns['capture']
replace=ns['replace'];time=ns['time'];SimpleNamespace=ns['SimpleNamespace']
spec=importlib.util.spec_from_file_location('prior_motion',prior)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
current=motion.effect_lines
report={'scope':'native Linux render+PNG readback/decode, same synthetic fixture; not Mac or JetLink performance','themes':{}}
try:
    assert ns['glyphs_valid'](ns['rl'],r._font_for_text(ns['PROBE']),tuple(sorted(set(map(ord,ns['PROBE'])))))
    style.HUD_PANEL='auto';style.PHOTO_ENABLED=False
    style.MOTION_OPTIONS.update(level='medium',motion=True,turn=True,hazard=True,night=False)
    for theme in ns['names']:
        style.HUD_THEME=theme
        counts={}
        for label,fn in [('before',old.effect_lines),('after',current)]:
            motion.effect_lines=fn
            frames=[]
            for accel in (1.6,-1.6):
                fixture=replace(state,accel_mps2=accel)
                crops=[]
                for j in range(8):
                    motion.time=SimpleNamespace(monotonic=lambda j=j:10.+j*.075)
                    im=cap(fixture)
                    crops.append(im.crop((0,0,24,462)))
                    if j==0: im.save(out/f'{theme}-{label}-{"accel" if accel>0 else "decel"}.png')
                    frames.append(im.resize((1280,308),Image.Resampling.LANCZOS))
                # Left 24 pixels only: count frame-to-frame differences, not a safety score.
                counts[label+('accel' if accel>0 else 'decel')]=sum(sum(p!=(0,0,0) for p in ImageChops.difference(a,b).getdata()) for a,b in zip(crops,crops[1:]))
            frames[0].save(out/f'{theme}-{label}.gif',save_all=True,append_images=frames[1:],duration=75,loop=0,disposal=2)
        fixture=replace(state,accel_mps2=1.6)
        motion.time=SimpleNamespace(monotonic=lambda:10.25)
        timings={'before':[],'after':[]}
        for j in range(12):
            for label in (('before','after') if j%2==0 else ('after','before')):
                motion.effect_lines=old.effect_lines if label=='before' else current
                start=time.perf_counter();cap(fixture)
                timings[label].append((time.perf_counter()-start)*1000)
        # Native signals, guard, off and cruise geometry must be exactly unchanged.
        for kwargs in ({},{'left_signal':True},{'right_signal':True},{'left_signal':True,'right_signal':True},{'gear_text':'P'},{'gear_text':'R'},{'camera_view_mode':2},{'surround_view_active':True},{'onroad':False},{'alert':object()}):
            ss=replace(state,**kwargs)
            lights=(bool(ss.left_signal),bool(ss.right_signal))
            assert current(ss,lights,10.,'medium',theme=theme)==old.effect_lines(ss,lights,10.,'medium',theme=theme), (theme,kwargs)
        report['themes'][theme]={'changed_edge_pixel_samples':counts,**{k:{'median_ms':statistics.median(v),'samples_ms':v} for k,v in timings.items()}}
        print(theme,report['themes'][theme]['changed_edge_pixel_samples'],*(round(statistics.median(v),2) for v in timings.values()),flush=True)
    (out/'paired-workload.json').write_text(json.dumps(report,indent=2))
finally:
    motion.effect_lines=current
    motion.time=ns['saved_time']
    r.close()
