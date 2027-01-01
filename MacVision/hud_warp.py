"""Opt-in background streaks, sustained positive acceleration only. Display I/O only.
No sensed geometry, vehicle writes, transport changes, textures or model inference.
Thresholds are provisional visual settings, not vehicle/control safety thresholds.
"""
import math
from hud_signature import SIGNATURES
from hud_style import read_config
from hud_cruise_flow import CruiseGate, eligible as cruise_eligible, cruise_streaks, mask_segments

# Local opt-in only. Existing configs keep the latest sweep; neither style
# can turn the master switch on. Unknown values fail back to the same default.
WARP_STYLES = ("classic", "sweep")
WARP_STYLE_NAMES = ("經典光條（舊版）", "連續後掠（新版）")

def warp_style_choice(data):
    value = data.get("motion_warp_style") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value in WARP_STYLES else "sweep"

_warp_config = read_config()
LOCAL_WARP_ENABLED = _warp_config.get("motion_warp", False) is True
WARP_ENABLED = LOCAL_WARP_ENABLED
WARP_STYLE = warp_style_choice(_warp_config)

ON_ACCEL = 1.8
OFF_ACCEL = 1.2
DWELL_S = .35
ATTACK_S = .18
FADE_S = .25
MAX_GAP_S = .25
MAX_DRAW_CALLS = 400
THEMES = ('ar','technology','premium','bmw','hyundai','tesla','fusion')

def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


# Local display tuning; existing installations keep all original defaults.
THRESHOLD_KEYS = ("motion_warp_on_mps2", "motion_warp_off_mps2", "motion_warp_dwell_s")
DEFAULT_THRESHOLDS = (ON_ACCEL, OFF_ACCEL, DWELL_S)


def validate_thresholds(data):
    """Reject malformed settings as a group; never clamp toward easier activation."""
    if not isinstance(data, dict):
        raise ValueError("加速度設定必須是物件。")
    values = tuple(data.get(key, default) for key, default in zip(THRESHOLD_KEYS, DEFAULT_THRESHOLDS))
    try:
        valid = all(finite(value) for value in values)
    except (OverflowError, ValueError):
        valid = False
    if not valid:
        raise ValueError("請輸入有限數字；不可使用空值、布林值、字串、NaN 或無限大。")
    on, off, dwell = map(float, values)
    if not .5 <= on <= 4.:
        raise ValueError("啟動加速度範圍為 0.5–4.0 m/s²。")
    if not .1 <= off <= 3.9 or off + .1 > on + 1e-9:
        raise ValueError("退出加速度至少 0.1 m/s²，且須比啟動值低至少 0.1 m/s²。")
    if not .30 <= dwell <= 2.:
        raise ValueError("持續時間範圍為 0.30–2.00 秒。")
    return on, off, dwell


def threshold_settings(data):
    """Missing keys use defaults; any invalid group falls back to all defaults."""
    try:
        return validate_thresholds(data)
    except ValueError:
        return DEFAULT_THRESHOLDS


WARP_THRESHOLDS = threshold_settings(_warp_config)

# Local values are immutable fallbacks; incoming display preferences never write
# appearance.json, car parameters or any model/transport state.
LOCAL_WARP_STYLE = WARP_STYLE
LOCAL_WARP_THRESHOLDS = WARP_THRESHOLDS
REMOTE_WARP_STATUS = "local"


def _snapshot_integer(values, key):
    """Canonical bounded base64 integer. Distinguish zero/local from malformed."""
    from base64 import b64decode
    value = values.get(key)
    if not isinstance(value, str) or len(value) > 16:
        return None
    try:
        raw = b64decode(value, validate=True)
        if not raw or len(raw) > 4 or not raw.isdigit():
            return None
        number = int(raw)
        return number if raw == str(number).encode() else None
    except (TypeError, ValueError):
        return None


