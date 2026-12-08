"""AR-only display materials. No vehicle state, geometry estimates or I/O."""
from functools import lru_cache
from math import hypot, isfinite

# Existing mesh material IDs only. Preserve red/amber/white lamp pixels, alloy,
# and any unrecognized color exactly; the caller passes the BODY, not lenses.
_GLASS = {(45,60,76), (57,70,83), (68,88,104)}
_SHADE = {(126,139,151), (161,176,185), (106,124,137)}


def _mix(a,b,t):
    return tuple(round(max(0,min(255,x+(y-x)*t))) for x,y in zip(a,b))


def _body_color(rgb, paint, p):
    x,y,z=p
    # Smooth, bounded illumination across the original polygons. No artificial
    # brake/turn lights, additional targets, or enlarged vehicle envelope.
    if rgb==paint or rgb in _SHADE:
        k=max(0.,min(1.,.22+.50*z+.22*(1.-min(1.,abs(x)*2.))))
        return _mix(_mix(rgb,(34,46,59),.25), (232,245,251), .48*k)
    if rgb in _GLASS:
        k=max(0.,min(1.,(z-.55)/.44))
        return _mix(_mix(rgb,(13,28,42),.25), (107,158,182), .48*k)
    return rgb


@lru_cache(maxsize=6)
def ego_finish_vertices(faces, paint):
    """Cached triangle vertices; retain every original face and its envelope.

    The one existing planar roof face is subdivided IN its polygon to show a
    glass-like inset. No z offset or overlapping coplanar polygons.
    """
    out=[]
    def tri(points, colors):
        out.extend(zip(colors,points))
    def fan(points, colors):
        for i in range(1,len(points)-1):
            tri((points[0],points[i],points[i+1]),(colors[0],colors[i],colors[i+1]))
    for rgb,points in faces:
        colors=tuple(_body_color(rgb,paint,p) for p in points)
        roof=(rgb==paint and len(points)==8 and all(abs(p[2]-.958)<1e-8 for p in points))
        if not roof:
            fan(points,colors)
            continue
        center=tuple(sum(p[j] for p in points)/len(points) for j in range(3))
        inner=tuple((center[0]+.78*(x-center[0]),center[1]+.78*(y-center[1]),z) for x,y,z in points)
        inner_colors=tuple(_mix((39,66,88),(115,170,194),max(0.,min(1.,.5+y*1.8))) for x,y,z in inner)
        for i in range(len(points)):
            j=(i+1)%len(points)
            fan((points[i],points[j],inner[j],inner[i]),(colors[i],colors[j],inner_colors[j],inner_colors[i]))
        fan(inner,inner_colors)
    return tuple(out)


def draw_ego_finish(rl,faces,paint):
    """Called inside the native ego model's existing triangle pass."""
    for rgb,p in ego_finish_vertices(faces,paint):
        rl.rl_color4ub(*rgb,255)
        rl.rl_vertex3f(*p)


@lru_cache(maxsize=4096)
def road_color(rgb,alpha,t,u,opacity):
    """Only color the existing native road mesh. Keep its endpoints/alpha."""
    t=max(0.,min(1.,t))
    u=max(0.,min(1.,u))
    fade=min(1.,t/.12,(1.-t)/.24)
    fade=fade*fade*(3.-2.*fade)
    # A dark asphalt center with subtly illuminated near shoulders; no extra
    # lane marks. Use exactly the original longitudinal opacity envelope.
    shoulder=abs(2.*u-1.)**2
    gain=.58+.18*(1.-t)+.12*shoulder
    base=tuple(round(c*gain) for c in rgb)
    color=_mix(base,(28,77,96),.24*shoulder*(1.-.5*t))
    return (*color,round(max(0,min(255,alpha*fade*opacity))))


def feather_vertices(x,y,xx,yy,width,rgb,alpha):
    """Subpixel feather inside the existing mask's +1px allowance.

    Return CCW-in-screen-space triangles (negative signed screen area).
    The four corners extend <1px beyond the original butt-cap rectangle.
    """
    if not all(isfinite(v) for v in (x,y,xx,yy,width)) or width<=0 or alpha<=0:
        return ()
    length=hypot(xx-x,yy-y)
    if length<=1e-6:
        return ()
    dx,dy=(xx-x)/length,(yy-y)/length
    nx,ny=-dy,dx
    half=width*.5
    inside=max(.05,half-.35)
    outer=half+.65
    rows=(-.65,0.,length,length+.65)
    cols=(-outer,-inside,inside,outer)
    vertices=tuple(tuple((x+dx*a+nx*b,y+dy*a+ny*b,*rgb,alpha if i in (1,2) and j in (1,2) else 0)
                         for j,b in enumerate(cols)) for i,a in enumerate(rows))
    return tuple(vertices[i+di][j+dj] for i in range(3) for j in range(3)
                 for di,dj in ((0,0),(0,1),(1,1),(0,0),(1,1),(1,0)))


def draw_flow_stroke(rl,x,y,xx,yy,width,rgb,alpha,*,soft=False):
    # Faint broad halo retains native fast draw; refine only visible cores.
    if not soft or alpha<48:
        rl.draw_line_ex(rl.Vector2(x,y),rl.Vector2(xx,yy),width,rl.Color(*rgb,alpha))
        return
    vertices=feather_vertices(x,y,xx,yy,width,rgb,alpha)
    if not vertices:
        return
    # Use the default white texture, as the native shape path does. Do not
    # allocate textures or change blend mode, projection, culling or timing.
    rl.rl_set_texture(0)
    rl.rl_check_render_batch_limit(len(vertices))
    rl.rl_begin(0x0004)
    try:
        for a,b,r,g,c,opacity in vertices:
            rl.rl_color4ub(r,g,c,opacity)
            rl.rl_vertex2f(a,b)
    finally:
        rl.rl_end()
        rl.rl_color4ub(255,255,255,255)
