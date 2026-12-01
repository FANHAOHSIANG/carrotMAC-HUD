import unittest
import numpy as np
from replay import synthetic_input

class TestSyntheticInput(unittest.TestCase):
    def test_shapes(self):
        s = synthetic_input()
        self.assertEqual(s["image_frames"].shape,(10,3,432,768))
        self.assertEqual(s["image_frames"].dtype,np.uint8)
        self.assertEqual(s["ego_history_xyz"].shape,(1,1,20,3))
        self.assertEqual(s["ego_history_rot"].shape,(1,1,20,3,3))
        np.testing.assert_array_equal(s["camera_indices"],[1]*5+[6]*5)
        self.assertTrue(np.all(np.diff(s["absolute_timestamps"][:5])>0))
        self.assertNotIn("source_revision",s)
