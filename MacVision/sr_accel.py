"""Opt-in SR dual-lens display worker. No HUD cache, telemetry or vehicle commands."""
import argparse
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import secrets
import time

PROTOCOL = "carrot-srmac116"
STATE = Path.home() / "Library/Application Support/CarrotMacVision"
WEIGHTS = STATE / "yolo11n.pt"
PRIVATE_WEIGHTS = STATE / "sr-model/yolo11n.pt"
WEIGHTS_SHA256 = "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"
CLASSES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
KEY_ID = ("CarrotMacVision.SR", "mac116")
TOKEN = re.compile("[a-f0-9]{32}")


def address(host):
    ip = ipaddress.IPv4Address(host)
    if not (ip.is_private or ip.is_link_local) or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        raise ValueError("local C4 address required")
    return f"http://{ip}:7000"


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()


async def pair(session, base, show_code):
    """Use the C4 approval dialog with an independent, Mac-only key domain."""
    from cryptography.hazmat.primitives import hashes, serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    async def request(**fields):
        async with session.post(base + "/api/sr111/pair", headers={"X-SR-Pair": "111"},
                                json=dict(role="mac116", **fields), allow_redirects=False) as response:
            if response.status != 200 or not 0 < (response.content_length or 0) <= 1024:
                raise ValueError("pairing unavailable")
            data = await response.json()
            if not isinstance(data, dict):
                raise ValueError("invalid response")
            return data

    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(ser.Encoding.DER, ser.PublicFormat.SubjectPublicKeyInfo)
    start = await request(op="start", public=base64.b64encode(public).decode())
    if start.get("state") != "compare" or not TOKEN.fullmatch(start["id"]):
        raise ValueError("pairing unavailable")
    token = start["id"]
    raw = base64.b64decode(start["public"], validate=True)
    peer = ser.load_der_public_key(raw)
    if len(raw) != 91 or not isinstance(peer, ec.EllipticCurvePublicKey) or not isinstance(peer.curve, ec.SECP256R1):
        raise ValueError("invalid pairing key")
    secret = HKDF(algorithm=hashes.SHA256(), length=32, salt=hashlib.sha256(public + raw).digest(),
                  info=b"CarrotBridge/SR111/mac116").derive(private.exchange(ec.ECDH(), peer))

    def proof(label):
        return hmac.digest(secret[16:], label.encode(), "sha256").hex()

    show_code(str(int(proof("display")[:8], 16) % 100000000).zfill(8))
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        reply = await request(op="check", id=token, proof=proof("check/" + token))
        if reply.get("state") == "allowed" and hmac.compare_digest(reply["proof"], proof("allowed/" + token)):
            return secret[:16]
        if reply.get("state") != "pending":
            break
        await asyncio.sleep(.35)
    raise ValueError("pairing not approved")


class SRClient:
    """One in-flight request on the dedicated encrypted subprotocol. No resends."""
    def __init__(self, session, base, key):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if len(key) != 16:
            raise ValueError("invalid key")
        self.session, self.base = session, base
        self.cipher, self.serial = AESGCM(key), 0

    async def __aenter__(self):
        self.ws = await self.session.ws_connect(self.base + "/ws/sr110", origin="http://localhost",
                                                protocols=(PROTOCOL,), max_msg_size=400 * 1024)
        try:
            challenge = await self.ws.receive_str(timeout=3)
            if self.ws.protocol != PROTOCOL or not TOKEN.fullmatch(challenge):
                raise ValueError("wrong channel")
            client = secrets.token_hex(16)
            await self.ws.send_str(client)
            self.prefix = f"sr110/{challenge}/{client}/"
            self.serial = 0
            return self
        except BaseException:
            await self.ws.close()
            raise

    async def __aexit__(self, *args):
        await self.ws.close()

    async def poll(self, result=None, ready=True):
        self.serial += 1
        query = dict(id=self.serial, op="macVision116", ready=ready)
        if result is not None and ready:
            query["result"] = result
        raw = compact(query)
        if len(raw) > 4096:
            raise ValueError("oversize result")
        iv = secrets.token_bytes(12)
        request = iv + self.cipher.encrypt(iv, raw, f"{self.prefix}c/{self.serial}".encode())
        await self.ws.send_str(base64.b64encode(request).decode())
        frame = base64.b64decode(await self.ws.receive_str(timeout=2), validate=True)
        reply = json.loads(self.cipher.decrypt(frame[:12], frame[12:], f"{self.prefix}s/{self.serial}".encode()))
        if (not isinstance(reply, dict) or type(reply.get("id")) is not int or reply["id"] != self.serial or
                reply.get("macState") not in ("idle", "warming", "active", "busy", "stale", "waiting", "off", "unavailable")):
            raise ValueError("unrecognized response")
        return reply


def boxes(result):
    """YOLO's xyxyn includes both corners. Quantize the edges before computing extents."""
    rows = []
    for box in result.boxes:
        label = int(box.cls.item())
        score = float(box.conf.item())
        coords = box.xyxyn[0].tolist()
        if (label not in CLASSES or result.names[label] != CLASSES[label] or not .35 <= score <= 1 or
                not all(math.isfinite(x) for x in coords)):
            continue
        x, y, right, bottom = (min(10000, max(0, round(x * 10000))) for x in coords)
        if right > x and bottom > y:
            rows.append([CLASSES[label], x/10000, y/10000, (right-x)/10000, (bottom-y)/10000, round(score, 4)])
    return sorted(rows, key=lambda row: -row[-1])[:20]


