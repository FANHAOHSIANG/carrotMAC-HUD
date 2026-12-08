"""Synthetic timing faults only; no private recordings or images."""
from dataclasses import replace
import hashlib
import unittest
from unittest.mock import patch
from DualCamera.continuity import SegmentMeta, SegmentReplayer

MS = 1_000_000


def meta(n, *, source='synthetic-session', commit='a' * 40, tag=''):
    digest = hashlib.sha256(f'{source}/{n}/{commit}/{tag}'.encode()).hexdigest()
    return SegmentMeta(source, n, commit, digest, True)


def row(cam, fid, ms, *, received=None, valid=True):
    return dict(type={'r': 'roadCameraState', 'w': 'wideRoadCameraState'}[cam],
                frame_id=fid, eof_ns=int(ms * MS),
                event_ns=int((ms + (1 if cam == 'r' else 2) if received is None else received) * MS), valid=valid)


def seam():
    return ([row('r', 0, 1000), row('w', 0, 1000), row('r', 1, 1050)],
            [row('w', 1, 1050), row('r', 2, 1100), row('w', 2, 1100)])


class ContinuityTests(unittest.TestCase):
    def test_recovers_one_boundary_pair_without_reuse(self):
        a, b = seam(); p = SegmentReplayer()
        x = p.feed(meta(28), a); y = p.feed(meta(29), b)
        self.assertEqual([len(x.pairs), len(y.pairs)], [1, 2])
        self.assertEqual(y.action, 'continued')
        self.assertEqual(y.cross_boundary_pairs, 1)
        for camera in ('road', 'wide'):
            self.assertEqual(len({getattr(q, camera).frame_id for q in x.pairs + y.pairs}), 3)

    def test_missing_segment_never_carries(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        result = p.feed(meta(30), b)
        self.assertEqual(result.reason, 'missing_segment')
        self.assertEqual((len(result.pairs), result.cross_boundary_pairs), (1, 0))

    def test_source_change_never_carries(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        r = p.feed(meta(29, source='another-session'), b)
        self.assertEqual(r.reason, 'source_session_changed'); self.assertEqual(len(r.pairs), 1)

    def test_commit_change_never_carries(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        r = p.feed(meta(29, commit='b'*40), b)
        self.assertEqual(r.reason, 'source_commit_changed'); self.assertEqual(r.cross_boundary_pairs, 0)

    def test_frame_gap_never_carries(self):
        a, b = seam(); b[1]['frame_id'] = 3
        p = SegmentReplayer(); p.feed(meta(28), a)
        self.assertEqual(p.feed(meta(29), b).reason, 'camera_frame_gap')

    def test_event_gap_never_carries(self):
        a, b = seam()
        for r in b:
            r['event_ns'] += 400*MS; r['eof_ns'] += 400*MS
        p = SegmentReplayer(); p.feed(meta(28), a)
        self.assertEqual(p.feed(meta(29), b).reason, 'event_gap_or_overlap')

    def test_capture_gap_never_carries(self):
        p = SegmentReplayer()
        p.feed(meta(0), [row('w', 0, 1000), row('r', 0, 1500)])
        r = p.feed(meta(1), [row('r', 1, 1550), row('w', 1, 1550)])
        self.assertEqual(r.reason, 'camera_capture_gap')

    def test_missing_camera_never_carries(self):
        p = SegmentReplayer(); p.feed(meta(0), [row('r', 0, 1000)])
        r = p.feed(meta(1), [row('w', 0, 1000), row('r', 1, 1050)])
        self.assertEqual(r.reason, 'missing_camera_at_boundary'); self.assertEqual(len(r.pairs), 0)

    def test_invalid_boundary_never_carries(self):
        a, b = seam(); a[-1]['valid'] = False
        p = SegmentReplayer(); p.feed(meta(28), a)
        self.assertEqual(p.feed(meta(29), b).reason, 'invalid_boundary_event')

    def test_duplicate_content_is_noop(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        x = p.feed(meta(28), a)
        self.assertEqual(x.action, 'skipped'); self.assertEqual(len(x.pairs), 0)
        y = p.feed(meta(29), b)
        self.assertEqual(y.cross_boundary_pairs, 1)

    def test_overlap_with_changed_digest_rejected(self):
        a, _ = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        with self.assertRaises(ValueError): p.feed(meta(29), [a[-1]])
        self.assertIsNone(p._previous)

    def test_reset_keeps_source_watermarks(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a); p.feed(meta(30), b)
        with self.assertRaises(ValueError): p.feed(meta(31), [row('r', 1, 1200)])

    def test_fault_cannot_recover_by_ids_catching_up(self):
        a, _ = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        with self.assertRaises(ValueError): p.feed(meta(29), [row('r', 0, 1200)])
        with self.assertRaises(ValueError): p.feed(meta(30), [row('r', 50, 1300)])
        result = p.feed(meta(0, source='explicit-new-session'), [row('r', 0, 1000), row('w', 0, 1000)])
        self.assertEqual(len(result.pairs), 1)

    def test_segment_regression_rejected(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        with self.assertRaises(ValueError): p.feed(meta(27), b)

    def test_wrong_provenance_rejected(self):
        a, _ = seam()
        for changes in (dict(checksum_verified=False), dict(checksum_verified=1), dict(number=True),
                        dict(number=-1), dict(sha256='wrong'), dict(source_commit='main'),
                        dict(source_epoch=''), dict(source_epoch='x'*129)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                SegmentReplayer().feed(replace(meta(0), **changes), a)

    def test_invalid_metadata_clears_pending(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        with self.assertRaises(ValueError): p.feed(None, b)
        self.assertEqual(p.feed(meta(29), b).cross_boundary_pairs, 0)

    def test_iterator_failure_clears_pending(self):
        def broken():
            raise OSError('synthetic interrupted reader')
            yield
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a)
        with self.assertRaises(OSError): p.feed(meta(29), broken())
        self.assertEqual(p.feed(meta(29), b).cross_boundary_pairs, 0)

    def test_row_budget(self):
        with patch('DualCamera.continuity.MAX_ROWS', 2), self.assertRaises(ValueError):
            SegmentReplayer().feed(meta(0), [row('r', 0, 1000)]*3)

    def test_segment_budget(self):
        a, b = seam(); p = SegmentReplayer()
        with patch('DualCamera.continuity.MAX_SEGMENTS', 1):
            p.feed(meta(28), a)
            with self.assertRaises(ValueError): p.feed(meta(29), b)

    def test_unsorted_source_schedule_is_rejected(self):
        a, _ = seam()
        with self.assertRaises(ValueError): SegmentReplayer().feed(meta(0), a[::-1])

    def test_identity_regression_is_rejected(self):
        for b in (row('r', 0, 1050), row('r', 2, 1000, received=1050)):
            with self.subTest(b=b), self.assertRaises(ValueError):
                SegmentReplayer().feed(meta(0), [row('r', 1, 1000), b])

    def test_exact_duplicate_event_not_a_new_pair(self):
        a, b = seam(); rows = a+b
        r = SegmentReplayer().feed(meta(0), [x for e in rows for x in (e,e,e)])
        self.assertEqual(len(r.pairs), 3)

    def test_future_capture_invalidated(self):
        r = SegmentReplayer().feed(meta(0), [row('r', 0, 1000, received=999), row('w', 0, 1000)])
        self.assertEqual((len(r.pairs), r.invalid_events), (0, 1))

    def test_adjacent_exposures_not_force_matched(self):
        r = SegmentReplayer().feed(meta(0), [row('r', 0, 1000), row('w', 1, 1050)])
        self.assertEqual(len(r.pairs), 0)

    def test_old_frames_not_rejuvenated(self):
        r = SegmentReplayer().feed(meta(0), [row('r', 0, 1000, received=1300), row('w', 0, 1000, received=1301)])
        self.assertEqual(len(r.pairs), 0)

    def test_invalid_event_clears_queued_camera(self):
        r = SegmentReplayer().feed(meta(0), [row('r', 0, 1000), row('r', 1, 1000, received=1002,valid=False), row('w', 0, 1000,received=1003)])
        self.assertEqual(len(r.pairs), 0)

    def test_empty_segment_breaks_continuity(self):
        a, b = seam(); p = SegmentReplayer(); p.feed(meta(28), a); p.feed(meta(29), [])
        self.assertEqual(p.feed(meta(30), b).cross_boundary_pairs, 0)

    def test_queue_bound_retained(self):
        p = SegmentReplayer(); p.feed(meta(0), [row('r', i, 1000+i) for i in range(10)])
        self.assertLessEqual(len(p._pairer.queues['road']), 4)

    def test_camera_ids_need_not_equal_each_other(self):
        p = SegmentReplayer()
        a = [row('r', 100, 1000), row('w', 200, 1000), row('r', 101, 1050)]
        b = [row('w', 201, 1050), row('r', 102, 1100), row('w', 202, 1100)]
        p.feed(meta(0), a); r = p.feed(meta(1), b)
        self.assertEqual((len(r.pairs), r.cross_boundary_pairs), (2, 1))

    def test_invalid_timing_types(self):
        for change in (dict(frame_id=True), dict(eof_ns=float('nan')), dict(event_ns=-1),
                       dict(valid=1),dict(type='road_hd'),dict(frame_id=2**32)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                SegmentReplayer().feed(meta(0), [dict(row('r', 0, 1000), **change)])

    def test_cross_segment_event_clock_regression_latches(self):
        p = SegmentReplayer(); p.feed(meta(0), [row('r', 0, 1000, received=1300)])
        with self.assertRaises(ValueError): p.feed(meta(1), [row('r', 1, 1050, received=1200)])
        with self.assertRaises(ValueError): p.feed(meta(2), [row('r', 50, 1400)])

    def test_policy_is_not_relaxed(self):
        p = SegmentReplayer()
        self.assertEqual(p.policy, dict(skew_ns=10_000_000,max_age_ns=300_000_000,capacity=4))
        for bad in (-1, True, 0, 1_000_000_001):
            with self.assertRaises(ValueError): SegmentReplayer(boundary_gap_ns=bad)


if __name__ == '__main__':
    unittest.main()
