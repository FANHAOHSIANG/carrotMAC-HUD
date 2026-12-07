"""No vehicle I/O. Decorative smoothing must never delay warning cuts."""
import math
from types import SimpleNamespace
from unittest import TestCase
import hud_warp as warp


def sample(**changes):
    values=dict(onroad=True, gear_valid=True, road_edge_filter_active=True,
                gear_text='D', camera_view_mode=0, surround_view_active=False,
                alert=None, speed_kph=60., accel_mps2=3.5)
    values.update(changes)
    return SimpleNamespace(**values)


class DiagnosticTests(TestCase):
    def activate(self):
        gate=warp.WarpGate()
        for i in range(21):
            gate.step(sample(),10.+i*.04,enabled=True,context='test')
        self.assertTrue(gate.active)
        return gate

    def test_dwell_diagnostics_and_hysteresis(self):
        gate=warp.WarpGate()
        for i in range(10):
            gate.step(sample(accel_mps2=1.9),10.+i*.04,enabled=True,context='test')
        self.assertTrue(gate.active)
        gate.step(sample(accel_mps2=1.79),10.40,enabled=True,context='test')
        self.assertEqual(gate.reason,'active')
        d=gate.diagnostics()
        self.assertEqual((d['on_mps2'],d['off_mps2'],d['dwell_s']),(1.8,1.2,.35))
        self.assertEqual(d['pending_s'],0.)

    def test_active_fall_is_bounded_not_abrupt(self):
        gate=self.activate(); before=gate.amount
        gate.step(sample(accel_mps2=1.3),10.84,enabled=True,context='test')
        self.assertTrue(gate.active)
        self.assertGreater(gate.amount,.6)
        self.assertLessEqual(before-gate.amount,.04*warp.ACTIVE_FALL_PER_S+1e-10)

    def test_every_guard_cuts_same_frame_after_active(self):
        cases=[('onroad',False,'offroad'),('gear_valid',False,'gear_invalid'),
               ('road_edge_filter_active',False,'model_stale'),('gear_text','R','not_drive'),
               ('camera_view_mode',2,'camera_view'),('surround_view_active',True,'surround_view'),
               ('alert',object(),'alert')]
        cases.extend((key,True,key) for key in ('left_signal','right_signal','left_blindspot',
                     'right_blindspot','hard_brake_predicted','longitudinal_plan_fcw',
                     'should_stop','longitudinal_plan_should_stop','live_brake_lamps'))
        cases.extend([('lane_change','left','lane_change'),('lane_change_phase','starting','lane_change')])
        for key,value,reason in cases:
            with self.subTest(key=key):
                gate=self.activate()
                self.assertEqual(gate.step(sample(**{key:value}),10.84,enabled=True,context='test'),0.)
                self.assertFalse(gate.active)
                self.assertEqual(gate.reason,reason)

    def test_frozen_snapshot_has_distinct_reason(self):
        gate=self.activate();s=sample()
        for i in range(9):gate.step(s,10.84+i*.04,enabled=True,context='test')
        self.assertEqual(gate.amount,0.)
        self.assertEqual(gate.reason,'telemetry_frozen')

    def test_disabled_does_not_keep_decorative_fade(self):
        gate=self.activate()
        self.assertEqual(gate.step(sample(),10.84,enabled=False,context='test'),0.)
        self.assertEqual(gate.reason,'disabled')

    def test_invalid_clock_cuts(self):
        gate=self.activate()
        self.assertEqual(gate.step(sample(),math.nan,enabled=True,context='test'),0.)
        self.assertEqual(gate.reason,'invalid_clock')

    def test_dwell_accumulates_only_after_release_of_signal(self):
        gate=warp.WarpGate()
        for i in range(30):gate.step(sample(left_signal=True),10.+i*.04,enabled=True,context='test')
        for i in range(8):
            self.assertEqual(gate.step(sample(),11.2+i*.04,enabled=True,context='test'),0.)
        self.assertEqual(gate.reason,'dwell')

    def test_new_context_resets_activation(self):
        gate=self.activate()
        self.assertEqual(gate.step(sample(),10.84,enabled=True,context='new'),0.)
        self.assertEqual(gate.reason,'dwell')

    def test_zero_or_braking_still_cuts_instead_of_smoothing(self):
        for accel in (0.,-1.,math.nan,math.inf,9.):
            gate=self.activate()
            self.assertEqual(gate.step(sample(accel_mps2=accel),10.84,enabled=True,context='test'),0.)
            self.assertEqual(gate.reason,'accel_nonpositive_or_invalid')

    def test_diagnostics_are_detached(self):
        gate=self.activate();d=gate.diagnostics();d['amount']=100
        self.assertLessEqual(gate.amount,1.)

    def test_amount_never_exceeds_one(self):
        gate=warp.WarpGate()
        for i in range(100):
            result=gate.step(sample(accel_mps2=7.8 if i%4 else 1.3),10.+i*.04,enabled=True,context='test')
            self.assertTrue(0<=result<=1.)

    def test_diagnostics_do_not_mutate_gate(self):
        gate=self.activate();before=vars(gate).copy()
        for _ in range(100):gate.diagnostics()
        self.assertEqual(before,vars(gate))


class MonitorClipTests(TestCase):
    def test_transparent_gauge_full_stroke_has_no_intersection(self):
        regions=((923.,44.,1091.,375.),(1003.,350.,1121.,462.))
        for effect in ('classic','sweep'):
            for phase in (i/40 for i in range(40)):
                source=warp.selected_streaks(.29375,phase,1.,'hyundai','medium',False,False,style=effect)
                clipped=warp.monitor_safe_segments(source,regions,1920.,462.)
                self.assertLessEqual(len(clipped),warp.MAX_DRAW_CALLS)
                for x,y,xx,yy,width,rgb,alpha in clipped:
                    margin=width*462/480/2.+.75
                    for l,t,r,b in regions:
                        # Any non-empty centerline strictly inside the padded
                        # rectangle would let its thick halo cover the gauge.
                        planes=((1,0,-(l-margin)/1920),(-1,0,(r+margin)/1920),
                                (0,1,-(t-margin)/462),(0,-1,(b+margin)/462))
                        self.assertIsNone(warp._clip((x,y,xx,yy),planes))

    def test_unaffected_segment_preserves_visual_properties(self):
        source=((.25,.2,.27,.4,4.,(1,2,3),75),)
        self.assertEqual(warp.monitor_safe_segments(source,((923,44,1091,375),),1920,462),source)

    def test_empty_and_bad_viewport(self):
        self.assertEqual(warp.monitor_safe_segments((),(),1920,462),())
        self.assertEqual(warp.monitor_safe_segments(((.1,.1,.2,.2,3.,(1,2,3),5),),(),0,462),())

    def test_clip_cost_remains_bounded(self):
        source=((.2,.4,.7,.4,3.,(1,2,3),5),)*1000
        self.assertEqual(len(warp.monitor_safe_segments(source,((923,44,1091,375),),1920,462)),warp.MAX_DRAW_CALLS)
