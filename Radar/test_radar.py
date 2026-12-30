import base64
import json
from pathlib import Path
import struct
import tempfile
import unittest
from zipfile import ZipFile

import zstandard

from recorder import Collector, convert, import_one, paths
from signals import FRAMES, WIRE, decode, frame, snapshot


def car():
    e = WIRE.Event.new_message(ns=42, kind=21)
    c = e.payload.as_struct(WIRE.Car)
    c.speed, c.gear, c.flags = 3, 4, (1 << 30) | (1 << 26) | 2
    return e


def packet(**changes):
    meta = dict(version=1, sent=11, received={"carState": 10.98}, mono={"carState": 42},
                events={"carState": base64.b64encode(car().to_bytes()).decode(), "navRoute": "private"},
                valid={"carState": True}, alive={"carState": True})
    return struct.pack("<d", 100.) + json.dumps(dict(meta, **changes)).encode()


class SignalTests(unittest.TestCase):
    def test_snapshot_selection(self):
        rows = snapshot(packet(), 100.1)
        self.assertEqual(rows, [(42, "carState", dict(gear="R", kph=10.8, steer=0, oem=True, blind=[1, 0]))])

    def test_snapshot_validity(self):
        self.assertEqual(snapshot(packet(), 100.5), [])
        self.assertEqual(snapshot(packet(), 99.9), [])
        for change in (dict(valid={}), dict(alive={}), dict(received={"carState": 10.5}),
                       dict(version=2), dict(mono={"carState": 123})):
            self.assertEqual(snapshot(packet(**change), 100.), [])

    def test_parking_groups(self):
        b = bytearray(24)
        b[3] = 0x48
        b[4:11] = bytes.fromhex("0000001b0030c0")
        self.assertEqual(frame(0, 0x165, b)["groups"], [0, 0, 0, 3, 3])
        b[4:11] = bytes.fromhex("00000000030000")
        self.assertTrue(frame(0, 0x165, b)["pulse"])
        b[10] = 255
        self.assertEqual(frame(0, 0x165, b), {"hex": b.hex()})
        self.assertIsNone(frame(1, 0x165, b))
        self.assertIsNone(frame(0, 0x165, b[:-1]))

    def test_conflicting_flags(self):
        b = bytearray(24)
        b[3] = 64
        self.assertEqual(frame(0, 0x1BA, b)["blind"], [None, 0])
        b[5] = 2
        self.assertEqual(frame(0, 0x1BA, b)["blind"], [1, 0])
        b[17] = 4
        self.assertEqual(frame(0, 0x1BA, b)["blind"], [None, 0])

    def test_rear_raw_only(self):
        e = car()
        c = e.payload.as_struct(WIRE.Car)
        self.assertNotIn("rearRaw", dict(decode(e))["carState"])
        c.leftRearLatDist = 1.5
        self.assertEqual(dict(decode(e))["carState"]["rearRaw"], [0, 0, 1.5, 0])

    def test_projection(self):
        e = WIRE.Event.new_message(ns=123, kind=4)
        frames = e.payload.init_as_list(FRAMES, 4)
        for f, addr, size in zip(frames, (0x165, 0x16A, 0x1BA, 0x1E5), (24, 32, 24, 16)):
            f.address, f.dat = addr, bytes(size)
        self.assertEqual(list(dict(decode(e))), ["165", "16A", "1BA", "1E5"])
        e.valid = False
        self.assertEqual(list(decode(e)), [])

    def test_source_and_id(self):
        e = WIRE.Event.new_message(ns=41, kind=129)
        t = e.payload.as_struct(WIRE.Tracks)
        t.init("points", 1)[0].measured = False
        p = t.init("display", 1)[0]
        p.source, p.id, p.x, p.y, p.v, p.measured = 3, 2**60+1, 5, 2, -1, True
        tr = dict(decode(e))["liveTracks"]
        self.assertEqual(tr["points"], [[3, str(2**60+1), 5, 2, -1, "display"]])
        t.faults.canError = True
        self.assertTrue(dict(decode(e))["liveTracks"]["fault"])


class FileTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.out = self.root / "recordings"
        self.out.mkdir()

    def test_no_partial(self):
        f = self.root / "rlog.zst"
        f.write_bytes(b"bad")
        with self.assertRaises(zstandard.ZstdError):
            convert(f, self.out)
        self.assertFalse(list(self.out.iterdir()))

    def test_zip_and_resume(self):
        f = self.root / "logs.zip"
        raw = zstandard.ZstdCompressor().compress(car().to_bytes())
        with ZipFile(f, "w") as z:
            z.writestr("../private--3--rlog.zst", raw)
            z.writestr("private--4/rlog.zst", raw)
            z.writestr("video.hevc", b"unused")
        done = set()
        for n in [2, 0]:
            self.assertEqual(import_one(f, self.out, "1", done, lambda: None), n)
        self.assertEqual(len(paths(self.out)), 2)
        self.assertFalse((self.root / "private--3--rlog.zst").exists())
        for p in paths(self.out):
            self.assertNotIn("private", p.name)
            self.assertEqual(json.loads(p.read_text())[2]["gear"], "R")

    def test_partial_last_message(self):
        path = self.root / "rlog.zst"
        msg = car().to_bytes()
        for n in (3, 8, len(msg)-8):
            path.write_bytes(zstandard.ZstdCompressor().compress(msg + msg[:n]))
            rows = list(map(json.loads, convert(path, self.out).read_text().splitlines()))
            self.assertEqual(rows[0][1], "carState")
            self.assertEqual(rows[1], [42, "incomplete", {"discardedBytes": n}])
        path.write_bytes(zstandard.ZstdCompressor().compress(msg[:8]))
        with self.assertRaises(ValueError):
            convert(path, self.out)

    def test_bad_member_does_not_hide_later_segments(self):
        f = self.root / "logs.zip"
        with ZipFile(f, "w") as z:
            z.writestr("bad/rlog.zst", b"invalid")
            z.writestr("valid/rlog.zst", zstandard.ZstdCompressor().compress(car().to_bytes()))
        done = set()
        with self.assertRaises(ValueError):
            import_one(f, self.out, "1", done, lambda: None)
        self.assertEqual(done, {"1-1"})
        self.assertEqual(len(paths(self.out)), 1)

    def test_live_rotation(self):
        c = Collector(self.out)
        self.addCleanup(c.close)
        rows = snapshot(packet(), 100)
        c.accept(rows, 100)
        c.accept(rows, 100.1)
        self.assertEqual(c.count, 1)
        self.assertFalse(c.status(100.5)["values"])
        rlog = self.out / "rlog-20261229-123456-123456abcdef.jsonl"
        rlog.touch()
        for i in range(1, 18):
            c.accept(rows, 100+300*i)
        self.assertEqual(len(paths(self.out)), 17)
        self.assertTrue(rlog.exists())


if __name__ == "__main__":
    unittest.main()
