"""Low-poly first-generation IONIQ 5. Coordinates are fractions of the HUD ego box."""
import math

from hud_style import STYLE

SILVER = (188, 197, 204)
SHADE = (126, 139, 151)
GLASS = (45, 60, 76)
TRIM = (39, 43, 50)
TIRE = (28, 30, 34)
ALLOY = (159, 172, 184)


# Scale the visual mesh only. Lane and vehicle tracking use the original box.
# Width, length and height scale independently to keep the road in view.
EGO_MESH_SCALE = .92
SCALES = {"factory": (1.15, 1.04, 1.10), "night": (1.20, 1.05, 1.13),
          "large": (1.27, 1.06, 1.18)}
PAINT = {"factory": (200, 211, 218), "night": (89, 118, 132), "large": (221, 225, 212)}


def lamp_geometry(style, brake, left, right):
    faces = []
    def rect(x, z, w, h, rgb, y=-.535):
        faces.append((rgb, ((x-w/2,y,z-h/2),(x+w/2,y,z-h/2),
                            (x+w/2,y,z+h/2),(x-w/2,y,z+h/2))))

    # The centers follow the reduced body. Lens dimensions use the original HUD box.
    # This keeps the two rows distinct at the small on-road drawing size.
    rect(0, .505, .93, .336, TRIM, -.530)
    for x in (-.063, -.021, .021, .063):
        rect(x, .515, .024, .029, (170, 182, 191))
    rect(0, .922, .49 / EGO_MESH_SCALE, .061 / EGO_MESH_SCALE,
         (255, 56, 52) if brake else (53, 36, 40), -.397)
    pixels, bank_width, red_height, amber_height = {
        "factory": (4, .315, .133, .097),
        "night": (3, .322, .138, .101),
        "large": (2, .333, .144, .105),
    }[style]
    pitch = bank_width / (pixels * EGO_MESH_SCALE)
    for side, turning in ((-1, left), (1, right)):
        for i in range(pixels):
            x = side * (.45 - (i + .5) * pitch)
            rect(x, .575, .88 * pitch, red_height / EGO_MESH_SCALE,
                 (255, 42, 45) if brake else (83, 33, 39))
            rect(x, .412, .88 * pitch, amber_height / EGO_MESH_SCALE,
                 (255, 186, 35) if turning else (60, 47, 38))
            if brake:
                rect(x, .593, .66 * pitch, .031 / EGO_MESH_SCALE, (255, 149, 125), -.538)
    return tuple(faces)


