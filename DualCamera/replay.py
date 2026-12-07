"""Replay allowlisted camera timing from an existing rlog ZIP, never car I/O.

Requires the system zstd executable. Original ZIP is opened read-only. Temporary
uncompressed bytes stay private; only aggregate anonymous statistics are written.
This is NOT video replay, inference accuracy or measured network latency.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import tempfile
import zipfile

from .pairing import Frame, Pairer
from .timing_capnp import messages, extract

SUPPORTED_LOG_COMMITS = frozenset((
    '665a0d6e3ee26c92e7939bc136e2d048a35189e7',
    'e6e91acdcb34f7109d18c29e5bcb0b48ba84bc1c',
))
SCHEMA_LOG_SHA256 = 'ac9f4fce03245d15c95a6861e3ce53ba246981bb080fd49f1b0b72a34a18b2c8'


def summary(values):
    if not values:
        return None
    a=sorted(values)
    return {'count':len(a),'min':a[0],'mean':statistics.mean(a),
            'median':statistics.median(a),
            'p95':a[math.ceil(.95*len(a))-1],
            'p99':a[math.ceil(.99*len(a))-1],'max':a[-1]}


def replay_rows(rows, *, repeat=False, drop_wide_every=0):
    """Source-event schedule only. Injection flags are explicitly synthetic."""
    p=Pairer('segment');pairs=[];n=0;seen={c:set() for c in ('road','wide')}
    events=sorted((r for r in rows if r['type'] in ('roadCameraState','wideRoadCameraState')),
                  key=lambda r:r['event_ns'])
    for r in events:
        camera='road' if r['type']=='roadCameraState' else 'wide'
        if camera=='wide':
            n+=1
            if drop_wide_every and n%drop_wide_every==0:continue
        if not r['valid'] or r['eof_ns']<=0 or r['event_ns']<r['eof_ns']:
            p.invalidate(camera);p.counts['invalid_log_event']+=1;continue
        frame=Frame(camera,r['frame_id'],r['eof_ns'],r['event_ns'],
                    r['event_ns']-r['eof_ns'],'segment')
        for _ in range(3 if repeat else 1):
            pair=p.offer(frame,r['event_ns'])
            if pair is not None:
                for f in (pair.road,pair.wide):
                    identity=(f.frame_id,f.capture_ns)
                    if identity in seen[f.camera]:raise AssertionError('source frame reused')
                    seen[f.camera].add(identity)
                pairs.append(pair)
    return p,pairs


def inspect_zip(path: Path):
    report={'anonymous_id':'HUDLOG-001','scope':'real source-timing metadata replay only',
            'schema_log_sha256':SCHEMA_LOG_SHA256,'segments':[],
            'raw_images_exported':False,'coordinates_exported':False}
    with path.open('rb') as fp:
        report['archive_sha256']=hashlib.file_digest(fp,'sha256').hexdigest()
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>10000:raise ValueError('too many archive entries')
        names=[x for x in z.infolist() if not x.is_dir()]
        if len({x.filename for x in names})!=len(names):raise ValueError('duplicate ZIP member names')
        formats=Counter(Path(x.filename).name for x in names)
        report['media_counts']={k:formats[k] for k in ('rlog.zst','qlog.zst','qcamera.ts','fcamera.hevc','ecamera.hevc')}
        manifest={}
        manifests=[n for n in names if Path(n.filename).name=='SHA256SUMS']
        if len(manifests)==1:
            if manifests[0].file_size>2_000_000:raise ValueError('oversize checksum manifest')
            for line in z.read(manifests[0]).decode('utf8').splitlines():
                match=re.fullmatch(r'([0-9a-f]{64})\s+\*?(.+)',line)
                if match:manifest[match[2].removeprefix('./')]=match[1]
        checks=[]
        for member in names:
            if member.file_size>1_000_000_000:raise ValueError('oversize archive member')
            with z.open(member) as fp:
                digest=hashlib.file_digest(fp,'sha256').hexdigest()  # ZIP CRC is checked on EOF.
            wanted=manifest.get(member.filename)
            if wanted is None:
                candidates=[v for k,v in manifest.items() if member.filename.endswith('/'+k) or k.endswith('/'+member.filename)]
                wanted=candidates[0] if len(candidates)==1 else None
            if wanted is not None and wanted!=digest:raise ValueError('archive member checksum mismatch')
            checks.append((member,digest,wanted==digest))
        report['zip_crc_pass']=True
        report['checksum_entries_matched']=sum(match for _,_,match in checks)
        logs=[c for c in checks if Path(c[0].filename).name=='rlog.zst']
        if not logs:raise ValueError('archive contains no rlog.zst')
        def order(row):
            match=re.search(r'(\d+)/rlog\.zst$',row[0].filename)
            return (int(match[1]) if match else 0,row[0].filename)
        for i,(member,digest,matched) in enumerate(sorted(logs,key=order)):
            if not matched:raise ValueError('rlog lacks verified SHA256 manifest entry')
            counts=Counter();rows=[];source=set();cal=Counter();wide_cal=0;models=[];speed=[]
            envelopes=total_bytes=0;inline_images=Counter()
            with tempfile.TemporaryFile() as compressed:
                with z.open(member) as src:
                    while chunk:=src.read(1024*1024):compressed.write(chunk)
                compressed.seek(0)
                proc=subprocess.Popen(['zstd','-d','-q','-c'],stdin=compressed,
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                try:
                    for msg in messages(proc.stdout):
                        envelopes+=1;total_bytes+=sum(len(x) for x in msg.segs)
                        if envelopes>500_000 or total_bytes>2*1024**3:
                            raise ValueError('per-segment metadata read budget exceeded')
                        r=extract(msg);t=r['type'];counts[t]+=1
                        if t=='initData':
                            commit=r['git_commit'];source.add(commit)
                            if commit not in SUPPORTED_LOG_COMMITS:
                                raise ValueError('unverified log schema commit; inspect schema before adding support')
                        elif t in ('roadCameraState','wideRoadCameraState','roadEncodeIdx','wideRoadEncodeIdx','qRoadEncodeIdx'):
                            rows.append(r)
                            if t in ('roadCameraState','wideRoadCameraState'):
                                frame=msg.root().child(0)
                                image=frame.m.pointer(frame.s,frame.p+frame.dw*8) if frame.pc else None
                                if image is not None:
                                    word,_,_=image
                                    if word&3!=1 or (word>>32)&7!=2:
                                        raise ValueError('unexpected inline image field')
                                    inline_images[t]+=word>>35
                        elif t=='liveCalibration':
                            cal[r['cal_status']]+=1
                            wide_cal+=len(r['wide_rpy'])==3
                        elif t=='modelV2':models.append(r['model_execution']*1000.)
                        elif t=='carState':speed.append(r['v_ego'])
                    if proc.wait()!=0:raise ValueError('zstd failed')
                finally:
                    if proc.poll() is None:proc.kill();proc.wait()
                    proc.stdout.close();proc.stderr.close()
            if not source:raise ValueError('missing initData schema provenance')
            p,pairs=replay_rows(rows);rp,repeated=replay_rows(rows,repeat=True)
            dp,dropped=replay_rows(rows,drop_wide_every=10)
            if len(repeated)!=len(pairs):raise AssertionError('repeat regression')
            camera_rows={t:[r for r in rows if r['type']==t] for t in ('roadCameraState','wideRoadCameraState')}
            road=camera_rows['roadCameraState'];wide=camera_rows['wideRoadCameraState']
            # A missing camera is a reportable condition, not fabricated input.
            r_by_id={r['frame_id']:r for r in road};w_by_id={r['frame_id']:r for r in wide}
            eq=set(r_by_id)&set(w_by_id)
            framespan=(max(r['eof_ns'] for r in road)-min(r['eof_ns'] for r in road))/1e9 if road else 0.
            intervals=[(b['eof_ns']-a['eof_ns'])/1e9 for a,b in zip(road,road[1:])]
            item={'id':f'S{i:03d}','source_commits':sorted(source),'rlog_sha256':digest,
                  'manifest_match':matched,'message_envelopes':sum(counts.values()),
                  'camera_counts':{t:len(v) for t,v in camera_rows.items()},
                  'encode_index_counts':{t:counts[t] for t in ('roadEncodeIdx','wideRoadEncodeIdx','qRoadEncodeIdx')},
                  'inline_image_bytes':{t:inline_images[t] for t in camera_rows},
                  'camera_span_s':framespan,'estimated_recorded_duration_s':framespan+(statistics.median(intervals) if intervals else 0.),
                  'invalid_camera_events':sum(not r['valid'] for r in road+wide),
                  'unique_pairs':len(pairs),'paired_equal_frame_ids':sum(q.road.frame_id==q.wide.frame_id for q in pairs),
                  'unpaired_road':len(road)-len(pairs),'unpaired_wide':len(wide)-len(pairs),
                  'pair_skew_ms':summary([q.skew_ns/1e6 for q in pairs]),
                  'same_id_eof_skew_ms':summary([abs(r_by_id[k]['eof_ns']-w_by_id[k]['eof_ns'])/1e6 for k in eq]),
                  'same_id_sof_skew_ms':summary([abs(r_by_id[k]['sof_ns']-w_by_id[k]['sof_ns'])/1e6 for k in eq]),
                  'source_event_after_eof_ms':{t:summary([(r['event_ns']-r['eof_ns'])/1e6 for r in v]) for t,v in camera_rows.items()},
                  'calibration_status_counts':dict(cal),'wide_rotation_records':wide_cal,
                  'model_execution_ms':summary(models),'v_ego_mps_minmax':[min(speed),max(speed)] if speed else None,
                  'pairer_counts':dict(p.counts),
                  'injection_repeated_offer':{'synthetic':True,'pairs':len(repeated),'duplicate_rejections':rp.counts['duplicate_frame']},
                  'injection_drop_every_10th_wide':{'synthetic':True,'pairs':len(dropped),'pairer_counts':dict(dp.counts)}}
            report['segments'].append(item)
            print(item['id'],'ROAD',len(road),'WIDE',len(wide),'PAIRS',len(pairs),'HASH_PASS',flush=True)
    report['totals']={'message_envelopes':sum(s['message_envelopes'] for s in report['segments']),
                      'unique_pairs':sum(s['unique_pairs'] for s in report['segments']),
                      'segments':len(report['segments']),
                      'recorded_camera_duration_s':sum(s['estimated_recorded_duration_s'] for s in report['segments']),
                      'max_skew_ms':max((s['pair_skew_ms']['max'] for s in report['segments'] if s['pair_skew_ms']),default=None)}
    report['limitations']=['No video pixels are used by this timing-only tool',
        'No dual-image inference, cross-camera object identity or metric depth validation',
        'Event timestamps do not measure C4-to-Mac or JetLink concurrent-load latency',
        'Selected segments are not assumed contiguous; pairer starts a new session per segment',
        'Repeated-offer and removed-WIDE cases are synthetic faults on real recorded timing',
        'Envelope reader decodes allowlisted fields only, not every payload in each event']
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    if args.out.exists():parser.error('output exists; will not overwrite')
    result=inspect_zip(args.archive)
    with args.out.open('x',encoding='utf8') as fp:json.dump(result,fp,indent=2,ensure_ascii=False,allow_nan=False)


if __name__=='__main__':main()
