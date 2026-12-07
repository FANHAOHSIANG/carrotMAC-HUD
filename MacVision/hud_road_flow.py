"""Opt-in 3D acceleration artwork INSIDE the verified native road surface.
Not a lane, obstacle, drivable-space estimate or control signal. No I/O.
Draw after the floor and BEFORE native lanes, vehicles, labels and warnings.
"""
import math
from hud_signature import SIGNATURES

THEMES = ('ar', 'technology', 'premium', 'bmw', 'hyundai', 'tesla', 'fusion')
MAX_ROWS = 129
MAX_VERTICES = 6144


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def ready(state, now, theme, level, motion):
    """Use existing live model (<.5s) and car-state freshness gates; fail closed."""
    if (theme not in THEMES or level not in ('low', 'medium') or not motion
            or not finite(now) or now < 0
            or getattr(state, 'onroad', False) is not True
            or getattr(state, 'gear_valid', False) is not True
            or getattr(state, 'road_edge_filter_active', False) is not True
            or getattr(state, 'gear_text', None) != 'D'
            or getattr(state, 'camera_view_mode', None) != 0
            or getattr(state, 'surround_view_active', True)
            or getattr(state, 'alert', None) is not None):
        return False
    for flag in ('left_signal', 'right_signal', 'left_blindspot', 'right_blindspot',
                 'hard_brake_predicted', 'longitudinal_plan_fcw', 'should_stop'):
        if getattr(state, flag, False):
            return False
    if getattr(state, 'lane_change', None) or getattr(state, 'lane_change_phase', 'off') not in ('idle', 'off', 'inactive'):
        return False
    speed, accel = getattr(state, 'speed_kph', None), getattr(state, 'accel_mps2', None)
    if not finite(speed) or not 1 <= speed <= 350 or not finite(accel) or not .2 < abs(accel) <= 8:
        return False
    for side in ('left', 'right'):
        confidence = getattr(state, side + '_road_edge_confidence', None)
        pts = getattr(state, side + '_road_edge_points', ())
        if not finite(confidence) or not .75 <= confidence <= 1 or not 2 <= len(pts) <= MAX_ROWS:
            return False
        if any(not finite(p.forward_m) or not finite(p.lateral_m) for p in pts):
            return False
        if any(not 0 < b.forward_m - a.forward_m <= 15 for a, b in zip(pts, pts[1:])):
            return False
    # Reject crossed/implausible source edges before using the native mesh.
    l, r = state.left_road_edge_points, state.right_road_edge_points
    low, high = max(l[0].forward_m,r[0].forward_m), min(l[-1].forward_m,r[-1].forward_m)
    if high-low < 4: return False
    shifts = [getattr(state, side+'_road_edge_lateral_shift_m',0.) for side in ('left','right')]
    if not all(finite(v) for v in shifts): return False
    def at(points, y):
        for a,b in zip(points,points[1:]):
            if a.forward_m <= y <= b.forward_m:
                return a.lateral_m+(b.lateral_m-a.lateral_m)*(y-a.forward_m)/(b.forward_m-a.forward_m)
    for y in sorted({low,high,*[p.forward_m for p in (*l,*r) if low<=p.forward_m<=high]}):
        width = at(r,y)+shifts[1]-at(l,y)-shifts[0]
        if not 2.5 <= width <= 30: return False
    return True


def envelope(t, now, accel, theme):
    """Three broken travelling streaks: accel toward ego, decel away; no arrows."""
    phase = (now * .55) % 1.
    v = (3. * t + (phase if accel > 0 else -phase)) % 1.
    width = .22 if theme == 'hyundai' else .34 if theme == 'tesla' else .52
    if v >= width:
        return 0.
    pulse = math.sin(math.pi * v / width) ** (1.2 if theme == 'hyundai' else .7)
    end_fade = min(1., max(0., t) / .08, max(0., 1. - t) / .18)
    return pulse * end_fade


