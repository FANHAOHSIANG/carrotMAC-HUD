"""Mac front-camera recognition worker. All coordinates are image-relative."""
import argparse
import base64
import json
import math
import os
import struct
import time
from pathlib import Path

CACHE = Path(os.environ.get("CARROT_HUD_DIR", Path.home() / "Library/Caches/io.zoompilot.jetlink/carrot-hud"))
KINDS = {"person", "motorcycle", "bicycle", "car", "truck", "bus"}


def frame_identity(frame):
    if not isinstance(frame, dict):
        return None
    frame_id = frame.get("frame")
    captured = "capture_time" in frame
    source_time = frame.get("capture_time" if captured else "time")
    if (type(frame_id) is not int or frame_id < 0 or type(source_time) not in (int, float)
            or not math.isfinite(source_time) or source_time < 0):
        return None
    return frame_id, source_time, "capture" if captured else "preview"


def packet_frame(data, wall_now, *, with_return=False, auxiliary=None):
    received, = struct.unpack_from("<d", data)
    packet = json.loads(data[8:])
    cameras = packet["cameras"]
    low, high = cameras.get("road"), cameras.get("road_hd")
    low_key, high_key = frame_identity(low), frame_identity(high)
    # The C4 creates both JPEGs from the same full ROAD image. Prefer native
    # displayed ROAD preview if a sender presents conflicting capture identities.
    use_hd = high_key is not None and (low is None or high_key == low_key)
    frame, key = (high, high_key) if use_hd else (low, low_key)
    if key is None:
        return None
    age = packet["sent"] - key[1]
    # Both Python processes share Unix time, even with different macOS runtimes.
    receipt_age = wall_now - received
    if not (0 <= receipt_age < .5 and 0 <= age < .4):
        return None
    if auxiliary is not None:
        auxiliary["px_usb"] = packet.get("px_usb")
        params = packet.get("params")
        auxiliary["px_requested"] = isinstance(params, dict) and params.get("ClusterMacPxApp") == "MQ=="
    item = key, received - age, base64.b64decode(frame["jpeg"], validate=True)
    if auxiliary is not None and key == low_key and key[2] == "capture":
        from formosa import wide_frame
        geometry = packet.get("formosa_v2")
        if isinstance(geometry, dict) and geometry.get("road"):
            auxiliary["lens"] = geometry
            auxiliary["pair"] = wide_frame(cameras, key, packet["sent"], geometry)
    if not with_return:
        return item
    reply = None
    if key == low_key and key[2] == "capture" and packet.get("mac_scene_v1"):
        reply = [packet.get("vehicle_network_address"), packet["mac_scene_v1"]]
    return (*item, reply)


def publish_results(cache, key, stamp, scene_objects, frame_objects, reply=None, extra=None):
    # Each file is independently complete. Older HUDs continue reading the
    # smoothed scene list. Camera-view HUDs match unsmoothed coordinates to
    # the C4 frame they actually displayed.
    frame_id, source_time, time_kind = key
    packet = {"version": 2, "camera": "road", "frame_id": frame_id,
              "source_time": source_time, "time_kind": time_kind,
              "stamp": stamp, "objects": frame_objects}
    if extra is not None:
        tmp = cache / f"vision-extra-{os.getpid()}.tmp"
        tmp.write_text(json.dumps([stamp, extra], allow_nan=False))
        tmp.replace(cache / "vision-extra.json")
    if reply is not None:
        # Publish the matching return ticket before the renderer sees the detection.
        try:
            tmp = cache / f"vision-ticket-{os.getpid()}.tmp"
            tmp.write_text(json.dumps([stamp, frame_id, reply]))
            tmp.replace(cache / "vision-ticket.json")
        except OSError:
            pass
    for name, value in (("vision", [stamp, scene_objects]), ("vision-frame", packet)):
        tmp = cache / f"{name}-{os.getpid()}.tmp"
        tmp.write_text(json.dumps(value))
        tmp.replace(cache / f"{name}.json")