def remote_preferences(values):
    """One complete Web threshold group, or local. Invalid Web groups disable art."""
    from hud_style import remote_warp
    if not isinstance(values, dict):
        return LOCAL_WARP_ENABLED, LOCAL_WARP_STYLE, LOCAL_WARP_THRESHOLDS, "local"
    enabled = remote_warp(values, LOCAL_WARP_ENABLED)
    mode = _snapshot_integer(values, "ClusterMacHudWarpStyle")
    style = {1: "classic", 2: "sweep"}.get(mode, LOCAL_WARP_STYLE)
    source = _snapshot_integer(values, "ClusterMacHudWarpThresholdSource")
    if "ClusterMacHudWarpThresholdSource" not in values or source == 0:
        return enabled, style, LOCAL_WARP_THRESHOLDS, "local"
    if source != 1:
        return enabled, style, LOCAL_WARP_THRESHOLDS, "invalid-web-source"
    keys = ("ClusterMacHudWarpOnAccel", "ClusterMacHudWarpOffAccel", "ClusterMacHudWarpDwellMs")
    raw = tuple(_snapshot_integer(values, key) for key in keys)
    if any(value is None for value in raw):
        return enabled, style, LOCAL_WARP_THRESHOLDS, "incomplete-web-thresholds"
    on, off, dwell = raw
    try:
        thresholds = validate_thresholds(dict(zip(THRESHOLD_KEYS, (on / 10., off / 10., dwell / 1000.))))
    except ValueError:
        return enabled, style, LOCAL_WARP_THRESHOLDS, "invalid-web-thresholds"
    return enabled, style, thresholds, "web"


def apply_remote_settings(values):
    global WARP_ENABLED, WARP_STYLE, WARP_THRESHOLDS, REMOTE_WARP_STATUS
    WARP_ENABLED, WARP_STYLE, WARP_THRESHOLDS, REMOTE_WARP_STATUS = remote_preferences(values)


def allowed(s):
    if (getattr(s,'onroad',False) is not True
        or getattr(s,'gear_valid',False) is not True
        or getattr(s,'road_edge_filter_active',False) is not True
        or getattr(s,'gear_text',None) != 'D'
        or getattr(s,'camera_view_mode',None) != 0
        or getattr(s,'surround_view_active',True)
        or getattr(s,'alert',None) is not None):
        return False
    for k in ('left_signal','right_signal','left_blindspot','right_blindspot',
              'hard_brake_predicted','longitudinal_plan_fcw','should_stop',
              'longitudinal_plan_should_stop','live_brake_lamps'):
        if getattr(s,k,False): return False
    if getattr(s,'lane_change',None) or getattr(s,'lane_change_phase','off') not in ('idle','off','inactive'):
        return False
    v,a=getattr(s,'speed_kph',None),getattr(s,'accel_mps2',None)
    return finite(v) and 1<=v<=350 and finite(a) and 0<a<=8

class WarpGate:
    """A renderer-local latch. Warnings/invalid data cut immediately, never fade."""
    def __init__(self, config=None):
        # Read once, not each frame. Reset clears animation but retains tuning.
        self.on_accel, self.off_accel, self.dwell_s = (WARP_THRESHOLDS if config is None
                                                    else threshold_settings(config))
        self.reset()
    def reset(self):
        self.last_t=None; self.pending=None; self.active=False; self.amount=0.
        self.phase=0.; self.context=None; self.last_state=None; self.received=None
    def step(self,s,now,*,enabled,context):
        if not enabled or not finite(now) or now<0 or not allowed(s):
            self.reset(); return 0.
        if self.context!=context or (self.last_t is not None and
                                     (now<self.last_t or now-self.last_t>MAX_GAP_S)):
            self.reset()
        self.context=context
        dt=0. if self.last_t is None else max(0.,now-self.last_t)
        self.last_t=now
        # Rendering the same frozen snapshot is not fresh telemetry. The native
        # live source produces a new immutable state; retain the ref, not id().
        if s is not self.last_state:
            self.last_state=s; self.received=now
        if self.received is None or now-self.received>MAX_GAP_S:
            self.pending=None; self.active=False; self.amount=0.; self.phase=0.
            return 0.
        a=s.accel_mps2
        if self.active and a<self.off_accel:
            self.active=False; self.pending=None
        if not self.active:
            if a>=self.on_accel:
                if self.pending is None: self.pending=now
                if now-self.pending>=self.dwell_s-1e-9:
                    self.active=True; self.pending=None
            else: self.pending=None
        if self.active:
            target=.6+.4*min(1.,max(0.,(a-self.on_accel)/1.7))
            self.amount=min(target,self.amount+dt/ATTACK_S)
        else:
            self.amount=max(0.,self.amount-dt/FADE_S)
        self.phase=(self.phase+dt*(.75+.15*max(0.,a-self.on_accel)))%1.
        return self.amount


