import ast
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as S
import unittest
import hud_warp as w

class WarpTests(unittest.TestCase):
    def s(self,a=2.4,**kw):
        d=dict(onroad=True,gear_valid=True,road_edge_filter_active=True,gear_text='D',
               camera_view_mode=0,surround_view_active=False,alert=None,speed_kph=72.,accel_mps2=a)
        d.update(kw);return S(**d)
    def run_gate(self,a=2.4,steps=20,g=None,start=0.):
        g=g or w.WarpGate()
        values=[g.step(self.s(a),start+i*.05,enabled=True,context='same') for i in range(steps)]
        return g,values
    def test_gentle_cruise_and_decel_never_start(self):
        for a in (0.,.05,.8,1.2,1.79,-.8,-2.8):
            g,v=self.run_gate(a,100)
            self.assertFalse(any(v),a)
    def test_dwell_strong_only_and_no_spike(self):
        g,v=self.run_gate(1.8,14)
        self.assertTrue(all(x==0 for x in v[:7]))
        self.assertGreater(v[7],0.)
        self.assertGreater(v[-1],v[7])
        g=w.WarpGate()
        seq=[1.0]*5+[3.5]*3+[.6]*10
        self.assertFalse(any(g.step(self.s(a),i*.05,enabled=True,context='s') for i,a in enumerate(seq)))
    def test_hysteresis_and_short_fade(self):
        g,v=self.run_gate()
        self.assertGreater(v[-1],.5)
        held=[g.step(self.s(a),1.+i*.05,enabled=True,context='same') for i,a in enumerate([1.7,1.4,1.6,1.3])]
        self.assertTrue(all(x>0 for x in held))
        fade=[g.step(self.s(.9),1.2+i*.05,enabled=True,context='same') for i in range(7)]
        self.assertEqual(fade[-1],0.)
        self.assertTrue(all(a>=b for a,b in zip(fade,fade[1:])))
    def test_immediate_guard_not_fade(self):
        changes=[dict(onroad=False),dict(gear_valid=False),dict(road_edge_filter_active=False),
                 dict(gear_text='P'),dict(gear_text='R'),dict(gear_text='N'),dict(camera_view_mode=2),
                 dict(surround_view_active=True),dict(alert=object()),dict(left_signal=True),
                 dict(right_signal=True),dict(left_blindspot=True),dict(right_blindspot=True),
                 dict(hard_brake_predicted=True),dict(longitudinal_plan_fcw=True),
                 dict(should_stop=True),dict(longitudinal_plan_should_stop=True),dict(live_brake_lamps=True),
                 dict(lane_change='left'),dict(lane_change_phase='starting')]
        for kw in changes:
            g,_=self.run_gate();self.assertEqual(g.step(self.s(**kw),1.,enabled=True,context='same'),0.,kw)
    def test_reverse_time_gap_context_and_off(self):
        for now,enabled,ctx in [(-1.,True,'same'),(2.,True,'same'),(1.,False,'same'),(1.,True,'different')]:
            g,_=self.run_gate()
            self.assertEqual(g.step(self.s(),now,enabled=enabled,context=ctx),0.)
    def test_frozen_frame_does_not_charge_or_run(self):
        g=w.WarpGate();s=self.s()
        self.assertFalse(any(g.step(s,i*.05,enabled=True,context='same') for i in range(20)))
        g,_=self.run_gate()
        vals=[g.step(s,1+i*.05,enabled=True,context='same') for i in range(15)]
        self.assertEqual(vals[-1],0.)
    def test_bad_numbers_and_speed_not_trigger(self):
        for a in (True,None,'2',float('nan'),float('inf'),8.1):
            self.assertFalse(w.allowed(self.s(a)))
        for speed in (0.,-1.,351.,float('nan')):
            self.assertFalse(w.allowed(self.s(speed_kph=speed)))
        self.assertFalse(any(self.run_gate(0.,100)[1]))
    def test_no_duplicate_clock_charge(self):
        g=w.WarpGate()
        self.assertFalse(any(g.step(self.s(),1.,enabled=True,context='same') for _ in range(1000)))
    def test_geometry_hue_center_and_budget(self):
        for theme in w.THEMES:
            for nav,cx in [(True,.427),(False,.294)]:
                for phase in (.0,.13,.31,.55,.92):
                    ops=w.streaks(cx,phase,1.,theme,'medium',False,nav)
                    self.assertTrue(ops)
                    self.assertLessEqual(len(ops),w.MAX_DRAW_CALLS)
                    for x,y,xx,yy,width,rgb,a in ops:
                        self.assertTrue(.20499<=x<=.713 and .20499<=xx<=.713)
                        self.assertTrue(.0899<=y<=.9401 and .0899<=yy<=.9401)
                        self.assertTrue((x<cx-.0719 and xx<cx-.0719) or (x>cx+.0719 and xx>cx+.0719))
                        self.assertTrue(0<=a<=225 and 0<width<=20)
                        for t in (0.01,.25,.5,.75,.99):
                            u,v=x+(xx-x)*t,y+(yy-y)*t
                            for l,top,r,b in ((.585,.05,.675,.48),(.63,.71,.713,1.)):
                                self.assertFalse(l+1e-7<u<r-1e-7 and top+1e-7<v<b-1e-7)
    def test_night_low_zero_and_no_io(self):
        args=(.427,.31,1.,'technology')
        day=w.streaks(*args,'medium',False,True)
        night=w.streaks(*args,'medium',True,True)
        low=w.streaks(*args,'low',False,True)
        self.assertLess(max(x[-1] for x in night),max(x[-1] for x in day))
        self.assertLess(max(x[-1] for x in low),max(x[-1] for x in day))
        self.assertEqual(w.streaks(.427,.31,0.,'technology','medium',False,True),())
        self.assertEqual(w.streaks(.427,.31,1.,'original','medium',False,True),())
        imports={a.name for n in ast.walk(ast.parse(Path(w.__file__).read_text())) if isinstance(n,ast.Import) for a in n.names}
        self.assertEqual(imports,{'math'})
    def test_frame_reset_does_not_break_upgrade_removal(self):
        from install import POLISH_HOOKS, set_frame_reset
        before,after=next((a,b) for a,b in POLISH_HOOKS if 'tick_renderer(' in b)
        source='class ClusterUiRenderer:\n    def render(self,state):\n        """Frame."""\n'+before
        installed=set_frame_reset(source.replace(before,after),False)
        removed=set_frame_reset(installed.replace(after,before),True)
        self.assertEqual(removed,source)
        self.assertEqual(installed.count('tick_renderer(self,'),1)

    def test_every_frame_hook_and_background_order(self):
        from install import POLISH_HOOKS
        rows=[(a,b) for a,b in POLISH_HOOKS if 'tick_renderer(' in b]
        self.assertEqual(len(rows),1)
        self.assertIn('self._gear_screens.draw',rows[0][0])
        draw=[b for a,b in POLISH_HOOKS if 'draw_background(rl' in b]
        self.assertTrue(draw[0].startswith('        self._draw_mac_scene_art(state)'))
    def test_normal_motion_only_yields_to_an_actual_warp(self):
        with patch.object(w,'WARP_ENABLED',True),patch.object(w,'REMOTE_WARP_STATUS','local'):
            r=S(_mac_warp_gate=S(amount=0.),_mac_motion_safe=True)
            self.assertTrue(w.ordinary_motion_enabled(r))
            r._mac_warp_gate.amount=.8
            r._mac_warp_drawn=True
            self.assertFalse(w.ordinary_motion_enabled(r))
            r._mac_warp_drawn=False
            self.assertTrue(w.ordinary_motion_enabled(r))
            r._mac_warp_gate.amount=0.
            r._mac_cruise_drawn=True
            self.assertFalse(w.ordinary_motion_enabled(r))
            r._mac_cruise_drawn=False
            r._mac_motion_safe=False
            self.assertFalse(w.ordinary_motion_enabled(r))

    def test_visible_geometry_halo_and_style(self):
        from hud_visible_warp import monitor_safe_segments
        for cx in (.294,.427):
            for phase in (.0,.17,.31,.55,.92):
                for name in w.THEMES:
                    ops=w.visible_geometry(cx,phase,.8,name,'medium',False,.585,'sweep')
                    classic=w.visible_geometry(cx,phase,.8,name,'medium',False,.585,'classic')
                    self.assertTrue(ops and classic)
                    self.assertNotEqual(ops,classic)
                    self.assertLessEqual(len(ops),400)
                    self.assertTrue(all(0<q[-1]<=245 for q in ops))
                    masks=((0,0,370,462),(cx*1920-110,0,cx*1920+110,462))
                    safe=monitor_safe_segments(ops,masks,1920,462)
                    for x,y,xx,yy,thickness,_,alpha in safe:
                        self.assertGreater(alpha,0)
                        pad=thickness*462/480/2.
                        for t in (0.,.25,.5,.75,1.):
                            px=(x+(xx-x)*t)*1920
                            py=(y+(yy-y)*t)*462
                            self.assertFalse(any(l-pad+1e-6<px<r+pad-1e-6 and top-pad+1e-6<py<bottom+pad-1e-6
                                                 for l,top,r,bottom in masks))

