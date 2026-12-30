"""Synthetic-only checks. Optional model test uses preinstalled, hash-pinned weights."""
import base64
from importlib.util import find_spec
import json
import math
from pathlib import Path
import secrets
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase, TestCase, skipUnless
from unittest.mock import AsyncMock, patch

import sr_accel as sr


def detection(label=3, score=.83, coords=(.3, .25, .5, .65)):
    return NS(cls=NS(item=lambda: label), conf=NS(item=lambda: score), xyxyn=[NS(tolist=lambda: coords)])


class DetectorTests(TestCase):
    def test_clips_and_rejects(self):
        rows = sr.boxes(NS(names=sr.CLASSES, boxes=[
            detection(), detection(0, .82, (-.02, .1, 1.03, .66577)),
            detection(7, .349), detection(8), detection(2, math.nan),
            detection(5, .9, (.5, .1, .3, .5)), detection(1, .7, (.1, math.inf, .4, .5))]))
        self.assertEqual(rows, [["motorcycle", .3, .25, .2, .4, .83], ["person", 0., .1, 1., .5658, .82]])

    def test_wire_budget(self):
        rows = sr.boxes(NS(names=sr.CLASSES, boxes=[detection(3, .9999, (.1111, .2222, .4444, .7777))] * 50))
        result = dict(road=rows, wide=rows, ticket="x"*128)
        self.assertEqual(len(rows), 20)
        self.assertLess(len(sr.compact(dict(op="macVision116", result=result, ready=True, id=123456789))), 4096)

    def test_local_only(self):
        self.assertEqual(sr.address("192.168.10.5"), "http://192.168.10.5:7000")
        for host in ("", "0.0.0.0", "example.org", "255.255.255.255", "8.8.8.8", "127.0.0.1:8080"):
            with self.assertRaises(ValueError):
                sr.address(host)

    def test_bad_model_never_loaded(self):
        with self.assertRaises(ValueError):
            sr.YoloPair(Path(__file__))

    @skipUnless(find_spec("cv2") and find_spec("PIL"), "requires Mac Vision dependencies")
    def test_jpeg_dimensions(self):
        import cv2
        import numpy as np

        def frame(width):
            return base64.b64encode(cv2.imencode(".jpg", np.zeros((360, width, 3), dtype=np.uint8))[1]).decode()
        self.assertEqual(sr.decode(frame(640)).shape, (360, 640, 3))
        with self.assertRaises(ValueError):
            sr.decode(frame(641))

    @skipUnless(sr.WEIGHTS.exists(), "requires local YOLO11n")
    def test_local_model_both_lenses(self):
        import cv2
        import numpy as np
        detector = sr.YoloPair()
        image = np.zeros((360, 640, 3), dtype=np.uint8)
        data = base64.b64encode(cv2.imencode(".jpg", image)[1]).decode()
        for i in range(2):
            self.assertEqual(detector(dict(ticket=str(i), road=data, wide=data)), dict(ticket=str(i), road=[], wide=[]))
        self.assertIsNone(detector.model.predictor.dataset)
        self.assertIsNone(detector.model.predictor.batch)
        self.assertIsNone(detector.model.predictor.results)


class WorkerTests(IsolatedAsyncioTestCase):
    async def test_stale_and_busy_results_discarded(self):
        for elapsed, pressure, expected in ((.08, False, True), (.34, False, False), (.08, True, False)):
            now, polls = [0.], []
            result = dict(ticket="abc", road=[], wide=[])

            async def poll(**kwargs):
                polls.append(kwargs)
                if len(polls) == 2:
                    raise EOFError
                return dict(macState="warming", pair={"ticket": "abc"})

            def predict(pair):
                self.assertEqual(pair["ticket"], result["ticket"])
                now[0] += elapsed
                return result

            with self.assertRaises(EOFError):
                await sr.serve(NS(poll=poll), predict, pressure=lambda: bool(polls) and pressure, clock=lambda: now[0])
            self.assertEqual(polls, [dict(result=None, ready=True),
                                     dict(result=result if expected else None, ready=expected)])

    async def test_idle_no_inference(self):
        client = NS(poll=AsyncMock(side_effect=[dict(macState="idle"), EOFError]))
        with patch("sr_accel.asyncio.sleep", new_callable=AsyncMock) as wait, self.assertRaises(EOFError):
            await sr.serve(client, lambda _: self.fail("idle camera inference"), lambda: False)
        wait.assert_awaited_once_with(.8)

    @skipUnless(find_spec("cryptography"), "requires optional SR dependencies")
    async def test_authenticated_poll_and_no_replay(self):
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key, challenge = secrets.token_bytes(16), secrets.token_hex(16)
        cipher = AESGCM(key)
        calls = []

        async def send(data):
            calls.append(data)

        async def receive(timeout):
            if not calls:
                return challenge
            prefix = f"sr110/{challenge}/{calls[0]}/"
            data = base64.b64decode(calls[1])
            request = json.loads(cipher.decrypt(data[:12], data[12:], (prefix+"c/1").encode()))
            self.assertEqual(request, dict(id=1, op="macVision116", ready=True))
            response = sr.compact(dict(id=1, macState="active"))
            iv = secrets.token_bytes(12)
            return base64.b64encode(iv + cipher.encrypt(iv, response, (prefix+"s/1").encode())).decode()

        ws = NS(protocol=sr.PROTOCOL, receive_str=receive, send_str=send, close=AsyncMock())
        session = NS(ws_connect=AsyncMock(return_value=ws))
        async with sr.SRClient(session, "http://127.0.0.1", key) as client:
            self.assertEqual((await client.poll())["macState"], "active")
            with self.assertRaises(InvalidTag):
                await client.poll()
        ws.close.assert_awaited_once()