def vertices(strip, state, now, *, theme='technology', level='off', motion=True,
             night=True, turn=True, hazard=True):
    """RGBA vertices interpolated within the supplied native mesh, never extended."""
    if not ready(state, now, theme, level, motion):
        return ()
    left, right = getattr(strip, 'left', ()), getattr(strip, 'right', ())
    if len(left) != len(right) or not 3 <= len(left) <= 65:
        return ()
    offset = getattr(strip, 'x_offset_m', 0.)
    if not finite(offset):
        return ()
    rows = tuple(zip(left, right))
    if any(not all(finite(v) for v in (a.x,a.y,a.z,b.x,b.y,b.z))
           or not 2.5 <= b.x-a.x <= 30. or abs(a.y-b.y) > .01
           for a,b in rows):
        return ()
    if any(b[0].y <= a[0].y for a,b in zip(rows, rows[1:])):
        return ()
    y0,y1 = left[0].y,left[-1].y
    if y1-y0 < 4:
        return ()
    strength = min(1., (abs(state.accel_mps2)-.2)/1.5)
    rgb = SIGNATURES.get(theme, SIGNATURES['technology'])[1]
    if state.accel_mps2 < 0:
        # Desaturate, do not imply brakes, regeneration or an alert.
        rgb = tuple(round(c*.4 + 185*.6) for c in rgb)
    cap = (95 if level == 'low' else 220) * (.48 if night else 1.)
    if theme == 'tesla': cap *= .65
    # Two narrow shoulder strips, inside only the outer 18% of native floor.
    # Layered transverse alpha makes a soft edge without blur or new textures.
    bands = ((.075,0.),(.095,.25),(.120,1.),(.135,1.),(.160,.25),(.180,0.))
    if theme == 'tesla':
        bands = ((.085,0.),(.100,.30),(.115,1.),(.130,.30),(.145,0.))
    result = []
    # Keep every native segment; never bridge over a measured bend.
    indices = range(len(rows))
    for side in (0,1):
        cached = {}
        for i in indices:
            a,b = rows[i]
            t = (a.y-y0)/(y1-y0)
            alpha = cap * strength * envelope(t,now,state.accel_mps2,theme)
            for j,(u,gain) in enumerate(bands):
                q = u if side == 0 else 1.-u
                lit = tuple(round(c*.65+255*.35) for c in rgb) if gain == 1. else rgb
                cached[i,j] = (a.x+(b.x-a.x)*q+offset, a.y+(b.y-a.y)*q,
                               a.z+(b.z-a.z)*q+.002, *lit, round(alpha*gain))
        for i,k in zip(indices,indices[1:]):
            for j in range(len(bands)-1):
                keys=((i,j),(i,j+1),(k,j+1),(i,j),(k,j+1),(k,j))
                if side:
                    keys=(keys[0],keys[2],keys[1],keys[3],keys[5],keys[4])
                if any(cached[key][-1] for key in keys):
                    result.extend(cached[key] for key in keys)
    return tuple(result)


def clip_bounds(width, height, navigation):
    """Known normal, unswapped layouts only; exclude instruments and right data."""
    if not all(finite(v) and v > 0 for v in (width,height)): return None
    sx,sy=width/1920.,height/480.
    return (round(390*sx),round(96*sy),round((830 if navigation else 724)*sx),round(384*sy))


def draw(rl, strip, state, now, *, clip=None, **options):
    points = vertices(strip,state,now,**options)
    if not points: return 0
    # Caller uses the non-camera 3D pass, which has no enclosing scissor.
    # Raylib flushes before/after scissor. Correct winding keeps native depth
    # and culling untouched, including any already batched native geometry.
    if clip is not None: rl.begin_scissor_mode(*clip)
    try:
        rl.rl_begin(0x0004)
        try:
            for x,y,z,r,g,b,a in points:
                rl.rl_color4ub(r,g,b,a)
                rl.rl_vertex3f(x,y,z)
        finally:
            rl.rl_end()
    finally:
        if clip is not None: rl.end_scissor_mode()
    return len(points)