def _clip(seg, planes):
    """Clip line against ax+by+c>=0 halfplanes, including a protected center."""
    x,y,xx,yy=seg; lo,hi=0.,1.
    for a,b,c in planes:
        p=a*x+b*y+c; d=a*(xx-x)+b*(yy-y)
        if abs(d)<1e-12:
            if p<0: return None
        elif d>0: lo=max(lo,-p/d)
        else: hi=min(hi,-p/d)
        if lo>=hi: return None
    return x+(xx-x)*lo,y+(yy-y)*lo,x+(xx-x)*hi,y+(yy-y)*hi


def _exclude(seg,rect):
    x0,y0,x1,y1=rect
    inside=_clip(seg,((1,0,-x0),(-1,0,x1),(0,1,-y0),(0,-1,y1)))
    if inside is None: return (seg,)
    x,y,xx,yy=seg; a,b,c,d=inside
    result=[]
    if abs(x-a)+abs(y-b)>1e-8: result.append((x,y,a,b))
    if abs(xx-c)+abs(yy-d)>1e-8: result.append((c,d,xx,yy))
    return tuple(result)


# Preserve the exact 0a16623 geometry, clipping, hue and cost cap.
def streaks_classic(cx,phase,amount,theme,level,night,navigation):
    """Screen-space background decoration. No world/road points or fake objects."""
    if theme not in THEMES or level not in ('low','medium') or not all(map(finite,(cx,phase,amount))): return ()
    if not .24<cx<.55 or amount<=0: return ()
    amount=min(1.,amount); rgb=SIGNATURES.get(theme,SIGNATURES['technology'])[1]
    cap=(105 if level=='low' else 225)*(.45 if night else 1.)
    if theme=='tesla': cap*=.65
    right=.704 if navigation else .574
    # Fixed current layout regions: never alter instrument, accel, TPMS or cards.
    exclusions=((.58,.04,.68,.49),(.625,.70,.713,1.))
    result=[]
    for side in (-1,1):
        planes=((1,0,-.205),(-1,0,right),(0,1,-.09),(0,-1,.94),
                (side,0,-side*cx-.072),(side,-.27,-side*cx-.072+.27*.34))
        for i in range(12):
            target=(-.22 if side<0 else 1.22, -.32+i*.158)
            for j in range(2):
                u=(phase+i*.073+j*.5)%1.
                start=.12+.84*u; end=min(1.2,start+.24+.25*u*amount)
                seg=tuple(v for t in (start,end) for v in (cx+(target[0]-cx)*t,.34+(target[1]-.34)*t))
                seg=_clip(seg,planes)
                if seg is None: continue
                pieces=(seg,)
                for rect in exclusions:
                    pieces=tuple(p for s in pieces for p in _exclude(s,rect))
                alpha=round(cap*amount*min(1.,u*9.,(1.-u)*9.))
                if alpha<=0: continue
                thick=(1.4+5.5*u*amount) if i%3==0 else (.9+2.5*u*amount)
                # No full-screen bloom. Limited halo, mid and bright core.
                for p in pieces:
                    for width,gain in ((thick+12.,.10),(thick+4.,.26),(thick,1.)):
                        result.append((*p,width,rgb,round(alpha*gain)))
    return tuple(result[:MAX_DRAW_CALLS])

def particle_segment(cx, side, lane, u, amount, navigation):
    """One persistent ray, projected from decreasing depth. No vertical drift.

    Dimensionless depth is decorative, never a measured distance. The bright
    head is nearer than its tail. Perspective alone makes near streaks longer
    and faster. Both ends leave the viewport before the particle respawns.
    """
    edge = .195 if side < 0 else (.714 if navigation else .584)
    target_y = (-.16, .02, .19, .37, .56, .76, .99, 1.23)[lane]
    z = 4.0 - 3.8*u
    head = 1. / z
    tail = 1. / (z + .42 + .36*amount)
    dx,dy = edge-cx,target_y-.34
    return (cx+dx*tail,.34+dy*tail,cx+dx*head,.34+dy*head),head


