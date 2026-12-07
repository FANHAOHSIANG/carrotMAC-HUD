"""Selectable classic/sweep parity; shared gates and no double rendering."""
import ast
import hashlib
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import unittest
import hud_warp as w
import hud_style as style
import configure_appearance as dialog

class DualWarpTests(unittest.TestCase):
    def state(self, **kw):
        d=dict(onroad=True,gear_valid=True,road_edge_filter_active=True,gear_text='D',
               camera_view_mode=0,surround_view_active=False,alert=None,speed_kph=72.,accel_mps2=2.4)
        d.update(kw)
        return NS(**d)
    def renderer(self):
        return NS(screen_mode=0,_mac_reference_layout=lambda s:True,
                  _effective_screen_mode=lambda s:3)
    def test_config_defaults_and_bad_values(self):
        for data in (None,[],{}, {'motion_warp_style':[]}, {'motion_warp_style':True},
                     {'motion_warp_style':'rainbow'},{'motion_warp_style':None}):
            self.assertEqual(w.warp_style_choice(data),'sweep')
        for name in w.WARP_STYLES:
            self.assertEqual(w.warp_style_choice({'motion_warp_style':name}),name)
        self.assertEqual(len(w.WARP_STYLES),len(w.WARP_STYLE_NAMES))
    def test_historical_geometry_source_preserved(self):
        expected=HISTORICAL_HASHES
        tree=ast.parse(Path(w.__file__).read_text())
        for node in tree.body:
            if isinstance(node,ast.FunctionDef) and node.name in expected:
                key=node.name
                node.name='streaks'
                actual=hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()
                self.assertEqual(actual,expected[key],key)
    def test_dispatch_and_no_superposition(self):
        args=(.427,.31,1.,'hyundai','medium',False,True)
        self.assertNotEqual(w.streaks_classic(*args),w.streaks(*args))
        for mode, fn in [('classic','streaks_classic'),('sweep','streaks')]:
            with patch.object(w,'streaks_classic',return_value=('classic',)) as a, \
                 patch.object(w,'streaks',return_value=('sweep',)) as b:
                self.assertEqual(w.selected_streaks(*args,style=mode),(mode,))
                self.assertEqual(a.call_count,mode=='classic')
                self.assertEqual(b.call_count,mode=='sweep')
        with patch.object(w,'WARP_STYLE','classic'):
            self.assertEqual(w.selected_streaks(*args),w.streaks_classic(*args))
    def test_both_modes_keep_bounds_caps_and_zero(self):
        for mode in w.WARP_STYLES:
            fn=w.streaks_classic if mode=='classic' else w.streaks
            for theme in w.THEMES:
                for nav,cx in ((True,.427),(False,.294)):
                    for phase in (0.,.13,.31,.55,.92):
                        args=(cx,phase,1.,theme,'medium',False,nav)
                        ops=w.selected_streaks(*args,style=mode)
                        self.assertEqual(ops,fn(*args))
                        self.assertLessEqual(len(ops),w.MAX_DRAW_CALLS)
                        self.assertTrue(all(0<=q[-1]<=225 for q in ops))
                self.assertEqual(w.selected_streaks(.427,.31,0.,theme,'medium',False,True,style=mode),())
    def test_dialog_select_and_preserve_disabled(self):
        data={'motion_warp':False,'motion_warp_style':'classic'}
        with patch.object(dialog,'ask') as ask:
            dialog.choose_warp_style(data)
            ask.assert_not_called()
        self.assertEqual(data,{'motion_warp':False,'motion_warp_style':'classic'})
        for index,name in enumerate(w.WARP_STYLES):
            data={'motion_warp':True}
            with patch.object(dialog,'ask',return_value=index) as ask:
                dialog.choose_warp_style(data)
                self.assertEqual(ask.call_args.args[2],w.WARP_STYLE_NAMES[1])
            self.assertEqual(data['motion_warp_style'],name)
            self.assertIs(data['motion_warp'],True)
    def test_cancel_does_not_change_selection(self):
        data={'motion_warp':True,'motion_warp_style':'classic'}
        with patch.object(dialog,'ask',side_effect=SystemExit('cancel')):
            with self.assertRaises(SystemExit):dialog.choose_warp_style(data)
        self.assertEqual(data,{'motion_warp':True,'motion_warp_style':'classic'})
    def test_mode_switch_requires_new_full_dwell(self):
        r=self.renderer()
        with patch.object(w,'WARP_ENABLED',True),patch.object(style,'HUD_THEME','hyundai'), \
             patch.dict(style.MOTION_OPTIONS,level='medium',motion=True,night=False), \
             patch.object(w,'WARP_STYLE','sweep'):
            for i in range(14):w.tick_renderer(r,self.state(),i*.05)
            self.assertGreater(r._mac_warp_gate.amount,0.)
            w.WARP_STYLE='classic'
            w.tick_renderer(r,self.state(),.70)
            self.assertEqual(r._mac_warp_gate.amount,0.)
            for i in range(1,7):
                w.tick_renderer(r,self.state(),.70+i*.05)
                self.assertEqual(r._mac_warp_gate.amount,0.)
            w.tick_renderer(r,self.state(),1.05)
            self.assertGreater(r._mac_warp_gate.amount,0.)
    def test_each_style_obeys_gentle_warning_off(self):
        for mode in w.WARP_STYLES:
            r=self.renderer()
            with patch.object(w,'WARP_ENABLED',True),patch.object(w,'WARP_STYLE',mode), \
                 patch.object(style,'HUD_THEME','hyundai'), \
                 patch.dict(style.MOTION_OPTIONS,level='medium',motion=True,night=False):
                for i in range(16):w.tick_renderer(r,self.state(accel_mps2=.6),i*.05)
                self.assertEqual(r._mac_warp_gate.amount,0.)
                for i in range(16):w.tick_renderer(r,self.state(),.8+i*.05)
                self.assertGreater(r._mac_warp_gate.amount,0.)
                w.tick_renderer(r,self.state(alert=object()),1.6)
                self.assertEqual(r._mac_warp_gate.amount,0.)
                for i in range(16):w.tick_renderer(r,self.state(),1.65+i*.05)
                with patch.object(w,'WARP_ENABLED',False):w.tick_renderer(r,self.state(),2.45)
                self.assertEqual(r._mac_warp_gate.amount,0.)

HISTORICAL_HASHES = {'streaks_classic': 'd7ad01f135f995893435b1c6e42240701d48b0868420b6fc9908c694eb209aeb', 'streaks': '4177c172a4ef53577fb515025bbd5110520e88288b43dc54b2f94466804d4096'}  # pinned 0a16623 / d2ca5eb AST
if __name__=='__main__':unittest.main()
