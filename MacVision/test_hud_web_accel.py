"""Existing Web display snapshot -> retained styles and tunable gate; no transport I/O."""
import ast
import base64
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch
import sys
import hud_warp as warp
import hud_style as style


def enc(value):return base64.b64encode(str(value).encode()).decode()


def values(**changes):
    data={'ClusterMacHudWarp':2,'ClusterMacHudWarpStyle':2,
          'ClusterMacHudWarpThresholdSource':1,'ClusterMacHudWarpOnAccel':28,
          'ClusterMacHudWarpOffAccel':18,'ClusterMacHudWarpDwellMs':500,
          'ClusterMacHudStyle':9,'ClusterHudMotionLevel':3,'ClusterHudMotionAccel':2}
    data.update(changes)
    return {k:enc(v) for k,v in data.items()}


def state(accel=3.,**kw):
    data=dict(onroad=True,gear_valid=True,road_edge_filter_active=True,gear_text='D',
              camera_view_mode=0,surround_view_active=False,alert=None,speed_kph=72.,accel_mps2=accel)
    data.update(kw)
    return NS(**data)


class WebAccelerationTests(TestCase):
    def setUp(self):
        self.stack=[]
        for key,value in {'LOCAL_WARP_ENABLED':False,'LOCAL_WARP_STYLE':'classic',
                          'LOCAL_WARP_THRESHOLDS':(1.8,1.2,.35),'WARP_ENABLED':False,
                          'WARP_STYLE':'classic','WARP_THRESHOLDS':(1.8,1.2,.35),'REMOTE_WARP_STATUS':'local'}.items():
            p=patch.object(warp,key,value);p.start();self.addCleanup(p.stop)
    def test_remote_complete_group_and_units(self):
        self.assertEqual(warp.remote_preferences(values()),(True,'sweep',(2.8,1.8,.5),'web'))
        self.assertEqual(warp.remote_preferences(values(ClusterMacHudWarpStyle=1)),(True,'classic',(2.8,1.8,.5),'web'))
    def test_local_zero_and_old_host(self):
        self.assertEqual(warp.remote_preferences({}),(False,'classic',(1.8,1.2,.35),'local'))
        self.assertEqual(warp.remote_preferences(values(ClusterMacHudWarp=0,ClusterMacHudWarpStyle=0,ClusterMacHudWarpThresholdSource=0)),
                         (False,'classic',(1.8,1.2,.35),'local'))
        self.assertFalse(warp.remote_preferences(values(ClusterMacHudWarp=1))[0])
    def test_invalid_group_never_partial_or_silently_relaxed(self):
        for change in ({'ClusterMacHudWarpOnAccel':4},{'ClusterMacHudWarpOffAccel':29},
                       {'ClusterMacHudWarpDwellMs':299},{'ClusterMacHudWarpOnAccel':41}):
            enabled,_,thresholds,status=warp.remote_preferences(values(**change))
            self.assertTrue(enabled);self.assertEqual(thresholds,(1.8,1.2,.35));self.assertEqual(status,'invalid-web-thresholds')
        data=values();del data['ClusterMacHudWarpOffAccel']
        self.assertEqual(warp.remote_preferences(data)[3],'incomplete-web-thresholds')
        for bad in ('!',enc('028'),enc('NaN'),enc(True),None,enc('2.8'),enc('-1')):
            data=values();data['ClusterMacHudWarpOnAccel']=bad
            self.assertNotEqual(warp.remote_preferences(data)[3],'web')
        self.assertEqual(warp.remote_preferences(values(ClusterMacHudWarpThresholdSource=2))[3],'invalid-web-source')
    def test_invalid_group_cuts_art_without_reenabling_legacy(self):
        r=NS(screen_mode=0,_mac_reference_layout=lambda s:True,_effective_screen_mode=lambda s:3)
        warp.apply_remote_settings(values(ClusterMacHudWarpOffAccel=29))
        self.assertTrue(warp.WARP_ENABLED)  # requested mode still replaces gentle effects
        with patch.object(style,'refresh_remote'),patch.object(style,'HUD_THEME','technology'),patch.dict(style.MOTION_OPTIONS,level='medium',motion=True):
            for i in range(20):warp.tick_renderer(r,state(),i*.05)
            self.assertEqual(r._mac_warp_gate.amount,0.)

    def test_saved_user_settings_not_written_or_mutated(self):
        data=values();old=data.copy()
        warp.apply_remote_settings(data)
        self.assertEqual(data,old)
        self.assertEqual(warp.LOCAL_WARP_THRESHOLDS,(1.8,1.2,.35))
        self.assertEqual(warp.WARP_THRESHOLDS,(2.8,1.8,.5))
        warp.apply_remote_settings({})
        self.assertEqual(warp.WARP_THRESHOLDS,(1.8,1.2,.35))
    def test_live_change_restarts_full_dwell_and_old_packet_ignored(self):
        row=[None]
        r=NS(screen_mode=0,_mac_reference_layout=lambda s:True,_effective_screen_mode=lambda s:3)
        saved=style.MOTION_OPTIONS.copy()
        old_style=(style.HUD_THEME,style.HUD_PANEL,style.PHOTO_ENABLED,style.PHOTO_OPACITY)
        try:
            with patch.dict(sys.modules,{'hud_protocol':NS(read_snapshot=lambda:row[0])}),patch.object(style,'_remote_next',0.):
                def tick(t,data,accel=3.):
                    row[0]=(t,{'params':data});warp.tick_renderer(r,state(accel),t)
                for i in range(20):tick(10+i*.05,values())
                self.assertGreater(r._mac_warp_gate.amount,0.)
                tick(11.2,values(ClusterMacHudWarpOnAccel=35))
                self.assertEqual(r._mac_warp_gate.amount,0.)
                self.assertEqual(r._mac_warp_gate.on_accel,3.5)
                for i in range(10):tick(11.25+i*.05,values(ClusterMacHudWarpOnAccel=35),4.)
                self.assertEqual(r._mac_warp_gate.amount,0.)
                tick(11.80,values(ClusterMacHudWarpOnAccel=35),4.)
                self.assertGreater(r._mac_warp_gate.amount,0.)
                row[0]=(1.,{'params':values(ClusterMacHudWarp=1)})
                style.refresh_remote(12.2)
                self.assertTrue(warp.WARP_ENABLED)
                tick(12.6,values(ClusterMacHudWarp=1))
                self.assertFalse(warp.WARP_ENABLED);self.assertEqual(r._mac_warp_gate.amount,0.)
        finally:
            style.MOTION_OPTIONS.clear();style.MOTION_OPTIONS.update(saved)
            style.HUD_THEME,style.HUD_PANEL,style.PHOTO_ENABLED,style.PHOTO_OPACITY=old_style
    def test_all_theme_ids_preserved(self):
        self.assertEqual(len(style.THEMES),11)
        self.assertEqual(warp.WARP_STYLES,('classic','sweep'))
    def test_schema_wire_agreement_when_host_fixture_supplied(self):
        # Unit-level canonical contract, with full producer roundtrip in offline script.
        data=values(ClusterMacHudWarpOnAccel=18,ClusterMacHudWarpOffAccel=12,ClusterMacHudWarpDwellMs=350)
        self.assertEqual(warp.remote_preferences(data)[2],(1.8,1.2,.35))
