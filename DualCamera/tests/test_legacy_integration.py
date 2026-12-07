import unittest
from TonySceneLab import pair_audit as legacy

class AdditiveAuditTests(unittest.TestCase):
    def test_additive_counts_do_not_replace_historical_metric(self):
        fixtures=legacy.Tests();a=legacy.Audit()
        first=fixtures.raw(wide=99.900001)
        a.observe(first,200.01);a.observe(first,200.02)
        a.observe(fixtures.raw(wide=99.900002,wid=22),200.03)
        out=a.report(1.)
        self.assertEqual(out['counts']['changed_pair:timestamp_match'],2)
        self.assertEqual(out['counts']['partial_frame_reuse'],1)
        self.assertEqual(out['unique_timing_pair_counts']['unique_pairs'],1)
        self.assertEqual(out['unique_pair_policy_ms'],10.)
        self.assertEqual(out['unique_timing_pair_rate_hz'],1.)

if __name__=='__main__':unittest.main()
