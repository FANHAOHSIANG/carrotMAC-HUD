"""Shared AR-only decorative art, with native data/semantic colors left untouched."""
from functools import lru_cache

# A darker, clean glass instrument surface and sparse peripheral circuit lines.
# These are screen-space shapes, NOT sensed buildings, road or gauge values.
@lru_cache(maxsize=1)
def grid_segments():
    lines = []
    for mirror in (False, True):
        def add(x, y, xx, yy, opacity):
            if mirror:
                x, xx = 1.-x, 1.-xx
            lines.append((x,y,xx,yy,opacity))
        # Keep the information surfaces quiet, rather than a lattice through
        # the instrument text. Short, asymmetric traces live at the outer edge.
        add(.015,.045,.17,.045,42)
        add(.015,.075,.115,.075,24)
        add(.015,.045,.015,.145,42)
        add(.17,.045,.215,.105,36)
        add(.215,.105,.292,.105,28)
        add(.015,.955,.12,.955,40)
        add(.12,.955,.155,.90,34)
        add(.155,.90,.245,.90,24)
        add(.025,.875,.025,.935,27)
    return tuple(lines)


@lru_cache(maxsize=2)
def glass_ops(role):
    """Return the old material renderer's bounded operation format.
    No label, gauge tick or semantic status is invented.
    """
    if role not in ("instrument","route"):
        return ()
    # Dark translucent panel with a very short specular highlight and deep
    # footer. Angular corner trims remain inside the native card footprint.
    return (
        ("gradient",.025,.025,.95,.95,185),
        ("shine",.05,.04,.90,.095,38),
        ("shadow",.035,.78,.93,.185,92),
        ("line",.055,.16,.055,.055,2.,174),
        ("line",.055,.055,.29,.055,2.,174),
        ("line",.71,.055,.945,.055,2.,174),
        ("line",.945,.055,.945,.16,2.,174),
        ("line",.055,.84,.055,.945,2.,150),
        ("line",.055,.945,.29,.945,2.,150),
        ("line",.71,.945,.945,.945,2.,150),
        ("line",.945,.945,.945,.84,2.,150),
        ("line",.32,.055,.68,.055,1.,65),
        ("line",.32,.945,.68,.945,1.,65),
    )
