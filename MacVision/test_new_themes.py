"""Four new local presentation profiles; old Web numbers remain stable."""
import base64
import unittest
import hud_style as h

class NewThemesTests(unittest.TestCase):
    def test_ids_and_local_fallback(self):
        self.assertEqual(h.THEMES[:7], ("original","ar","oem","minimal","tesla","bmw","hyundai"))
        self.assertEqual(len(h.THEMES), len(h.THEME_NAMES))
        for theme in h.NEW_THEMES:
            self.assertEqual(h.theme_choice({"hud_theme":theme}), theme)
            local=(theme,"auto",False,14)
            for value in (0,12,99):
                packet={"ClusterMacHudStyle":base64.b64encode(str(value).encode()).decode()}
                self.assertEqual(h.remote_appearance(packet,local),local)
            packet={"ClusterMacHudStyle":base64.b64encode(b"7").decode()}
            self.assertEqual(h.remote_appearance(packet,local)[0],"hyundai")
        for number,theme in enumerate(h.NEW_THEMES,8):
            packet={"ClusterMacHudStyle":base64.b64encode(str(number).encode()).decode()}
            self.assertEqual(h.remote_appearance(packet,("original","legacy",False,14))[0],theme)
    def test_distinct_bounded_instrument_art(self):
        segments=[h.instrument_segments(theme) for theme in h.NEW_THEMES]
        self.assertEqual(len(set(segments)),4)
        for group in segments:
            self.assertGreaterEqual(len(group),6)
            for ax,ay,bx,by,width,alpha in group:
                self.assertTrue(0<=ax<=360 and 0<=bx<=360)
                self.assertTrue(95<=ay<=375 and 95<=by<=375)
                self.assertTrue(0<width<=4 and 0<alpha<=255)
        for theme in h.LEGACY_THEMES:
            self.assertEqual(h.instrument_segments(theme),())
