"""Pure geometry/freshness/layer contract; no raylib runtime or vehicle I/O."""
from dataclasses import dataclass, replace
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
import math
import unittest
import hud_road_flow as f

@dataclass(frozen=True)
class P:
    x: float
    y: float
    z: float = -.035

class RoadFlowTests(unittest.TestCase):
    def state(self, **kw):
        d=dict(onroad=True,gear_valid=True,road_edge_filter_active=True,gear_text='D',
               camera_view_mode=0,surround_view_active=False,alert=None,
               speed_kph=72.,accel_mps2=1.6,left_signal=False,right_signal=False,
               lane_change=None,lane_change_phase='off',
               left_road_edge_confidence=.95,right_road_edge_confidence=.95,
               left_road_edge_points=tuple(NS(forward_m=float(i),lateral_m=-5.4) for i in range(0,81,4)),
               right_road_edge_points=tuple(NS(forward_m=float(i),lateral_m=5.4) for i in range(0,81,4)))
        d.update(kw); return NS(**d)
    def strip(self,n=49,curve=False):
        ys=[3+i*40/(n-1) for i in range(n)]
        return NS(left=tuple(P(-5.4+(.002*y*y if curve else 0),y) for y in ys),
                  right=tuple(P(5.4+(.002*y*y if curve else 0),y) for y in ys),x_offset_m=.4)
    def v(self,state=None,strip=None,**kw):
        return f.vertices(strip or self.strip(),state or self.state(),.23,level='medium',night=False,**kw)
    def test_themes_enabled_but_not_original(self):
        for theme in f.THEMES: self.assertTrue(self.v(theme=theme),theme)
        for theme in ('original','clarity','oem','minimal','bad'): self.assertFalse(self.v(theme=theme))
    def test_fail_closed_modes_and_freshness(self):
        for key,value in (('onroad',False),('gear_valid',False),('road_edge_filter_active',False),
                          ('gear_text','P'),('gear_text','R'),('gear_text','N'),('camera_view_mode',2),
                          ('surround_view_active',True),('alert',object()),('left_signal',True),
                          ('right_signal',True),('left_blindspot',True),('right_blindspot',True),
                          ('hard_brake_predicted',True),('longitudinal_plan_fcw',True),
                          ('should_stop',True),('lane_change','left'),('lane_change_phase','starting')):
            self.assertFalse(self.v(self.state(**{key:value})),(key,value))
        for name in ('gear_valid','road_edge_filter_active','onroad'):
            s=self.state();delattr(s,name);self.assertFalse(self.v(s))
    def test_bad_numeric(self):
        for key in ('speed_kph','accel_mps2','left_road_edge_confidence'):
            for value in (None,True,'80',float('nan'),float('inf')):
                self.assertFalse(self.v(self.state(**{key:value})))
        for accel in (0.,.15,-.2,8.1): self.assertFalse(self.v(self.state(accel_mps2=accel)))
        for speed in (0.,-1.,351.): self.assertFalse(self.v(self.state(speed_kph=speed)))
        for now in (-1.,float('nan'),float('inf'),True):
            self.assertFalse(f.vertices(self.strip(),self.state(),now,level='medium'))
    def test_bad_sources(self):
        for changes in (dict(left_road_edge_points=()),dict(right_road_edge_confidence=.74),
                        dict(left_road_edge_points=(NS(forward_m=0.,lateral_m=0.),NS(forward_m=16.,lateral_m=0.))),
                        dict(right_road_edge_points=(NS(forward_m=1.,lateral_m=0.),NS(forward_m=0.,lateral_m=0.)))):
            self.assertFalse(self.v(self.state(**changes)))
    def test_crossed_and_nan_source_edges(self):
        s=self.state();s.right_road_edge_points=tuple(NS(forward_m=p.forward_m,lateral_m=-6.) for p in s.right_road_edge_points)
        self.assertFalse(self.v(s))
        s=self.state();s.left_road_edge_lateral_shift_m=float('nan')
        self.assertFalse(self.v(s))
        s=self.state();s.left_road_edge_points=(NS(forward_m=0.,lateral_m=float('nan')),NS(forward_m=4.,lateral_m=-5.))
        self.assertFalse(self.v(s))
    def test_mesh_invalid(self):
        for changes in (dict(right=()),dict(x_offset_m=float('nan'))):
            s=self.strip();s.__dict__.update(changes);self.assertFalse(self.v(strip=s))
        for n in (2,66,130):self.assertFalse(self.v(strip=self.strip(n)))
        s=self.strip();s.left=tuple(replace(p,y=1.) for p in s.left);self.assertFalse(self.v(strip=s))
    def test_inside_mesh_curve_and_budget(self):
        for curve in (False,True):
            s=self.strip(curve=curve)
            rows=self.v(strip=s)
            self.assertLessEqual(len(rows),f.MAX_VERTICES)
            self.assertEqual(len(rows)%3,0)
            for x,y,z,r,g,b,a in rows:
                index=min(range(len(s.left)),key=lambda i:abs(s.left[i].y-y))
                lo,hi=s.left[index].x+s.x_offset_m,s.right[index].x+s.x_offset_m
                u=(x-lo)/(hi-lo)
                self.assertTrue(.074<=u<=.181 or .819<=u<=.926)
                self.assertTrue(s.left[0].y<=y<=s.left[-1].y)
                self.assertAlmostEqual(z,-.033)
                self.assertTrue(all(0<=c<=255 for c in (r,g,b,a)))
    def test_travel_opposite_direction(self):
        dt=.04;ds=.55*dt/3
        # The travelling envelope conserves its interior profile at the shifted position.
        for t in (.2,.4,.6):
            for accel in (1.6,-1.6):
                shift=-ds if accel>0 else ds
                self.assertAlmostEqual(f.envelope(t,.23,accel,'technology'),
                                       f.envelope(t+shift,.23+dt,accel,'technology'),places=9)
    def test_night_low_off(self):
        strip,state=self.strip(),self.state()
        maxa=lambda **kw:max(v[-1] for v in f.vertices(strip,state,.23,**kw))
        self.assertLess(maxa(level='medium',night=True),maxa(level='medium',night=False))
        self.assertLess(maxa(level='low',night=False),maxa(level='medium',night=False))
        for level in ('off','demo','bad'):self.assertFalse(f.vertices(strip,state,.23,level=level))
        self.assertFalse(f.vertices(strip,state,.23,level='medium',motion=False))
    def test_no_mutation_or_fake_braking(self):
        s=self.state(accel_mps2=-1.6);before=repr(s)
        self.assertTrue(self.v(s));self.assertEqual(before,repr(s));self.assertFalse(hasattr(s,'live_brake_lamps'))
    def test_winding_and_clipping(self):
        pts=self.v()
        for i in range(0,len(pts),3):
            a,b,c=pts[i:i+3]
            self.assertGreater((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]),0)
        self.assertEqual(f.clip_bounds(1920,480,True),(390,96,830,384))
        self.assertEqual(f.clip_bounds(1920,480,False),(390,96,724,384))
        self.assertIsNone(f.clip_bounds(0,480,False))
    def test_draw_restores_culling(self):
        rl=MagicMock();f.draw(rl,self.strip(),self.state(),.23,level='medium')
        rl.rl_enable_backface_culling.assert_not_called();rl.rl_end.assert_called_once()
        self.assertFalse(rl.rl_disable_depth_test.called)
    def test_install_before_semantic_layers(self):
        from install import POLISH_HOOKS
        hooks=[b for a,b in POLISH_HOOKS if 'draw_road_flow(' in b]
        self.assertEqual(len(hooks),1)
        self.assertTrue(hooks[0].startswith('            self._draw_mac_theme_surface'))

if __name__=='__main__':unittest.main()
