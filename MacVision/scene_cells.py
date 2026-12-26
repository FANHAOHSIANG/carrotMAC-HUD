"""Display geometry shared by the 1221 Mac and C4 bundles. No model imports."""
import base64
import math
import struct


def pack_surface(cells, spans):
    if len(cells) > 72 or len(spans) > 8:
        raise ValueError("scene budget")
    data = bytearray([len(cells), len(spans)])
    for x, y, z in cells:
        data.extend(struct.pack("!bBb", x, y, z))
    for line in spans:
        data.extend(struct.pack("!6h", *(round(n*10) for n in line)))
    return base64.b64encode(data).decode("ascii")


def unpack_surface(value):
    if not value:
        return (), ()
    if not isinstance(value, str) or len(value) > 420:
        raise ValueError("invalid scene")
    data = base64.b64decode(value, validate=True)
    if len(data) < 2:
        raise ValueError("short scene")
    nc, ns = data[:2]
    if nc > 72 or ns > 8 or len(data) != 2+3*nc+12*ns:
        raise ValueError("invalid scene size")
    cells = list(struct.iter_unpack("!bBb", data[2:2+3*nc]))
    if any(not (-17 <= x <= 17 and 2 <= y <= 45 and 0 <= z <= 6) for x, y, z in cells):
        raise ValueError("invalid cell")
    spans = []
    for raw in struct.iter_unpack("!6h", data[2+3*nc:]):
        line = tuple(n/10 for n in raw)
        for x, y, z in (line[:3], line[3:]):
            if not (abs(x) <= 17 and 2 <= y <= 45 and -.7 <= z <= 6):
                raise ValueError("invalid interval")
        if math.dist(line[:3], line[3:]) > 9:
            raise ValueError("long interval")
        spans.append(line)
    return cells, spans


def paint_surface(rl, geometry, shift, forward):
    cells, spans = geometry
    if not cells and not spans:
        return
    tile = rl.Color(20, 180, 201, 92)
    raised = rl.Color(0, 154, 191, 154)
    uncertain = rl.Color(164, 115, 224, 202)
    for x, y, z in cells:
        center = rl.Vector3(x+.5-shift, forward(y+.5), z if z else .028)
        depth = max(.08, abs(forward(y+1)-forward(y))*.86)
        if z:
            rl.draw_cube_wires(center, .84, depth, .84, raised)
        else:
            rl.draw_cube(center, .84, depth, .026, tile)
    for line in spans:
        a, b, h, c, d, k = line
        rl.draw_line_3d(rl.Vector3(a-shift, forward(b), max(.05,h)),
                        rl.Vector3(c-shift, forward(d), max(.05,k)), uncertain)


def merge_objects(road, wide):
    """Use the ROAD position for one-to-one matches. Keep separate neighbours."""
    used = set()
    result = list(road)
    for kind, x, y in wide:
        choices = []
        for i, (other, u, v) in enumerate(road):
            if i in used:
                continue
            if kind == other or {kind, other} == {"motorcycle", "bicycle"}:
                close = abs(x-u) < .65+.025*v and abs(y-v) < 1.5+.07*v
            else:
                close = {kind, other} <= {"car","truck","bus"} and abs(x-u) < .35 and abs(y-v) < .7
            if close:
                choices.append((math.hypot(x-u, y-v), i))
        if choices:
            used.add(min(choices)[1])
        else:
            result.append((kind, x, y))
    return result
