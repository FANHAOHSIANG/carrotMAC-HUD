"""Small, network-free tests. No model files required."""
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import onnx
from onnx import TensorProto as T
from onnx import helper

import rebuild as r
import replay


class ContractTests(unittest.TestCase):
    def test_wrong_file(self):
        with self.assertRaises(ValueError):
            r.verify_file(io.BytesIO(b"wrong model"), r.SOURCE)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / r.ARTIFACTS[0][0]
            path.write_bytes(b"do not replace")
            with self.assertRaises(ValueError):
                r.emit(onnx.ModelProto(), Path(temp), 0)
            self.assertEqual(path.read_bytes(), b"do not replace")

    def test_pixels(self):
        values = np.arange(256, dtype=np.uint8)
        self.assertTrue(np.array_equal(values.astype(np.float16).astype(np.float32), values))

    def test_adapter(self):
        model = onnx.ModelProto()
        model.metadata_props.add(key="model_checkpoint", value="synthetic")
        model.graph.node.append(helper.make_node("Cast", ["cat_2"], ["_to_copy_4"],
                                                name="node__to_copy_4", to=T.FLOAT))
        r.adapt(model)
        self.assertEqual([n.attribute[0].i for n in model.graph.node], [T.FLOAT16, T.FLOAT])
        self.assertEqual(model.graph.node[0].output[0], model.graph.node[1].input[0])
        with self.assertRaises(ValueError):
            r.adapt(model)

    def test_spec(self):
        folder = Path(__file__).parent
        a, b = [json.loads((folder / name).read_text()) for name in ("source.json", "jetlink.json")]
        self.assertEqual((a["sha256"], b["sha256"]), (r.SOURCE, r.ADAPTED))
        for key in ("input_shapes", "output_shapes", "output_slices", "extra_inputs", "frame_skip"):
            self.assertEqual(a[key], b[key])
        self.assertEqual(b["output_slices"]["action"], [2062, 2066])
        self.assertEqual(b["output_slices"]["hidden_state"], [2066, 18450])

    def test_independent_queues_and_output_contract(self):
        reference = [np.zeros(replay.SPEC["output_shapes"][k], np.uint8 if k == "next_state_img_q" else np.float32)
                     for k in replay.KEYS]
        for i in range(4):
            actual = [v.copy() for v in reference]
            actual[i].flat[0] = 1
            with self.subTest(changed=replay.KEYS[i]), self.assertRaises(ValueError):
                replay.compare(reference, actual)
        actual[3].flat[0] = np.nan
        with self.assertRaises(ValueError):
            replay.compare(reference, actual)


if __name__ == "__main__":
    unittest.main()
