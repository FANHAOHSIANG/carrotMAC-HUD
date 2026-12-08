"""Offline, checksum-gated segment continuity around the existing Pairer.

Callers must verify original bytes/schema and declare a source session. Adjacent
filenames alone never establish continuity. No images, inference, vehicle I/O,
filesystem access or live-HUD fallback is implemented here.
"""
from dataclasses import dataclass
import re
from typing import Iterable

from .pairing import CAMERAS, Frame, Pair, Pairer, integer

CAMERA_TYPES = {'roadCameraState': 'road', 'wideRoadCameraState': 'wide'}
MAX_ROWS = 10000
MAX_SEGMENTS = 10000


@dataclass(frozen=True)
class SegmentMeta:
    # Opaque input-only identifier: do not include private route names in reports.
    source_epoch: str
    number: int
    source_commit: str
    sha256: str
    checksum_verified: bool

    def validate(self):
        if (not isinstance(self.source_epoch, str) or not 0 < len(self.source_epoch) <= 128
                or not integer(self.number, 0, 2**31 - 1)
                or not isinstance(self.source_commit, str)
                or re.fullmatch(r'[0-9a-f]{40}', self.source_commit) is None
                or not isinstance(self.sha256, str)
                or re.fullmatch(r'[0-9a-f]{64}', self.sha256) is None
                or self.checksum_verified is not True):
            raise ValueError('verified segment provenance required')


@dataclass(frozen=True)
class SegmentFrame(Frame):
    segment_number: int


@dataclass(frozen=True)
class SegmentResult:
    action: str
    reason: str
    block: int
    input_frames: int
    pairs: tuple[Pair, ...]
    invalid_events: int

    @property
    def cross_boundary_pairs(self):
        return sum(p.road.segment_number != p.wide.segment_number for p in self.pairs)


def _checked_rows(rows: Iterable[dict]):
    """Copy only timing fields, with a bounded and already causal event schedule."""
    checked = []
    first, last, valid_last = {}, {}, {}
    last_event = None
    identities = {}
    for row in rows:
        if len(checked) >= MAX_ROWS:
            raise ValueError('camera event budget exceeded')
        if not isinstance(row, dict):
            raise ValueError('camera event must be a mapping')
        camera = CAMERA_TYPES.get(row.get('type'))
        if (camera is None or type(row.get('valid')) is not bool
                or not integer(row.get('frame_id'), 0, 2**32 - 1)
                or not integer(row.get('event_ns')) or not integer(row.get('eof_ns'))):
            raise ValueError('invalid camera timing fields')
        event, captured = row['event_ns'], row['eof_ns']
        if last_event is not None and event < last_event:
            raise ValueError('source event schedule went backwards')
        last_event = event
        clean = {k: row[k] for k in ('type', 'valid', 'frame_id', 'event_ns', 'eof_ns')}
        good = clean['valid'] and 0 < captured <= event
        if good:
            identity = (clean['frame_id'], captured)
            previous = identities.get(camera)
            if previous is not None and identity != previous:
                if identity[0] <= previous[0] or identity[1] <= previous[1]:
                    raise ValueError('camera identity regressed within source session')
            identities[camera] = identity
            valid_last[camera] = clean
        first.setdefault(camera, clean)
        last[camera] = clean
        checked.append(clean)
    return checked, first, last, valid_last


