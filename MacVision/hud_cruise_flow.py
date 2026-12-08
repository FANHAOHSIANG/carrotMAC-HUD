"""Shared display-only cruising streaks; no vehicle writes or synthetic geometry."""
import math


def finite(v):
    return type(v) in (int, float) and math.isfinite(v)


def eligible(state, now, received, deadline, brake_attr):
    """Caller supplies source-derived receipt/deadline, never frame creation time."""
    speed = getattr(state, 'speed_kph', None)
    accel = getattr(state, 'accel_mps2', None)
    if not all(finite(v) for v in (now, received, deadline, speed, accel)):
        return False
    if not (0 <= received <= now < deadline and now-received < .25 and 1 <= speed <= 350 and abs(accel) <= 8):
        return False
    if (not getattr(state, 'onroad', False) or getattr(state, 'gear_text', None) not in ('D', '1', '2', '3', '4', '5', '6', '7', '8')
            or not getattr(state, 'road_edge_filter_active', False) or getattr(state, 'camera_view_mode', None) != 0
            or getattr(state, 'surround_view_active', True) or getattr(state, 'alert', None) is not None
            or getattr(state, brake_attr, None) is not False):
        return False
    flags = ('left_signal', 'right_signal', 'left_blindspot', 'right_blindspot', 'hard_brake_predicted',
             'longitudinal_plan_fcw', 'should_stop', 'longitudinal_plan_should_stop', 'lane_change')
    return not any(getattr(state, k, False) for k in flags) and getattr(state, 'lane_change_phase', None) in ('idle', 'off', 'inactive')


class CruiseGate:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = self.received = self.context = None
        self.phase = self.amount = 0.

    def step(self, speed, now, received, *, enabled, context):
        if not enabled or not all(finite(v) for v in (speed, now, received)) or not 1 <= speed <= 350 or not 0 <= now-received < .25:
            self.reset()
            return
        if (self.context != context or self.last is None or not 0 <= now-self.last <= .25
                or not 0 <= received-self.received <= .25):
            self.reset()
        dt = 0. if self.last is None else now-self.last
        self.last, self.received, self.context = now, received, context
        ratio = min(1., speed/130.)
        self.amount = ratio ** .55
        self.phase = (self.phase + dt*(.18+.82*ratio)) % 1.


def _clip(seg, planes):
    x,y,xx,yy = seg
    lo,hi = 0.,1.
    for a,b,c in planes:
        p,d = a*x+b*y+c, a*(xx-x)+b*(yy-y)
        if abs(d) < 1e-12:
            if p < 0: return None
        elif d > 0: lo = max(lo,-p/d)
        else: hi = min(hi,-p/d)
        if lo >= hi: return None
    return x+(xx-x)*lo,y+(yy-y)*lo,x+(xx-x)*hi,y+(yy-y)*hi


def mask_segments(lines, regions, width, height):
    if min(width,height) <= 0: return ()
    result = []
    for x,y,xx,yy,thick,rgb,alpha in lines:
        radius = thick*height/480./2.+1.
        pieces = ((x,y,xx,yy),)
        for l,t,r,b in regions:
            box=((l-radius)/width,(t-radius)/height,(r+radius)/width,(b+radius)/height)
            next_pieces=[]
            for seg in pieces:
                cut=_clip(seg,((1,0,-box[0]),(-1,0,box[2]),(0,1,-box[1]),(0,-1,box[3])))
                if cut is None: next_pieces.append(seg); continue
                a,c,d,e=cut
                if abs(seg[0]-a)+abs(seg[1]-c)>1e-8: next_pieces.append((seg[0],seg[1],a,c))
                if abs(seg[2]-d)+abs(seg[3]-e)>1e-8: next_pieces.append((d,e,seg[2],seg[3]))
            pieces=tuple(next_pieces)
        result.extend((*seg,thick,rgb,alpha) for seg in pieces)
    return tuple(result[:160])


def cruise_streaks(cx, phase, amount, accent, night, right, level='medium'):
    """Fixed rays with continuous rearward depth motion. Never draw a road estimate."""
    if not all(finite(v) for v in (cx,phase,amount,right)) or not .24<cx<.55 or amount<=0 or level not in ('low','medium'):
        return ()
    amount=min(1.,amount)
    cap=(130 if level=='low' else 194)*(.76 if night else 1.)
    core=tuple(round(c+(255-c)*.48) for c in accent)
    result=[]
    for side in (-1,1):
        edge=.195 if side<0 else right
        planes=((1,0,-.205),(-1,0,right),(0,1,-.25),(0,-1,.93),
                (side,0,-side*cx-.065),(side,-.20,-side*cx-.065+.20*.34))
        for i,target_y in enumerate((.23,.42,.61,.80,1.04,1.25)):
            for j in range(3):
                u=(phase+i*.381966+j/3.+(.173 if side>0 else 0.))%1.
                head=1./(2.5-2.08*u)
                tail=head*(.72-.14*amount)
                dx,dy=edge-cx,target_y-.34
                seg=_clip((cx+dx*tail,.34+dy*tail,cx+dx*head,.34+dy*head),planes)
                if seg is None: continue
                alpha=cap*amount*min(1.,u*8.,(1.-u)*12.,.35+head)
                width=2.6+4.0*min(1.,head)*amount
                for thickness,rgb,gain in ((width+9.,accent,.20),(width+3.,accent,.45),(width,core,1.)):
                    opacity=round(alpha*gain)
                    if opacity: result.append((*seg,thickness,rgb,opacity))
    return tuple(result[:160])