if __name__=='__main__':unittest.main()


class AllCruiseThemesTests(unittest.TestCase):
    def test_every_theme_draws_only_cruise_on_supported_3d_panels(self):
        import sys
        from unittest.mock import Mock
        import hud_style as style
        import hud_ar_finish as finish

        state = S(onroad=True, gear_valid=True, gear_text="D", camera_view_mode=0,
                  surround_view_active=False, alert=None, speed_kph=60., accel_mps2=0.,
                  road_edge_filter_active=True, live_brake_lamps=False, lane_change_phase="idle",
                  hud_motion_received=12., hud_motion_deadline=12.24)
        native = S(DESIGN_WIDTH=1920, DESIGN_HEIGHT=462, NAVI_LIVE_PANEL_X=1375,
                   SIDE_GAUGE_LEFT_CENTER_X=910, SIDE_GAUGE_COLUMN_GAP=70, TPMS_STATUS_CENTER_X=1100)
        mode = 0
        renderer = S(screen_mode=0, width=1920, height=462, _panel_swap_active=lambda: False,
                     _effective_screen_mode=lambda _: mode,
                     _world_view_shift_x=lambda _: 200 if mode else 0,
                     _side_gauge_offset_design_x=lambda _: 0.,
                     _mac_reference_layout=lambda _: style.HUD_THEME != "original" and mode in (2, 7))
        draw = Mock()
        with patch.dict(sys.modules, {"cluster_renderer": native}), patch.object(finish, "draw_flow_stroke", draw), \
                patch.object(style, "refresh_remote"), patch.dict(style.MOTION_OPTIONS, motion=True, level="medium"), \
                patch.object(w, "WARP_ENABLED", True), patch.object(w, "REMOTE_WARP_STATUS", "local"):
            for theme in style.THEMES:
                for mode in (0, 2, 5, 7):
                    with self.subTest(theme=theme, mode=mode), patch.object(style, "HUD_THEME", theme):
                        draw.reset_mock()
                        w.tick_renderer(renderer, state, 12.1)
                        w.draw_cruise_background(None, renderer, state)
                        self.assertEqual(renderer._mac_warp_gate.amount, 0.)
                        self.assertGreater(renderer._mac_cruise_gate.amount, 0.)
                        self.assertTrue(draw.called)
                        for changes in (dict(left_signal=True), dict(alert=object()), dict(live_brake_lamps=True),
                                        dict(hud_motion_deadline=12.08), dict(camera_view_mode=1)):
                            blocked = S(**{**vars(state), **changes})
                            draw.reset_mock()
                            w.tick_renderer(renderer, blocked, 12.1)
                            w.draw_cruise_background(None, renderer, blocked)
                            draw.assert_not_called()