def box_iou(a, b):
    """Intersection over union for normalized bottom-center boxes."""
    _, x, y, w, h = a
    _, u, v, bw, bh = b
    iw = max(0., min(x+w/2, u+bw/2) - max(x-w/2, u-bw/2))
    ih = max(0., min(y, v) - max(y-h, v-bh))
    overlap = iw * ih
    union = w*h + bw*bh - overlap
    return overlap / union if union > 0 else 0.


def riding(person, bike):
    _, x, foot, w, h = person
    _, cx, bottom, bw, bh = bike
    return (abs(x-cx) <= .26*bw and w <= 1.15*bw and
            bottom-1.05*bh <= foot <= bottom-.06*bh and
            foot-h < bottom-.8*bh)


class RoadDetections:
    """Use current motorcycle evidence and the immediately preceding ROAD frame."""
    def __init__(self):
        self.stamp = None
        self.bikes = []

    def resolve(self, scored, stamp):
        recent = self.bikes if self.stamp is not None and 0 < stamp-self.stamp < .55 else []
        bikes = []
        for box, score in scored:
            if box[0] != "motorcycle":
                continue
            corroborated = any(box_iou(box, previous) >= .42 for previous in recent)
            if score >= .50 or corroborated:
                bikes.append((box, score, corroborated))
        # Weak isolated detections can establish a match on the next capture.
        self.bikes = [box for box, score in scored if box[0] == "motorcycle" and score >= .35]
        self.stamp = stamp
        riders = [box for box, score in scored if box[0] == "person" and score >= .50]
        output = []
        for box, score in scored:
            kind = box[0]
            if kind == "motorcycle":
                if any(box is bike for bike, _, _ in bikes):
                    output.append(box)
            elif score >= .50:
                if kind == "person":
                    matches = [bike for bike, _, _ in bikes if riding(box, bike)]
                    if len(matches) == 1 and sum(riding(p, matches[0]) for p in riders) == 1:
                        continue
                if kind == "car" and any(stable and strength >= score and box_iou(box, bike) >= .75
                                         for bike, strength, stable in bikes):
                    continue
                output.append(box)
        return output


def detect(model, image, cone=False, road=None, stamp=None, device="cpu"):
    # Fixed-shape cone ONNX uses a square letterbox. Ultralytics maps the
    # boxes back to the original aspect ratio before exposing xywhn.
    classes = [6] if cone else [0, 1, 2, 3, 5, 7]
    result = model.predict(image, device=device, verbose=False, imgsz=640,
                           rect=not cone, classes=classes, conf=.35 if road is not None else .50)[0]
    objects = []
    for box in result.boxes:
        cls = int(box.cls.item())
        kind = "cone" if cone and cls == 6 else result.names[cls]
        if (cone and cls != 6) or (not cone and kind not in KINDS):
            continue
        x, y, w, h = box.xywhn[0].tolist()
        obj = [kind, x, y + h / 2, w, h]
        objects.append((obj, float(box.conf.item())) if road is not None else obj)
    return road.resolve(objects, stamp) if road is not None else objects


def smooth(previous, objects):
    pending = list(previous)
    for obj in objects:
        choices = [(abs(p[1]-obj[1]) + abs(p[2]-obj[2]), i) for i,p in enumerate(pending) if p[0] == obj[0]]
        if choices:
            distance, idx = min(choices)
            if distance < .10:
                prev = pending.pop(idx)
                obj[1:3] = [.7*b + .3*a for a,b in zip(prev[1:3], obj[1:3])]
    return objects


