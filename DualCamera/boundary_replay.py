"""Read-only rlog boundary audit. No camera pixels or vehicle connections.

This opt-in audit complements, not replaces, DualCamera.replay. A directory is
only a *declared* session, not proof of capture synchronization or geometry.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import zipfile

from .continuity import SegmentMeta, SegmentReplayer
from .timing_capnp import messages, extract

# Existing baseline plus c02ffc9: all five schema files were independently
# hash-compared to e6e91ac in the reviewed Dec-07 project report. No new offsets.
SUPPORTED_COMMITS = frozenset((
    '665a0d6e3ee26c92e7939bc136e2d048a35189e7',
    'e6e91acdcb34f7109d18c29e5bcb0b48ba84bc1c',
    'c02ffc9ffa3bc3722f8c74fade68f6559c18cb7a',
))
SCHEMA_LOG_SHA256 = 'ac9f4fce03245d15c95a6861e3ce53ba246981bb080fd49f1b0b72a34a18b2c8'


def manifest_entries(text):
    entries = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r'([0-9a-f]{64})\s+\*?(.+)', line)
        if match is None:
            raise ValueError('invalid checksum manifest')
        key = match[2].removeprefix('./')
        if key in entries:
            raise ValueError('duplicate checksum manifest key')
        entries[key] = match[1]
    return entries


def expected_digest(entries, path):
    if path in entries:
        return entries[path]
    candidates = [v for k, v in entries.items() if path.endswith('/'+k) or k.endswith('/'+path)]
    if len(candidates) != 1:
        raise ValueError('rlog checksum missing or ambiguous')
    return candidates[0]


def route_segment(path):
    p = PurePosixPath(path)
    if p.is_absolute() or '..' in p.parts or '\\' in path:
        raise ValueError('unsafe archive name')
    match = re.fullmatch(r'(.+)--([0-9]+)', p.parent.name)
    if p.name != 'rlog.zst' or match is None:
        raise ValueError('unrecognized route/segment layout; do not infer a session')
    # Never output this source identifier or a reversible variant of it.
    return (str(p.parent.parent), match[1]), int(match[2])


def read_timing(z, member, wanted):
    if not 0 < member.file_size <= 1_000_000_000:
        raise ValueError('rlog size budget exceeded')
    with tempfile.TemporaryFile() as compressed:
        h = hashlib.sha256()
        with z.open(member) as source:
            while chunk := source.read(1 << 20):
                h.update(chunk); compressed.write(chunk)
        if h.hexdigest() != wanted:
            raise ValueError('rlog checksum mismatch')
        compressed.seek(0)
        with tempfile.TemporaryFile() as errors:
            p = subprocess.Popen(['zstd', '-d', '-q', '-c'], stdin=compressed,
                                 stdout=subprocess.PIPE, stderr=errors)
            rows, commits = [], set()
            count = byte_count = 0
            try:
                for message in messages(p.stdout):
                    count += 1; byte_count += sum(map(len, message.segs))
                    if count > 500_000 or byte_count > 2 * 1024**3:
                        raise ValueError('decompressed segment budget exceeded')
                    kind = message.root().scalar('<H', 8)
                    if kind == 0:
                        record = extract(message)
                        commit = record['git_commit']
                        if commit not in SUPPORTED_COMMITS:
                            raise ValueError('unverified source schema; stop before decoding camera fields')
                        commits.add(commit)
                    elif kind in (1, 72):
                        if len(commits) != 1:
                            raise ValueError('missing or conflicting initData provenance')
                        record = extract(message)
                        rows.append({k: record[k] for k in ('type','valid','frame_id','event_ns','eof_ns')})
                if p.wait(timeout=10) != 0:
                    raise ValueError('zstd did not finish cleanly')
                if len(commits) != 1:
                    raise ValueError('source schema missing or changed within segment')
            finally:
                if p.poll() is None:
                    p.kill(); p.wait()
                p.stdout.close()
    # Like the existing offline replay: order recorded arrivals in their source
    # event clock, never synthesize timing or interpolate missing camera events.
    rows.sort(key=lambda r: r['event_ns'])
    return rows, next(iter(commits)), count


def inspect_archive(path, *, stitch=False):
    path = Path(path)
    with path.open('rb') as f:
        archive_sha = hashlib.file_digest(f, 'sha256').hexdigest()
    report = dict(scope='recorded source-time metadata, NOT image/depth/transport verification',
                  archive_sha256=archive_sha, stitch_requested=stitch,
                  schema_log_sha256=SCHEMA_LOG_SHA256,
                  source_session_basis='explicitly reviewed route folder claim plus timing/identity guards',
                  original_images_read=False, private_identifiers_exported=False, segments=[])
    with zipfile.ZipFile(path) as z:
        members = [n for n in z.infolist() if not n.is_dir()]
        if len(members) > 10000 or len({n.filename for n in members}) != len(members):
            raise ValueError('duplicate or excessive archive entries')
        manifests = [n for n in members if PurePosixPath(n.filename).name == 'SHA256SUMS']
        if len(manifests) != 1 or manifests[0].file_size > 2_000_000:
            raise ValueError('exactly one bounded checksum manifest required')
        manifest = manifest_entries(z.read(manifests[0]).decode('utf-8'))
        logs = [n for n in members if PurePosixPath(n.filename).name == 'rlog.zst']
        if not logs:
            raise ValueError('no original rlog members')
        ordered = sorted(logs, key=lambda n: route_segment(n.filename))
        session_labels = {}
        shared = SegmentReplayer()
        seen = set()
        road = wide = 0
        for n in ordered:
            source, number = route_segment(n.filename)
            session = session_labels.setdefault(source, f'source-{len(session_labels)+1}')
            wanted = expected_digest(manifest, n.filename)
            rows, commit, envelopes = read_timing(z, n, wanted)
            metadata = SegmentMeta(session, number, commit, wanted, True)
            baseline = SegmentReplayer().feed(metadata, rows)
            outcome = shared.feed(metadata, rows) if stitch else baseline
            duplicate = wanted in seen
            if duplicate and not stitch:
                # Even independent mode does not count identical bytes twice.
                item = dict(segment=number, action='skipped', reason='duplicate_verified_content',
                            unique_pairs=0, independent_pairs=0, cross_boundary_pairs=0)
            else:
                if not duplicate:
                    road += sum(r['type']=='roadCameraState' for r in rows)
                    wide += sum(r['type']=='wideRoadCameraState' for r in rows)
                item = dict(segment=number, input_sha256=wanted, source_commit=commit,
                            read_envelopes=envelopes, input_frames=outcome.input_frames,
                            action=outcome.action, reason=outcome.reason, block=outcome.block,
                            unique_pairs=len(outcome.pairs), independent_pairs=0 if duplicate else len(baseline.pairs),
                            invalid_events=outcome.invalid_events,
                            cross_boundary_pairs=outcome.cross_boundary_pairs,
                            cross_boundary_skew_ms=[p.skew_ns/1e6 for p in outcome.pairs
                                if p.road.segment_number != p.wide.segment_number],
                            max_skew_ms=max((p.skew_ns/1e6 for p in outcome.pairs), default=None))
            seen.add(wanted); report['segments'].append(item)
            print('segment', number, item['action'], item['reason'], 'pairs', item['unique_pairs'], flush=True)
    paired = sum(x['unique_pairs'] for x in report['segments'])
    report['totals'] = dict(verified_rlogs=len(logs), unique_rlogs=len(seen), road_records=road,
        wide_records=wide, independent_pairs=sum(x['independent_pairs'] for x in report['segments']),
        unique_pairs=paired, cross_boundary_pairs=sum(x['cross_boundary_pairs'] for x in report['segments']),
        unconsumed_road_records=road-paired, unconsumed_wide_records=wide-paired)
    report['limitations'] = [
        'Only rlog members and the manifest were CRC/read verified; videos were not decoded in this audit.',
        'Source session is a reviewed metadata claim, not a hardware-authenticated identity.',
        'Unconsumed records are not automatically physical camera frame loss.',
        'No image inference, fusion, metric depth, Mac/C4 workload or live renderer is validated.',
        'No changes to Pairer admission thresholds, C4 transport, controls or original recordings.',
    ]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--stitch-reviewed-route-layout', action='store_true',
                        help='Explicitly assert source route-folder layout has been reviewed; all guards still apply')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output exists; refusing overwrite')
    report = inspect_archive(args.archive, stitch=args.stitch_reviewed_route_layout)
    with args.out.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2, ensure_ascii=False, allow_nan=False)


if __name__ == '__main__':
    main()
