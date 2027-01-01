"""Mac Vision side-window inference. Never save or display received images."""
import hashlib
import json
from pathlib import Path
import socket
import struct
import time

from dm_wire import SIZE, RESULT, local, receive, seal

SHA = '00247ede5159dff9a0768c171095711d40f1ee109ac7b5e24adce344fe4ba6f9'


class Engine:
    def __init__(self, path):
        import onnxruntime as ort
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != SHA:
            raise ValueError('V-ASM checksum')
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry('session.intra_op.allow_spinning','0')
        self.net = ort.InferenceSession(raw, sess_options=opts, providers=['CPUExecutionProvider'])
        self.name = self.net.get_inputs()[0].name
        self.predict(bytes(SIZE))

    def predict(self, raw):
        import numpy as np
        images = np.frombuffer(raw,np.uint8).reshape(2,256,352,3)
        scores = []
        for image in images:
            inp = (image.astype(np.float32)/255.).transpose(2,0,1)[None]
            out = self.net.run(None,{self.name:inp})[0]
            if out.shape != (1,299,6) or not np.isfinite(out).all():
                raise ValueError('invalid V-ASM output')
            scores.append(float(out[0,np.rint(out[0,:,5])==0,4].max(initial=0.)))
        return scores


def offer(cache):
    data = (cache/'snapshot.packet').read_bytes()
    if not 0 <= time.time()-struct.unpack_from('<d',data)[0] < .6:
        return None
    packet = json.loads(data[8:])
    item = packet.get('dmCompute')
    if not isinstance(item,list) or len(item)!=3:
        return None
    ip,port,key = item
    if (ip != packet.get('vehicle_network_address') or not local(ip) or
            type(port)!=int or not 1024<=port<=65535 or len(bytes.fromhex(key))!=32):
        return None
    return ip,port,bytes.fromhex(key)


def service(sock, key, engine, connected):
    sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    challenge = receive(sock,key,b'hello',16,time.monotonic()+1.2)
    sock.sendall(seal(key,b'ready'+challenge,b''))
    seq = 0
    while connected():
        seq += 1
        ident = challenge + seq.to_bytes(8,'big')
        raw = receive(sock,key,b'image'+ident,SIZE,time.monotonic()+1.)
        start = time.monotonic()
        a,b = engine.predict(raw)
        ms = (time.monotonic()-start)*1000
        del raw
        sock.settimeout(.08)
        sock.sendall(seal(key,b'result'+ident,RESULT.pack(a,b,ms)))


def run(cache):
    engine = None
    while True:
        try:
            target = offer(cache)
            if target:
                if engine is None:
                    engine = Engine(Path('v_asm_model.onnx'))
                ip,port,key = target
                with socket.create_connection((ip,port),timeout=.6) as sock:
                    service(sock,key,engine,lambda: offer(cache)==target)
        except Exception:
            # Optional worker. Losing the host/connection causes C4 local fallback.
            time.sleep(.6)
        time.sleep(.4)
