"""Shared, display-only perimeter accents. No car writes or synthetic warnings."""
import math
import os
import time

CYAN=(67,191,233)
COAST=(125,174,204)
AMBER=(238,174,64)
LEVELS=("off","low","medium","demo")

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def effect_lines(state,lights,now,level="off",motion=True,turn=True,hazard=True,night=True,offline_demo=False,theme="technology"):
    if (level not in LEVELS or level=="off" or not finite(now)
            or getattr(state,"camera_view_mode",None)!=0
            or getattr(state,"surround_view_active",True)
            or getattr(state,"alert",None) is not None):
        return ()
    onroad=getattr(state,"onroad",False)
    if (not onroad and not offline_demo) or (onroad and offline_demo):
        return ()
    gear=getattr(state,"gear_text",None)
    speed=getattr(state,"speed_kph",None)
    accel=getattr(state,"accel_mps2",None)
    if gear not in ("D","P","N") or not finite(speed) or not 0<=speed<=350 or not finite(accel) or abs(accel)>15:
        return ()
    cap=130 if offline_demo and level=="demo" else (48 if level=="low" else 65)
    if night:
        cap=round(cap*.65)
    from hud_signature import SIGNATURES
    accent=SIGNATURES.get(theme,(None,CYAN,None))[1] if theme not in ("ar","technology") else CYAN
    coast=COAST if theme in ("ar","technology") else tuple(round(c*.35+190*.65) for c in accent)
    result=[]
    def line(a,b,c,d,width,color,alpha):
        alpha=max(0,min(cap,round(alpha)))
        if alpha:
            # Wider core + faint local halo, not fullscreen bloom. Keep old
            # alpha caps, native blink phase, warning and camera suppression.
            core=width*(1.4 if level=="low" else 2.)
            if level!="low":
                result.append((a,b,c,d,core+4.,color,max(1,round(alpha*.20))))
            result.append((a,b,c,d,core,color,alpha))
    left,right=bool(getattr(state,"left_signal",False)),bool(getattr(state,"right_signal",False))
    ll,rr=lights
    # Native blink phase only; motion yields even during the dark phase.
    if left or right:
        if (left and right and hazard) or (left!=right and turn):
            for side,lit in ((0,left and ll),(1,right and rr)):
                if not lit:
                    continue
                x=.004 if side==0 else .996
                dx=.014 if side==0 else -.014
                for i in range(5):
                    y=.12+i*.16
                    line(x+dx,y,x,y+.0425,2.,AMBER,cap*(1.-i*.09))
                    line(x+dx,y+.085,x,y+.0425,2.,AMBER,cap*(1.-i*.09))
                line(x,.08,x,.92,2.,AMBER,cap)
        return tuple(result)
    if not motion or gear!="D":
        return ()
    # Fixed decorative 0-160 km/h scale; never indicates a legal limit.
    ratio=min(1.,speed/160.)
    strength=min(1.,max(0.,(abs(accel)-.15)/1.8))
    phase=(now*.8)%1.
    if accel<0:
        phase=1.-phase
    for side in (0,1):
        for i in range(16):
            x=.018+i*.008 if side==0 else .982-i*.008
            dx=.005 if side==0 else -.005
            amount=max(0.,min(1.,ratio*16-i))
            if amount:
                line(x,.006,x+dx*amount,.006,2.,accent,cap*.75)
        # Translate short decorative pulses instead of flashing stationary
        # slashes. Confine them to the existing perimeter band; fade at wrap.
        # The native turn/hazard path above remains completely unchanged.
        if strength and speed > 0.:
            x=.004 if side==0 else .996
            inward=1 if side==0 else -1
            length=.052 if theme=="hyundai" else .09 if theme=="tesla" else .115
            dx=(.004 if theme in ("hyundai","tesla") else .012)*inward
            count=4 if theme in ("tesla","hyundai") else 5
            for i in range(count):
                u=(phase+i/count)%1.
                y=.08+.72*u
                fade=min(1.,u*8.,(1.-u)*8.)
                alpha=cap*strength*fade*(.65+.35*math.sin(math.pi*u))
                color=accent if accel>=0 else coast
                line(x,y,x+dx,y+length,2.,color,alpha)
                if theme=="hyundai":
                    line(x+dx,y+.018,x+2*dx,y+.018+length*.52,1.,color,alpha*.72)
    return tuple(result)

def draw(rl,state,lights,width,height,*,level=None,motion=True,turn=True,hazard=True,night=True,theme="technology"):
    selected=os.environ.get("CARROT_HUD_MOTION","off") if level is None else level
    for x,y,xx,yy,thick,rgb,alpha in effect_lines(state,lights,time.monotonic(),selected,motion,turn,hazard,night,theme=theme):
        rl.draw_line_ex(rl.Vector2(x*width,y*height),rl.Vector2(xx*width,yy*height),thick,rl.Color(*rgb,alpha))
