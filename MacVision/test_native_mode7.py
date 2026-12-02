"""Regression for both mode-7 renderer layouts, including the installed Mac variant."""
import unittest
from install import appearance_hook_groups, SCENE_FINISH_HOOKS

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
