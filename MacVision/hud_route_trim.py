"""Native navigation card ornament only; turn icon/text/data stay untouched."""
from functools import lru_cache
from hud_signature import SIGNATURES, draw_ops

@lru_cache(maxsize=96)
def route_ops(theme,x,y,w,h):
    if theme not in SIGNATURES or w<360 or h<150: return ()
    kind,rgb,base=SIGNATURES[theme]
    ops=[]
    def line(a,b,c,d,t=1.5,alpha=180):
        ops.append(('line',x+a,y+b,x+c,y+d,t,rgb,alpha))
    def chain(points,t=2.,alpha=180):
        for a,b in zip(points,points[1:]):line(*a,*b,t,alpha)
    # Footer is the existing remaining-distance/time row, never new values.
    ops.append(('round',x+20,y+h-46,w-40,32,10,base,210))
    if kind=='jewel':
        ops.extend((('ring',x+59,y+54,42.,46.,0.,360.,rgb,110),
                    ('ring',x+59,y+54,44.,45.,210.,310.,(248,222,170),220)))
        line(27,h-44,w-27,h-44,1.,110)
    elif kind=='scan':
        for pts in (((17,39),(17,13),(43,13)),((77,13),(103,13),(103,39)),
                    ((17,71),(17,97),(43,97)),((77,97),(103,97),(103,71))):
            chain(pts,2.5,210)
        for j in range(3):line(w-58+j*12,h-39,w-54+j*12,h-29,2.,125)
    elif kind=='swept':
        chain(((19,97),(12,79),(26,13),(99,13)),4.,165)
        line(26,18,96,18,1.,90)
        line(26,h-15,w*.52,h-15,2.,150)
    elif kind=='pixel':
        for a,b in ((16,17),(27,17),(16,28),(94,17),(94,28),(16,86),(27,86),(94,86)):
            ops.append(('rect',x+a,y+b,5,5,rgb,180))
        for j in range(4):ops.append(('rect',x+w-66+j*10,y+h-33,5,5,rgb,115))
    elif kind=='facet':
        chain(((17,32),(34,13),(87,13),(103,31)),2.,195)
        chain(((17,79),(34,97),(87,97),(103,79)),2.,195)
        line(26,h-16,w-26,h-16,1.,105)
    else:
        line(104,18,104,94,1.,90)
        line(26,h-15,w-26,h-15,1.,65)
    return tuple(ops)

def draw_route_trim(rl,theme,x,y,w,h):
    draw_ops(rl,route_ops(theme,x,y,w,h))
