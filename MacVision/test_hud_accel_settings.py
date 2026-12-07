"""Display settings only: numeric bounds, both styles, cancellation and atomic save."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import json
import tempfile
import unittest
import hud_warp as w
import configure_appearance as ui


def config(on=1.8, off=1.2, dwell=.35):
    return dict(zip(w.THRESHOLD_KEYS, (on, off, dwell)))


def state(a=2., **changes):
    values = dict(onroad=True, gear_valid=True, road_edge_filter_active=True,
                  gear_text='D', camera_view_mode=0, surround_view_active=False,
                  alert=None, speed_kph=72., accel_mps2=a)
    values.update(changes)
    return NS(**values)


class AccelSettingsTests(unittest.TestCase):
    def test_defaults_and_unknown_keys(self):
        for data in ({}, {'unrelated': True}, config()):
            self.assertEqual(w.threshold_settings(data), (1.8, 1.2, .35))
        self.assertEqual(w.threshold_settings(config(3., 2., .75)), (3., 2., .75))

    def test_bad_types_are_not_converted_or_partially_applied(self):
        for key in w.THRESHOLD_KEYS:
            for value in (True, False, None, '2.0', '', [], {}, float('nan'), float('inf'), -(10**1000), 10**1000):
                data = config(3., 2., .75); data[key] = value
                with self.assertRaises(ValueError): w.validate_thresholds(data)
                self.assertEqual(w.threshold_settings(data), w.DEFAULT_THRESHOLDS)
        for data in (None, [], 'bad'):
            self.assertEqual(w.threshold_settings(data), w.DEFAULT_THRESHOLDS)

    def test_module_reads_local_settings_once_and_keeps_them_on_reset(self):
        import importlib.util
        import hud_style
        data={**config(2.8,1.8,.5),"motion_warp_style":"classic","motion_warp":False}
        spec=importlib.util.spec_from_file_location("isolated_warp_settings",w.__file__)
        module=importlib.util.module_from_spec(spec)
        with patch.object(hud_style,"read_config",return_value=data) as read:
            spec.loader.exec_module(module)
            gate=module.WarpGate()
            for i in range(20):gate.step(state(3.),i*.05,enabled=True,context="test")
            gate.reset()
            read.assert_called_once()
        self.assertFalse(module.WARP_ENABLED)
        self.assertEqual(module.WARP_STYLE,"classic")
        self.assertEqual((gate.on_accel,gate.off_accel,gate.dwell_s),(2.8,1.8,.5))

    def test_numeric_ranges_and_hysteresis(self):
        for values in ((.49,.1,.35),(4.01,1.,.35),(1.8,.09,.35),
                       (1.8,1.71,.35),(1.8,1.8,.35),(1.8,1.2,.299),(1.8,1.2,2.01)):
            with self.assertRaises(ValueError): w.validate_thresholds(config(*values))
        for values in ((.5,.1,.30),(4.,3.9,2.),(1.,.9,.35)):
            self.assertEqual(w.validate_thresholds(config(*values)), values)

    def test_same_acceleration_different_thresholds(self):
        for on, off, expected in ((1., .6, True),(1.8,1.2,True),(2.8,1.8,False)):
            gate=w.WarpGate(config(on,off))
            vals=[gate.step(state(),i*.05,enabled=True,context='test') for i in range(30)]
            self.assertEqual(any(vals), expected)
            self.assertTrue(all(v==0 for v in vals[:7]))

    def test_custom_dwell_release_and_reset(self):
        gate=w.WarpGate(config(2.5,1.5,.6))
        vals=[gate.step(state(3.),i*.05,enabled=True,context='test') for i in range(20)]
        self.assertFalse(any(vals[:12])); self.assertGreater(vals[12],0.)
        for i in range(7): amount=gate.step(state(1.),1.+i*.05,enabled=True,context='test')
        self.assertEqual(amount,0.)
        gate.reset();self.assertEqual((gate.on_accel,gate.off_accel,gate.dwell_s),(2.5,1.5,.6))

    def test_custom_values_cannot_disable_guards(self):
        cases=({'gear_text':'R'},{'gear_text':'P'},{'gear_valid':False},
               {'road_edge_filter_active':False},{'alert':object()},
               {'left_signal':True},{'right_signal':True},{'live_brake_lamps':True},
               {'surround_view_active':True},{'camera_view_mode':2},
               {'longitudinal_plan_fcw':True})
        for changes in cases:
            gate=w.WarpGate(config(.5,.1,.30))
            for i in range(15): gate.step(state(),i*.05,enabled=True,context='test')
            self.assertGreater(gate.amount,0.)
            self.assertEqual(gate.step(state(**changes),.75,enabled=True,context='test'),0.)
        gate=w.WarpGate(config(.5,.1,.30));same=state()
        self.assertEqual(gate.step(same,0.,enabled=False,context='test'),0.)
        vals=[gate.step(same,i*.05,enabled=True,context='test') for i in range(15)]
        self.assertFalse(any(vals))

    def test_styles_are_preserved_and_not_rainbow(self):
        self.assertEqual(w.warp_style_choice({'motion_warp_style':'classic'}),'classic')
        for value in (None,[],{},0,True,'unknown'):
            self.assertEqual(w.warp_style_choice({'motion_warp_style':value}),'sweep')
        args=(.427,.31,.8,'hyundai','medium',False,True)
        self.assertEqual(w.selected_streaks(*args,style='classic'),w.streaks_classic(*args))
        self.assertNotEqual(w.selected_streaks(*args,style='classic'),w.selected_streaks(*args,style='sweep'))
        for effect in w.WARP_STYLES:
            for nav,cx in ((True,.427),(False,.294)):
                for i in range(120):
                    ops=w.selected_streaks(cx,i/120.,.8,'hyundai','medium',False,nav,style=effect)
                    self.assertLessEqual(len(ops),w.MAX_DRAW_CALLS)
                    self.assertLessEqual(len({op[-2] for op in ops}),1)
                    self.assertTrue(all(.20499<=op[0]<=.714 and .20499<=op[2]<=.714 for op in ops))


class SettingsDialogTests(unittest.TestCase):
    def reply(self,value,code=0): return NS(stdout=value,returncode=code)

    def test_decimal_input_and_invalid_retry(self):
        with patch.object(ui.subprocess,'run',side_effect=[self.reply(v) for v in ('NaN','inf','abc','9','2.3')]) as run:
            self.assertEqual(ui.ask_number('測試',1.8,.5,4.),2.3)
            self.assertEqual(run.call_count,5)
            self.assertIn('輸入無效',run.call_args.args[0][3])
            self.assertNotIn('shell',run.call_args.kwargs)

    def test_dialog_cancel_or_unavailable(self):
        with patch.object(ui.subprocess,'run',return_value=self.reply('',1)):
            with self.assertRaises(SystemExit):ui.ask_number('測試',1.8,.5,4.)
        with patch.object(ui.subprocess,'run',side_effect=FileNotFoundError()):
            with self.assertRaises(SystemExit):ui.ask_number('測試',1.8,.5,4.)

    def test_candidate_preserves_enabled_and_unrelated(self):
        data={'motion_warp':False,'motion_level':'off','hud_theme':'hyundai','motion_warp_style':'classic','custom':{'x':7}}
        before=json.dumps(data)
        with patch.object(ui,'ask',return_value=2),patch.object(ui,'ask_number',side_effect=[2.8,1.8,.5]):
            out=ui.configure_warp_parameters(data)
        self.assertEqual(w.validate_thresholds(out),(2.8,1.8,.5))
        self.assertEqual(out['motion_warp_style'],'classic')
        self.assertFalse(out['motion_warp']);self.assertEqual(out['motion_level'],'off')
        self.assertEqual(out['custom'],data['custom']);self.assertEqual(json.dumps(data),before)

    def test_cancel_custom_is_transactional(self):
        data=config();before=data.copy()
        with patch.object(ui,'ask',return_value=2),patch.object(ui,'ask_number',side_effect=[2.8,SystemExit('cancel')]):
            with self.assertRaises(SystemExit):ui.configure_warp_parameters(data)
        self.assertEqual(data,before)

    def test_restore_defaults_and_keep_selection(self):
        with patch.object(ui,'ask',return_value=1):out=ui.configure_warp_parameters({**config(3.,2.,.6),'motion_warp_style':'classic'})
        self.assertEqual(w.validate_thresholds(out),w.DEFAULT_THRESHOLDS)
        self.assertEqual(out['motion_warp_style'],'classic')
        with patch.object(ui,'ask',return_value=0):out=ui.configure_warp_parameters(config(3.,2.,.6))
        self.assertEqual(w.validate_thresholds(out),(3.,2.,.6))

    def test_acceleration_only_cancel_never_saves(self):
        with patch.object(ui,'read_config',return_value=config()),patch.object(ui,'ask',side_effect=SystemExit('cancel')),patch.object(ui,'save_and_notify') as save:
            with self.assertRaises(SystemExit):ui.acceleration_only()
            save.assert_not_called()

    def test_atomic_save_and_failed_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'appearance.json';dest.write_text('{"keep":1}')
            with patch.object(ui,'CONFIG',dest):
                ui.save_config({'keep':1,**config(2.8,1.8,.5)})
                self.assertEqual(json.loads(dest.read_text())['keep'],1)
                before=dest.read_bytes()
                with patch.object(Path,'replace',side_effect=OSError('write blocked')):
                    with self.assertRaises(OSError):ui.save_config(config())
                self.assertEqual(dest.read_bytes(),before)
                with self.assertRaises(ValueError):ui.save_config({'bad':float('nan')})
                self.assertEqual(dest.read_bytes(),before)
                self.assertEqual(list(Path(tmp).iterdir()),[dest])

if __name__=='__main__':unittest.main()
