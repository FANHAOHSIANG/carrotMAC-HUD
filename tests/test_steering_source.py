"""Exercise the exact module shipped in the optional display overlay."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[1] / 'overlays/protocol3/carrot-hud-steering-source.patch'
SOURCE = 'openpilot/selfdrive/carrot/cluster/cluster_steering_source.py'


class SteeringSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(['git', 'apply', '--include=' + SOURCE, str(PATCH)], cwd=root, check=True)
            cls.module = runpy.run_path(str(Path(root) / SOURCE))

    def setUp(self):
        self.record = dict(steering_source='PX', sent=320.04, steering_tx_ns=320_050_000_000,
                           mono={'controlsState': 320_000_000_000},
                           alive={'controlsState': True}, valid={'controlsState': True})

    def read(self, now=10_150_000_000):
        sample = self.module['remote_steering_sample'](10., self.record, now)
        return self.module['cluster_badge'](sample, now)

    def test_labels(self):
        for label in ('PX', 'V1.5', 'MODEL', 'LANE', 'OFF'):
            self.record['steering_source'] = label
            self.assertEqual(self.read()[0], label)

    def test_age_includes_c4_queue_and_mac_delay(self):
        self.assertEqual(self.read()[0], 'PX')
        self.assertEqual(self.read(10_150_000_001)[0], '--')
        self.assertEqual(self.read(9_999_999_999)[0], '--')
        self.record['steering_tx_ns'] += 1
        self.assertEqual(self.read()[0], '--')

    def test_missing_and_untrusted_inputs(self):
        for field, bad in [('valid', {'controlsState': False}), ('alive', {}), ('sent', float('nan')),
                           ('sent', 319.), ('steering_tx_ns', 1), ('mono', {'controlsState': 0}),
                           ('steering_source', []), ('steering_source', 'UNKNOWN')]:
            good = self.record.pop(field)
            self.assertEqual(self.read()[0], '--')
            self.record[field] = bad
            self.assertEqual(self.read()[0], '--')
            self.record[field] = good
