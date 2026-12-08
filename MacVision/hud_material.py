"""Shared bounded decorative material primitives. Display only, no telemetry.
All coordinates relative to an existing panel. Draw before native text.
"""
# opacity, top band, lower band, accent strength, trim motif
PROFILES={
    "ar": (150,.18,.12,150,"circuit"),
    "oem": (168,.20,.11,112,"arc"),
    "minimal": (30,.09,.04,60,"line"),
    "tesla": (100,.11,.07,84,"line"),
    "bmw": (164,.17,.13,144,"angle"),
    "hyundai": (42,.13,.10,105,"pixel"),
    "premium": (185,.22,.15,145,"metal"),
    "technology": (160,.17,.13,175,"circuit"),
    "clarity": (174,.14,.10,105,"split"),
    "fusion": (168,.21,.14,155,"angle"),
}

def material_ops(theme,role):
    """Panel-relative rectangles and strokes; no vehicle or warning semantics."""
    if theme not in PROFILES or role not in ("instrument","route"):
        return ()
    if theme == "ar":
        from hud_ar_art import glass_ops
        return glass_ops(role)
    opacity,top,bottom,accent,kind=PROFILES[theme]
    ops=[("gradient",.03,.03,.94,.94,opacity),
         ("shine",.05,.055,.90,top,round(accent*.22)),
         ("shadow",.05,.96-bottom,.90,bottom,round(opacity*.50))]
    if kind=="line":
        ops.append(("line",.12,.96,.88,.96,1.,accent))
    elif kind=="arc":
        ops.extend(("line",.04+j*.019,.20+j*.04,.04+j*.019,.76-j*.025,1.4,accent-j*18) for j in range(4))
        ops.append(("line",.08,.06,.88,.06,1.,accent))
    elif kind=="circuit":
        for j in range(4):
            x=.065+j*.032
            ops.append(("line",x,.075,x+.017,.075,1.6,accent))
            ops.append(("line",1-x,.925,1-x-.017,.925,1.6,accent))
        ops.extend((("line",.05,.13,.05,.38,2.,accent),("line",.95,.62,.95,.87,2.,accent)))
    elif kind=="pixel":
        for j in range(5):
            ops.append(("shine",.07+j*.041,.065,.019,.022,accent-j*12))
            ops.append(("shine",.91-j*.041,.913,.019,.022,accent-j*12))
    elif kind=="metal":
        for j in range(4):
            ops.append(("line",.09,.07+j*.025,.91,.07+j*.025,1.,max(18,accent-j*26)))
        ops.append(("line",.12,.94,.88,.94,1.5,accent))
    elif kind=="split":
        ops.extend((("line",.06,.06,.94,.06,2.,accent),("line",.06,.94,.94,.94,2.,accent)))
    elif kind=="angle":
        for j in range(3):
            x=.06+j*.027
            ops.extend((("line",x,.27,x+.065,.065,2.,accent-j*28),
                        ("line",1-x,.73,1-x-.065,.935,2.,accent-j*28)))
    return tuple(ops)

def draw_material(rl,theme,role,x,y,w,h,panel,accent):
    if w<=0 or h<=0:
        return
    from hud_signature import SIGNATURES, draw_panel
    if role == "route" and theme in SIGNATURES:
        draw_panel(rl,theme,x,y,w,h)
        return
    # Flat bounded draw cost, no texture allocation or shader changes.
    for op in material_ops(theme,role):
        kind=op[0]
        if kind=="line":
            _,a,b,c,d,thick,alpha=op
            rl.draw_line_ex(rl.Vector2(x+w*a,y+h*b),rl.Vector2(x+w*c,y+h*d),thick,rl.Color(*accent[:3],alpha))
        else:
            _,a,b,c,d,alpha=op
            xx,yy,ww,hh=round(x+w*a),round(y+h*b),max(1,round(w*c)),max(1,round(h*d))
            if kind=="gradient":
                rgb=tuple(min(255,v+8) for v in panel[:3])
                rl.draw_rectangle_gradient_v(xx,yy,ww,hh,rl.Color(*rgb,alpha),rl.Color(*panel[:3],max(0,alpha-65)))
            elif kind=="shine":
                rl.draw_rectangle_gradient_v(xx,yy,ww,hh,rl.Color(*accent[:3],alpha),rl.Color(*accent[:3],0))
            else:
                rl.draw_rectangle_gradient_v(xx,yy,ww,hh,rl.Color(0,0,0,0),rl.Color(0,0,0,alpha))
