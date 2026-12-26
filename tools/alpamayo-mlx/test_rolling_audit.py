import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
from rolling_audit import window, compare, identities, run
from replay import synthetic_input, sampler_options, result_xyz


class RollingTest(unittest.TestCase):
    def test_alignment(self):
        for step,count in [(100000,2),(500000,4),(1000000,4)]:
            a,b = (window(synthetic_input,step,i) for i in (0,1))
            self.assertEqual(len(identities(a) & identities(b)), count)
            def frames(s):
                return dict(zip(zip(s["camera_indices"],s["absolute_timestamps"]),s["image_frames"]))
            old,new = frames(a),frames(b)
            for key in old.keys() & new.keys():
                self.assertTrue(np.array_equal(old[key],new[key]))
            self.assertEqual(len({img.tobytes() for img in list(old.values())+list(new.values())}),20-count)

    def test_diff(self):
        a=dict(xyz=np.zeros((64,3)),rot=np.ones(3),ids=np.array([1,2,3]))
        self.assertTrue(compare(a,a)["exact"])
        b=dict(a,ids=np.array([1,2,4]),xyz=np.ones((64,3))*.01)
        r=compare(a,b)
        self.assertFalse(r["exact"])
        self.assertEqual(r["first_token_difference"],2)
        self.assertAlmostEqual(r["max_abs_xyz_m"],.01)
        self.assertFalse(compare(a,dict(a,ids=None))["exact"])
        with self.assertRaises(ValueError):
            compare(a,dict(a,rot=np.array([np.nan]*3)))

    def test_mock_report(self):
        mx,model,guard=Mock(),Mock(),Mock()
        mx.get_peak_memory.return_value = 400
        model.prepare_driving_inputs.return_value = {"tokenized_data":{}}
        model.sample_trajectories.return_value = (np.zeros((1,1,1,64,3)),np.ones(3),None,
                                                  {"generated_ids":np.array([[4,5,-1]])})
        def tiny():
            sample = dict(camera_indices=np.array([1,6]),absolute_timestamps=np.array([2000000]*2),
                          image_frames=np.zeros((2,3,4,4),dtype=np.uint8))
            return sample
        with tempfile.TemporaryDirectory() as folder:
            report=run(model,NS(tokenizer=object()),mx,tiny,sampler_options,result_xyz,guard,Path(folder),{})
            self.assertFalse(report["driving_qualified"])
            self.assertEqual(guard.call_count,36)
            self.assertEqual(model.clear_vision_cache.call_count,9)
            self.assertTrue(report["intervals"][0]["records"][0]["cache_delta"]["exact"])
            self.assertNotIn("trajectory_xyz",(Path(folder)/"rolling-audit.json").read_text())
