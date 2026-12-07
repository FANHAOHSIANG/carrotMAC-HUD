"""Bounded one-to-one ROAD/WIDE timing admission, never stereo geometry.

Capture timestamps must share a declared source clock/epoch. Receipt timestamps
and ``now_ns`` use one observer clock. ``age_at_receipt_ns`` bridges clocks without
comparing C4 uptime to Mac wall time. No image, transport, inference or car I/O.
"""
from collections import Counter, deque
from dataclasses import dataclass
from typing import Optional

CAMERAS = ('road', 'wide')


def integer(value, minimum=0, maximum=2**63-1):
    return type(value) is int and minimum <= value <= maximum


@dataclass(frozen=True)
class Frame:
    camera: str
    frame_id: int
    capture_ns: int
    received_ns: int
    age_at_receipt_ns: int
    epoch: str

    def age(self, now_ns: int) -> int:
        return self.age_at_receipt_ns + now_ns - self.received_ns


@dataclass(frozen=True)
class Pair:
    road: Frame
    wide: Frame
    emitted_ns: int

    @property
    def skew_ns(self):
        return abs(self.road.capture_ns - self.wide.capture_ns)


class Pairer:
    """Consume each source frame at most once in a caller-supplied session.

    Default 10 ms skew is a conservative *display research* policy, not proof of
    simultaneous exposure. Never infer session changes from decreasing IDs: the
    caller must explicitly reset after reconnection/source reboot. Skipped frames
    are permitted; wraps/rewinds fail closed until reset. Memory is bounded.
    """
    def __init__(self, epoch: str, skew_ns=10_000_000,
                 max_age_ns=300_000_000, capacity=4):
        if not integer(skew_ns, 0, 50_000_000):
            raise ValueError('skew must be 0..50 ms')
        if not integer(max_age_ns, max(1, skew_ns), 1_000_000_000):
            raise ValueError('invalid freshness budget')
        if not integer(capacity, 1, 16):
            raise ValueError('capacity must be 1..16')
        self.skew_ns, self.max_age_ns, self.capacity = skew_ns, max_age_ns, capacity
        self.counts = Counter()
        self.reset(epoch)

    def reset(self, epoch: str):
        if not isinstance(epoch, str) or not epoch or len(epoch) > 128:
            raise ValueError('explicit non-empty source epoch required')
        if getattr(self, 'epoch', None) == epoch:
            raise ValueError('reset requires a new source epoch')
        self.epoch = epoch
        self.queues = {c: deque() for c in CAMERAS}
        self.seen = {}
        self.latest = {}
        self.last_now = None
        self.clock_fault = False
        self.counts['session_resets'] += 1

    def invalidate(self, camera: Optional[str] = None):
        """Clear display candidates but retain anti-replay watermarks."""
        if camera is not None and camera not in CAMERAS:
            raise ValueError('unsupported camera')
        for c in CAMERAS if camera is None else (camera,):
            self.queues[c].clear()
            self.latest.pop(c, None)

    def _advance(self, now_ns):
        if not integer(now_ns):
            self.invalidate(); self.clock_fault = True
            self.counts['invalid_clock'] += 1
            return False
        if self.clock_fault:
            return False
        if self.last_now is not None and now_ns < self.last_now:
            self.invalidate(); self.clock_fault = True
            self.counts['clock_regression'] += 1
            return False
        self.last_now = now_ns
        for camera, queue in self.queues.items():
            fresh = [frame for frame in queue if frame.age(now_ns) < self.max_age_ns]
            self.counts['expired_pending'] += len(queue)-len(fresh)
            queue.clear(); queue.extend(fresh)
            frame = self.latest.get(camera)
            if frame is not None and frame.age(now_ns) >= self.max_age_ns:
                self.latest.pop(camera)
        return True

    def offer(self, frame: Frame, now_ns: int) -> Optional[Pair]:
        if not self._advance(now_ns):
            return None
        if (not isinstance(frame, Frame) or frame.camera not in CAMERAS
                or frame.epoch != self.epoch
                or not integer(frame.frame_id, 0, 2**32-1)
                or not integer(frame.capture_ns)
                or not integer(frame.received_ns)
                or not integer(frame.age_at_receipt_ns)
                or frame.received_ns > now_ns):
            self.counts['invalid_frame'] += 1
            if isinstance(frame, Frame) and frame.camera in CAMERAS:
                self.invalidate(frame.camera)
            return None
        c = frame.camera
        if frame.age(now_ns) >= self.max_age_ns:
            self.counts['stale_frame'] += 1
            self.invalidate(c)
            return None
        last = self.seen.get(c)
        if last is not None:
            if (frame.frame_id, frame.capture_ns) == last:
                self.counts['duplicate_frame'] += 1
                return None
            if frame.frame_id <= last[0] or frame.capture_ns <= last[1]:
                self.counts['regressed_identity'] += 1
                self.invalidate(c)
                return None
        self.seen[c] = (frame.frame_id, frame.capture_ns)
        self.latest[c] = frame
        q = self.queues[c]
        if len(q) >= self.capacity:
            q.popleft(); self.counts['queue_overflow'] += 1
        q.append(frame)
        road, wide = self.queues['road'], self.queues['wide']
        while road and wide:
            delta = road[0].capture_ns - wide[0].capture_ns
            if abs(delta) <= self.skew_ns:
                pair = Pair(road.popleft(), wide.popleft(), now_ns)
                self.counts['unique_pairs'] += 1
                return pair
            (road if delta < 0 else wide).popleft()
            self.counts['skew_rejected'] += 1
        return None

    def mode(self, now_ns: int) -> str:
        """Diagnostic fallback only, NOT permission to project WIDE into 3D."""
        if not self._advance(now_ns):
            return 'clock_fault'
        if len(self.latest) == 2:
            if abs(self.latest['road'].capture_ns-self.latest['wide'].capture_ns) <= self.skew_ns:
                return 'timestamp_aligned'
            return 'unsynchronised'
        if len(self.latest) == 1:
            return next(iter(self.latest)) + '_only'
        return 'waiting'
