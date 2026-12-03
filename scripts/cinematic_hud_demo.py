"""Offline animated visual study from native-rendered synthetic HUD frames.
Never imported by the vehicle renderer; no network, vehicle inputs or control.
"""
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import math
from pathlib import Path

def glow_frame(base, phase, strength, kind):
    """Phase in [0,1]; strong cinematic light only in offline export."""
    w,h=base.size
    layer=Image.new("RGBA",(w,h))
    d=ImageDraw.Draw(layer)
    cx,cy=w*.49,h*.42
    strength=max(0.,min(1.,strength))
    if kind in ("left","right","hazard"):
        sides=(-1,1) if kind=="hazard" else (-1,) if kind=="left" else (1,)
        rgb=(255,178,39)
        blink=phase<.65
        if blink:
            for side in sides:
                edge=w*.012 if side<0 else w*.988
                for j in range(8):
                    y=h*(.12+j*.105)
                    start=edge-side*w*(.035+.09*phase)
                    tip=edge-side*w*.01
                    d.line([(start,y-h*.032),(tip,y),(start,y+h*.032)],fill=(*rgb,180),width=max(1,round(h*.009)))
                d.line([(edge,h*.04),(edge,h*.96)],fill=(*rgb,220),width=max(1,round(w*.003)))
    else:
        rgb=(41,209,255) if kind=="accel" else (255,156,64) if kind=="decel" else (54,133,207)
        p=phase if kind!="decel" else 1-phase
        # Perspective streaks anchored to a visual vanishing point, not
        # perceived lanes. Their length/width follows the synthetic motion.
        for side in (-1,1):
            for j in range(22):
                v=(j/22+p*.32)%1
                angle=(.20+.76*((j*7)%23)/22)*math.pi/2
                dx=side*math.cos(angle)*w*.70
                dy=math.sin(angle)*h*.96*(-1 if j%3==0 else 1)
                start=.27+.57*v
                end=min(1.3,start+.08+.34*strength)
                a=(cx+dx*start,cy+dy*start)
                b=(cx+dx*end,cy+dy*end)
                alpha=round((35+180*strength)*(.3+.7*v))
                d.line([a,b],fill=(*rgb,alpha),width=max(1,round(1+3*strength)))
        # Long speed light rails. This is not the native speed/limit gauge.
        margin=round(w*.025)
        y=round(h*.95)
        length=round((w*.25+w*.18*strength)*(.65+.35*phase))
        for side in (-1,1):
            x=margin if side<0 else w-margin
            d.line([(x,y),(x-side*length,y)],fill=(*rgb,180),width=max(1,round(h*.009)))
    # Layered soft bloom with sharp cores, not used in on-road renderer.
    bloom=layer.filter(ImageFilter.GaussianBlur(max(2,round(h*.022))))
    image=Image.alpha_composite(base.convert("RGBA"),bloom)
    image=Image.alpha_composite(image,layer)
    draw=ImageDraw.Draw(image)
    draw.rectangle((0,0,w,28),fill=(4,8,15,245))
    draw.text((12,7),"OFFLINE CINEMATIC DEMO  /  SYNTHETIC TELEMETRY  /  "+kind.upper(),fill=(226,243,255,255))
    return image.convert("RGB")

def export_cinematic(out, capture, state, replace):
    out=Path(out)
    frames=[]
    for kind in ("cruise","accel","decel","left","right","hazard"):
        for i in range(8):
            p=i/7
            speed=72+16*p if kind=="accel" else 88-16*p if kind=="decel" else 72.
            left=kind in ("left","hazard")
            right=kind in ("right","hazard")
            lit=p<.65
            sample=replace(state,speed_kph=speed,display_speed_kph=speed,accel_mps2=1.5 if kind=="accel" else -1.5 if kind=="decel" else 0.,
                           left_signal=left,right_signal=right)
            # Native renderer draws the matching speed and light state.
            base=capture(sample,signals=(left and lit,right and lit))
            strength=p if kind=="accel" else 1-p if kind=="decel" else .13
            frame=glow_frame(base,p,strength,kind)
            frames.append(frame)
            if i==3:
                frame.save(out/("cinematic-"+kind+".png"),optimize=True)
    # Reduce GIF dimensions only; full native-resolution stills are retained.
    small=[im.resize((1280,308),Image.Resampling.LANCZOS) for im in frames]
    small[0].save(out/"cinematic-offline-demo.gif",save_all=True,append_images=small[1:],duration=100,loop=0,disposal=2,optimize=False)
