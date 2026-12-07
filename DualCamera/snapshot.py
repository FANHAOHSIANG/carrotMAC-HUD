"""Read-only existing snapshot adapter. Metadata admission, no image validity claim.

JPEG content is intentionally not decoded: a timing pair is not an inference-ready
image pair. This observer does not start cameras or change a renderer/model.
"""
from collections import Counter
from dataclasses import dataclass
import json
import math
import struct
from .pairing import Frame, Pairer, integer

MAX_PACKET = 96 * 1024 + 8


def ns(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value < 9e9:
        raise ValueError('invalid clock value')
    return round(value * 1e9)


@dataclass(frozen=True)
class Observation:
    status: str
    pairs: tuple
    reasons: dict
    images_verified: bool = False
    geometry_verified: bool = False


class SnapshotObserver:
    def __init__(self, epoch: str, **kwargs):
        self.pairer = Pairer(epoch, **kwargs)
        self.counts = Counter()

    def reset(self, epoch: str):
        self.pairer.reset(epoch)

    def observe(self, raw: bytes, now_s: float) -> Observation:
        self.counts['polls'] += 1
        try:
            now = ns(now_s)
            if not isinstance(raw, bytes) or not 8 < len(raw) <= MAX_PACKET:
                raise ValueError('size')
            received = ns(struct.unpack_from('<d', raw)[0])
            record = json.loads(raw[8:])
            if (not isinstance(record, dict) or type(record.get('version')) is not int
                    or record['version'] != 1 or not 0 <= now-received < 500_000_000):
                raise ValueError('snapshot age/version')
            sent = ns(record['sent'])
            cameras = record['cameras']
            if not isinstance(cameras, dict):
                raise ValueError('cameras')
        except (ValueError, TypeError, KeyError, OverflowError, struct.error, RecursionError):
            self.pairer.invalidate()
            self.counts['invalid_snapshot'] += 1
            return Observation('invalid_snapshot', (), {})
        pairs, reasons, candidates = [], {}, []
        for camera in ('road', 'wide'):
            frame = cameras.get(camera)
            try:
                if not isinstance(frame, dict):
                    raise ValueError('missing_camera')
                # Never substitute JPEG encoding time or ROAD_HD for WIDE capture.
                captured = ns(frame['capture_time'])
                fid = frame['frame']
                if not integer(fid, 0, 2**32-1) or captured > sent:
                    raise ValueError('invalid_capture')
                age = sent-captured
                if age + now-received >= self.pairer.max_age_ns:
                    raise ValueError('stale_camera')
                value = Frame(camera, fid, captured, received, age, self.pairer.epoch)
            except (ValueError, TypeError, KeyError, OverflowError):
                self.pairer.invalidate(camera)
                reasons[camera] = 'missing_or_invalid_capture'
                self.counts[camera + ':rejected'] += 1
                continue
            candidates.append(value)
            reasons[camera] = 'timing_available'
        # Invalidate missing/bad cameras before any old queued frame can pair.
        for value in candidates:
            pair = self.pairer.offer(value, now)
            if pair is not None:
                pairs.append(pair)
        status = self.pairer.mode(now)
        self.counts['status:' + status] += 1
        return Observation(status, tuple(pairs), reasons)
