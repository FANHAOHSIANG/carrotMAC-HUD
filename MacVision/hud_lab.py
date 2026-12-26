"""Read-only preview in the native cluster scene. No optical registration."""
from bisect import bisect_left
import math

import hud_style
from hud_cruise_flow import eligible, finite


def sample(times, values, target):
    i = bisect_left(times, target)
    if i == len(times):
        return None
    if times[i] == target:
        return values[i]
    if not i or times[i] - times[i-1] > .75:
        return None
    f = (target-times[i-1]) / (times[i]-times[i-1])
    return values[i-1] + f*(values[i]-values[i-1])


def series(vector, limit):
    t, x = tuple(vector.t), tuple(vector.x)
    if not 2 <= len(t) == len(x) <= 128:
        return (), ()
    if not all(finite(v) and 0 <= v <= limit for v in x):
        return (), ()
    if not all(finite(v) and 0 <= v <= 30 for v in t) or any(a >= b for a,b in zip(t,t[1:])):
        return (), ()
    return t, x


def capture(source, state):
    if hud_style.HUD_SELECTION != 'ar_lab' or len(state.model_path) < 2:
        return ()
    try:
        if state.model_path is getattr(source, '_nav_route_model_path', None):
            return ()
        model = source._service_data('modelV2')
        t, x = series(model.position, 1000)
        if not t or any(b < a for a,b in zip(x,x[1:])):
            return ()
        distances = tuple(sample(t,x,i/2) for i in range(1,7))
        if any(d is None for d in distances):
            return ()
        vt, vx = series(model.velocity, 100)
        return state.model_path, distances, sample(vt,vx,3.)
    except (AttributeError, IndexError, KeyError, RuntimeError, TypeError, ValueError, OverflowError):
        return ()


def active(renderer, state, now):
    return (hud_style.HUD_SELECTION == 'ar_lab' and renderer._mac_reference_layout(state)
            and state.gear_valid and state.gear_text == 'D' and state.hud_lab_frame
            and state.hud_lab_frame[0] is state.model_path
            and eligible(state,now,state.hud_motion_received,state.hud_motion_deadline,'live_brake_lamps'))


def speed_caption(renderer, state, now):
    unit = 'km/h' if renderer.is_metric else 'mph'
    if active(renderer,state,now):
        speed = state.hud_lab_frame[2]
        if finite(speed):
            forecast = round(speed * (3.6 if renderer.is_metric else 2.236936))
            return f'{unit}   +3s ~{forecast}'
    return unit


def mesh(strip, marks, z):
    """Clip to native shadow strip, including lead cutoff. No extrapolation."""
    if not 2 <= len(strip.left) == len(strip.right) <= 192:
        return ()
    rows = [((a.x+b.x)*.5,(a.y+b.y)*.5) for a,b in zip(strip.left,strip.right)]
    if any(not finite(v) or abs(v)>2000 for row in rows for v in row):
        return ()
    if any(b[1]<=a[1] for a,b in zip(rows,rows[1:])):
        return ()
    out = []
    end = min(rows[-1][1],marks[-1])
    if end <= rows[0][1]:
        return ()
    for (x,y),(xx,yy) in zip(rows,rows[1:]):
        if y >= end:
            break
        f = min(1.,(end-y)/(yy-y))
        xx,yy = x+f*(xx-x),y+f*(yy-y)
        for lo,hi,color in ((-.34,.34,(25,158,255,105)),(-.39,-.34,(55,235,255,222)),
                            (.34,.39,(55,235,255,222))):
            a,b,c,d = ((u,v,z,*color) for u,v in ((x+lo,y),(x+hi,y),(xx+hi,yy),(xx+lo,yy)))
            out.extend((a,b,c,a,c,d))
    last = -math.inf
    for y in marks:
        if not rows[0][1]+.14 <= y <= end or y-last < .3:
            continue
        last = y
        i = bisect_left([r[1] for r in rows],y)
        x0,y0 = rows[i-1]
        x1,y1 = rows[i]
        x = x0+(x1-x0)*(y-y0)/(y1-y0)
        y = min(y,rows[-1][1]-.14)
        color = (200,255,252,250)
        for j in range(12):
            out.append((x,y,z+.012,*color))
            for k in (j,j+1):
                angle = math.pi*k/6
                out.append((x+.13*math.cos(angle),y+.13*math.sin(angle),z+.012,*color))
    return out


def draw_lab(rl, renderer, state, scene, now):
    if not active(renderer,state,now):
        return
    from cluster_scene import PATH_HIGHLIGHT_LAYER_M, PATH_START_M, render_scene_forward_m
    if render_scene_forward_m(state.model_path[-1].forward_m,state) <= PATH_START_M + .6:
        return
    shadow = renderer._current_theme().path_shadow
    strip = next((s for s in scene.planned_path if s.color == shadow),None)
    if strip is None:
        return
    marks = tuple(render_scene_forward_m(d,state) for d in state.hud_lab_frame[1])
    if not all(finite(v) for v in marks):
        return
    points = mesh(strip,marks,PATH_HIGHLIGHT_LAYER_M+.008)
    if not points:
        return
    rl.rl_begin(0x0004)
    try:
        for x,y,z,r,g,b,a in points:
            rl.rl_color4ub(r,g,b,a)
            rl.rl_vertex3f(x,y,z)
    finally:
        rl.rl_end()
        rl.rl_color4ub(255,255,255,255)
