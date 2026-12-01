import unittest
from collections import OrderedDict
import numpy as np
from synthetic_overlap_probe import cache_features
class TestSyntheticCache(unittest.TestCase):
    def test_content_reuse(self):
        cache=OrderedDict()
        frames=[np.array([[i]],dtype=np.float32) for i in range(10)]
        encode=lambda a:a*2
        out,miss=cache_features(frames,(1,1,1),encode,cache)
        self.assertEqual(miss,10)
        new=frames[2:]+[np.array([[10]],dtype=np.float32),np.array([[11]],dtype=np.float32)]
        out,miss=cache_features(new,(1,1,1),encode,cache)
        self.assertEqual(miss,2)
        np.testing.assert_array_equal(out,np.concatenate([encode(f) for f in new]))
    def test_grid_isolated(self):
        cache=OrderedDict()
        f=[np.ones((1,2),dtype=np.float32)]
        cache_features(f,(1,1,1),lambda a:a,cache)
        _,miss=cache_features(f,(1,1,2),lambda a:a,cache)
        self.assertEqual(miss,1)
