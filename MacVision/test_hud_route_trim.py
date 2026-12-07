from hud_route_trim import route_ops
from hud_signature import SIGNATURES
from install import POLISH_HOOKS
import unittest

class RouteTrimTests(unittest.TestCase):
    def test_distinct_and_bounded(self):
        groups=[]
        for theme in SIGNATURES:
            ops=route_ops(theme,1410.,150.,482.,180.)
            self.assertTrue(ops);self.assertLessEqual(len(ops),24)
            self.assertIs(ops,route_ops(theme,1410.,150.,482.,180.))
            for op in ops:
                if op[0]=='line':x,y,xx,yy=op[1:5]
                elif op[0]=='ring':
                    _,cx,cy,r0,r1,*_=op;x,y,xx,yy=cx-r1,cy-r1,cx+r1,cy+r1
                else:x,y,w,h=op[1:5];xx,yy=x+w,y+h
                self.assertTrue(1410<=min(x,xx)<=max(x,xx)<=1892)
                self.assertTrue(150<=min(y,yy)<=max(y,yy)<=330)
            groups.append(ops)
        self.assertEqual(len(set(groups)),len(SIGNATURES))
        self.assertFalse(route_ops('original',0,0,500,180))
    def test_small_cards_untouched(self):
        self.assertEqual(route_ops('premium',0,0,200,80),())
    def test_cjk_padding_preserves_every_requested_character(self):
        pair=next((a,b) for a,b in POLISH_HOOKS if 'set(range(32,127))' in b)
        for text in ('繁體導航','胎壓 (psi)','車道'):
            ns={'text':text};exec(pair[1].strip(),{},ns)
            self.assertTrue(set(map(ord,text))<=set(ns['key']))
            self.assertTrue(set(range(32,127))<=set(ns['key']))