class SegmentReplayer:
    """Keep pending frames only across a demonstrated contiguous file boundary.

    Uses the unchanged 10ms/300ms/four-frame Pairer policy by default. A boundary
    additionally requires both cameras to advance exactly one ID, a positive
    bounded capture/event gap, an adjacent segment number and matching declared
    session/commit. Failures start independent blocks; malformed/overlapping
    input raises and clears candidates. Replaying identical verified bytes is a
    no-op. High-watermarks survive block resets in each declared source session.
    """
    def __init__(self, *, boundary_gap_ns=300_000_000, skew_ns=10_000_000,
                 max_age_ns=300_000_000, capacity=4):
        if not integer(boundary_gap_ns, 1, 1_000_000_000):
            raise ValueError('invalid boundary gap policy')
        # Validate existing policy even before a segment is supplied.
        Pairer('validation', skew_ns, max_age_ns, capacity)
        self.policy = dict(skew_ns=skew_ns, max_age_ns=max_age_ns, capacity=capacity)
        self.boundary_gap_ns = boundary_gap_ns
        self._digests = set()
        self._sources = {}
        self._faulted_sources = set()
        self._previous = None
        self._tails = {}
        self._end_event = None
        self._pairer = None
        self._block = 0
        self._segments = 0

    def _break(self):
        if self._pairer is not None:
            self._pairer.invalidate()
        self._previous = None
        self._tails = {}
        self._end_event = None

    def _boundary_reason(self, meta, rows, first):
        old = self._previous
        if old is None:
            return 'first_or_interrupted'
        if meta.source_epoch != old.source_epoch:
            return 'source_session_changed'
        if meta.source_commit != old.source_commit:
            return 'source_commit_changed'
        if meta.number != old.number + 1:
            return 'missing_segment'
        if not rows or self._end_event is None:
            return 'empty_segment'
        if not 0 < rows[0]['event_ns'] - self._end_event <= self.boundary_gap_ns:
            return 'event_gap_or_overlap'
        for camera in CAMERAS:
            a, b = self._tails.get(camera), first.get(camera)
            if a is None or b is None:
                return 'missing_camera_at_boundary'
            if not (a['valid'] and b['valid'] and 0 < a['eof_ns'] <= a['event_ns']
                    and 0 < b['eof_ns'] <= b['event_ns']):
                return 'invalid_boundary_event'
            if b['frame_id'] != a['frame_id'] + 1:
                return 'camera_frame_gap'
            if not 0 < b['eof_ns'] - a['eof_ns'] <= self.boundary_gap_ns:
                return 'camera_capture_gap'
        return 'verified_continuity'

    def feed(self, meta: SegmentMeta, rows: Iterable[dict]) -> SegmentResult:
        try:
            if not isinstance(meta, SegmentMeta):
                raise ValueError('segment metadata required')
            meta.validate()
            if meta.sha256 in self._digests:
                return SegmentResult('skipped', 'duplicate_verified_content', self._block, 0, (), 0)
            if self._segments >= MAX_SEGMENTS:
                raise ValueError('segment budget exceeded')
            records, first, last, valid_last = _checked_rows(rows)
            if meta.source_epoch in self._faulted_sources:
                raise ValueError('new explicit source session required after timing fault')
            old_source = self._sources.get(meta.source_epoch)
            if old_source is not None:
                if records and old_source['end_event'] is not None and records[0]['event_ns'] < old_source['end_event']:
                    self._faulted_sources.add(meta.source_epoch)
                    raise ValueError('source event clock regressed across segments')
                if meta.number <= old_source['number']:
                    raise ValueError('segment index repeated or regressed')
                for r in records:
                    c = CAMERA_TYPES[r['type']]
                    old = old_source['watermarks'].get(c)
                    if (old is not None and r['valid'] and 0 < r['eof_ns'] <= r['event_ns']
                            and (r['frame_id'] <= old[0] or r['eof_ns'] <= old[1])):
                        self._faulted_sources.add(meta.source_epoch)
                        raise ValueError('overlapping/replayed camera identity across segments')
            reason = self._boundary_reason(meta, records, first)
        except Exception:
            self._break()
            raise

        action = 'continued' if reason == 'verified_continuity' else 'reset'
        if action == 'reset':
            self._block += 1
            self._pairer = Pairer(f'offline-block-{self._block}', **self.policy)
        pairs = []
        invalid = 0
        for r in records:
            c = CAMERA_TYPES[r['type']]
            if not r['valid'] or not 0 < r['eof_ns'] <= r['event_ns']:
                self._pairer.invalidate(c)
                invalid += 1
                continue
            f = SegmentFrame(c, r['frame_id'], r['eof_ns'], r['event_ns'],
                             r['event_ns'] - r['eof_ns'], self._pairer.epoch, meta.number)
            p = self._pairer.offer(f, r['event_ns'])
            if p is not None:
                pairs.append(p)
        watermarks = dict(old_source['watermarks']) if old_source else {}
        watermarks.update({c: (r['frame_id'], r['eof_ns']) for c, r in valid_last.items()})
        self._sources[meta.source_epoch] = dict(number=meta.number, watermarks=watermarks,
            end_event=records[-1]['event_ns'] if records else (old_source['end_event'] if old_source else None))
        self._digests.add(meta.sha256)
        self._segments += 1
        self._previous = meta
        self._tails = last
        self._end_event = records[-1]['event_ns'] if records else None
        return SegmentResult(action, reason, self._block, len(records), tuple(pairs), invalid)
