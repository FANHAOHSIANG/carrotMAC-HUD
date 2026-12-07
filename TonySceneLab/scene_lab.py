"""Loopback-only external HUD lab. No controls, no changes to Jetlink or native HUD."""
import argparse
import base64
import json
import math
import os
import struct
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE=Path(__file__).resolve().parent
CACHE=Path(os.environ.get('CARROT_HUD_DIR',Path.home()/'Library/Caches/io.zoompilot.jetlink/carrot-hud'))
KINDS={'car','van','truck','bus','motorcycle','bicycle','person'}
def num(x):
    return type(x) in (int,float) and abs(x)<=1e100 and math.isfinite(x)
def fresh(age,receipt,limit):
    return num(age) and num(receipt) and 0<=age and 0<=receipt and age+receipt<limit
def pair_evidence(cameras, accepted, sent, receipt):
    """Diagnostic only; a timestamp match does not establish spatial alignment."""
    result={'status':'waiting','skew_ms':None,'frames':{}}
    if not isinstance(cameras,dict) or not num(sent) or not num(receipt):
        return result
    stamps={}
    for name in ('road','wide'):
        frame=cameras.get(name)
        if name not in accepted or not isinstance(frame,dict):
            continue
        stamp=frame.get('capture_time')
        fid=frame.get('frame')
        if not num(stamp) or type(fid) is not int or not 0<=fid<2**32 or not fresh(sent-stamp,receipt,.4):
            continue
        stamps[name]=stamp
        result['frames'][name]=fid
    if len(stamps)==2:
        skew=abs(stamps['road']-stamps['wide'])
        result['skew_ms']=round(skew*1000,3)
        result['status']='timestamp_match' if skew<=.05 else 'skewed'
    elif len(stamps)==1:
        result['status']='single_camera'
    return result
def view(raw,receipt,mode='live'):
    result={'mode':mode,'objects':[],'cells':[],'junction':[],'unplaced':{},'sources':{},'detectorBackends':{},'objects_status':'waiting','cells_status':'waiting','objects_ttl':0,'cells_ttl':0,'cameras':{},'camera_pair':{'status':'waiting','skew_ms':None,'frames':{}}}
    if not isinstance(raw,dict) or raw.get('version')!=1:
        return result
    if fresh(raw.get('objects_age'),receipt,.65):
        result['objects_status']='fresh'
        result['objects_ttl']=.65-raw['objects_age']-receipt
        for row in (raw.get('objects') if isinstance(raw.get('objects'),list) else [])[:24]:
            if not isinstance(row,list) or len(row) not in (3,4):
                continue
            k,d,y,*tail=row
            h=tail[0] if tail else None
            if isinstance(k,str) and k in KINDS and num(d) and num(y) and 1<=d<=65 and abs(y)<=18 and (h is None or num(h) and abs(h)<=math.pi*2):
                result['objects'].append([k,d,y,h])
        for key in ('sources','detectorBackends','unplaced'):
            metadata=raw.get(key)
            if not isinstance(metadata,dict):
                continue
            if key=='sources':
                result[key]={k:v for k,v in metadata.items() if k in ('road','wide') and isinstance(v,list) and len(v)==2 and all(num(n) for n in v)}
            elif key=='detectorBackends':
                result[key]={k:v for k,v in metadata.items() if k in ('road','wide') and v in ('cpu','chestnut')}
            else:
                result[key]={k:v for k,v in metadata.items() if k in KINDS and type(v) is int and 0<v<=24}
        for line in (raw.get('junction') if isinstance(raw.get('junction'),list) else [])[:8]:
            if isinstance(line,list) and 2<=len(line)<=16 and all(isinstance(pt,list) and len(pt)==2 and all(num(n) for n in pt) and abs(pt[0])<75 and abs(pt[1])<110 for pt in line):
                result['junction'].append(line)
    if fresh(raw.get('cells_age'),receipt,.9):
        result['cells_status']='fresh'
        result['cells_ttl']=.9-raw['cells_age']-receipt
        for row in (raw.get('cells') if isinstance(raw.get('cells'),list) else [])[:96]:
            if isinstance(row,list) and len(row)==3 and all(num(n) for n in row) and 2<=row[0]<=45.5 and abs(row[1])<=17.5 and 1<=row[2]<=6:
                result['cells'].append(row)
    return result
def read_live(path,now):
    try:
        with path.open('rb') as f:
            data=f.read(96*1024+9)
        if not 8<len(data)<=96*1024+8:
            return view(None,0)
        received,=struct.unpack_from('<d',data)
        receipt=now-received
        if not 0<=receipt<.5:
            return view(None,0)
        packet=json.loads(data[8:])
        if not isinstance(packet,dict) or packet.get('version')!=1:
            return view(None,0)
        result=view(packet.get('tony_scene_v1'),receipt)
        cameras=packet.get('cameras')
        sent=packet.get('sent')
        if isinstance(cameras,dict) and num(sent):
            for name in ('road','wide'):
                frame=cameras.get(name)
                if not isinstance(frame,dict):
                    continue
                stamp=frame.get('capture_time',frame.get('time'))
                jpeg=frame.get('jpeg')
                if num(stamp) and fresh(sent-stamp,receipt,.4) and isinstance(jpeg,str) and len(jpeg)<=28000:
                    try:
                        decoded=base64.b64decode(jpeg,validate=True)
                    except ValueError:
                        continue
                    if decoded.startswith(b'\xff\xd8') and decoded.endswith(b'\xff\xd9'):
                        result['cameras'][name]=jpeg
        result['camera_pair']=pair_evidence(cameras,result['cameras'],sent,receipt)
        return result
    except (OSError,ValueError,TypeError,struct.error):
        return view(None,0)
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',type=int,default=8769)
    ap.add_argument('--snapshot',type=Path,default=CACHE/'snapshot.packet')
    ap.add_argument('--replay',type=Path,help='Explicit static offline scene packet; always labeled replay')
    args=ap.parse_args()
    replay=None
    if args.replay:
        with args.replay.open('rb') as f:
            raw=f.read(32769)
        if len(raw)>32768:
            ap.error('Replay file too large')
        replay=json.loads(raw)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=='/':
                data=(HERE/'index.html').read_bytes(); kind='text/html; charset=utf-8'
            elif self.path=='/api/scene':
                state=view(replay,0,'replay') if args.replay else read_live(args.snapshot,time.time())
                data=json.dumps(state,allow_nan=False).encode(); kind='application/json'
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type',kind)
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):
                pass
        def log_message(self,*_):
            pass
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'External HUD lab: http://127.0.0.1:{args.port} ({ "REPLAY" if args.replay else "LIVE READ ONLY" })',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
if __name__=='__main__':
    main()