def streaks(cx,phase,amount,theme,level,night,navigation):
    """Continuous rearward background flow; native information stays protected."""
    if theme not in THEMES or level not in ('low','medium') or not all(map(finite,(cx,phase,amount))): return ()
    if not .24<cx<.55 or amount<=0: return ()
    amount=min(1.,amount); rgb=SIGNATURES.get(theme,SIGNATURES['technology'])[1]
    cap=(105 if level=='low' else 225)*(.45 if night else 1.)
    if theme=='tesla': cap*=.65
    right=.704 if navigation else .574
    # Same protected layout as the baseline. Direction is fixed per ray:
    # no sine in Y, no row hopping, and no opacity pulse at a fixed position.
    exclusions=((.58,.04,.68,.49),(.625,.70,.713,1.))
    result=[]
    for side in (-1,1):
        planes=((1,0,-.205),(-1,0,right),(0,1,-.09),(0,-1,.94),
                (side,0,-side*cx-.072),(side,-.27,-side*cx-.072+.27*.34))
        for i in range(8):
            for j in range(2):
                # Staggered births avoid a global flash or a vertical wave.
                u=(phase+i*.38196601125+j*.5+(0.173 if side>0 else 0.))%1.
                raw,near=particle_segment(cx,side,i,u,amount,navigation)
                x,y,xx,yy=raw
                brightness=min(1.,max(0.,(near-.16)/.70))
                alpha=cap*amount*brightness
                if alpha<1.: continue
                thick=.9+4.5*min(1.,near)*amount
                if theme=='tesla': thick*=.72
                # Tapered tail and bright moving head, with bounded local halo.
                for lo,hi,gain,scale in ((0.,.55,.42,.60),(.55,1.,1.,1.)):
                    seg=_clip((x+(xx-x)*lo,y+(yy-y)*lo,
                               x+(xx-x)*hi,y+(yy-y)*hi),planes)
                    if seg is None: continue
                    pieces=(seg,)
                    for rect in exclusions:
                        pieces=tuple(p for s in pieces for p in _exclude(s,rect))
                    for piece in pieces:
                        for width,glow in ((thick*scale+10.,.10),(thick*scale+3.,.26),(thick*scale,1.)):
                            a=round(alpha*gain*glow)
                            if a: result.append((*piece,width,rgb,a))
    # Fixed upper bound retained; tests ensure normal layouts do not hit it.
    return tuple(result[:MAX_DRAW_CALLS])


def selected_streaks(cx, phase, amount, theme, level, night, navigation, *, style=None):
    """Select ONE geometry; both share the renderer's unchanged WarpGate."""
    choice = WARP_STYLE if style is None else style
    fn = streaks_classic if choice == "classic" else streaks
    return fn(cx, phase, amount, theme, level, night, navigation)


def tick_renderer(renderer,s,now):
    from hud_style import refresh_remote
    refresh_remote(now)
    from hud_style import HUD_THEME, MOTION_OPTIONS
    gate=getattr(renderer,'_mac_warp_gate',None)
    if gate is None or (gate.on_accel, gate.off_accel, gate.dwell_s) != WARP_THRESHOLDS:
        gate=renderer._mac_warp_gate=WarpGate()
    # Keep the requested on flag for legacy-motion suppression, but an invalid
    # complete Web threshold group must never run either acceleration effect.
    enabled=(WARP_ENABLED and REMOTE_WARP_STATUS in ("local", "web") and HUD_THEME in THEMES
             and MOTION_OPTIONS.get('level') in ('low','medium')
             and MOTION_OPTIONS.get('motion') is True
             and renderer._mac_reference_layout(s))
    context=(HUD_THEME,renderer.screen_mode,renderer._effective_screen_mode(s),
             MOTION_OPTIONS.get('level'),MOTION_OPTIONS.get('night'),WARP_STYLE)
    gate.step(s,now,enabled=enabled,context=context)
    cruise=getattr(renderer,'_mac_cruise_gate',None)
    if cruise is None:
        cruise=renderer._mac_cruise_gate=CruiseGate()
    received=getattr(s,'hud_motion_received',0.)
    deadline=getattr(s,'hud_motion_deadline',0.)
    renderer._mac_motion_safe=(getattr(s,'gear_valid',False) is True and
                               cruise_eligible(s,now,received,deadline,'live_brake_lamps'))
    renderer._mac_cruise_drawn=False
    renderer._mac_warp_drawn=False
    cruise.step(getattr(s,'speed_kph',None),now,received,
                enabled=(renderer._mac_motion_safe and HUD_THEME in THEMES
                         and MOTION_OPTIONS.get('level') in ('low','medium')
                         and MOTION_OPTIONS.get('motion') is True
                         and (not WARP_ENABLED or REMOTE_WARP_STATUS in ('local','web'))
                         and renderer._mac_reference_layout(s)),context=context)


