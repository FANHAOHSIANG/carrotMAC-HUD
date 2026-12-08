# Shared visible stroke geometry from openpilot-carrot 035b281f58d79b54725a00efc3a48cc18961a227.
# Original Mac classic/sweep functions remain as historical regression references.
from functools import lru_cache
from math import isfinite as finite
from hud_signature import SIGNATURES

MAX_DRAW_CALLS = 400
THEMES = ("ar", "technology", "premium", "bmw", "hyundai", "tesla", "fusion")


def _clip(seg, planes):
    """Clip line against ax+by+c>=0 halfplanes, including a protected center."""
    x, y, xx, yy = seg
    lo, hi = 0.0, 1.0
    for a, b, c in planes:
        p = a * x + b * y + c
        d = a * (xx - x) + b * (yy - y)
        if abs(d) < 1e-12:
            if p < 0:
                return None
        elif d > 0:
            lo = max(lo, -p / d)
        else:
            hi = min(hi, -p / d)
        if lo >= hi:
            return None
    return x + (xx - x) * lo, y + (yy - y) * lo, x + (xx - x) * hi, y + (yy - y) * hi


def _exclude(seg, rect):
    x0, y0, x1, y1 = rect
    inside = _clip(seg, ((1, 0, -x0), (-1, 0, x1), (0, 1, -y0), (0, -1, y1)))
    if inside is None:
        return (seg,)
    x, y, xx, yy = seg
    a, b, c, d = inside
    result = []
    if abs(x - a) + abs(y - b) > 1e-8:
        result.append((x, y, a, b))
    if abs(xx - c) + abs(yy - d) > 1e-8:
        result.append((c, d, xx, yy))
    return tuple(result)


@lru_cache(maxsize=len(THEMES) * 2)
def _stroke_palette(theme, night):
    tint = SIGNATURES.get(theme, SIGNATURES["technology"])[1]
    # Keep the halo in the theme color. A lighter core stays readable after
    # alpha blending and downsampling on the direct HUD.
    core = tuple(round(channel + (255 - channel) * 0.42) for channel in tint)
    cap = 205 if night else 245
    return tint, core, cap * (0.88 if theme == "tesla" else 1.0)


def _flank_planes(cx, side, right):
    # Reserve the original widening road corridor; widget masks are applied
    # in physical pixels after the rays are projected into the driving panel.
    return (
        (1, 0, -0.205),
        (-1, 0, right),
        (0, 1, -0.09),
        (0, -1, 0.94),
        (side, 0, -side * cx - 0.072),
        (side, -0.27, -side * cx - 0.072 + 0.27 * 0.34),
    )


def streaks_classic(cx, phase, amount, theme, night, right):
    """Long radial dashes with a colored shoulder and a distinct light core."""
    if theme not in THEMES or not all(map(finite, (cx, phase, amount, right))):
        return ()
    if not 0.24 < cx < 0.55 or amount <= 0:
        return ()
    amount = min(1.0, amount)
    tint, core, cap = _stroke_palette(theme, night)
    result = []
    for side in (-1, 1):
        planes = _flank_planes(cx, side, right)
        # End each fan at the usable flank, even when the monitor moves the
        # vanishing point far to the left. Bright heads stay on the HUD.
        edge = 0.195 if side < 0 else right
        for i in range(12):
            dy = -0.60 + i * 0.148
            for j in range(2):
                u = (phase + i * 0.073 + j * 0.5) % 1.0
                tail = 0.10 + 0.96 * u
                head = tail + 0.16 + 0.19 * u * amount
                seg = _clip(
                    (cx + (edge - cx) * tail, 0.34 + dy * tail, cx + (edge - cx) * head, 0.34 + dy * head), planes
                )
                if seg is None:
                    continue
                alpha = cap * amount * min(1.0, 8.0 * u, 10.0 * (1.0 - u))
                width = (4.0 + 6.0 * u * amount) if i % 3 == 0 else (2.4 + 4.0 * u * amount)
                for thickness, color, gain in ((width + 13, tint, 0.16), (width + 4, tint, 0.46), (width, core, 1.0)):
                    opacity = round(alpha * gain)
                    if opacity:
                        result.append((*seg, thickness, color, opacity))
    return tuple(result[:MAX_DRAW_CALLS])


def particle_segment(cx, side, lane, u, amount, right):
    """Project one tapered trail along a fixed ray, with elapsed-time phase."""
    edge = 0.195 if side < 0 else right
    target_y = (-0.16, 0.02, 0.19, 0.37, 0.56, 0.76, 0.99, 1.23)[lane]
    head = 1.0 / (2.55 - 2.18 * u)
    tail = head * (0.67 - 0.18 * amount)
    dx, dy = edge - cx, target_y - 0.34
    return (cx + dx * tail, 0.34 + dy * tail, cx + dx * head, 0.34 + dy * head), head


def streaks(cx, phase, amount, theme, night, right):
    """Perspective trails with a long colored tail and a widening, brighter head."""
    if theme not in THEMES or not all(map(finite, (cx, phase, amount, right))):
        return ()
    if not 0.24 < cx < 0.55 or amount <= 0:
        return ()
    amount = min(1.0, amount)
    tint, core, cap = _stroke_palette(theme, night)
    result = []
    for side in (-1, 1):
        planes = _flank_planes(cx, side, right)
        for i in range(8):
            for j in range(3):
                u = (phase + i * 0.38196601125 + j / 3.0 + (0.173 if side > 0 else 0.0)) % 1.0
                (x, y, xx, yy), near = particle_segment(cx, side, i, u, amount, right)
                alpha = cap * amount * min(1.0, u * 7.0, 0.28 + near)
                width = 3.8 + 9.0 * min(1.0, near) * amount
                for lo, hi, scale, gain, color in (
                    (0, 0.38, 0.42, 0.48, tint),
                    (0.38, 0.72, 0.74, 0.84, tint),
                    (0.72, 1, 1.0, 1.0, core),
                ):
                    seg = _clip((x + (xx - x) * lo, y + (yy - y) * lo, x + (xx - x) * hi, y + (yy - y) * hi), planes)
                    if seg is None:
                        continue
                    for thickness, rgb, opacity in ((width * scale + 12, tint, 0.22), (width * scale, color, 1.0)):
                        a = round(alpha * gain * opacity)
                        if a:
                            result.append((*seg, thickness, rgb, a))
    return tuple(result[:MAX_DRAW_CALLS])


def monitor_safe_segments(segments, regions, width, height):
    """Clip complete stroke width/halo out of transparent native monitor gauges.

    Source geometry and phase are unchanged; returned fragments retain color and
    thickness. Regions are actual renderer design positions, not sensed objects.
    """
    if min(width, height) <= 0:
        return ()
    result = []
    for x, y, xx, yy, thick, rgb, alpha in segments:
        # draw_line_ex uses this pixel thickness; pad the mask for the full halo.
        radius = thick * height / 480.0 / 2.0 + 1.0
        pieces = ((x, y, xx, yy),)
        for l, t, r, b in regions:
            rect = ((l - radius) / width, (t - radius) / height, (r + radius) / width, (b + radius) / height)
            pieces = tuple(q for piece in pieces for q in _exclude(piece, rect))
        result.extend((*q, thick, rgb, alpha) for q in pieces)
    # Splitting may add fragments. Decorative work stays bounded.
    return tuple(result[:MAX_DRAW_CALLS])
