"""Geometry, safety and workload contracts for brand-inspired display art."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
import hud_signature as s
from hud_motion_art import effect_lines, AMBER

class SignatureTests(unittest.TestCase):
    def test_distinct_geometries_and_cache(self):
        geometries=[]
        for name in s.SIGNATURES:
            ops=s.instrument_ops(name)
            self.assertIs(ops,s.instrument_ops(name))
            self.assertTrue(ops)
            self.assertLessEqual(len(ops),96)
            # Exclude colors and alpha: silhouettes must differ, not just palettes.
            geometries.append(tuple(op[:-2] for op in ops))
        self.assertEqual(len(set(geometries)),len(s.SIGNATURES))
        for name in ('original','minimal','unknown'):
            self.assertEqual(s.instrument_ops(name),())
    def test_instrument_bounds_and_finite_values(self):
        for name in s.SIGNATURES:
            for op in s.instrument_ops(name):
                if op[0]=='line':
                    _,x,y,xx,yy,w,rgb,a=op
                    self.assertTrue(0<w<=14)
                elif op[0]=='ring':
                    _,cx,cy,r0,r1,a0,a1,rgb,a=op
                    self.assertTrue(0<r0<r1 and a0<a1)
                    x,y,xx,yy=cx-r1,cy-r1,cx+r1,cy+r1
                else:
                    x,y,w,h=op[1:5];xx,yy=x+w,y+h;rgb,a=op[-2:]
                self.assertTrue(20<=min(x,xx)<=max(x,xx)<=360, (name,op))
                self.assertTrue(95<=min(y,yy)<=max(y,yy)<=375, (name,op))
                self.assertTrue(all(0<=c<=255 for c in (*rgb,a)))
    def test_panel_bounds(self):
        for name in s.SIGNATURES:
            for x,y,w,h in ((1124,0,300,462),(1410,150,482,180),(0,0,20,15)):
                for op in s.panel_ops(name,x,y,w,h):
                    if op[0]=='line': a,b,c,d=op[1:5]
                    else:
                        a,b,ww,hh=op[1:5];c,d=a+ww,b+hh
                    self.assertTrue(x<=min(a,c)<=max(a,c)<=x+w)
                    self.assertTrue(y<=min(b,d)<=max(b,d)<=y+h)
        self.assertEqual(s.panel_ops('premium',0,0,0,10),())
    def test_material_layers_stay_subtle_and_bounded(self):
        for theme in ("premium","technology","bmw","hyundai","tesla","fusion"):
            instrument=[op for op in s.instrument_ops(theme) if op[0]=="gradient"]
            self.assertEqual(len(instrument),1)
            self.assertLessEqual(instrument[0][-1],35)
            route=[op for op in s.panel_ops(theme,1410,150,482,180) if op[0]=="gradient"]
            self.assertEqual(len(route),2)
            self.assertTrue(all(0<op[-1]<=66 for op in route))
            self.assertFalse(any(op[0]=="gradient" for op in s.panel_ops(theme,0,0,20,15)))
        self.assertEqual(s.instrument_ops("original"),())
        self.assertEqual(s.panel_ops("original",1410,150,482,180),())
        for theme in ("premium","technology"):
            rings=[op for op in s.instrument_ops(theme) if op[0]=="ring"]
            self.assertTrue(any(op[4]-op[3]>=9 for op in rings))
    def test_no_io_or_new_telemetry(self):
        tree=ast.parse(Path(s.__file__).read_text())
        imports={n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)}
        imports|={a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names}
        self.assertEqual(imports,{'math','functools','hud_style'})
    def test_native_light_phase_and_suppression_all_themes(self):
        state=NS(onroad=True,gear_text='D',speed_kph=80.,accel_mps2=1.5,
                 camera_view_mode=0,surround_view_active=False,alert=None,
                 left_signal=False,right_signal=False)
        for theme in s.SIGNATURES:
            rows=effect_lines(state,(False,False),1.,'medium',theme=theme)
            self.assertTrue(rows)
            self.assertLessEqual(len(rows),100)
            self.assertTrue(all(row[-1]<=65 and row[4]<=8 for row in rows))
            state.left_signal=True
            self.assertEqual(effect_lines(state,(False,False),1.,'medium',theme=theme),())
            self.assertTrue(all(row[-2]==AMBER for row in effect_lines(state,(True,False),1.,'medium',theme=theme)))
            state.left_signal=False
            state.alert=object()
            self.assertEqual(effect_lines(state,(False,False),1.,'medium',theme=theme),())
            state.alert=None
    def test_renderer_dispatch(self):
        class Recorder:
            def __getattr__(self,name):
                return lambda *args: None
        rl=Recorder()
        for name in s.SIGNATURES:
            self.assertTrue(s.draw_instrument(rl,name))
            s.draw_panel(rl,name,1400,145,480,180)
        self.assertFalse(s.draw_instrument(rl,'original'))

if __name__=='__main__': unittest.main()
