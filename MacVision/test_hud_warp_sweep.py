"""Perspective motion regression, extending the unmodified gate tests."""
import unittest
import hud_warp as w

class SweepTrajectoryTests(unittest.TestCase):
    """Motion is in position/depth, not stationary opacity or vertical row changes."""
    def test_fixed_ray_outward_head_and_tail(self):
        for side in (-1,1):
            for lane in range(8):
                previous=None
                for u in (.15,.35,.55,.75,.90):
                    seg,_=w.particle_segment(.427,side,lane,u,.8,True)
                    x,y,xx,yy=seg
                    self.assertGreater(side*(xx-x),0.)
                    self.assertAlmostEqual((x-.427)*(yy-.34)-(xx-.427)*(y-.34),0.,places=12)
                    if previous:
                        self.assertGreater(side*(x-previous[0]),0.)
                        self.assertGreater(side*(xx-previous[2]),0.)
                    previous=seg

    def test_near_streaks_longer_faster_not_y_oscillation(self):
        for side in (-1,1):
            for lane in range(8):
                velocities=[]; lengths=[]
                for u in (.15,.40,.70):
                    a,_=w.particle_segment(.427,side,lane,u,.8,True)
                    b,_=w.particle_segment(.427,side,lane,u+.01,.8,True)
                    velocities.append(side*(b[2]-a[2]))
                    lengths.append(abs(a[2]-a[0]))
                    self.assertAlmostEqual((b[1]-a[1])*(b[2]-a[2]),
                                           (b[3]-a[3])*(b[0]-a[0]),places=10)
                self.assertTrue(all(a<b for a,b in zip(velocities,velocities[1:])))
                self.assertTrue(all(a<b for a,b in zip(lengths,lengths[1:])))

    def test_particle_respawns_outside_visible_band(self):
        for nav,cx in ((True,.427),(False,.294)):
            for side in (-1,1):
                for lane in range(8):
                    seg,_=w.particle_segment(cx,side,lane,1.-1e-8,1.,nav)
                    x,_,xx,_=seg
                    if side<0:self.assertTrue(x<.205 and xx<.205)
                    else:self.assertTrue(x>(.704 if nav else .574) and xx>(.704 if nav else .574))

    def test_dense_phase_cost_no_truncation_and_both_sides(self):
        for nav,cx in ((True,.427),(False,.294)):
            seen=set()
            for i in range(181):
                ops=w.streaks(cx,i/180.,1.,'technology','medium',False,nav)
                self.assertLess(len(ops),w.MAX_DRAW_CALLS)
                for x,y,xx,yy,thick,rgb,a in ops:
                    seen.add(-1 if x<cx else 1)
                    self.assertLessEqual(thick,20.)
            self.assertEqual(seen,{-1,1})

    def test_phase_period_is_continuous(self):
        for phase in (.02,.37,.81):
            a=w.streaks(.427,phase,.8,'hyundai','medium',False,True)
            b=w.streaks(.427,phase+1.,.8,'hyundai','medium',False,True)
            self.assertEqual(len(a),len(b))
            for p,q in zip(a,b):
                for x,y in zip(p[:5],q[:5]):self.assertAlmostEqual(x,y,places=9)
                self.assertEqual(p[5:],q[5:])

if __name__=='__main__':unittest.main()
