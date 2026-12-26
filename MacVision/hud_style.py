"""Mac-specific HUD appearance, loaded once when the HUD helper starts."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

CONFIG = Path.home() / "Library/Application Support/CarrotMacVision/appearance.json"
STYLES = ("factory", "night", "large")
# Keep semantic colors, vehicle geometry, labels, path and alert rendering native.
PALETTES = {
    "ar": ((4, 10, 16), (12, 30, 42), (43, 60, 72), (61, 97, 113)),
    "oem": ((6, 9, 13), (21, 29, 38), (37, 44, 53), (67, 83, 99)),
    "minimal": ((0, 0, 0), (12, 14, 17), (24, 27, 30), (63, 70, 78)),
    "tesla": ((10, 11, 14), (24, 26, 30), (49, 53, 59), (69, 77, 89)),
    "bmw": ((6, 9, 18), (19, 27, 48), (35, 42, 59), (76, 94, 125)),
    "hyundai": ((4, 12, 15), (15, 30, 34), (31, 46, 49), (60, 92, 96)),
}
LEGACY_THEMES = ("original", *PALETTES)
NEW_THEMES = ("premium", "technology", "clarity", "fusion")
THEMES = LEGACY_THEMES + NEW_THEMES
THEME_NAMES = ("現行原版", "科技 AR", "原廠風", "極簡", "類 Tesla", "類 BMW", "類 Hyundai",
               "原廠高級感", "科技感", "資訊清楚", "綜合版")
PANEL_MODES = ("legacy", "auto", "monitor", "navigation")
# Radius, border width, non-semantic accent, speed text scale.
FRAMES = {
    "ar": (16., 2.5, (67,213,233), 1.0),
    "oem": (12., 1.5, (154,188,211), 1.0),
    "minimal": (2., 1., (125,145,155), .94),
    "tesla": (22., 1., (110,155,220), 1.02),
    "bmw": (4., 3., (111,169,247), 1.0),
    "hyundai": (18., 2., (92,203,190), .98),
}
# Decorative backing only: preserve lane body, risk colors and path metrics.
ROAD_ACCENTS = {
    "ar": ((74,185,207),(27,117,145,180),(10,37,51,196),(12,100,141,100)),
    "oem": ((142,165,181),(12,20,27,205),(9,15,22,196),(0,0,0,110)),
    "minimal": ((122,135,147),(3,6,10,205),(4,8,12,196),(0,0,0,110)),
    "tesla": ((133,151,173),(18,31,48,170),(8,15,24,196),(20,49,83,90)),
    "bmw": ((119,160,225),(25,51,99,190),(12,23,49,196),(24,66,140,100)),
    "hyundai": ((116,188,183),(17,67,66,180),(8,28,31,196),(11,70,68,90)),
}

def transition(previous, mode, now, duration=.24):
    """New content is immediate; only the border accent decays."""
    if previous is None:
        return (mode, now-duration), 0.
    old_mode, started = previous
    if old_mode != mode or now < started:
        started = now
    phase = max(0., min(1., 1.-(now-started)/duration))
    return (mode, started), phase*phase

# Layout coordinates are normalized within existing native panels.
# Keep all other vehicle status widgets and warning geometry at their native positions.
SPEED_LAYOUTS = {
    "ar": (.22, .46, .80, .36, 1.00),
    "oem": (.22, .51, .76, .39, .96),
    "minimal": (.22, .52, .80, .45, 1.02),
    "tesla": (.22, .46, .77, .39, .92),
    "bmw": (.22, .54, .79, .34, 1.04),
    "hyundai": (.22, .48, .76, .42, .98),
}

def speed_positions(choice, x, y, w, h, native):
    if choice not in SPEED_LAYOUTS:
        return (*native, 1.)
    sx, sy, cx, cy, scale = SPEED_LAYOUTS[choice]
    return x+w*sx, y+h*sy, x+w*cx, y+h*cy, scale

def monitor_columns(choice, panel_x, panel_w):
    # Preserve native column widths (including CPU cores / health widgets).
    detail_w=474.
    health_w=panel_w-32.-10.-detail_w
    if choice in ("tesla","bmw","hyundai","premium","fusion"):
        health_x=panel_x+16.
        detail_x=health_x+health_w+10.
    else:
        detail_x=panel_x+16.
        health_x=detail_x+detail_w+10.
    return detail_x,detail_w,health_x,health_w

def map_layout(choice, x, width, height):
    # Header locations are separate from map content; no fake route geometry.
    if choice in ("ar","bmw","technology"):
        # Dedicated vertical instruction area, larger distance and a map to its right.
        return dict(title=(x+18.,22.), text=(x+18.,106.), distance=(x+18.,64.),
                    text_w=200., dist_size=37., dist_anchor="left",
                    rect=(x+236.,40.,width-252.,height-72.))
    if choice in ("tesla","hyundai","premium","fusion"):
        # Horizontal map above a bottom navigation strip.
        return dict(title=(x+20.,22.),text=(x+20.,height-80.),distance=(x+width-22.,height-80.),
                    text_w=width-235.,dist_size=33.,dist_anchor="right",
                    rect=(x+16.,48.,width-32.,height-154.))
    if choice == "minimal":
        return dict(title=(x+20.,22.),text=(x+20.,52.),distance=(x+width-22.,52.),
                    text_w=width-235.,dist_size=38.,dist_anchor="right",
                    rect=(x+16.,88.,width-32.,height-116.))
    return dict(title=(x+20.,22.),text=(x+20.,51.),distance=(x+width-22.,58.),
                text_w=width-240.,dist_size=30.,dist_anchor="right",
                rect=(x+16.,94.,width-32.,height-132.))

# Full-panel art direction; screen-space decoration is never a sensed object.
SCENE_ART = {
    "ar": ((2,12,22),(16,47,60),(38,178,204)),
    "oem": ((8,15,24),(24,33,44),(119,164,194)),
    "minimal": ((0,0,0),(0,0,0),(76,95,107)),
    "tesla": ((235,239,243),(209,214,220),(112,142,172)),
    "bmw": ((4,10,26),(20,37,65),(54,124,235)),
    "hyundai": ((5,15,23),(28,53,65),(95,193,207)),
}

def road_fade_ranges(count):
    """Fade at both observed boundaries, never add or extend geometry."""
    if count<2:
        return ()
    segments=count-1
    if segments<8:
        return ((0,count,.45),)
    edge=max(1,segments//8)
    cuts=(0,edge,2*edge,segments-2*edge,segments-edge,segments)
    return tuple((a,b+1,opacity) for a,b,opacity in
                 zip(cuts,cuts[1:],(.18,.52,1.,.52,.18)) if a<b)

def compact_route_box(choice, panel_x, panel_w, height):
    # A compact navigation card occupies the same reserved information region.
    _,target_w,target_h,_=CARD_LAYOUTS[choice]
    width=min(panel_w-40.,target_w)
    card_h=min(height-48.,target_h)
    return panel_x+panel_w-width-22., (height-card_h)*.5, width, card_h

def ambient_color(choice, x, y):
    """Smooth, non-spatial background illumination; no implied sensed objects."""
    import math
    top,bottom,accent=SCENE_ART[choice]
    if choice=="minimal":
        return (0,0,0)
    horizon=math.exp(-((y-.34)/.23)**2)
    center=math.exp(-((x-.47)/.32)**2)
    blend=y*y*.72
    gain={"ar":.16,"oem":.10,"tesla":.08,"bmw":.12,"hyundai":.14,
          "premium":.11,"technology":.16,"clarity":.07,"fusion":.13}[choice]
    return tuple(max(0,min(255,round(a*(1-blend)+b*blend+c*horizon*center*gain)))
                 for a,b,c in zip(top,bottom,accent))

def surface_vertex_color(rgb, alpha, t, edge):
    """Continuously shade existing mesh; fade to zero at measured endpoints."""
    import math
    t=max(0.,min(1.,t))
    u=min(1.,t/.12,(1.-t)/.22)
    fade=u*u*(3.-2.*u)
    shade=(.82+.18*math.sin(math.pi*t))*(.82 if edge else 1.)
    return (*[max(0,min(255,round(c*shade))) for c in rgb],round(alpha*fade))

def scene_center_shift(choice, native_shift, compact_navigation, swapped, surround):
    if choice=="original" or not compact_navigation or swapped or surround:
        return native_shift
    # Center the existing scene within the available wide viewport; do not
    # transform vehicle coordinates or change the camera projection model.
    return min(native_shift,140.)

# Different material algorithms, not a palette substitution. Fractions are
# internal tessellation of an existing road strip, never additional boundaries.
MATERIALS = {
    "ar": ("mesh",(0.,.18,.5,.82,1.),.84),
    "oem": ("asphalt",(0.,.14,.5,.86,1.),1.),
    "minimal": ("void",(0.,1.),0.),
    "tesla": ("matte",(0.,1.),.88),
    "bmw": ("satin",(0.,.24,.5,.76,1.),1.),
    "hyundai": ("silk",(0.,.08,.28,.5,.72,.92,1.),.94),
}

def road_material_spec(choice):
    return MATERIALS.get(choice)

def material_vertex(choice, rgb, alpha, t, u):
    import math
    t=max(0.,min(1.,t))
    u=max(0.,min(1.,u))
    spec=MATERIALS.get(choice)
    if spec is None:
        return (*rgb,alpha)
    kind,_,opacity=spec
    if choice=="ar":
        from hud_ar_finish import road_color
        return road_color(tuple(rgb),alpha,t,u,opacity)
    fade=min(1.,t/.12,(1.-t)/.24)
    fade=fade*fade*(3.-2.*fade)
    center=1.-abs(2.*u-1.)
    if kind=="mesh":
        gain=.43+.40*center
    elif kind=="asphalt":
        gain=.82+.18*center+.035*math.sin(t*71.)*math.sin(t*29.)
    elif kind=="matte":
        gain=.92
    elif kind=="satin":
        gain=.58+.46*center**2+.10*math.sin(math.pi*t)
    elif kind=="silk":
        gain=.55+.55*math.sin(math.pi*u)**.7
    else:
        gain=0.
    return (*[max(0,min(255,round(c*gain))) for c in rgb],
            round(max(0,min(255,alpha*fade*opacity))))

# Navigation card structure: independent content positions and decorative form.
# The original guidance, route and remaining time remain available in every style.
CARD_LAYOUTS = {
    "ar": ("corners",460.,296.,90.),
    "oem": ("glass",440.,282.,92.),
    "minimal": ("divider",420.,260.,84.),
    "tesla": ("split",430.,292.,94.),
    "bmw": ("angular",480.,300.,96.),
    "hyundai": ("capsule",460.,288.,100.),
}

def card_spec(choice):
    return CARD_LAYOUTS[choice]

# Decorative lighting inside native strip bounds. These are screen artwork
# profiles, not lane-width estimates or a drivable-space classification.
# (cross-strip samples, edge opacity, core opacity, accent mix)
RIBBON_PROFILES = {
    "ar": ((0.,.12,.34,.5,.66,.88,1.),.10,.92,.82),
    "oem": ((0.,.20,.5,.80,1.),.16,.76,.36),
    "minimal": ((0.,1.),1.,1.,0.),
    "tesla": ((0.,.15,.85,1.),.35,.78,.32),
    "bmw": ((0.,.10,.25,.5,.75,.90,1.),.12,.94,.70),
    "hyundai": ((0.,.08,.28,.5,.72,.92,1.),.08,.90,.58),
}

def ribbon_bands(choice):
    return RIBBON_PROFILES[choice][0] if choice in RIBBON_PROFILES else ()

def ribbon_color(choice, layer, native, accent, u):
    """Only decorative backing or ordinary path body; no semantic recoloring."""
    import math
    if choice not in RIBBON_PROFILES or choice=="minimal":
        return native
    _,edge,core,mix=RIBBON_PROFILES[choice]
    u=max(0.,min(1.,u))
    v=1.-abs(2.*u-1.)
    if choice=="ar":
        glow=v**.65
    elif choice=="bmw":
        glow=min(1.,v*2.)*.75+v*.25
    elif choice=="tesla":
        glow=min(1.,v*3.)
    elif choice=="hyundai":
        glow=math.sin(math.pi*u)**.65
    else:
        glow=v*v*(3.-2.*v)
    if layer=="body":
        # Keep the ordinary path's original hue and central opacity.
        # The other path strips, metrics, warnings and follow marker are native.
        return (*native[:3],round(native[3]*(.88+.12*glow)))
    amount=mix*(.45+.55*glow)
    rgb=tuple(round(a*(1.-amount)+b*amount) for a,b in zip(native[:3],accent[:3]))
    return (*rgb,round(native[3]*(edge+(core-edge)*glow)))

# Reference image art direction, in design coordinates. Camera parameters
# only affect the synthetic 3D viewer, never model points or car control.
# eye Y, eye Z, target Y, target Z, vertical FOV, path artwork width multiplier
REFERENCE_SCENES = {
    "ar": (-12.5,4.6,18.,-.2,32.,2.20),
    "oem": (-12.0,4.5,20.,-.2,32.,2.00),
    "minimal": (-12.5,4.6,19.,-.2,32.,1.72),
    "tesla": (-11.2,5.7,21.,-.2,35.,2.05),
    "bmw": (-12.2,4.4,21.,-.2,31.,2.28),
    "hyundai": (-12.8,4.7,19.,-.2,32.,2.15),
}
def reference_scene(choice):
    return REFERENCE_SCENES.get(choice)

def reference_speed(choice):
    # speed / set / speed limit positions, open instrument composition.
    return {
        "ar": (136.,211.,148.,315.,307.,224.),
        "oem": (140.,208.,150.,318.,306.,225.),
        "minimal": (126.,211.,139.,316.,310.,225.),
        "tesla": (128.,207.,144.,315.,304.,224.),
        "bmw": (154.,210.,164.,318.,322.,225.),
        "hyundai": (140.,210.,150.,318.,306.,224.),
        "premium": (140.,210.,148.,318.,302.,224.),
        "technology": (135.,208.,143.,315.,300.,224.),
        "clarity": (138.,212.,145.,320.,299.,224.),
        "fusion": (142.,210.,150.,317.,304.,224.),
    }.get(choice)

def reference_card(choice):
    return {"ar":(460.,182.),"oem":(450.,166.),"minimal":(426.,158.),
            "tesla":(448.,172.),"bmw":(488.,176.),"hyundai":(460.,172.),
            "premium":(482.,180.),"technology":(490.,182.),"clarity":(492.,184.),"fusion":(486.,182.)}[choice]

def path_art_opacity(choice,u,t):
    # Opacity, not a drivable width. The forward endpoints never move.
    u=max(0.,min(1.,u)); t=max(0.,min(1.,t))
    edge=1.-abs(2.*u-1.)
    fade=min(1.,t/.08,(1.-t)/.12)
    peak={"ar":170,"oem":148,"minimal":128,"tesla":168,"bmw":162,"hyundai":155,
          "premium":152,"technology":174,"clarity":145,"fusion":164}[choice]
    return round(peak*edge**(.35 if choice=="tesla" else .65)*max(0.,fade))

# Reference-inspired path artwork, independent of the planner. Width is
# a decorative stroke, never a claimed road boundary or vehicle clearance.
GUIDE_ART = {
    "ar": (2.75,(28,166,206),(105,248,255),.94),
    "oem": (2.40,(30,104,186),(121,224,255),.85),
    "minimal": (2.15,(25,96,172),(109,227,255),.80),
    "tesla": (2.50,(34,113,220),(123,219,255),.90),
    "bmw": (2.70,(35,108,211),(111,221,255),.92),
    "hyundai": (2.60,(37,128,201),(124,229,255),.88),
}
def guide_art(choice):
    return GUIDE_ART.get(choice)

# New presentation-only profiles. Keep the seven legacy IDs and their data unchanged.
# Existing scene geometry, vehicle states and warning colors remain native.
PALETTES.update({
    "premium": ((7,13,23),(22,34,48),(40,53,66),(103,129,153)),
    "technology": ((2,9,19),(9,27,44),(29,51,68),(50,128,157)),
    "clarity": ((8,11,15),(21,27,35),(42,48,56),(121,137,152)),
    "fusion": ((5,12,24),(17,30,47),(35,51,70),(83,118,158)),
})
FRAMES.update({
    "premium": (24.,2.6,(179,207,225),1.02),
    "technology": (8.,3.2,(78,220,245),1.04),
    "clarity": (6.,2.2,(206,221,235),1.05),
    "fusion": (16.,2.8,(108,178,242),1.03),
})
ROAD_ACCENTS.update({
    "premium": ((145,172,194),(18,35,48,192),(14,23,35,196),(18,55,88,90)),
    "technology": ((75,185,211),(19,88,119,175),(8,28,47,196),(15,89,143,105)),
    "clarity": ((153,168,181),(18,26,34,205),(12,19,25,196),(15,47,78,85)),
    "fusion": ((115,166,202),(22,57,95,180),(10,25,44,196),(17,73,134,95)),
})
SPEED_LAYOUTS.update({
    "premium": (.24,.49,.78,.40,1.02),
    "technology": (.23,.45,.79,.37,1.04),
    "clarity": (.23,.53,.78,.43,1.05),
    "fusion": (.24,.50,.79,.39,1.03),
})
SCENE_ART.update({
    "premium": ((6,12,22),(26,40,56),(164,194,217)),
    "technology": ((2,8,18),(12,40,59),(66,211,241)),
    "clarity": ((8,11,15),(24,33,42),(157,177,196)),
    "fusion": ((5,11,24),(23,43,68),(100,171,238)),
})
MATERIALS.update({
    "premium": ("silk",(0.,.12,.32,.5,.68,.88,1.),.93),
    "technology": ("mesh",(0.,.10,.28,.5,.72,.90,1.),.90),
    "clarity": ("asphalt",(0.,.2,.5,.8,1.),.97),
    "fusion": ("satin",(0.,.12,.32,.5,.68,.88,1.),.96),
})
CARD_LAYOUTS.update({
    "premium": ("glass",500.,306.,96.),
    "technology": ("corners",490.,310.,94.),
    "clarity": ("split",520.,306.,98.),
    "fusion": ("capsule",510.,312.,96.),
})
RIBBON_PROFILES.update({
    "premium": ((0.,.12,.32,.5,.68,.88,1.),.13,.85,.40),
    "technology": ((0.,.08,.24,.5,.76,.92,1.),.12,.95,.78),
    "clarity": ((0.,.16,.5,.84,1.),.25,.84,.25),
    "fusion": ((0.,.10,.30,.5,.70,.90,1.),.10,.92,.55),
})
REFERENCE_SCENES.update({
    "premium": (-12.8,4.7,19.,-.2,32.,2.05),
    "technology": (-12.5,4.6,18.,-.2,32.,2.20),
    "clarity": (-12.0,4.5,20.,-.2,32.,1.90),
    "fusion": (-12.8,4.7,19.,-.2,32.,2.15),
})
GUIDE_ART.update({
    "premium": (2.42,(31,119,190),(137,227,255),.86),
    "technology": (2.78,(30,166,211),(114,247,255),.94),
    "clarity": (2.28,(32,110,179),(132,224,255),.84),
    "fusion": (2.62,(37,130,209),(125,235,255),.91),
})

def instrument_segments(choice):
    """Static instrument perimeter art only; never a status, scale or gauge value."""
    premium = ((30,105,350,105,2.5,180),(30,105,24,132,3.,180),
               (24,132,24,337,2.,140),(24,337,40,363,3.,180),
               (40,363,350,363,2.5,180),(42,115,338,115,1.,90),
               (42,353,338,353,1.,90),(242,155,242,279,1.5,120))
    technology = ((24,103,116,103,4.,215),(24,103,24,153,4.,215),
                  (350,103,270,103,4.,215),(350,103,350,148,4.,215),
                  (24,365,124,365,4.,215),(24,365,24,317,4.,215),
                  (350,365,266,365,4.,215),(350,365,350,318,4.,215),
                  (39,114,220,114,1.5,130),(39,354,220,354,1.5,130),
                  (239,150,239,282,2.,150))
    clarity = ((28,105,350,105,3.,205),(28,105,28,363,3.,205),
               (28,363,350,363,3.,205),(350,105,350,363,2.,160),
               (236,150,236,280,2.,170),(46,289,210,289,2.,135))
    fusion = ((28,118,55,100,3.5,200),(55,100,340,100,2.5,180),
              (28,118,28,341,2.5,170),(28,341,55,365,3.5,200),
              (55,365,340,365,2.5,180),(40,115,333,115,1.,100),
              (40,350,333,350,1.,100),(240,151,240,280,2.,150),
              (340,100,353,125,3.,180),(353,341,340,365,3.,180))
    return {"premium":premium,"technology":technology,
            "clarity":clarity,"fusion":fusion}.get(choice, ())

def visible_arrow_spans(start,end,ego_front):
    """Decorative chevrons fit ahead of ego, within the existing path only."""
    import math
    if not all(math.isfinite(v) for v in (start,end,ego_front)):
        return ()
    a=max(start+.35,ego_front+.9)
    b=end-.65
    length=b-a
    if length<1.65:
        return ()
    count=min(3,max(1,int(length/4.2)))
    step=length/(count+1.)
    size=min(2.5,max(1.1,step*.72))
    return tuple((a+step*(i+1)-size*.5,a+step*(i+1)+size*.5)
                 for i in range(count)
                 if a<=a+step*(i+1)-size*.5 and a+step*(i+1)+size*.5<=b)

def background_opacity(data):
    value=data.get("hyundai_background_opacity",14)
    return value if type(value) is int and 0<=value<=18 else 14

def photo_box(width,height,iw,ih):
    """Fit decorative image in left instrument region, never central road."""
    if min(width,height,iw,ih)<=0:
        return None
    w=min(width*.215,height*1.05)
    h=w*ih/iw
    if h>height*.74:
        h=height*.74
        w=h*iw/ih
    return (width*.014,(height-h)*.5,w,h)

def photo_feather_mesh():
    """Bounded UV quads with a smooth, zero-alpha perimeter."""
    cuts = (0., .05, .10, .18, .30, .70, .82, .90, .95, 1.)
    def vertex(u, v):
        t = min(1., min(u, v, 1.-u, 1.-v) / .18)
        return (u, v, t*t*(3.-2.*t))
    return tuple(tuple(vertex(u,v) for u,v in ((a,c),(a,d),(b,d),(b,c)))
                 for a,b in zip(cuts,cuts[1:])
                 for c,d in zip(cuts,cuts[1:]))


PHOTO_PATH=CONFIG.parent/"hyundai-background.png"

def arrow_spans(start,end):
    """Return up to three decorative spans strictly inside native path extent."""
    import math
    if not (math.isfinite(start) and math.isfinite(end)) or end-start<7.:
        return ()
    # Length in displayed world units, not travel time or a navigation instruction.
    usable=min(29.,end-start-2.)
    if usable<5.:
        return ()
    length=min(2.7,usable*.16)
    return tuple((start+usable*f,start+usable*f+length)
                 for f in (.20,.41,.62)
                 if start+usable*f+length<end-1.)

def ar_grid_segments():
    from hud_ar_art import grid_segments
    return grid_segments()


def scene_art(choice):
    return SCENE_ART.get(choice)

def panel_choice(data):
    mode = data.get("hud_panel")
    return mode if isinstance(mode, str) and mode in PANEL_MODES else ("legacy" if theme_choice(data) == "original" else "auto")

def frame_style(choice, radius, border, outline):
    if choice not in FRAMES:
        return radius, border, outline
    r, w, accent, _ = FRAMES[choice]
    return r, w, accent

def speed_scale(choice):
    return FRAMES[choice][3] if choice in FRAMES else 1.0

def fresh(item, now, ttl):
    try:
        age = now - item.meta.received_mono_s
        return 0 <= age < ttl
    except (AttributeError, TypeError, ValueError):
        return False

def valid_route(navi, now):
    status = getattr(navi, "status", None)
    route = getattr(navi, "route", None)
    return bool(fresh(status, now, 10.) and status.guidance_active
                and status.route_present and not status.off_route
                and (fresh(route, now, 30.) or fresh(getattr(navi, "current", None), now, 6.)))

def choose_panel(mode, requested, default, monitor, map_card, navi, now):
    # Respect explicit legacy layouts such as fullscreen, graph, trip and nav.
    if mode == "legacy" or requested not in (default, monitor, map_card):
        return requested
    if mode == "monitor":
        return monitor
    if mode == "navigation":
        return map_card
    if mode == "auto":
        return map_card if valid_route(navi, now) else monitor
    return requested

def sanitized_navigation(state, now):
    navi = getattr(state, "navi_live", None)
    if not valid_route(navi, now):
        return replace(state, navi_live=None, navi_dashboard=None)
    # Stale geometry and guidance must never leak into the new map panel.
    navi = replace(navi, route=navi.route if fresh(navi.route, now, 30.) else None,
                   current=navi.current if fresh(navi.current, now, 6.) else None)
    return replace(state, navi_live=navi)


def read_config():
    try:
        data = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}

def theme_choice(data):
    choice = data.get("hud_theme")
    return choice if isinstance(choice, str) and choice in THEMES else "original"

def apply_palette(base, dark_base, choice):
    if choice == "tesla":
        from cluster_config import LIGHT_CLUSTER_THEME
        # Preserve native warning colours. Match the light driving canvas on both HUDs.
        return replace(LIGHT_CLUSTER_THEME, bg=(235,239,243), panel_bg=(249,250,252),
                       road=(195,202,210), road_edge=(110,121,132),
                       lane_marking_border=(85,99,112,182), path_shadow=(47,83,123,85),
                       path_body=(47,129,222,218), path_highlight=(219,240,255,236),
                       primary_vehicle=(42,58,74), model_vehicle=(89,105,120))
    if choice not in PALETTES:
        return base
    bg, panel, road, border = PALETTES[choice]
    edge, lane_border, edge_back, path_shadow = ROAD_ACCENTS[choice]
    return replace(dark_base, bg=bg, panel_bg=panel, road=road,
                   faint=border, gauge_bg=panel, route_panel_bg=panel,
                   route_video_bg=bg, road_edge=edge, lane_marking_border=lane_border,
                   road_edge_backing=edge_back, path_shadow=path_shadow)



def load():
    data = read_config()
    style = data.get("style")
    return (style if style in STYLES else "factory",
            data.get("arrows") is True, data.get("limit") is not False)


STYLE, SHOW_ARROWS, SHOW_LIMIT = load()
_motion = read_config()
MOTION_OPTIONS = dict(level=_motion.get("motion_level","off"),
                      motion=_motion.get("motion_accel",True) is True,
                      turn=_motion.get("motion_turn",True) is True,
                      hazard=_motion.get("motion_hazard",True) is True,
                      night=_motion.get("motion_night",True) is True)
HUD_THEME = theme_choice(read_config())
HUD_PANEL = panel_choice(read_config())
PHOTO_ENABLED = read_config().get('hyundai_background') is True
PHOTO_OPACITY = background_opacity(read_config())


# Existing JetLink read-only display snapshot. No C4 writes, new network
# listener or model-control messages. Zero in a web setting means local.
_REMOTE_LOCAL = (HUD_THEME, HUD_PANEL, PHOTO_ENABLED, PHOTO_OPACITY)
_REMOTE_MOTION_LOCAL = dict(MOTION_OPTIONS)
_remote_next = 0.

def remote_appearance(values, local):
    import base64
    if not isinstance(values,dict):
        return local
    def choice(key,options,fallback):
        encoded=values.get(key)
        if not isinstance(encoded,str) or len(encoded)>16:
            return fallback
        try:
            raw=base64.b64decode(encoded,validate=True)
            if not raw.isdigit() or len(raw)>2:
                return fallback
            n=int(raw)
        except (ValueError,TypeError):
            return fallback
        return options[n-1] if 1<=n<=len(options) else fallback
    theme,panel,photo,opacity=local
    selected=choice("ClusterMacHudStyle",THEMES,theme)
    default_panel=("auto" if theme=="original" and selected!="original" and panel=="legacy"
                   else panel)
    return (selected,choice("ClusterMacHudPanel",PANEL_MODES,default_panel),
            choice("ClusterMacHudPhoto",(False,True),photo),
            choice("ClusterMacHudPhotoOpacity",(10,14,18),opacity))

def remote_motion(values, local):
    """Validated display snapshot options. 0 / absent preserves local."""
    import base64
    result=dict(local)
    if not isinstance(values,dict):
        return result
    for key,option,choices in (
            ("ClusterHudMotionLevel","level",("off","low","medium")),
            ("ClusterHudMotionAccel","motion",(False,True)),
            ("ClusterHudMotionTurn","turn",(False,True)),
            ("ClusterHudMotionHazard","hazard",(False,True))):
        encoded=values.get(key)
        if not isinstance(encoded,str) or len(encoded)>16:
            continue
        try:
            raw=base64.b64decode(encoded,validate=True)
        except (ValueError,TypeError):
            continue
        if raw in tuple(str(i).encode() for i in range(1,len(choices)+1)):
            result[option]=choices[int(raw)-1]
    # Web overrides may not disable the conservative brightness limit.
    if result.get("level") not in ("off","low","medium"):
        result["level"]="off"
    return result


def remote_warp(values, local):
    """0/missing/invalid preserves local; only explicit 1/2 can override."""
    import base64
    if not isinstance(values, dict):
        return local
    encoded = values.get("ClusterMacHudWarp")
    if not isinstance(encoded, str) or len(encoded) > 16:
        return local
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        return local
    return {b"1": False, b"2": True}.get(raw, local)


def refresh_remote(now=None):
    """Apply a complete fresh snapshot at a display-only polling boundary."""
    global _remote_next, HUD_THEME, HUD_PANEL, PHOTO_ENABLED, PHOTO_OPACITY
    import sys,time
    if now is None:
        now=time.monotonic()
    if now<_remote_next:
        return
    _remote_next=now+.3
    module=sys.modules.get("hud_protocol")
    if module is None:
        return
    reader=getattr(module,"read_snapshot",None)
    if reader is None:
        return
    try:
        snap=reader()
        if snap is None:
            return
        received,record=snap
        if not 0<=now-received<2.5 or not isinstance(record,dict):
            return
        settings=record.get("params")
        if not isinstance(settings,dict):
            return
        # Do not flicker or blank the UI on a USB disconnect. Retain the last
        # settings until the next fresh settings packet; old hosts use local.
        HUD_THEME,HUD_PANEL,PHOTO_ENABLED,PHOTO_OPACITY=remote_appearance(settings,_REMOTE_LOCAL)
        MOTION_OPTIONS.update(remote_motion(settings,_REMOTE_MOTION_LOCAL))
        warp = sys.modules.get("hud_warp")
        if warp is not None and hasattr(warp, "apply_remote_settings"):
            warp.apply_remote_settings(settings)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return

def ar_outline_allowed(vehicle):
    # Same native vehicle, same dimensions and orientation. Never add a
    # second target, or mask primary/cut-in/risk coloring.
    return (bool(getattr(vehicle,"source",""))
            and not getattr(vehicle,"primary",False)
            and not getattr(vehicle,"cut_in",False)
            and getattr(vehicle,"confidence",0.)>=.5)

if __name__ == "__main__":
    def select(prompt, choices, current):
        while True:
            answer = input(f"{prompt} [Enter 保留 {current}]：").strip() or current
            if answer in choices:
                return answer
            print("請輸入選項中的數字。")

    number = select("車模  1 原廠像素  2 夜間黑鑽  3 大燈號", ("1", "2", "3"), str(STYLES.index(STYLE) + 1))
    arrows = select("懸浮方向箭頭  1 顯示  0 隱藏", ("0", "1"), str(int(SHOW_ARROWS)))
    limit = select("速限圓牌  1 顯示  0 隱藏", ("0", "1"), str(int(SHOW_LIMIT)))
    theme = select("HUD 風格  " + "  ".join(f"{i+1} {name}" for i,name in enumerate(THEME_NAMES)), tuple(str(n) for n in range(1, len(THEMES)+1)), str(THEMES.index(HUD_THEME) + 1))
    panel = select("右側資訊  1 沿用原版  2 自動  3 固定監控  4 固定導航", ("1","2","3","4"), str(PANEL_MODES.index(HUD_PANEL)+1) if HUD_THEME == THEMES[int(theme)-1] else ("1" if int(theme)==1 else "2"))
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=CONFIG.parent, delete=False) as output:
        data = read_config()
        data.update(style=STYLES[int(number)-1], arrows=arrows=="1", limit=limit=="1", hud_theme=THEMES[int(theme)-1], hud_panel=PANEL_MODES[int(panel)-1])
        json.dump(data, output)
    Path(output.name).replace(CONFIG)
    print("已儲存，下次開啟 Jetlink／HUD helper 生效。")
