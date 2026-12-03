import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import hud_cjk_font as f

class CJKFontTests(unittest.TestCase):
    def test_han(self):
        self.assertTrue(f.han("車"))
        self.assertFalse(f.han("A"))
    def test_real_coverage_required(self):
        with patch.object(f,"coverage",return_value=frozenset(map(ord,"A車"))):
            self.assertTrue(f.covers("local.ttf",tuple(map(ord,"A車"))))
            self.assertFalse(f.covers("local.ttf",tuple(map(ord,"導航"))))
    def test_glyph_fallback_rejected(self):
        font=NS(texture=NS(id=1),glyphs=[NS(value=ord("?")),NS(value=ord("車"))])
        rl=NS(get_glyph_index=lambda font,k:1 if k==ord("車") else 0)
        self.assertTrue(f.glyphs_valid(rl,font,(ord("車"),)))
        self.assertFalse(f.glyphs_valid(rl,font,(ord("路"),)))