def live_motion_times(source, car_state, now):
    """Tag actual source receipt; do not let recreated UI state extend validity."""
    from cluster_route_replay import safe_get
    try:
        if (not safe_get(car_state,'canValid',False) or safe_get(car_state,'brakePressed',True)
                or str(safe_get(car_state,'gearShifter','')).split('.')[-1].lower()!='drive'):
            return 0.,0.
        valid=getattr(source.sm,'valid',{})
        if not valid.get('deviceState',False):
            return 0.,0.
        deadlines=[]
        for service,ttl in (('carState',.25),('modelV2',.5),('longitudinalPlan',.5),('selfdriveState',.5)):
            received=source._service_receive_time(service)
            if (not source._service_alive(service) or not valid.get(service,False)
                    or not finite(received) or received>now):
                return 0.,0.
            deadlines.append(received+ttl)
        return source._service_receive_time('carState'),min(deadlines)
    except (AttributeError,KeyError,ValueError,TypeError):
        return 0.,0.


def warp_in_progress(renderer):
    gate=getattr(renderer,'_mac_warp_gate',None)
    # Track the rendered strokes, not just an enabled switch or a gate latch.
    return bool(WARP_ENABLED and gate is not None and gate.amount>0.
                and REMOTE_WARP_STATUS in ('local','web')
                and getattr(renderer,'_mac_warp_drawn',True))


def ordinary_motion_enabled(renderer):
    """Do not suppress normal motion simply because strong acceleration is selected."""
    if warp_in_progress(renderer) or getattr(renderer,'_mac_cruise_drawn',False):
        return False
    if WARP_ENABLED:
        # The fallback may only run with fresh, admissible source data.
        return REMOTE_WARP_STATUS in ('local','web') and getattr(renderer,'_mac_motion_safe',False)
    return True


def flow_layout(renderer,state):
    from cluster_renderer import (DESIGN_WIDTH,DESIGN_HEIGHT,NAVI_LIVE_PANEL_X,
                                  SIDE_GAUGE_LEFT_CENTER_X,SIDE_GAUGE_COLUMN_GAP,TPMS_STATUS_CENTER_X)
    w,h=renderer.width,renderer.height
    if min(w,h)<=0 or not renderer._mac_reference_layout(state):
        return None
    shift=renderer._world_view_shift_x(state)
    # Reference layout excludes swapped panels; the underlying Mac hook
    # shifts the gauges by 230 in mode 7, including when the route is missing.
    mode=renderer._effective_screen_mode(state)
    # Both supported names (MAP_CARD/NAV_MODEL) use the existing mode ID 7.
    gauge_offset=230. if mode==7 else 0.
    cx=.5-shift/w
    sx,sy=w/DESIGN_WIDTH,h/DESIGN_HEIGHT
    center=cx*DESIGN_WIDTH
    regions=((0,0,DESIGN_WIDTH,120),(0,0,370,DESIGN_HEIGHT),
             (0,252,460,DESIGN_HEIGHT),
             (center-110,0,center+110,DESIGN_HEIGHT),
             (SIDE_GAUGE_LEFT_CENTER_X+gauge_offset-54,0,
              SIDE_GAUGE_LEFT_CENTER_X+gauge_offset+SIDE_GAUGE_COLUMN_GAP+54,386),
             (TPMS_STATUS_CENTER_X+gauge_offset-65,350,
              TPMS_STATUS_CENTER_X+gauge_offset+65,DESIGN_HEIGHT),
             (NAVI_LIVE_PANEL_X,0,DESIGN_WIDTH,DESIGN_HEIGHT))
    boxes=tuple((l*sx,t*sy,r*sx,b*sy) for l,t,r,b in regions)
    return w,h,cx,NAVI_LIVE_PANEL_X/DESIGN_WIDTH,boxes


