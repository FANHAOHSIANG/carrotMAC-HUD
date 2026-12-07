"""Offline/parked metadata observer, bounded reads and aggregate-only output."""
import argparse
import json
from pathlib import Path
import time
from .snapshot import MAX_PACKET, SnapshotObserver


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--snapshot', type=Path, required=True)
    p.add_argument('--seconds', type=int, default=60)
    p.add_argument('--stationary', action='store_true')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    if not a.stationary or not 1 <= a.seconds <= 120:
        p.error('requires --stationary and duration 1..120')
    observer = SnapshotObserver('explicit-observer-session')
    skew = []; start = time.monotonic()
    # Refuse overwrites before doing any work. No raw snapshots or images saved.
    with a.out.open('x', encoding='utf8') as out:
        while time.monotonic()-start < a.seconds:
            try:
                with a.snapshot.open('rb') as source:
                    raw = source.read(MAX_PACKET+1)
                result = observer.observe(raw, time.time())
                skew.extend(pair.skew_ns/1e6 for pair in result.pairs)
            except OSError:
                observer.pairer.invalidate()
                observer.counts['read_error'] += 1
            time.sleep(.05)
        duration = time.monotonic()-start
        report = {'mode':'stationary_metadata_only', 'duration_s':duration,
                  'poll_counts':dict(observer.counts), 'pair_counts':dict(observer.pairer.counts),
                  'unique_pair_rate_hz':len(skew)/duration,
                  'skew_max_ms':max(skew) if skew else None,
                  'not_verified':['image decoding','cross-camera identity','metric depth',
                                  'inference','native HUD','JetLink concurrent load']}
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
    print('已儲存唯讀時間配對統計；不含原始影像或識別資料。')


if __name__ == '__main__':
    main()
