"""Pure shared geometry and guard regression; no graphics runtime required."""
from types import SimpleNamespace as State
import unittest
from hud_cruise_flow import CruiseGate, eligible, cruise_streaks, mask_segments
from hud_ar_art import grid_segments, glass_ops


def sample(**values):
    data=dict(speed_kph=60.,accel_mps2=0.,onroad=True,gear_text="D",road_edge_filter_active=True,
              camera_view_mode=0,surround_view_active=False,alert=None,brake=False,lane_change_phase="idle")
    return State(**(data|values))


class SharedHudFlowTests(unittest.TestCase):
    def test_freshness_and_safety(self):
        self.assertTrue(eligible(sample(),10.1,10.,10.25,"brake"))
        for key in ("left_signal","right_signal","left_blindspot","right_blindspot","hard_brake_predicted",
                    "longitudinal_plan_fcw","should_stop","longitudinal_plan_should_stop","lane_change","brake"):
            self.assertFalse(eligible(sample(**{key:True}),10.1,10.,10.25,"brake"),key)
        for data in (dict(gear_text="P"),dict(gear_text="R"),dict(brake=None),dict(speed_kph=0.),
                     dict(speed_kph=float("nan")),dict(camera_view_mode=2),dict(onroad=False),
                     dict(surround_view_active=True),dict(alert=object()),dict(road_edge_filter_active=False)):
            self.assertFalse(eligible(sample(**data),10.1,10.,10.25,"brake"),data)
        self.assertFalse(eligible(sample(),10.25,10.,10.25,"brake"))

    def test_speed_drives_phase_at_five_and_ten_fps(self):
        values=[]
        for speed in (30,60,100):
            for fps in (5,10):
                gate=CruiseGate()
                for i in range(fps+1):
                    gate.step(speed,i/fps,i/fps,enabled=True,context="nav")
                if fps==5: first=gate.phase,gate.amount
                else:
                    self.assertAlmostEqual(first[0],gate.phase)
                    self.assertEqual(first[1],gate.amount)
            values.append(first)
            gate.step(speed,1.25,1.,enabled=True,context="nav")
            self.assertEqual(gate.amount,0.)
        self.assertTrue(values[0][0]<values[1][0]<values[2][0])
        self.assertTrue(values[0][1]<values[1][1]<values[2][1])

    def test_full_halo_avoids_protected_regions(self):
        width,height=1920,462
        for cx,offset in ((.294,0),(.427,230)):
            center=cx*width
            regions=((0,0,1920,120),(0,0,370,480),(0,252,460,480),
                     (center-110,0,center+110,480),
                     (968+offset-54,0,968+offset+78+54,386),
                     (1124-62+offset-65,350,1124-62+offset+65,480),(1124,0,1920,480))
            boxes=tuple((l,t*height/480,r,b*height/480) for l,t,r,b in regions)
            for speed in (30.,60.,100.):
                for i in range(20):
                    lines=mask_segments(cruise_streaks(cx,i/20,(speed/130)**.55,
                                            (67,213,233),True,1124/1920),boxes,width,height)
                    self.assertTrue(any(q[0]<cx for q in lines) and any(q[0]>cx for q in lines),(cx,speed,i))
                    self.assertLessEqual(len(lines),160)
                    for x,y,xx,yy,w,_,alpha in lines:
                        self.assertGreater(alpha,0)
                        pad=w*height/480/2.
                        for t in (0.,.25,.5,.75,1.):
                            px=(x+(xx-x)*t)*width
                            py=(y+(yy-y)*t)*height
                            self.assertFalse(any(l-pad+1e-6<px<r+pad-1e-6 and top-pad+1e-6<py<bottom+pad-1e-6
                                                for l,top,r,bottom in boxes))

    def test_ar_only_art_is_bounded(self):
        self.assertEqual(len(grid_segments()),18)
        for x,y,xx,yy,a in grid_segments():
            self.assertTrue(all(0<=v<=1 for v in (x,y,xx,yy)))
            self.assertTrue(max(x,xx)<=.31 or min(x,xx)>=.69)
            self.assertTrue(0<a<=55)
        for role in ("instrument","route"):
            ops=glass_ops(role)
            self.assertLessEqual(len(ops),15)
            for op in ops:
                if op[0]=="line":
                    _,a,b,c,d,w,alpha=op
                    self.assertTrue(all(0<=v<=1 for v in (a,b,c,d)))
                    self.assertLessEqual(w,2.)
                else:
                    _,a,b,c,d,alpha=op
                    self.assertTrue(0<=a<=a+c<=1 and 0<=b<=b+d<=1)
                self.assertTrue(0<=alpha<=185)
        self.assertEqual(glass_ops("unknown"),())


if __name__=="__main__":
    unittest.main()
