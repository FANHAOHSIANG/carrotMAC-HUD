"""Local transport smoke test. No camera, model or JetLink required."""
import json
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest

from dm_wire import seal, receive, RESULT, SIZE
from dm_worker import offer, service


class FakeModel:
    def predict(self, raw):
        assert len(raw) == SIZE
        return .9, .2


class TestDM(unittest.TestCase):
    def test_requires_fresh_matched_offer(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            ip = '192.168.1.2'
            for owner,stamp,ok in [(ip,time.time()-1,False),('192.168.1.3',time.time(),False),(ip,time.time(),True)]:
                record = dict(vehicle_network_address=owner, dmCompute=[ip,45000,'a1'*32])
                (root/'snapshot.packet').write_bytes(struct.pack('<d',stamp)+json.dumps(record).encode())
                self.assertEqual(bool(offer(root)),ok)

    def test_single_reply(self):
        try:
            seal(bytes(32),b"test",b"")
        except ImportError:
            self.skipTest("Requires the Mac Vision AES-GCM dependency")
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen(1)
            key = bytes(range(32))
            with socket.create_connection(listener.getsockname()) as client, listener.accept()[0] as server:
                hello = bytes(range(16))
                active = iter([True,False])
                thread = threading.Thread(target=service,args=(client,key,FakeModel(),lambda:next(active)))
                thread.start()
                server.sendall(seal(key,b'hello',hello))
                receive(server,key,b'ready'+hello,0,time.monotonic()+2)
                ident = hello+(1).to_bytes(8,'big')
                server.sendall(seal(key,b'image'+ident,bytes(SIZE)))
                a,b,ms = RESULT.unpack(receive(server,key,b'result'+ident,RESULT.size,time.monotonic()+2))
                thread.join(1)
                self.assertFalse(thread.is_alive())
                self.assertAlmostEqual(a,.9)
                self.assertAlmostEqual(b,.2)
                self.assertGreaterEqual(ms,0)
