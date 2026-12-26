"""Offline tests. Set PYTHONPATH to the 1221 checkout for the paired round trip."""
import base64
import hmac
import ipaddress
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vision
import mac_vision_overlay as overlay


class ReturnTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        for name, value in (("RESULT", self.cache / "vision.json"), ("_sent_stamp", None),
                            ("_matches", overlay.VehicleMatches())):
            mock = patch.object(overlay, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.now = time.time()
        self.road = dict(frame=4, capture_time=12., jpeg=base64.b64encode(b"jpeg").decode())
        self.payload = dict(sent=12.05, cameras={"road": self.road},
                            vehicle_network_address="192.168.1.2", mac_scene_v1=[55678, "ab"*32])

    def process(self, data):
        packet = struct.pack("<d", self.now) + json.dumps(data).encode()
        key, stamp, jpeg, reply = vision.packet_frame(packet, self.now, with_return=True)
        self.assertEqual(jpeg, b"jpeg")
        objects = [["person", .6, .75, .05, .1]]
        vision.publish_results(self.cache, key, stamp, objects, objects, reply)
        return stamp

    def test_ticket_and_duplicate(self):
        stamp = self.process(self.payload)
        with patch.object(socket, "socket") as mock:
            self.assertTrue(overlay.return_scene(stamp, [("car", -2., 14.)]*19))
            self.assertFalse(overlay.return_scene(stamp, []))
            sock = mock.return_value.__enter__.return_value
            sock.sendto.assert_called_once()
            packet, dest = sock.sendto.call_args.args
            self.assertEqual(dest, ("192.168.1.2", 55678))
            self.assertEqual(packet[-32:], hmac.digest(bytes.fromhex("ab"*32), packet[:-32], "sha256"))
            self.assertEqual(len(json.loads(packet[4:-32])), 16)
            self.assertEqual(struct.unpack_from("!I", packet)[0], 4)

    def test_mismatch_old_c4_and_public_destination(self):
        with patch.object(socket, "socket") as mock:
            stamp = self.process(self.payload)
            self.assertFalse(overlay.return_scene(stamp+.01, []))
            stamp = self.process(dict(self.payload, vehicle_network_address="8.8.8.8"))
            self.assertFalse(overlay.return_scene(stamp, []))
            del self.payload["mac_scene_v1"]
            self.now += .01
            self.assertFalse(overlay.return_scene(self.process(self.payload), []))
            mock.assert_not_called()

    @unittest.skipUnless(os.getenv("MAC_SCENE_PAIRED") == "1", "requires 1221 checkout")
    def test_paired_projection(self):
        from openpilot.selfdrive.carrot import mac_scene
        from tools.jetlink.hud_protocol import encode_snapshot
        allowed = (ipaddress.ip_network("127.0.0.0/8"),)
        receiver = mac_scene.SceneReceiver(self.cache / "received.json")
        self.addCleanup(receiver.close)
        now = time.monotonic()
        self.road["capture_time"] = now - .05
        self.payload.update(sent=now, vehicle_network_address="127.0.0.1")
        del self.payload["mac_scene_v1"]
        # With these simple intrinsics, (.6, .75) intersects the road 6 m
        # ahead and 1.2 m to the right. Mock only the 3D graphics backend.
        projection = NS(wide_camera=False, camera_width=200, camera_height=100, focal_length=100,
                        camera_height_m=1.5, view_from_road=((0,-1,0), (0,0,-1), (1,0,0)))
        renderer = NS(_camera_overlay_projection=lambda state: projection, camera_overlay_z_offset_m=0.)
        state = NS(camera_calibration_euler=(0,0,0), road_transform_trans=None)
        with patch.object(mac_scene, "NETWORKS", allowed), patch.object(overlay, "_PRIVATE", allowed), \
             patch.dict(sys.modules, {"pyray": Mock(), "cluster_scene": NS(render_scene_forward_m=lambda d,s: d)}):
            receiver.update(self.payload, True, now)
            self.process(json.loads(encode_snapshot(self.payload)))
            overlay.draw(renderer, state, 0., 0.)
            receiver.update(self.payload, True, time.monotonic())
            self.assertEqual(mac_scene.read_scene(receiver.path), [["person", 1.2, 6.]])
            # Repeat with an occupancy-only packet and the full pair of display decoders.
            import scene_cells
            self.road.update(frame=5,capture_time=time.monotonic()-.01)
            self.now = time.time()
            self.payload["sent"] = time.monotonic()
            receiver.update(self.payload, True, time.monotonic())
            stamp = self.process(json.loads(encode_snapshot(self.payload)))
            packed = scene_cells.pack_surface([(1,8,1)],[(1,4,1,1,8,1)])
            vision.publish_results(self.cache,(5,self.road["capture_time"],"capture"),stamp,[],[],
                                   [self.payload["vehicle_network_address"],self.payload["mac_scene_v1"]],
                                   dict(mac=True,c4=True,wide=[],surface=packed))
            overlay.draw(renderer,state,0.,0.)
            self.assertTrue(sys.modules["pyray"].draw_cube_wires.called)
            receiver.update(self.payload, True, time.monotonic())
            self.assertEqual(mac_scene.read_scene(receiver.path).geometry,scene_cells.unpack_surface(packed))
            receiver.update(self.payload, False, time.monotonic())
            self.assertFalse(mac_scene.read_scene(receiver.path))


if __name__ == "__main__":
    unittest.main()