def geometry(style):
    faces = []

    def face(color, *points):
        faces.append((color, points))

    body = PAINT[style]
    # Horizontal octagons give the hatch and bumpers their chamfered corners.
    def ring(width, rear, nose, z):
        cut = .045
        return ((-width+cut,rear,z),(width-cut,rear,z),(width,rear+cut,z),
                (width,nose-cut,z),(width-cut,nose,z),(-width+cut,nose,z),
                (-width,nose-cut,z),(-width,rear+cut,z))

    def shell(lower, upper, sides, top):
        for i, color in enumerate(sides):
            j = (i+1) % len(lower)
            face(color, lower[i], lower[j], upper[j], upper[i])
        face(top, *upper)

    shell(ring(.45,-.475,.48,.18), ring(.49,-.50,.50,.36),
          [SHADE]*8, SHADE)
    shell(ring(.49,-.50,.50,.36), ring(.48,-.485,.475,.58),
          [body,SHADE,body,SHADE,body,SHADE,SHADE,SHADE], body)
    shell(ring(.445,-.45,.32,.585), ring(.365,-.33,.14,.935),
          [GLASS,(57,70,83),GLASS,GLASS,(68,88,104),GLASS,GLASS,GLASS], body)
    shell(ring(.372,-.36,.15,.927), ring(.365,-.36,.15,.958),
          [TRIM]*8, body)

    # Tailgate light bar, unlit pixels and the front twin pixel clusters.
    face(TRIM, (-.445,-.501,.455),(.445,-.501,.455),(.445,-.501,.607),(-.445,-.501,.607))
    face(TRIM,(-.115,-.5,.29),(.115,-.5,.29),(.115,-.5,.365),(-.115,-.5,.365))
    for side in (-1, 1):
        # B-pillar slopes inward with the side glass.
        face(TRIM,(side*.447,-.03,.59),(side*.447,.000,.59),
             (side*.367,-.014,.93),(side*.367,-.044,.93))
        for i in range(4):
            x = side*(.255+i*.055)
            face((106,36,44),(x-.021,-.503,.465),(x+.021,-.503,.465),
                 (x+.021,-.503,.535),(x-.021,-.503,.535))
        for i in range(2):
            x = side*(.28+i*.078)
            face((197,225,230),(x-.031,.498,.44),(x+.031,.498,.44),
                 (x+.031,.492,.51),(x-.031,.492,.51))
        x = side*.487
        face(SHADE,(x,-.25,.535),(x,.24,.39),(x,.25,.405),(x,-.25,.55))
        for axle in (-.31,.31):
            for color, radius, outer in ((TIRE,1,.502),(ALLOY,.58,.505)):
                rim = [(side*outer,axle+.083*radius*math.cos(a*math.tau/16),
                        .235+.223*radius*math.sin(a*math.tau/16)) for a in range(16)]
                if color == TIRE:
                    for i, point in enumerate(rim):
                        nxt = rim[(i+1)%len(rim)]
                        face(TIRE,point,nxt,(side*.42,*nxt[1:]),(side*.42,*point[1:]))
                face(color,*rim)
            for spoke in range(5):
                a = spoke*math.tau/5
                def hub_point(angle, radius):
                    return (side*.506, axle+.083*radius*math.cos(angle),
                            .235+.223*radius*math.sin(angle))
                face(TRIM,hub_point(a,.17),hub_point(a+.15,.53),hub_point(a+.75,.53))
    # Projecting roof spoiler, rear wiper recess, bumper lip and pixel reflectors.
    shell(ring(.38,-.39,-.32,.921), ring(.393,-.385,-.31,.962),
          [TRIM]*8, body)
    face(SHADE,(-.44,-.513,.30),(.44,-.513,.30),(.42,-.512,.345),(-.42,-.512,.345))
    # Bright bevels on the lower valance and diagonal creases in the D-pillars.
    for sign in (-1, 1):
        face((161,176,185),(sign*.438,-.512,.31),(sign*.30,-.512,.21),
             (sign*.22,-.512,.21),(sign*.405,-.512,.31))
        face((106,124,137),(sign*.432,-.454,.60),(sign*.394,-.435,.65),
             (sign*.34,-.345,.895),(sign*.362,-.347,.903))
    for sign in (-1,1):
        face((147,49,55),(sign*.32,-.515,.27),(sign*.435,-.515,.27),
             (sign*.435,-.515,.303),(sign*.32,-.515,.303))
    return tuple(faces)


FACES = geometry(STYLE)
LAMP_FACES = {(b,l,r): lamp_geometry(STYLE,b,l,r) for b in (False,True)
              for l in (False,True) for r in (False,True)}


REST_FACES = FACES + LAMP_FACES[False,False,False]

def draw(vehicle):
    from hud_style import HUD_THEME
    draw_mesh(vehicle, REST_FACES, ar_finish=HUD_THEME=="ar")


def draw_lamps(vehicle, brake, left, right):
    # Only lit lenses need an overlay. Draw them just aft of the unlit insert.
    draw_mesh(vehicle, LAMP_FACES[brake,left,right], -.0015)


def draw_mesh(vehicle, faces, lens_offset=0.0, *, ar_finish=False):
    import pyray as rl
    rl.rl_push_matrix()
    try:
        rl.rl_translatef(vehicle.center.x, vehicle.center.y, vehicle.center.z - vehicle.height_m*.5)
        rl.rl_rotatef(math.degrees(math.atan2(-vehicle.forward_x, vehicle.forward_y)), 0, 0, 1)
        w, length, h = SCALES[STYLE]
        rl.rl_scalef(vehicle.width_m*w, vehicle.length_m*length, vehicle.height_m*h)
        rl.rl_scalef(EGO_MESH_SCALE, EGO_MESH_SCALE, EGO_MESH_SCALE)
        if lens_offset:
            rl.rl_translatef(0, lens_offset, 0)
        rl.rl_disable_backface_culling()
        try:
            rl.rl_begin(0x0004)  # rlgl RL_TRIANGLES
            try:
                if ar_finish:
                    from hud_ar_finish import draw_ego_finish
                    draw_ego_finish(rl,FACES,PAINT[STYLE])
                    faces=LAMP_FACES[False,False,False]
                for rgb, points in faces:
                    rl.rl_color4ub(*rgb,255)
                    for i in range(1,len(points)-1):
                        for vertex in (points[0], points[i], points[i+1]):
                            rl.rl_vertex3f(*vertex)
            finally:
                rl.rl_end()
        finally:
            rl.rl_enable_backface_culling()
    finally:
        rl.rl_pop_matrix()
