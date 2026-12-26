import base64
import json
from pathlib import Path
import struct
import tempfile
import unittest

from px_budget import VisionBudget
from vision import packet_frame


def sample(index, peak, session=1):
    return dict(session=session, frames=index*20, samples=20, peak_us=peak)


class TestPXBudget(unittest.TestCase):
    def test_window_and_recovery(self):
        b = VisionBudget()
        b.update(sample(1, 49000), 1., True)
        self.assertEqual(b.admit(1., True, True), (False, False))
        self.assertIsNone(b.admit(1.1, True, True))
        for _ in range(100):
            b.update(sample(2, 37000), 2., True)
        self.assertEqual(b.level, 3)
        b.update(sample(3, 37000), 3., True)
        b.update(sample(4, 37000), 4., True)
        self.assertEqual(b.level, 2)
        self.assertEqual(b.admit(4., True, True), (True, False))
        self.assertEqual(b.admit(4.25, True, True), (False, True))
        b.update(sample(5, 48000), 5., True)
        self.assertEqual(b.level, 3)
        b.update(None, 6., False)
        self.assertEqual(b.admit(6., True, True), (True, True))

    def test_only_fresh_aggregates_restore_rate(self):
        b = VisionBudget()
        for i in range(1, 8):
            b.update(sample(i, 35000), i, True)
        self.assertEqual(b.level, 0)
        b.update(sample(7, 35000), 11., True)
        self.assertEqual(b.level, 2)
        for bad in (None, False, [], {"peak_us": -1}, sample(8, float("nan"))):
            b.update(bad, 12., True)
            self.assertEqual(b.level, 2)
        b.update(sample(1, 49100, 2), 13., True)
        self.assertEqual(b.level, 3)

    def test_receives_c4_timing_without_changing_road_identity(self):
        packet = dict(sent=100., params={"ClusterMacPxApp":"MQ=="}, px_usb=sample(5, 45000),
                      cameras=dict(road=dict(frame=3, capture_time=100., jpeg=base64.b64encode(b'image').decode())))
        data = struct.pack("<d", 1.) + json.dumps(packet).encode()
        auxiliary = {}
        key, stamp, image = packet_frame(data, 1.1, auxiliary=auxiliary)
        self.assertEqual((key, stamp, image), ((3, 100., 'capture'), 1., b'image'))
        self.assertEqual(auxiliary["px_usb"], packet["px_usb"])
        self.assertTrue(auxiliary["px_requested"])
        self.assertIsNone(packet_frame(data, 2.))

    def test_counters_and_disabled_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = VisionBudget()
            self.assertEqual(b.admit(1., False, False), (False, False))
            b.record(Path(tmp), True, False, True)
            data = json.loads((Path(tmp)/'vision-work.json').read_text())
            self.assertEqual((data['objects'], data['dual'], data['occupancy']), (1, 0, 1))
