"""Opt-in background streaks, sustained positive acceleration only. Display I/O only.
No sensed geometry, vehicle writes, transport changes, textures or model inference.
Thresholds are provisional visual settings, not vehicle/control safety thresholds.
"""
import math
from hud_signature import SIGNATURES
from hud_style import read_config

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
ACTIVE_FALL_PER_S = 2.0  # Decorative intensity only; never delays safety cut.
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


def block_reason(s):
    """Renderer-local diagnostics, sharing the exact original admission policy."""
    checks = ((getattr(s, 'onroad', False) is not True, 'offroad'),
              (getattr(s, 'gear_valid', False) is not True, 'gear_invalid'),
              (getattr(s, 'road_edge_filter_active', False) is not True, 'model_stale'),
              (getattr(s, 'gear_text', None) != 'D', 'not_drive'),
              (getattr(s, 'camera_view_mode', None) != 0, 'camera_view'),
              (bool(getattr(s, 'surround_view_active', True)), 'surround_view'),
              (getattr(s, 'alert', None) is not None, 'alert'))
    for blocked, reason in checks:
        if blocked:
            return reason
    for key in ('left_signal', 'right_signal', 'left_blindspot', 'right_blindspot',
                'hard_brake_predicted', 'longitudinal_plan_fcw', 'should_stop',
                'longitudinal_plan_should_stop', 'live_brake_lamps'):
        if getattr(s, key, False):
            return key
    if getattr(s, 'lane_change', None) or getattr(s, 'lane_change_phase', 'off') not in ('idle', 'off', 'inactive'):
        return 'lane_change'
    v, a = getattr(s, 'speed_kph', None), getattr(s, 'accel_mps2', None)
    if not finite(v) or not 1 <= v <= 350:
        return 'speed_invalid'
    if not finite(a) or not 0 < a <= 8:
        return 'accel_nonpositive_or_invalid'
    return None


def allowed(s):
    return block_reason(s) is None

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
        self.reason="reset"; self.pending_s=0.
    def step(self,s,now,*,enabled,context):
        reason = ('disabled' if not enabled else 'invalid_clock'
                  if not finite(now) or now < 0 else block_reason(s))
        if reason is not None:
            self.reset(); self.reason=reason; return 0.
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
            self.reason="telemetry_frozen"; self.pending_s=0.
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
            if self.amount > target:
                self.amount=max(target,self.amount-dt*ACTIVE_FALL_PER_S)
            else:
                self.amount=min(target,self.amount+dt/ATTACK_S)
        else:
            self.amount=max(0.,self.amount-dt/FADE_S)
        self.phase=(self.phase+dt*(.75+.15*max(0.,a-self.on_accel)))%1.
        self.pending_s=0. if self.pending is None else max(0.,now-self.pending)
        self.reason=("active" if self.active else "fading" if self.amount>0 else
                     "dwell" if self.pending is not None else "below_threshold")
        return self.amount

    def diagnostics(self):
        """No disk/network I/O, no claim that Web received an acknowledgement."""
        return {"reason":self.reason, "active":self.active, "amount":self.amount,
                "pending_s":self.pending_s, "on_mps2":self.on_accel,
                "off_mps2":self.off_accel, "dwell_s":self.dwell_s}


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
    gate.step(s,now,enabled=enabled,context=(HUD_THEME,renderer.screen_mode,
              renderer._effective_screen_mode(s),MOTION_OPTIONS.get('level'),MOTION_OPTIONS.get('night'),WARP_STYLE))



def monitor_safe_segments(segments, regions, width, height):
    """Clip complete stroke width/halo out of transparent native monitor gauges.

    Source geometry and phase are unchanged; returned fragments retain color and
    thickness. Regions are actual renderer design positions, not sensed objects.
    """
    if min(width, height) <= 0:
        return ()
    result=[]
    for x,y,xx,yy,thick,rgb,alpha in segments:
        # draw_line_ex uses this pixel thickness; pad the mask for the full halo.
        radius=thick*height/480./2.+1.
        pieces=((x,y,xx,yy),)
        for l,t,r,b in regions:
            rect=((l-radius)/width,(t-radius)/height,(r+radius)/width,(b+radius)/height)
            pieces=tuple(q for piece in pieces for q in _exclude(piece,rect))
        result.extend((*q,thick,rgb,alpha) for q in pieces)
    # Splitting may add fragments. Decorative work stays bounded.
    return tuple(result[:MAX_DRAW_CALLS])


def draw_background(rl,renderer,state):
    from hud_style import HUD_THEME,MOTION_OPTIONS
    gate=getattr(renderer,'_mac_warp_gate',None)
    if not WARP_ENABLED or gate is None or gate.amount<=0: return
    w,h=renderer.width,renderer.height
    if min(w,h)<=0: return
    shift=renderer._world_view_shift_x(state)
    offset=renderer._driving_panel_offset_design_x()*w/1920. if abs(shift)>.001 else 0.
    cx=(w*.5+offset-shift)/w
    # Monitor shift is much larger than the compact-navigation shift.
    navigation=abs(shift/w)<.12
    segments=selected_streaks(cx,gate.phase,gate.amount,HUD_THEME,
                              MOTION_OPTIONS['level'],MOTION_OPTIONS['night'],navigation)
    if not navigation:
        from cluster_renderer import SIDE_GAUGE_LEFT_CENTER_X, SIDE_GAUGE_COLUMN_GAP, TPMS_STATUS_CENTER_X
        mode=renderer._effective_screen_mode(state)
        panel_offset=renderer._driving_hud_offset_design_x(mode)
        gauge=SIDE_GAUGE_LEFT_CENTER_X+panel_offset+renderer._side_gauge_offset_design_x(mode)
        tire=TPMS_STATUS_CENTER_X+panel_offset+renderer._tpms_offset_design_x(mode)
        scale=w/1920.;yscale=h/462.
        regions=tuple((l*scale,t*yscale,r*scale,b*yscale) for l,t,r,b in
                      ((gauge-45,44,gauge+SIDE_GAUGE_COLUMN_GAP+45,375),
                       (tire-59,350,tire+59,462)))
        segments=monitor_safe_segments(segments,regions,w,h)
    for x,y,xx,yy,thick,rgb,a in segments:
        rl.draw_line_ex(rl.Vector2(x*w,y*h),rl.Vector2(xx*w,yy*h),thick*h/480.,rl.Color(*rgb,a))
