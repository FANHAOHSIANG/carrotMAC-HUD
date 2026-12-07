import base64
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import hud_style as style
import hud_warp as warp


def encoded(value):
    return base64.b64encode(str(value).encode()).decode()


class WebHudControlTests(TestCase):
    def test_remote_warp_fallback(self):
        for local in (False, True):
            for raw in (None, '', '!', encoded(0), encoded(3), encoded(-1), encoded('on')):
                self.assertIs(style.remote_warp({'ClusterMacHudWarp': raw}, local), local)
            self.assertFalse(style.remote_warp({'ClusterMacHudWarp': encoded(1)}, local))
            self.assertTrue(style.remote_warp({'ClusterMacHudWarp': encoded(2)}, local))

    def test_remote_style_and_motion_updates_only_on_fresh_snapshot(self):
        record = [None]
        mock = SimpleNamespace(read_snapshot=lambda: record[0])
        motion = dict(style.MOTION_OPTIONS)
        prior = (style.HUD_THEME, style.HUD_PANEL, style.PHOTO_ENABLED, style.PHOTO_OPACITY)
        try:
            with patch.dict(sys.modules, {'hud_protocol': mock}), patch.object(style, '_remote_next', 0.), patch.object(warp, 'WARP_ENABLED', False), patch.object(warp, 'LOCAL_WARP_ENABLED', False):
                record[0] = (10., {'params': {
                    'ClusterMacHudStyle': encoded(11),
                    'ClusterHudMotionLevel': encoded(2),
                    'ClusterHudMotionAccel': encoded(2),
                    'ClusterMacHudWarp': encoded(2),
                }})
                style.refresh_remote(10.1)
                self.assertEqual(style.HUD_THEME, 'fusion')
                self.assertEqual(style.MOTION_OPTIONS['level'], 'low')
                self.assertTrue(style.MOTION_OPTIONS['motion'])
                self.assertTrue(warp.WARP_ENABLED)
                # A stale off setting cannot disable or re-enable the effect.
                record[0] = (10., {'params': {'ClusterMacHudWarp': encoded(1)}})
                style.refresh_remote(14.)
                self.assertTrue(warp.WARP_ENABLED)
                record[0] = (14.4, {'params': {'ClusterMacHudWarp': encoded(1)}})
                style.refresh_remote(14.5)
                self.assertFalse(warp.WARP_ENABLED)
                record[0] = (15., {'params': {}})
                style.refresh_remote(15.1)
                self.assertFalse(warp.WARP_ENABLED)
        finally:
            style.HUD_THEME, style.HUD_PANEL, style.PHOTO_ENABLED, style.PHOTO_OPACITY = prior
            style.MOTION_OPTIONS.clear()
            style.MOTION_OPTIONS.update(motion)

    def test_fresh_remote_off_cuts_existing_effect_immediately(self):
        record = [None]
        mock = SimpleNamespace(read_snapshot=lambda: record[0])
        renderer = SimpleNamespace(screen_mode=0, _effective_screen_mode=lambda s: 0,
                                   _mac_reference_layout=lambda s: True)
        motion = dict(style.MOTION_OPTIONS)
        prior = (style.HUD_THEME, style.HUD_PANEL, style.PHOTO_ENABLED, style.PHOTO_OPACITY)
        def sample():
            return SimpleNamespace(onroad=True, gear_valid=True, road_edge_filter_active=True,
                                   gear_text='D', camera_view_mode=0, surround_view_active=False,
                                   alert=None, speed_kph=72., accel_mps2=2.4)
        try:
            with patch.dict(sys.modules, {'hud_protocol': mock}), patch.object(style, '_remote_next', 0.), patch.object(warp, 'WARP_ENABLED', False), patch.object(warp, 'LOCAL_WARP_ENABLED', False):
                params = {'ClusterMacHudStyle': encoded(9), 'ClusterHudMotionLevel': encoded(3),
                          'ClusterHudMotionAccel': encoded(2), 'ClusterMacHudWarp': encoded(2)}
                for i in range(20):
                    now = 10.+i*.05
                    record[0] = (now, {'params': params})
                    warp.tick_renderer(renderer, sample(), now)
                self.assertGreater(renderer._mac_warp_gate.amount, 0.)
                params = {**params, 'ClusterMacHudWarp': encoded(1)}
                now = 11.2
                record[0] = (now, {'params': params})
                warp.tick_renderer(renderer, sample(), now)
                self.assertFalse(warp.WARP_ENABLED)
                self.assertEqual(renderer._mac_warp_gate.amount, 0.)
        finally:
            style.HUD_THEME, style.HUD_PANEL, style.PHOTO_ENABLED, style.PHOTO_OPACITY = prior
            style.MOTION_OPTIONS.clear()
            style.MOTION_OPTIONS.update(motion)
