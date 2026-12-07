import json
import struct
import unittest
from DualCamera.pairing import Frame, Pairer
from DualCamera.snapshot import SnapshotObserver, MAX_PACKET


def f(camera='road', fid=1, capture=1_000_000_000, receipt=None, age=0, epoch='a'):
    return Frame(camera,fid,capture,capture if receipt is None else receipt,age,epoch)


class PairingTests(unittest.TestCase):
    def test_pair_different_ids_shared_clock(self):
        p=Pairer('a');self.assertIsNone(p.offer(f(),1_000_000_000))
        q=p.offer(f('wide',101,1_001_000_000),1_001_000_000)
        self.assertEqual(q.skew_ns,1_000_000)
        self.assertEqual(p.counts['unique_pairs'],1)

    def test_no_reused_single_side_or_revisited_pair(self):
        p=Pairer('a');a=f();b=f('wide')
        p.offer(a,1_000_000_000);self.assertIsNotNone(p.offer(b,1_000_000_000))
        for t in range(20):
            self.assertIsNone(p.offer(a,1_000_000_000+t))
            self.assertIsNone(p.offer(b,1_000_000_000+t))
        self.assertIsNone(p.offer(f('wide',2,1_005_000_000),1_005_000_000))
        self.assertEqual(p.counts['unique_pairs'],1)

    def test_adjacent_20hz_frames_not_a_pair(self):
        p=Pairer('a');p.offer(f(),1_000_000_000)
        self.assertIsNone(p.offer(f('wide',2,1_049_000_000),1_049_000_000))
        self.assertEqual(p.counts['skew_rejected'],1)
        self.assertIsNotNone(p.offer(f('road',2,1_050_000_000),1_050_000_000))

    def test_queue_waits_for_out_of_order_arrival_between_cameras(self):
        p=Pairer('a')
        for i in range(3):p.offer(f('road',i,1_000_000_000+i*50_000_000),1_100_000_000)
        for i in range(3):self.assertIsNotNone(p.offer(f('wide',i,1_000_001_000+i*50_000_000),1_100_001_000))
        self.assertEqual(p.counts['unique_pairs'],3)

    def test_queue_is_bounded(self):
        p=Pairer('a')
        for i in range(100):p.offer(f(fid=i,capture=i*1_000_000),i*1_000_000)
        self.assertEqual(len(p.queues['road']),4)
        self.assertEqual(p.counts['queue_overflow'],96)

    def test_no_clock_domain_subtraction(self):
        p=Pairer('a');now=1_700_000_000_000_000_000
        for c in ('road','wide'):q=p.offer(f(c,capture=7_000_000_000,receipt=now,age=20_000_000),now)
        self.assertIsNotNone(q)
        self.assertEqual(p.mode(now+280_000_000),'waiting')

    def test_stale_and_future_receipt_fail(self):
        for frame in [f(age=300_000_000),f(receipt=1_000_000_001)]:
            p=Pairer('a');self.assertIsNone(p.offer(frame,1_000_000_000));self.assertFalse(p.latest)

    def test_missing_camera_mode_and_recovery(self):
        p=Pairer('a');p.offer(f(),1_000_000_000);self.assertEqual(p.mode(1_000_000_000),'road_only')
        p.offer(f('wide'),1_000_000_000);p.invalidate('wide');self.assertEqual(p.mode(1_000_000_000),'road_only')
        self.assertIsNone(p.offer(f('wide'),1_000_000_001))
        p.offer(f('road',2,1_050_000_000),1_050_000_000)
        self.assertIsNotNone(p.offer(f('wide',2,1_050_000_000),1_050_000_000))

    def test_regression_requires_new_epoch(self):
        p=Pairer('a');p.offer(f(fid=10),1_000_000_000)
        self.assertIsNone(p.offer(f(fid=9,capture=1_050_000_000),1_050_000_000))
        p.reset('b');self.assertIsNone(p.offer(f(epoch='a'),1_050_000_000))
        p.offer(f(fid=1,epoch='b'),1_050_000_000)
        self.assertIsNotNone(p.offer(f('wide',epoch='b'),1_050_000_000))

    def test_observer_clock_backwards_latches_fault(self):
        p=Pairer('a');p.offer(f(),1_000_000_000)
        self.assertIsNone(p.offer(f('wide'),999_999_999))
        self.assertEqual(p.mode(1_000_000_100),'clock_fault')
        p.reset('b');self.assertEqual(p.mode(0),'waiting')

    def test_boundaries_types_and_epoch(self):
        for change in [dict(frame_id=True),dict(capture_ns=-1),dict(epoch='wrong'),dict(camera='road_hd'),dict(age_at_receipt_ns=-1)]:
            values=dict(camera='road',frame_id=1,capture_ns=1_000_000_000,received_ns=1_000_000_000,age_at_receipt_ns=0,epoch='a');values.update(change)
            p=Pairer('a');self.assertIsNone(p.offer(Frame(**values),1_000_000_000));self.assertFalse(p.latest)
        for args in [dict(skew_ns=True),dict(skew_ns=50_000_001),dict(max_age_ns=0),dict(capacity=0)]:
            with self.assertRaises(ValueError):Pairer('a',**args)

    def test_capture_time_and_id_each_must_progress(self):
        for fid,capture in [(1,1_050_000_000),(2,1_000_000_000),(2,999_999_999)]:
            p=Pairer('a');p.offer(f(),1_000_000_000)
            self.assertIsNone(p.offer(f(fid=fid,capture=capture),1_050_000_000))
            self.assertEqual(p.counts['regressed_identity'],1)


