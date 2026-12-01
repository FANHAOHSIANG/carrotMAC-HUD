import unittest
import numpy as np
from coreml_vision_probe import error_metrics
class TestCoreMLMetrics(unittest.TestCase):
    def test_equal(self):
        x=np.array([[1.,2.]])
        r=error_metrics(x,x)
        self.assertEqual(r["rmse"],0)
        self.assertAlmostEqual(r["cosine"],1)
    def test_invalid(self):
        with self.assertRaises(ValueError): error_metrics(np.ones((2,)),np.ones((3,)))
        with self.assertRaises(ValueError): error_metrics(np.ones((2,)),np.array([1,np.nan]))
