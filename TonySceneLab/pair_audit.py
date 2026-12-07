"""Stationary/offline metadata-only audit. No control, image saving or model changes."""
import argparse
import base64
import binascii
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import struct
import time
import unittest
import sys

# Keep legacy counters, add one-to-one admission without changing the live HUD.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from DualCamera.snapshot import SnapshotObserver

LIMIT = 96 * 1024 + 8
CACHE = Path.home() / "Library/Caches/io.zoompilot.jetlink/carrot-hud/snapshot.packet"
NAMES = ("road", "wide")

def number(x):
    return type(x) in (int, float) and abs(x) <= 1e100 and math.isfinite(x)

def inspect(raw, now):
    """Same freshness / 50 ms timestamp gate as scene_lab; no geometric claim."""
    if not 8 < len(raw) <= LIMIT:
        return "invalid_size", {}, None, None
    try:
        received = struct.unpack_from("<d", raw)[0]
        packet = json.loads(raw[8:])
    except (ValueError, TypeError, struct.error):
        return "invalid_packet", {}, None, None
    if not isinstance(packet, dict) or packet.get("version") != 1:
        return "invalid_packet", {}, None, None
    if not number(received) or not 0 <= now - received < .5:
        return "stale_or_future_snapshot", {}, None, None
    sent, cameras = packet.get("sent"), packet.get("cameras")
    if not number(sent) or not isinstance(cameras, dict):
        return "missing_camera_metadata", {}, received, None
    reasons, ids, stamps = {}, {}, {}
    for name in NAMES:
        frame = cameras.get(name)
        if not isinstance(frame, dict):
            reasons[name] = "missing_camera"
            continue
        t, fid, jpeg = frame.get("capture_time"), frame.get("frame"), frame.get("jpeg")
        if not number(t) or type(fid) is not int or not 0 <= fid < 2**32:
            reasons[name] = "invalid_frame_metadata"
            continue
        age = sent - t
        if not 0 <= age or not age + now - received < .4:
            reasons[name] = "stale_or_future_frame"
            continue
        try:
            if not isinstance(jpeg, str) or len(jpeg) > 28000:
                raise ValueError("jpeg")
            data = base64.b64decode(jpeg, validate=True)
            if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                raise ValueError("jpeg")
        except (ValueError, binascii.Error):
            reasons[name] = "invalid_jpeg"
            continue
        reasons[name] = "fresh"
        ids[name] = (fid, t)
        stamps[name] = t
    if len(ids) != 2:
        return "incomplete_pair", reasons, received, None
    skew = abs(stamps["road"] - stamps["wide"]) * 1000
    return ("timestamp_match" if skew <= 50 else "skewed"), reasons, received, (tuple(ids[n] for n in NAMES), skew)

def summary(values):
    if not values:
        return None
    ordered = sorted(values)
    return {"count": len(values), "mean": statistics.mean(values),
            "p95": ordered[math.ceil(.95 * len(values)) - 1], "max": max(values)}