def visible_geometry(cx,phase,amount,theme,level,night,right,style):
    """C4-reviewed bright core and halo. Preserve low/medium and style selection."""
    from hud_visible_warp import streaks_classic as classic, streaks as sweep
    if level not in ('low','medium'):
        return ()
    strength=amount*(.62 if level=='low' else 1.)
    return (classic if style=='classic' else sweep)(cx,phase,strength,theme,night,right)


def draw_cruise_background(rl,renderer,state):
    from hud_style import HUD_THEME,MOTION_OPTIONS,FRAMES
    gate=getattr(renderer,'_mac_cruise_gate',None)
    if gate is None or not gate.amount or warp_in_progress(renderer):
        return
    layout=flow_layout(renderer,state)
    if layout is None:
        return
    w,h,cx,right,boxes=layout
    lines=mask_segments(cruise_streaks(cx,gate.phase,gate.amount,FRAMES[HUD_THEME][2],
                        MOTION_OPTIONS.get('night',True),right,
                        MOTION_OPTIONS['level']),boxes,w,h)
    renderer._mac_cruise_drawn=bool(lines)
    from hud_ar_finish import draw_flow_stroke
    for x,y,xx,yy,width,rgb,alpha in lines:
        draw_flow_stroke(rl,x*w,y*h,xx*w,yy*h,width*h/480.,rgb,alpha,soft=HUD_THEME=="ar")


def dm_edges(state, snapshot, now):
    if (not snapshot or not getattr(state,'onroad',False) or getattr(state,'alert',None) is not None
            or not getattr(state,'gear_valid',False) or getattr(state,'gear_text',None)!='D'):
        return ()
    received,record=snapshot
    dm=record.get('dmWindow')
    if not 0 <= now-received < .3:
        return ()
    if (not isinstance(dm,list) or len(dm)!=3 or type(dm[0]) is not bool or type(dm[1]) is not bool
            or type(dm[2]) is not int or not 0 <= (now-received)*1000 < dm[2] <= 300):
        dm=(False,False)
    return tuple(2 if getattr(state,key,False) else int(dm[i]) for i,key in enumerate(('left_blindspot','right_blindspot')))


def draw_dm_edges(rl,renderer,state):
    import sys, time
    reader=getattr(sys.modules.get('hud_protocol'),'read_snapshot',None)
    if not reader:
        return
    try:
        for i,level in enumerate(dm_edges(state,reader(),time.monotonic())):
            if level:
                x=int(renderer.width)-10 if i else 0
                color=rl.Color(255,55,55,245) if level==2 else rl.Color(255,153,25,245)
                rl.draw_rectangle(x,int(renderer.height*.28),10,int(renderer.height*.44),color)
    except (AttributeError,TypeError,ValueError,OSError,OverflowError):
        return


def draw_background(rl,renderer,state):
    draw_dm_edges(rl,renderer,state)
    from hud_style import HUD_THEME,MOTION_OPTIONS
    from hud_visible_warp import monitor_safe_segments
    gate=getattr(renderer,'_mac_warp_gate',None)
    renderer._mac_warp_drawn=False
    if not WARP_ENABLED or gate is None or gate.amount<=0:
        return
    layout=flow_layout(renderer,state)
    if layout is None:
        return
    w,h,cx,right,boxes=layout
    lines=visible_geometry(cx,gate.phase,gate.amount,HUD_THEME,
                           MOTION_OPTIONS['level'],MOTION_OPTIONS['night'],right,WARP_STYLE)
    lines=monitor_safe_segments(lines,boxes,w,h)
    renderer._mac_warp_drawn=bool(lines)
    from hud_ar_finish import draw_flow_stroke
    for x,y,xx,yy,width,rgb,alpha in lines:
        draw_flow_stroke(rl,x*w,y*h,xx*w,yy*h,width*h/480.,rgb,alpha,soft=HUD_THEME=="ar")