def decode(data):
    import cv2
    import numpy as np
    from io import BytesIO
    from PIL import Image
    raw = base64.b64decode(data, validate=True)
    if len(raw) > 100 * 1024:
        raise ValueError("oversize frame")
    with Image.open(BytesIO(raw), formats=["JPEG"]) as header:
        w, h = header.size
        if max(w, h) > 640 or min(w, h) < 16:
            raise ValueError("unexpected dimensions")
    image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None or image.shape != (h, w, 3):
        raise ValueError("invalid frame")
    return image


class YoloPair:
    def __init__(self, weights=WEIGHTS):
        if weights.stat().st_size > 6_000_000 or hashlib.sha256(weights.read_bytes()).hexdigest() != WEIGHTS_SHA256:
            raise ValueError("unrecognized local YOLO11n weights")
        os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", YOLO_VERBOSE="false",
                          VECLIB_MAXIMUM_THREADS="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        import cv2
        import numpy as np
        import torch
        from ultralytics import YOLO
        from ultralytics.utils import torch_utils
        cv2.setNumThreads(1)
        torch.set_num_interop_threads(1)
        torch.set_num_threads(1)
        # The Ultralytics CPU device selector otherwise restores its own thread count.
        torch_utils.NUM_THREADS = 1
        self.model = YOLO(str(weights))
        self.size = 416
        self.predict([np.zeros((360, 640, 3), dtype=np.uint8) for _ in range(2)])
        torch.set_num_threads(1)

    def predict(self, images):
        try:
            road, wide = self.model.predict(images, device="cpu", verbose=False, imgsz=self.size, rect=True,
                                            classes=list(CLASSES), conf=.35, max_det=20, save=False,
                                            save_txt=False, save_crop=False, show=False)
            return boxes(road), boxes(wide)
        finally:
            # A cached predictor otherwise keeps the most recent camera pair while idle.
            predictor = self.model.predictor
            if predictor is not None:
                predictor.results = predictor.batch = predictor.dataset = None

    def __call__(self, pair):
        if not isinstance(pair["ticket"], str) or not 0 < len(pair["ticket"]) <= 128:
            raise ValueError("invalid ticket")
        start = time.monotonic()
        road, wide = self.predict([decode(pair["road"]), decode(pair["wide"])])
        # Keep subsequent pairs lighter for this run instead of chasing a deadline.
        if time.monotonic() - start > .20:
            self.size = 320
        return dict(ticket=pair["ticket"], road=road, wide=wide)


def overloaded():
    import psutil
    return psutil.virtual_memory().available < 1024**3 or psutil.cpu_percent() >= 85


async def serve(client, model, pressure=overloaded, clock=time.monotonic):
    """The C4 applies its own exposure-age limit on top of this local round-trip budget."""
    result, state, resume = None, None, 0.
    while True:
        started = clock()
        if pressure():
            resume = started + 1.
        ready = started >= resume
        response = await client.poll(result=result if ready else None, ready=ready)
        result = None
        current = response["macState"] if ready else "busy"
        if current != state:
            state = current
            print("SR", state, flush=True)
        if not ready or "pair" not in response:
            response.clear()
            await asyncio.sleep(.05 if current in ("warming", "active", "waiting") else .8)
            continue
        if clock() - started < .25:
            result = model(response.pop("pair"))
        if clock() - started >= .32:
            result, resume = None, clock() + 1.


async def run(args):
    import aiohttp
    from cryptography.exceptions import InvalidTag
    from keyring.backends.macOS import Keyring

    keychain = Keyring()
    stored = keychain.get_password(*KEY_ID)
    if args.forget:
        if stored:
            keychain.delete_password(*KEY_ID)
        print("已移除這台 Mac 的配對資料。")
        return

    async def reject_redirect(*_):
        raise ValueError("unexpected redirect")

    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4), trace_configs=[trace],
                                     cookie_jar=aiohttp.DummyCookieJar()) as session:
        if not stored and args.background:
            return
        if not stored or args.pair:
            if input("請先停妥車輛。要配對 C4，請輸入 PAIR 後按 Enter：").strip() != "PAIR":
                raise SystemExit("已取消配對。")
            host = input("C4 的區域網路 IPv4 位址：").strip()
            key = await pair(session, address(host), lambda code: print(
                "請核對 C4 的 Mac 配對碼，完全相同才在 C4 上允許。", code, flush=True))
            keychain.set_password(*KEY_ID, json.dumps([host, key.hex()]))
            print("Mac 已配對。")
        else:
            host, encoded = json.loads(stored)
            key = bytes.fromhex(encoded)
        base = address(host)
        if args.prepare_key:
            return
        print("準備本機 YOLO11n，按 Control-C 可停止。")
        detector = YoloPair(PRIVATE_WEIGHTS if PRIVATE_WEIGHTS.is_file() else WEIGHTS)
        delay = 1
        while True:
            started = time.monotonic()
            try:
                async with SRClient(session, base, key) as client:
                    await serve(client, detector)
            except (aiohttp.ClientError, OSError, asyncio.TimeoutError, TypeError, InvalidTag, ValueError):
                print("暫停 Mac 辨識，等待 C4，請確認分支版本、區網位址和配對。", flush=True)
                if time.monotonic() - started >= 15:
                    delay = 1
                await asyncio.sleep(delay)
                delay = min(12, delay * 2)


def main():
    import fcntl
    parser = argparse.ArgumentParser(description="Mac 雙鏡頭 SR 顯示辨識")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pair", action="store_true", help="手動重新配對 C4")
    group.add_argument("--forget", action="store_true", help="清除 Mac 鑰匙圈的配對資料")
    group.add_argument("--prepare-key", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    with (STATE / "sr-accel.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("這台 Mac 已有 SR 辨識程序。") from None
        asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        raise SystemExit(f"SR 已停止（{type(error).__name__}）。請檢查配對、鑰匙圈及本機模型。") from None
