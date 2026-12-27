import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import lat2v3_audit as audit


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"fixture"

    def test_no_untrusted_model_loading(self):
        self.path.write_bytes(b"SPTGPLN1" + bytes(1024))
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            audit.audit_file(self.path)

    def test_amd_never_accepted_as_onnx(self):
        self.path.write_bytes(b"SPTGPLN1")
        with self.path.open("ab") as file:
            file.truncate(798321283)
        with patch.object(audit.hashlib,"file_digest") as digest:
            digest.return_value.hexdigest.return_value = audit.AMD
            self.assertFalse(audit.audit_file(self.path)["mac_loadable"])

    def test_no_shape_alias(self):
        row = dict(name="different",sha256="0"*64,nbytes=123,status="reviewed")
        row["spec"] = dict(sha256=row["sha256"],nbytes=123,output_shapes=audit.SHAPES)
        self.path.write_text(json.dumps(dict(models=[row])))
        result = audit.audit_catalog(self.path)
        self.assertEqual(result["same_output_shapes_only"], ["different"])
        self.assertFalse(result["exact_artifacts"])
        row["spec"]["sha256"] = audit.CANDIDATE
        self.path.write_text(json.dumps(dict(models=[row])))
        with self.assertRaises(ValueError):
            audit.audit_catalog(self.path)

    def test_exact_index(self):
        self.path.write_text(json.dumps(dict(models=[dict(name="test",oid=audit.SOURCE)])))
        self.assertEqual(audit.audit_catalog(self.path,True)["exact_artifacts"], [["test",audit.IDS[audit.SOURCE]]])

    @staticmethod
    def frame():
        return {k:np.zeros(shape,dtype) for k,(shape,dtype) in audit.OUTPUTS.items()}

    def test_four_independent_failures(self):
        ref, trial = self.frame(), self.frame()
        for name in ref:
            with self.subTest(name=name):
                trial[name].flat[-1] = 1
                with self.assertRaises(ValueError):
                    audit.compare(ref,trial)
                trial[name].flat[-1] = 0

    def test_invalid_format(self):
        ref, trial = self.frame(), self.frame()
        with self.assertRaises(ValueError):
            audit.compare(ref, dict(reversed(list(trial.items()))))
        for value in (ref["outputs"].astype(np.float16),ref["outputs"][:,:-1],
                      np.full_like(ref["outputs"],np.nan)):
            trial["outputs"] = value
            with self.assertRaises(ValueError):
                audit.compare(ref,trial)

    def test_tolerance_and_npz(self):
        ref, trial = self.frame(), self.frame()
        trial["outputs"][0,2063] = .0001
        np.savez(self.path,**trial)
        with np.load(self.path.with_suffix(".npz"),allow_pickle=False) as frame:
            self.assertAlmostEqual(audit.compare(ref,frame)["outputs"],.0001)


if __name__ == "__main__":
    unittest.main()