def main():
    import cv2
    import numpy as np
    import onnxruntime as ort
    ort.disable_telemetry_events()
    from ultralytics import YOLO
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, help="Replay locally. Writes annotated MP4 only.")
    parser.add_argument("--output", default="vision-preview.mp4")
    parser.add_argument("--background", action="store_true", help="Run without a preview window")
    args = parser.parse_args()
    log = print
    if args.background:
        import logging
        from logging.handlers import RotatingFileHandler
        logger = logging.getLogger("carrot.vision")
        logger.setLevel(logging.INFO)
        logger.addHandler(RotatingFileHandler("worker.log", maxBytes=262144, backupCount=1, encoding="utf-8"))
        log = logger.info
    if not args.video:
        import fcntl
        CACHE.mkdir(parents=True, exist_ok=True)
        lock = (CACHE / "vision-worker.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if args.background:
                raise SystemExit(75)
            raise SystemExit("Mac Vision 已在執行。如需預覽，請先關閉登入自動啟動。")
    if args.video and args.video.resolve() == Path(args.output).resolve():
        parser.error("Use a separate output file")
    from crosswalk import Crosswalk
    from preview import Preview, hud_feedback
    from formosa import Occupancy, project_wide, settings
    import torch
    import sys
    from vision_options import WebSettings
    from px_budget import VisionBudget
    budget = VisionBudget()
    web = WebSettings()
    cfg = settings()
    if args.video:
        cfg.update(objects=True, dual=False, occupancy=False)
    gpu = cfg["gpu"]
    device = "mps" if gpu and torch.backends.mps.is_available() else "cpu"
    log(f"Mac Vision settings={cfg} YOLO requested={device}")
    crossing = Crosswalk(gpu,log) if cfg["objects"] else None
    road, wide_tracks = RoadDetections(), RoadDetections()
    vehicle = YOLO("yolo11n.pt") if cfg["objects"] else None
    cone = YOLO("cone.onnx", task="detect") if cfg["objects"] else None
    occupancy = None
    if cfg["occupancy"]:
        try:
            occupancy = Occupancy(gpu, log)
        except Exception as exc:
            log(f"3D 佔用停用，請確認研究模型：{exc}")
            from vision_options import STATE, MODEL, verified
            if not verified(STATE/MODEL):
                cfg["occupancy"] = False

    def recognize(img, tracks, capture):
        nonlocal device, vehicle
        try:
            result = detect(vehicle, img, road=tracks, stamp=capture, device=device)
            if device == "mps" and getattr(vehicle.predictor.device,"type",None) != "mps":
                device = "cpu"
                log("YOLO 執行裝置未確認為 MPS，回退 CPU")
            return result
        except Exception as exc:
            if device != "mps":
                raise
            device = "cpu"
            log(f"MPS 失敗，YOLO 回退 CPU：{exc}")
            vehicle = YOLO("yolo11n.pt")
            return detect(vehicle, img, road=tracks, stamp=capture)

    video = cv2.VideoCapture(str(args.video)) if args.video else None
    if video and not video.isOpened():
        raise SystemExit("Cannot open input video")
    preview = Preview(CACHE) if not video and not args.background else None
    fps = 0.
    writer = None
    last_key = None
    previous = []
    last_stamp = 0
    CACHE.mkdir(parents=True, exist_ok=True)
    last_report = time.monotonic()
    processed = detected = 0
    status = "等待 Jetlink 封包"
    log("Mac Vision 已啟動，等待 ROAD 影像")
    try:
        while True:
            if preview:
                preview.show()
                if not preview.running():
                    break
            if not video and time.monotonic() - last_report >= 5:
                log(f"Mac Vision｜近五秒推論 {processed} 幀，含物件 {detected} 幀｜{status}｜{hud_feedback(CACHE)}")
                fps = processed / (time.monotonic() - last_report)
                last_report = time.monotonic()
                processed = detected = 0
            if video:
                ok, image = video.read()
                if not ok:
                    break
                stamp = video.get(cv2.CAP_PROP_POS_FRAMES) / (video.get(cv2.CAP_PROP_FPS) or 20.)
            else:
                try:
                    auxiliary = {}
                    data = (CACHE / "snapshot.packet").read_bytes()
                    # Parked packets typically have no camera frame. Apply before decoding.
                    if web.refresh(data, cfg, log):
                        log("套用 Carrot Web 設定，重新載入 Mac Vision")
                        os.execv(sys.executable, [sys.executable, *sys.argv])
                    item = packet_frame(data, time.time(),
                                        with_return=True, auxiliary=auxiliary)
                    if not item:
                        time.sleep(.25 if args.background else .025)
                        status = "收到過期影格"
                        continue
                    if item[0] == last_key:
                        time.sleep(.015)
                        continue
                    now = time.monotonic()
                    budget.update(auxiliary.get("px_usb"), now, auxiliary.get("px_requested"))
                    schedule = budget.admit(now, bool(vehicle and cfg["dual"] and auxiliary.get("pair")),
                                            bool(occupancy and auxiliary.get("lens")))
                    if schedule is None:
                        time.sleep(.02)
                        continue
                    run_wide, run_surface = schedule
                    last_key, stamp, jpeg, reply = item
                    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                except (KeyError, ValueError, struct.error, OSError, TypeError, AttributeError) as exc:
                    time.sleep(.25 if args.background else .025)
                    status = f"等待 ROAD：{type(exc).__name__} {exc}"
                    continue
                if image is None:
                    continue
                if stamp - last_stamp > .65:
                    previous = []
                last_stamp = stamp
            start = time.perf_counter()
            vehicles = recognize(image, road, stamp) if vehicle else []
            after_vehicle = time.perf_counter()
            cones = detect(cone, image, True) if cone else []
            after_cone = time.perf_counter()
            frame_objects = vehicles + cones
            objects = smooth(previous, [obj.copy() for obj in frame_objects])
            previous = objects
            crosswalks = crossing.detect(image) if crossing else []
            objects = objects + crosswalks
            if video:
                h, w = image.shape[:2]
                if writer is None:
                    writer = cv2.VideoWriter(args.output, cv2.VideoWriter_fourcc(*"mp4v"), video.get(cv2.CAP_PROP_FPS) or 20, (w,h))
                    if not writer.isOpened():
                        raise SystemExit("Cannot open output video")
                for kind, x,y,_,_ in objects:
                    cv2.putText(image, kind, (int(x*w),int(y*h)), cv2.FONT_HERSHEY_SIMPLEX,.55,(0,210,255),2)
                writer.write(image)
            else:
                extra = dict(mac=cfg["mac"], c4=cfg["c4"], wide=[], surface="")
                geometry, pair = auxiliary.get("lens", {}), auxiliary.get("pair")
                dual = "off" if not cfg["dual"] else "waiting"
                if run_wide and vehicle and cfg["dual"] and pair and 0 <= time.time()-stamp < .42:
                    try:
                        wide = cv2.imdecode(np.frombuffer(pair[0], np.uint8), cv2.IMREAD_COLOR)
                        if wide is not None:
                            boxes = recognize(wide, wide_tracks, stamp+pair[1])
                            extra["wide"] = project_wide(boxes, geometry["wide"])
                            dual = f"paired {pair[1]*1000:.0f}ms / {len(extra['wide'])}"
                    except Exception as exc:
                        dual = f"skipped {type(exc).__name__}"
                occ = "off" if occupancy is None else "waiting"
                if run_surface and occupancy is not None and geometry and 0 <= time.time()-stamp < .38:
                    try:
                        extra["surface"] = occupancy.run(image,geometry["road"])
                        occ = "surface" if extra["surface"] else "no hits"
                    except Exception as exc:
                        occ = f"skipped {type(exc).__name__}"
                        log(f"佔用運算失敗，這次啟動停用佔用圖層：{exc}")
                        occupancy = None
                processed += 1
                detected += bool(objects)
                latency = (time.time() - stamp) * 1000
                status = (f"ROAD {image.shape[1]}×{image.shape[0]}，結果延遲 {latency:.0f} ms"
                          f"，車人 {(after_vehicle-start)*1000:.0f} / 錐 {(after_cone-after_vehicle)*1000:.0f}"
                          f" / 斑馬線與後處理 {(time.perf_counter()-after_cone)*1000:.0f} ms"
                          "，物件 " + (", ".join(o[0] for o in objects) or "0"))
                status += f" | YOLO={device} dual={dual} occupancy={occ} PX-load={budget.level}"
                budget.record(CACHE, vehicle is not None, dual.startswith("paired "), occ in ("surface", "no hits"))
                publish_results(CACHE, last_key, stamp, objects, frame_objects + crosswalks,
                                reply if cfg["c4"] else None, extra)
                if preview:
                    preview.show(image, objects, stamp, fps)
    finally:
        if video:
            video.release()
        if writer:
            writer.release()
        if preview:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
