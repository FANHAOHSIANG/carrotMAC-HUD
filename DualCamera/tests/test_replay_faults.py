import random
import unittest
from DualCamera.replay import replay_rows


class ReplayFaultTests(unittest.TestCase):
    def test_recorded_style_timing_randomised_arrival_no_reuse(self):
        for seed in range(10):
            rng=random.Random(seed);rows=[]
            for fid in range(200):
                for typ,offset in [('roadCameraState',0),('wideRoadCameraState',100_000)]:
                    capture=1_000_000_000+fid*50_000_000+offset
                    rows.append(dict(type=typ,event_ns=capture+rng.randrange(10_000_000,40_000_000),
                        eof_ns=capture,frame_id=fid,valid=True))
            for repeat,drop,n in [(False,0,200),(True,0,200),(False,10,180)]:
                p,pairs=replay_rows(rows,repeat=repeat,drop_wide_every=drop)
                self.assertEqual(len(pairs),n)
                self.assertTrue(all(q.road.frame_id==q.wide.frame_id for q in pairs))

    def test_stale_source_events_do_not_enter_buffer(self):
        rows=[dict(type=t,event_ns=1_400_000_000,eof_ns=1_000_000_000,frame_id=1,valid=True)
              for t in ('roadCameraState','wideRoadCameraState')]
        p,pairs=replay_rows(rows);self.assertEqual(pairs,[]);self.assertEqual(p.counts['stale_frame'],2)

    def test_invalid_source_events_clear_camera(self):
        row=dict(type='wideRoadCameraState',event_ns=1_000_000_000,eof_ns=999_000_000,frame_id=1,valid=False)
        p,pairs=replay_rows([row]);self.assertEqual(pairs,[]);self.assertEqual(p.counts['invalid_log_event'],1)

if __name__=='__main__':unittest.main()
