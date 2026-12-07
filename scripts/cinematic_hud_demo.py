"""Offline animated visual study from native-rendered synthetic HUD frames.
Never imported by the vehicle renderer; no network, vehicle inputs or control.
"""
from PIL import Image, ImageDraw, ImageFilter, ImageChops
from pathlib import Path

# Calibrated to the existing 1920x462 synthetic straight-road fixture.
# Not a live road estimator; do not reuse these screen-space coordinates
# for curved roads, other layouts, real telemetry, or vehicle control.
def lane_effect_mask(size):
    w,h=size
    mask=Image.new("L",size)
    d=ImageDraw.Draw(mask)
    # Reserve speed/limit widgets, the entire right information panel,
    # vehicle bodies and the upper header. Separate strips on each side.
    for points in (
        ((.268,.34),(.280,.34),(.216,.66),(.195,.95),(.183,.95),(.183,.75)),
        ((.310,.34),(.324,.34),(.522,.95),(.456,.95),(.376,.67)),
    ):
        d.polygon([(round(x*w),round(y*h)) for x,y in points],fill=255)
    return mask

def lane_streaks(draw,size,phase,strength,kind):
    w,h=size
    rgb=(41,209,255) if kind=="accel" else (255,156,64) if kind=="decel" else (54,133,207)
    # Perspective-aligned streams on both road shoulders, never across the
    # central vehicle or the instruments. Flow recedes on deceleration.
    for side in (-1,1):
        for j in range(4):
            for k in range(5):
                p=(k/5 + phase*.45*(1 if kind!="decel" else -1))%1
                start=.10+.76*p
                end=min(1.,start+.045+.21*strength)
                def point(t):
                    y=.34+.61*t
                    x=(.274-(.071+j*.007)*t if side<0
                       else .317+(.141+j*.015)*t)
                    return (round(w*x),round(h*y))
                alpha=round((45+165*strength)*(.35+.65*p))
                draw.line([point(start),point(end)],fill=(*rgb,alpha),
                          width=max(1,round(1+3*strength)))
    return rgb

def glow_frame(base, phase, strength, kind):
    """Phase in [0,1]; strong cinematic light only in offline export."""
    w,h=base.size
    layer=Image.new("RGBA",(w,h))
    d=ImageDraw.Draw(layer)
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
        lane_streaks(d,base.size,phase,strength,kind)
    # Layered soft bloom with sharp cores, not used in on-road renderer.
    bloom=layer.filter(ImageFilter.GaussianBlur(max(2,round(h*.013))))
    if kind not in ("left","right","hazard"):
        mask=lane_effect_mask(base.size)
        # Clip AFTER blur as well, so glow cannot leak into the information cards.
        for artwork in (layer,bloom):
            artwork.putalpha(ImageChops.multiply(artwork.getchannel("A"),mask))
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
