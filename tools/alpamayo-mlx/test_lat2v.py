import unittest
from replay import sampler_options, LAT2V_MODEL, LAT2V_REV

class TestLat2vOptions(unittest.TestCase):
    def test_lat2v_sampling(self):
        self.assertEqual(sampler_options(True), dict(reasoning_mode="adaptive", temperature=0.0, diffusion_steps=2, diffusion_temperature=0.0, seed=42))
    def test_baseline_unchanged(self):
        self.assertEqual(sampler_options(False), dict(reasoning_mode="adaptive", temperature=.6, diffusion_steps=10, seed=42))
    def test_distinct_weight_source(self):
        self.assertEqual(LAT2V_MODEL,"karelnagel/alpamayo2-edge-lat2v")
        self.assertRegex(LAT2V_REV,r"^[0-9a-f]{40}$")