def snapshot(sent=10.0,captured=9.98,fid=10,received=100.,wide=True):
    frames={'road':{'frame':fid,'capture_time':captured}}
    if wide:frames['wide']={'frame':fid+100,'capture_time':captured+.00001}
    return struct.pack('<d',received)+json.dumps({'version':1,'sent':sent,'cameras':frames}).encode()


class SnapshotTests(unittest.TestCase):
    def test_explicit_capture_time_and_two_clock_bridge(self):
        o=SnapshotObserver('s');r=o.observe(snapshot(),100.01)
        self.assertEqual(len(r.pairs),1);self.assertFalse(r.images_verified);self.assertFalse(r.geometry_verified)
        self.assertEqual(r.status,'timestamp_aligned')

    def test_repeated_snapshot_no_reinfer(self):
        o=SnapshotObserver('s');self.assertEqual(len(o.observe(snapshot(),100.01).pairs),1)
        for t in [100.02,100.03,100.04]:self.assertFalse(o.observe(snapshot(),t).pairs)
        self.assertEqual(o.pairer.counts['unique_pairs'],1)

    def test_no_rejuvenation_after_header_refresh(self):
        o=SnapshotObserver('s');o.observe(snapshot(),100.)
        self.assertFalse(o.observe(snapshot(sent=10.4,received=100.4),100.4).pairs)
        self.assertEqual(o.pairer.mode(100_400_000_000),'waiting')

    def test_missing_wide_preserves_road_only(self):
        o=SnapshotObserver('s');r=o.observe(snapshot(wide=False),100.)
        self.assertEqual(r.status,'road_only');self.assertFalse(r.pairs)

    def test_road_hd_is_not_wide(self):
        raw=snapshot(wide=False);r=json.loads(raw[8:]);r['cameras']['road_hd']=r['cameras']['road']
        o=SnapshotObserver('s');v=o.observe(raw[:8]+json.dumps(r).encode(),100.)
        self.assertEqual(v.status,'road_only')

    def test_legacy_preview_timestamp_not_capture(self):
        raw=snapshot();r=json.loads(raw[8:]);r['cameras']['wide']['time']=r['cameras']['wide'].pop('capture_time')
        o=SnapshotObserver('s');v=o.observe(raw[:8]+json.dumps(r).encode(),100.)
        self.assertEqual(v.status,'road_only')

    def test_bad_packets_fail_closed(self):
        cases=[b'',b'bad',b'x'*(MAX_PACKET+1),struct.pack('<d',100.)+b'null',snapshot(received=101.),snapshot(received=99.),snapshot(sent=True)]
        for raw in cases:
            o=SnapshotObserver('s');r=o.observe(raw,100.)
            self.assertEqual(r.status,'invalid_snapshot');self.assertFalse(r.pairs)
        self.assertEqual(SnapshotObserver('s').observe(snapshot(),float('nan')).status,'invalid_snapshot')

    def test_stale_camera_and_invalid_id(self):
        for value in [True,-1,2**32,None,'10']:
            o=SnapshotObserver('s');v=o.observe(snapshot(fid=value) if type(value) is int else self.bad_id(value),100.)
            self.assertFalse(v.pairs)
        self.assertFalse(SnapshotObserver('s').observe(snapshot(captured=9.),100.).pairs)

    def bad_id(self,value):
        raw=snapshot();r=json.loads(raw[8:]);r['cameras']['road']['frame']=value
        return raw[:8]+json.dumps(r).encode()

if __name__=='__main__':unittest.main()
