"""Offline image regression: light must never enter HUD information regions."""
import unittest
from PIL import Image, ImageChops, ImageDraw
from cinematic_hud_demo import glow_frame, lane_effect_mask

class TestLaneCinematic(unittest.TestCase):
    def test_motion_confined_to_shoulders(self):
        base=Image.new("RGB",(1920,462),(7,14,22))
        mask=lane_effect_mask(base.size)
        for kind in ("cruise","accel","decel"):
            for phase in (.0,.4,.9):
                result=glow_frame(base,phase,.7,kind)
                diff=ImageChops.difference(base,result).convert("L")
                ImageDraw.Draw(diff).rectangle((0,0,1919,28),fill=0)
                self.assertIsNotNone(diff.getbbox())
                self.assertIsNone(ImageChops.multiply(diff,ImageChops.invert(mask)).getbbox())
                self.assertIsNotNone(diff.crop((350,100,550,462)).getbbox())
                self.assertIsNotNone(diff.crop((590,100,1010,462)).getbbox())
                self.assertIsNone(diff.crop((1120,29,1920,462)).getbbox())

if __name__=="__main__":
    unittest.main()
