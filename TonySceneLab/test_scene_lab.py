import json
import struct
import tempfile
import unittest
from pathlib import Path
from scene_lab import view,read_live
class SceneLabTest(unittest.TestCase):
    def test_expiry_and_bounds(self):
        raw={'version':1,'objects_age':.2,'cells_age':.2,'objects':[['car',15,0],['van',25,2,.4],['person',80,0]],'cells':[[12,1,2],[200,0,2]]}
        result=view(raw,.1)
        self.assertEqual(len(result['objects']),2)
        self.assertEqual(len(result['cells']),1)
        self.assertAlmostEqual(result['objects_ttl'],.35)
        self.assertAlmostEqual(result['cells_ttl'],.6)
        self.assertEqual(view(raw,.5)['objects'],[])
        self.assertEqual(view(raw,.8)['cells'],[])
    def test_snapshot_receipt(self):
        packet={'version':1,'sent':100,'tony_scene_v1':{'version':1,'objects_age':.1,'objects':[['van',20,0]]}}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'snapshot.packet'
            p.write_bytes(struct.pack('<d',200)+json.dumps(packet).encode())
            self.assertEqual(read_live(p,200.1)['objects'][0][0],'van')
            self.assertEqual(read_live(p,201)['objects'],[])
    def test_replay_label(self):
        self.assertEqual(view({'version':1},0,'replay')['mode'],'replay')
if __name__=='__main__': unittest.main()
