import base64
import io
import struct
import unittest
from DualCamera.timing_capnp import messages,extract,DecodeError
from DualCamera.pairing import Pairer
from DualCamera.snapshot import SnapshotObserver

SAMPLE='AAAAABcAAAAAAAAAAgABANIClkkAAAAAAQAAAAAAAAAAAAAADAAHAB8AAAAAAAAAoPmUSQAAAAAAAAAAAAAAAAAAAAAAAAAAgFiNSQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAC5CwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'

class DecoderTests(unittest.TestCase):
    def test_pinned_pycapnp_fixture(self):
        v=extract(next(messages(io.BytesIO(base64.b64decode(SAMPLE)))))
        self.assertEqual(v,dict(type='roadCameraState',event_ns=1234567890,valid=True,
            frame_id=31,sof_ns=1234000000,eof_ns=1234500000,sensor_frame_id=3001))
    def test_concatenated_messages(self):
        raw=base64.b64decode(SAMPLE);self.assertEqual(len(list(messages(io.BytesIO(raw*3)))),3)
    def test_truncated_messages_rejected(self):
        raw=base64.b64decode(SAMPLE)
        for n in (1,4,8,len(raw)-1):
            with self.assertRaises(DecodeError):list(messages(io.BytesIO(raw[:n])))
    def test_huge_segment_tables_rejected(self):
        with self.assertRaises(DecodeError):list(messages(io.BytesIO(struct.pack('<I',1024))))
    def test_bad_pointer_bounds(self):
        raw=bytearray(base64.b64decode(SAMPLE));struct.pack_into('<Q',raw,8,4*0xfffffff)
        with self.assertRaises(DecodeError):extract(next(messages(io.BytesIO(raw))))
    def test_explicit_session_reset_changes_id(self):
        p=Pairer('session')
        with self.assertRaises(ValueError):p.reset('session')
    def test_invalid_snapshot_cannot_complete_queued_old_wide(self):
        from DualCamera.pairing import Frame
        o=SnapshotObserver('session')
        o.pairer.offer(Frame('wide',2,9_980_000_000,100_000_000_000,20_000_000,'session'),100_000_000_000)
        import json
        r=struct.pack('<d',100.)+json.dumps({'version':1,'sent':10.,'cameras':{'road':{'frame':2,'capture_time':9.98}}}).encode()
        self.assertFalse(o.observe(r,100.).pairs)
        self.assertEqual(o.pairer.mode(100_000_000_000),'road_only')

if __name__=='__main__':unittest.main()
