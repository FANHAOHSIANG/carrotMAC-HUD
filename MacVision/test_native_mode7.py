"""Regression for both mode-7 renderer layouts, including the installed Mac variant."""
import unittest
from install import appearance_hook_groups, SCENE_FINISH_HOOKS, HOOKS, adapt_mode7_draw_hook

FIRST = "        if screen_mode in (\n            CLUSTER_SCREEN_MODE_NAV_MODEL,\n            CLUSTER_SCREEN_MODE_DEBUG,\n"
LAST = ("        if screen_mode in (\n"
        "            CLUSTER_SCREEN_MODE_DEBUG,\n"
        "            CLUSTER_SCREEN_MODE_DEBUG_SYSTEM,\n"
        "            CLUSTER_SCREEN_MODE_DEBUG_GRAPH_RIGHT,\n"
        "            CLUSTER_SCREEN_MODE_TRIP_REPORT,\n"
        "            CLUSTER_SCREEN_MODE_NAV_MODEL,\n"
        "        ):\n"
        "            return NAVI_WORLD_VIEW_SHIFT_X * self.width / DESIGN_WIDTH\n")
IMPORT = "    CLUSTER_SCREEN_MODE_NAV_MODEL,\n"

class NativeMode7Tests(unittest.TestCase):
    def test_existing_mac_layout_and_idempotent_reverse(self):
        for anchor in (FIRST, LAST):
            source = IMPORT + anchor
            groups = appearance_hook_groups(source, "CLUSTER_SCREEN_MODE_NAV_MODEL = 7\n")
            self.assertFalse(any("CLUSTER_SCREEN_MODE_MAP_CARD" in part for g in groups for pair in g for part in pair))
            before, after = next(pair for pair in groups[4] if "scene_center_shift" in pair[1])
            self.assertEqual(before, anchor)
            installed = source.replace(before, after)
            self.assertEqual(installed.replace(after, before), source)
            self.assertEqual(appearance_hook_groups(installed, "CLUSTER_SCREEN_MODE_NAV_MODEL = 7\n"), groups)

    def test_card_layout_preserved(self):
        self.assertEqual(appearance_hook_groups("", "CLUSTER_SCREEN_MODE_MAP_CARD = 7\n")[4], SCENE_FINISH_HOOKS)

    def test_unknown_or_ambiguous_layout_refused(self):
        for config, source in (("CLUSTER_SCREEN_MODE_NAV_MODEL = 7\n", IMPORT),
                               ("CLUSTER_SCREEN_MODE_NAV_MODEL = 7\nCLUSTER_SCREEN_MODE_MAP_CARD = 7\n", IMPORT+LAST),
                               ("CLUSTER_SCREEN_MODE_NAV_MODEL = 7\n", IMPORT+FIRST+LAST)):
            with self.assertRaises(ValueError):
                appearance_hook_groups(source, config)

    def test_native_navigation_fallback_preserves_else(self):
        source = (
            "def render(self, state, screen_mode):\n"
            "            if screen_mode == 7:\n"
            "                if state.navi_live is not None:\n"
            "                    self._draw_mode7_map_card(state)\n"
            "                else:\n"
            "                    self._draw_nav_model_map()\n"
            "                self._draw_status_footer(state)\n"
        )
        old, new = next(pair for pair in HOOKS if pair[0].strip() == "self._draw_mode7_map_card(state)")
        # The previous hook inserted a 16-space statement before the native else.
        with self.assertRaises(SyntaxError):
            compile(source.replace(old, new), "<old-hook>", "exec")
        before, after = adapt_mode7_draw_hook(source, old, new)
        patched = source.replace(before, after)
        compile(patched, "<native-hook>", "exec")
        self.assertIn("                else:\n                    self._draw_nav_model_map()", patched)
        self.assertEqual(adapt_mode7_draw_hook(patched, old, new), (before, after))
        self.assertEqual(patched.replace(after, before), source)

    def test_polish_hooks_roundtrip(self):
        from install import POLISH_HOOKS
        for before, after in POLISH_HOOKS:
            self.assertNotEqual(before, after)
            self.assertEqual(before.replace(before, after).replace(after, before), before)

    def test_motion_hook_native_and_overlay(self):
        from install import POLISH_HOOKS, adapt_motion_hook
        before, after = next(pair for pair in POLISH_HOOKS if 'draw_motion_art' in pair[1])
        overlay = ('        self._profile_add("hud.push_scale", profile_stage)\n'
                   '        screen_mode = self._effective_screen_mode(state)\n'
                   '        try:\n')
        for prologue in (before, overlay):
            source = 'def render(self,state,signal_lights):\n' + prologue + '            pass\n        finally:\n            pass\n'
            a,b=adapt_motion_hook(source,before,after)
            self.assertEqual(a,prologue)
            patched=source.replace(a,b)
            compile(patched,'<motion>','exec')
            self.assertEqual(adapt_motion_hook(patched,before,after),(a,b))
            self.assertEqual(patched.replace(b,a),source)
