"""Pure presentation palette contract; no vehicle or graphical runtime."""
from dataclasses import dataclass
import unittest
from hud_style import THEMES, PALETTES, theme_choice, apply_palette

@dataclass(frozen=True)
class Theme:
    bg: tuple = (0,0,0)
    panel_bg: tuple = (1,1,1)
    road: tuple = (2,2,2)
    faint: tuple = (3,3,3)
    gauge_bg: tuple = (4,4,4)
    route_panel_bg: tuple = (5,5,5)
    route_video_bg: tuple = (6,6,6)
    path_body: tuple = (48,146,255,230)
    text: tuple = (238,242,247)
    primary_vehicle: tuple = (92,112,134)

class PaletteTests(unittest.TestCase):
    def test_default_and_invalid(self):
        base = Theme(bg=(255,255,255))
        dark = Theme()
        for value in (None, [], {}, "unknown"):
            self.assertEqual(theme_choice({"hud_theme":value}), "original")
        self.assertIs(apply_palette(base,dark,"original"),base)
    def test_six_distinct_presentations(self):
        dark = Theme()
        self.assertEqual(len(THEMES),7)
        self.assertEqual(len(set(PALETTES.values())),6)
        for name in PALETTES:
            result = apply_palette(dark,dark,name)
            self.assertEqual(result.path_body,dark.path_body)
            self.assertEqual(result.text,dark.text)
            self.assertEqual(result.primary_vehicle,dark.primary_vehicle)
            self.assertEqual(theme_choice({"hud_theme":name}),name)

if __name__ == "__main__":
    unittest.main()