class Audit:
    def __init__(self):
        self.counts = Counter()
        self.cameras = Counter()
        self.last_packet = None
        self.last_pair = None
        self.skews = []
        self.timing = []
        self.unique = SnapshotObserver("stationary-audit-session")
        self.unique_skews = []

    def observe(self, raw, now):
        started = time.monotonic()
        admission = self.unique.observe(raw, now)
        self.unique_skews.extend(p.skew_ns / 1e6 for p in admission.pairs)
        status, reasons, received, pair = inspect(raw, now)
        self.timing.append((time.monotonic() - started) * 1000)
        self.counts["polls"] += 1
        self.counts["status:" + status] += 1
        for name, reason in reasons.items():
            self.cameras[name + ":" + reason] += 1
        if received is not None:
            if received == self.last_packet:
                self.counts["repeated_snapshot_polls"] += 1
            else:
                self.counts["changed_snapshot_polls"] += 1
                self.last_packet = received
        if pair is None:
            return
        key, skew = pair
        if key == self.last_pair:
            self.counts["repeated_pair_polls"] += 1
            return
        if self.last_pair is not None and any(a == b for a, b in zip(key, self.last_pair)):
            self.counts["partial_frame_reuse"] += 1
        self.last_pair = key
        self.skews.append(skew)
        self.counts["changed_pair:" + status] += 1

    def report(self, duration):
        matched = self.counts["changed_pair:timestamp_match"]
        return {"mode": "stationary_metadata_only", "duration_s": duration,
                "counts": dict(self.counts), "camera_poll_counts": dict(self.cameras),
                "changed_match_events_per_second": matched / duration if duration > 0 else None,
                "changed_pair_skew_ms": summary(self.skews),
                "unique_timing_pair_counts": dict(self.unique.pairer.counts),
                "unique_timing_pair_skew_ms": summary(self.unique_skews),
                "unique_timing_pair_rate_hz": len(self.unique_skews)/duration if duration>0 else None,
                "unique_pair_policy_ms": self.unique.pairer.skew_ns/1e6,
                "parse_and_validation_ms": summary(self.timing),
                "limitations": ["polling samples, not source frame loss",
                                "changed pair events may reuse one frame or revisit a prior pair",
                                "no image decoding, inference, fusion or geometry",
                                "no Jetlink main-model latency measurement", "no control"]}

class Tests(unittest.TestCase):
    def raw(self, wide=99.88, rid=12, wid=21):
        frame = lambda t, i: {"capture_time": t, "frame": i, "jpeg": "/9j/2Q=="}
        return struct.pack("<d", 200) + json.dumps({"version": 1, "sent": 100,
            "cameras": {"road": frame(99.9, rid), "wide": frame(wide, wid)}}).encode()

    def test_match_and_skew(self):
        self.assertEqual(inspect(self.raw(), 200.01)[0], "timestamp_match")
        self.assertEqual(inspect(self.raw(99.8), 200.01)[0], "skewed")
        self.assertEqual(inspect(self.raw(), 201)[0], "stale_or_future_snapshot")

    def test_repeated_and_partial(self):
        a = Audit()
        a.observe(self.raw(), 200.01)
        a.observe(self.raw(), 200.02)
        a.observe(self.raw(wid=22), 200.03)
        self.assertEqual(a.counts["repeated_pair_polls"], 1)
        self.assertEqual(a.counts["partial_frame_reuse"], 1)
        self.assertEqual(a.counts["changed_pair:timestamp_match"], 2)

    def test_invalid(self):
        self.assertEqual(inspect(b"bad", 200)[0], "invalid_size")
        self.assertEqual(inspect(self.raw(rid=True), 200.01)[0], "incomplete_pair")
        self.assertEqual(inspect(self.raw(100.1), 200.01)[1]["wide"], "stale_or_future_frame")

    def test_empty_summary(self):
        self.assertIsNone(summary([]))
        self.assertEqual(summary([1, 2, 3])["p95"], 3)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", type=Path, default=CACHE)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--report", type=Path, default=Path("pair-audit.json"))
    p.add_argument("--stationary", action="store_true", help="Confirm safely parked or offline only")
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()
    if a.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    if not a.stationary or not 1 <= a.seconds <= 120:
        p.error("parked/offline only: --stationary and --seconds 1..120 required")
    audit = Audit()
    started = time.monotonic()
    try:
        while time.monotonic() - started < a.seconds:
            try:
                with a.snapshot.open("rb") as f:
                    raw = f.read(LIMIT + 1)
                audit.observe(raw, time.time())
            except OSError:
                audit.counts["polls"] += 1
                audit.counts["read_error"] += 1
            time.sleep(.05)
    except KeyboardInterrupt:
        pass
    report = audit.report(time.monotonic() - started)
    with a.report.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
