import unittest
from types import SimpleNamespace
from hud_motion_art import effect_lines,AMBER,COAST

class MotionArtTests(unittest.TestCase):
    def state(self,**kw):
        data=dict(camera_view_mode=0,surround_view_active=False,alert=None,onroad=True,gear_text="D",speed_kph=80.,accel_mps2=1.,left_signal=False,right_signal=False)
        data.update(kw)
        return SimpleNamespace(**data)
    def lines(self,**kw):
        return effect_lines(self.state(**kw),(False,False),1.,"medium")
    def test_suppression(self):
        self.assertEqual(effect_lines(self.state(),(False,False),1.),())
        for changes in (dict(camera_view_mode=2),dict(surround_view_active=True),dict(alert=object()),dict(onroad=False),dict(gear_text="R"),dict(speed_kph=float("nan")),dict(accel_mps2=float("inf"))):
            self.assertEqual(self.lines(**changes),())
    def test_turn(self):
        for left,right in ((True,False),(False,True),(True,True)):
            s=self.state(left_signal=left,right_signal=right)
            self.assertEqual(effect_lines(s,(False,False),1.,"medium"),())
            lit=effect_lines(s,(left,right),1.,"medium")
            self.assertTrue(lit)
            for a,b,c,d,w,color,alpha in lit:
                self.assertEqual(color,AMBER)
                self.assertTrue((left and max(a,c)<.03) or (right and min(a,c)>.97))
        self.assertEqual(effect_lines(self.state(left_signal=True),(True,False),1.,"medium",turn=False),())
        self.assertEqual(effect_lines(self.state(left_signal=True,right_signal=True),(True,True),1.,"medium",hazard=False),())
    def test_motion(self):
        self.assertNotEqual(self.lines(accel_mps2=2.),self.lines(accel_mps2=-2.))
        self.assertTrue(any(x[5]==COAST for x in self.lines(accel_mps2=-2.)))
        self.assertGreater(len(self.lines(speed_kph=120.)),len(self.lines(speed_kph=20.)))
    def test_bounds(self):
        for level in ("low","medium","demo"):
            for x,y,xx,yy,w,rgb,alpha in effect_lines(self.state(),(False,False),1.,level,night=False):
                self.assertTrue(all(0<=v<=1 for v in (x,y,xx,yy)))
                self.assertTrue(max(x,xx)<.16 or min(x,xx)>.84)
                self.assertLessEqual(alpha,65)
            self.assertEqual(effect_lines(self.state(),(False,False),1.,level,offline_demo=True),())
        self.assertTrue(effect_lines(self.state(onroad=False),(False,False),1.,"demo",offline_demo=True))

    def test_remote_motion(self):
        import base64
        from hud_style import remote_motion
        def enc(n):
            return base64.b64encode(str(n).encode()).decode()
        local=dict(level="low",motion=True,turn=False,hazard=True,night=True)
        self.assertEqual(remote_motion({},local),local)
        values=dict(ClusterHudMotionLevel=enc(3),ClusterHudMotionTurn=enc(2),
                    ClusterHudMotionAccel=enc(1),ClusterHudMotionHazard=enc(0))
        self.assertEqual(remote_motion(values,local),dict(level="medium",motion=False,turn=True,hazard=True,night=True))
        self.assertEqual(remote_motion({"ClusterHudMotionLevel":enc(1)},local)["level"],"off")
        for bad in ("!",enc(4),enc("03"),True):
            self.assertEqual(remote_motion({"ClusterHudMotionLevel":bad},local),local)
    def test_outward_chevrons(self):
        left=effect_lines(self.state(left_signal=True),(True,False),1.,"medium")
        right=effect_lines(self.state(right_signal=True),(False,True),1.,"medium")
        self.assertLess(left[0][2],left[0][0])
        self.assertGreater(right[0][2],right[0][0])
