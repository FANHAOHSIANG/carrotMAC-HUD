"""Project only the telemetry needed for the IONIQ 5 offline diagnostic page."""
import base64
import json
import math
from pathlib import Path
import struct

import capnp

WIRE = capnp.load(str(Path(__file__).with_name("radar.capnp").resolve()))
FRAMES = capnp._ListSchema(WIRE.Frame)
IDS = {0x165: 24, 0x16A: 32, 0x1BA: 24, 0x1E5: 16}
KINDS = {"carState": 21, "liveTracks": 129}
SEEN = frozenset("""
00000000000000 00000000030000 00000000040000 00000000080000 00000000090000
0003000000cc00 00080000000401 00100000000802 00001000002020 00000001001040
00000002002080 00000012002080 000000130030c0 0000001b0030c0
""".split())


def frame(bus, addr, b):
    if bus != 0 or addr not in IDS or len(b) != IDS[addr]:
        return None
    row = {"hex": b.hex()}
    if addr == 0x165:
        # Candidate groups only. No physical sensor numbering or distance scale.
        if b[3] in (0x48, 0x49, 0x4b) and b[4:11].hex() in SEEN:
            row["groups"] = [b[5] & 7, (b[5] >> 3) & 7, (b[6] >> 3) & 7, b[7] & 7, (b[7] >> 3) & 7]
            row["pulse"] = b[8] == 3
    elif addr == 0x1BA:
        row["blind"] = [code if code < 3 and bool(code) == bool(b[5+i] & 126)
                        and not b[17] & mask else None
                        for i, (code, mask) in enumerate(((b[3] >> 6, 4), (b[4] & 3, 32)))]
    elif addr == 0x1E5:
        row["reverseBit"] = b[3] & 1
    return row


def decode(event):
    if not event.valid:
        return
    if event.kind == 4:
        for f in event.payload.as_list(FRAMES):
            if f.src == 0 and f.address in IDS:
                data = frame(f.src, f.address, bytes(f.dat))
                if data:
                    yield f"{f.address:03X}", data
    elif event.kind == 21:
        c = event.payload.as_struct(WIRE.Car)
        if not math.isfinite(c.speed) or not math.isfinite(c.steering):
            return
        oem = bool(c.flags & (1 << 30))
        data = {"gear": {1:"P", 2:"D", 3:"N", 4:"R"}.get(c.gear, "?"),
                "kph": round(c.speed * 3.6, 2), "steer": round(c.steering, 1),
                "oem": oem, "blind": [(c.flags >> n) & 1 for n in ((26,27) if oem else (0,1))]}
        rear = [c.leftRearLongDist, c.rightRearLongDist, c.leftRearLatDist, c.rightRearLatDist]
        if any(rear) and all(math.isfinite(x) for x in rear):
            data["rearRaw"] = rear
        yield "carState", data
    elif event.kind == 129:
        tracks = event.payload.as_struct(WIRE.Tracks)
        f = tracks.faults
        fault = f.canError or f.radarFault or f.wrongConfig or f.unavailable
        points = []
        # displayPoints can include corners omitted by the planning point list.
        for group, items in (("track", tracks.points), ("display", tracks.display)):
            for p in items:
                if len(points) >= 128:
                    break
                if p.measured and all(math.isfinite(v) for v in (p.x, p.y, p.v)):
                    points.append([p.source, str(p.id), round(p.x, 3), round(p.y, 3), round(p.v, 3), group])
        yield "liveTracks", {"points": points, "fault": fault, "flip": tracks.flipped}


def snapshot(data, now):
    if len(data) < 10 or len(data) > 524296:
        raise ValueError("packet size")
    stamp, = struct.unpack_from("<d", data)
    if not 0 <= now-stamp < .5:
        return []
    obj = json.loads(data[8:])
    if obj["version"] != 1 or not math.isfinite(obj["sent"]):
        return []
    rows = []
    for key, kind in KINDS.items():
        if not (obj["valid"].get(key) is True and obj["alive"].get(key) is True):
            continue
        if not 0 <= obj["sent"] - obj["received"].get(key, -1) < .5:
            continue
        with WIRE.Event.from_bytes(base64.b64decode(obj["events"][key], validate=True)) as event:
            if event.kind == kind and event.ns == obj["mono"].get(key) and event.ns:
                rows.extend((event.ns, name, value) for name, value in decode(event))
    return sorted(rows, key=lambda r: r[0])


def complete_prefix(raw):
    """End of the last whole Cap'n Proto message. Never resync past damaged data."""
    pos = 0
    while pos + 8 <= len(raw):
        n = struct.unpack_from("<I", raw, pos)[0] + 1
        if n >= 512:
            raise ValueError("invalid segment count")
        # Size table is padded to a whole 64-bit word.
        data = pos + ((n + 2) // 2) * 8
        if data > len(raw):
            break
        end = data + 8 * sum(struct.unpack_from(f"<{n}I", raw, pos+4))
        if end > len(raw):
            break
        pos = end
    if not pos:
        raise ValueError("no complete messages")
    return pos


def recorded(path):
    """Bound decompressed input. Read only local user-selected rlog segments."""
    import zstandard
    limit = 384 * 1024 * 1024
    with path.open("rb") as fp:
        with zstandard.ZstdDecompressor(max_window_size=128 * 1024 * 1024).stream_reader(fp) as stream:
            raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError("rlog segment too large")
    end = complete_prefix(raw)
    tail = len(raw)-end
    raw = raw[:end]
    last = None
    for event in WIRE.Event.read_multiple_bytes(raw):
        if event.kind in (4, 21, 129):
            for key, value in decode(event):
                last = event.ns
                yield last, key, value
    if tail and last is not None:
        yield last, "incomplete", {"discardedBytes": tail}
