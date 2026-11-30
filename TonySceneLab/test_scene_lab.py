import json
import struct
import tempfile
import unittest
from pathlib import Path
from scene_lab import view,read_live,pair_evidence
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
    def test_corrupt_camera_does_not_clear_valid_scene(self):
        packet={'version':1,'sent':100,'tony_scene_v1':{'version':1,'objects_age':.1,'objects':[['van',20,0]]},
                'cameras':{'road':{'capture_time':99.9,'jpeg':'!!!!'},'wide':{'capture_time':99.9,'jpeg':'/9j/2Q=='}}}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'snapshot.packet'
            p.write_bytes(struct.pack('<d',200)+json.dumps(packet).encode())
            result=read_live(p,200.1)
            self.assertEqual(result['objects'][0][0],'van')
            self.assertNotIn('road',result['cameras'])
            self.assertEqual(result['cameras']['wide'],'/9j/2Q==')
    def test_metadata_and_invalid_numbers_are_bounded(self):
        raw={'version':1,'objects_age':.1,'objects':[['van',10**400,0],['car',12,0]],
             'sources':{'road':[float('nan'),1],'wide':[1,2],'other':[1,2]},
             'detectorBackends':{'road':'cpu','wide':{'invalid':1}},
             'unplaced':{'car':2,'van':True,'truck':25}}
        result=view(raw,0)
        self.assertEqual(result['objects'],[['car',12,0,None]])
        self.assertEqual(result['sources'],{'wide':[1,2]})
        self.assertEqual(result['detectorBackends'],{'road':'cpu'})
        self.assertEqual(result['unplaced'],{'car':2})
        json.dumps(result,allow_nan=False)
    def test_capture_pair_evidence(self):
        cameras={'road':{'frame':12,'capture_time':99.9},'wide':{'frame':21,'capture_time':99.88}}
        pair=pair_evidence(cameras,{'road','wide'},100,.01)
        self.assertEqual(pair['status'],'timestamp_match')
        self.assertAlmostEqual(pair['skew_ms'],20)
        self.assertEqual(pair['frames'],{'road':12,'wide':21})
        cameras['wide']['capture_time']=99.8
        self.assertEqual(pair_evidence(cameras,{'road','wide'},100,.01)['status'],'skewed')
        self.assertEqual(pair_evidence(cameras,{'road'},100,.01)['status'],'single_camera')
        cameras['wide'].pop('capture_time')
        cameras['wide']['time']=99.9
        self.assertEqual(pair_evidence(cameras,{'road','wide'},100,.01)['status'],'single_camera')
        self.assertEqual(pair_evidence(cameras,{'road','wide'},100,.5)['status'],'waiting')
    def test_invalid_pair_frame_id(self):
        cameras={'road':{'frame':True,'capture_time':99.9},'wide':{'frame':12,'capture_time':100.1}}
        self.assertEqual(pair_evidence(cameras,{'road','wide'},100,0)['status'],'waiting')
if __name__=='__main__': unittest.main()
