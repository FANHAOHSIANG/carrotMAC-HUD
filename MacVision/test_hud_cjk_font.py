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

    def test_both_font_hook_variants(self):
        from install import POLISH_HOOKS,adapt_cjk_hook
        pairs=[pair for pair in POLISH_HOOKS if "from hud_cjk_font import han" in pair[1] or "for candidate in cjk_candidates" in pair[1]]
        self.assertEqual(len(pairs),2)
        for before,after in pairs:
            self.assertEqual(adapt_cjk_hook(before,before,after),(before,after))

    def test_legacy_cjk_loader_upgrade(self):
        from install import POLISH_HOOKS, normalize_cjk_loader
        _, after = next(pair for pair in POLISH_HOOKS if "for candidate in cjk_candidates" in pair[1])
        legacy = after.replace('                            glyph_array = rl.ffi.new("int[]", key)\n', '').replace('rl.ffi.cast("int *", glyph_array)', 'rl.ffi.new("int[]", key)')
        self.assertNotEqual(legacy, after)
        self.assertEqual(normalize_cjk_loader(legacy), after)
        self.assertEqual(normalize_cjk_loader(after), after)
        self.assertIn('rl.ffi.cast("int *", glyph_array)', after)
