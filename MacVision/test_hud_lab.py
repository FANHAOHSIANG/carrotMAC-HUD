import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock
import sys

import hud_lab as lab
import hud_style as style


class LabTest(unittest.TestCase):
    def setUp(self):
        selection = patch.object(style,'HUD_SELECTION','ar_lab')
        selection.start()
        self.addCleanup(selection.stop)
        self.r = NS(is_metric=True,_mac_reference_layout=lambda s: True,
                    _current_theme=lambda:NS(path_shadow='shadow'))
        self.s = NS(model_path=(NS(forward_m=0),NS(forward_m=60)),gear_valid=True,gear_text='D',
                    onroad=True,road_edge_filter_active=True,camera_view_mode=0,surround_view_active=False,
                    live_brake_lamps=False,lane_change_phase='idle',speed_kph=61.,accel_mps2=.1,
                    hud_motion_received=10.,hud_motion_deadline=10.25)
        self.pos = NS(t=[i*.4 for i in range(10)],x=[i*8. for i in range(10)])
        self.source = NS(_service_data=lambda _:NS(position=self.pos,velocity=NS(t=self.pos.t,x=[20.]*10)))
        self.s.hud_lab_frame = lab.capture(self.source,self.s)
        self.strip = NS(color='shadow',left=[NS(x=x,y=y) for x,y in [(0,1),(1,15),(4,28)]],
                        right=[NS(x=x,y=y) for x,y in [(1,1),(2,15),(5,28)]])

    def test_choices(self):
        local = ('fusion','auto',False,14)
        self.assertEqual(style.STYLE_CHOICES[:-1],style.THEMES)
        self.assertEqual(style.theme_choice({'hud_theme':'ar_lab'}),'ar_lab')
        self.assertEqual(style.remote_appearance({'ClusterMacHudStyle':'MTI='},local)[0],'ar_lab')
        self.assertEqual(style.remote_appearance({'ClusterMacHudStyle':'MTM='},local),local)

    def test_preview(self):
        for i,d in enumerate(self.s.hud_lab_frame[1]):
            self.assertAlmostEqual(d,(i+1)*10.)
        self.assertEqual(lab.speed_caption(self.r,self.s,10.1),'km/h   +3s ~72')
        self.r.is_metric=False
        self.assertEqual(lab.speed_caption(self.r,self.s,10.1),'mph   +3s ~45')

    def test_hide(self):
        for key,value in dict(gear_text='R',live_brake_lamps=True,left_signal=True,
                              alert='FCW',surround_view_active=True,model_path=()).items():
            with patch.object(self.s,key,value,create=True):
                self.assertFalse(lab.active(self.r,self.s,10.1))
        self.assertEqual(lab.speed_caption(self.r,self.s,10.25),'km/h')
        with patch.object(style,'HUD_SELECTION','ar'):
            self.assertFalse(lab.active(self.r,self.s,10.1))

    def test_reject(self):
        self.source._nav_route_model_path = self.s.model_path
        self.assertFalse(lab.capture(self.source,self.s))
        del self.source._nav_route_model_path
        for value in [float('nan'),-1.,10000.,0.]:
            self.pos.x[4]=value
            self.assertFalse(lab.capture(self.source,self.s))

    def test_mesh_and_draw(self):
        pts = lab.mesh(self.strip,self.s.hud_lab_frame[1],.2)
        self.assertEqual(len(pts),2*18+2*36)
        self.assertLessEqual(max(p[1] for p in pts),28)
        rl = Mock()
        scene = NS(planned_path=(self.strip,))
        fake = NS(PATH_HIGHLIGHT_LAYER_M=.192,PATH_START_M=1,render_scene_forward_m=lambda d,s:d)
        with patch.dict(sys.modules,{'cluster_scene':fake}):
            lab.draw_lab(rl,self.r,self.s,scene,10.1)
            lab.draw_lab(rl,self.r,self.s,scene,11.)
        self.assertEqual(rl.rl_vertex3f.call_count,len(pts))
        rl.rl_end.assert_called_once()
