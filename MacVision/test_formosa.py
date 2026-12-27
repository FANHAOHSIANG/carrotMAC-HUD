"""Portable tests for the paired HUD. No weights or cameras required."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
import formosa
import scene_cells
import vision
import vision_options
import mac_vision_overlay as overlay

LENS = [1344,760,1141.5,1.5,0.,0.,0.]
WIDE = [1344,760,425.25,1.5,0.,0.,0.,0.,0.,0.]


class FormosaTest(unittest.TestCase):
    def test_opt_in(self):
        self.assertEqual(formosa.OPTIONS, vision_options.DEFAULT)
        self.assertEqual(formosa.SHA,vision_options.HASH)
        self.assertFalse(formosa.OPTIONS["occupancy"])
        self.assertFalse(formosa.OPTIONS["dual"])
        with tempfile.TemporaryDirectory() as folder, patch.object(formosa,"STATE",Path(folder)):
            (Path(folder)/"vision-web-v1.json").write_text('{"dual":true,"occupancy":"yes","gpu":false}')
            cfg = formosa.settings()
            self.assertTrue(cfg["dual"])
            self.assertFalse(cfg["gpu"] or cfg["occupancy"])

    def test_web_settings(self):
        import struct
        params = {"ClusterMacVision"+v: "MQ==" for v in vision_options.NAMES.values()}
        params["ClusterMacVisionOccupancy"] = "MA=="
        def snapshot(parked=True):
            return struct.pack("<d",time.time()) + json.dumps(dict(version=1, mac_settings_parked=parked,
                                                                   params=params, cameras={})).encode()
        with tempfile.TemporaryDirectory() as folder, patch.object(formosa,"STATE",Path(folder)), \
             patch.object(vision_options,"STATE",Path(folder)):
            active = formosa.settings()
            self.assertIsNone(vision_options.decode(snapshot(False),time.time()))
            self.assertIsNone(vision_options.decode(snapshot(),time.time()+1))
            self.assertTrue(vision_options.WebSettings().refresh(snapshot(), active, print))
            self.assertTrue(formosa.settings()["dual"])
            self.assertFalse(vision_options.WebSettings().refresh(snapshot(), formosa.settings(), print))
            params["ClusterMacVisionObjects"] = "MA=="
            self.assertFalse(vision_options.decode(snapshot(),time.time())["dual"])
            params["ClusterMacVisionReturn"] = "MQ"
            self.assertIsNone(vision_options.decode(snapshot(),time.time()))
            del params["ClusterMacVisionReturn"]
            self.assertIsNone(vision_options.decode(snapshot(),time.time()))

    def test_web_model_download_is_opt_in_and_nonblocking(self):
        import struct
        params = {"ClusterMacVision"+v: "MQ==" if vision_options.DEFAULT[k] else "MA=="
                  for k,v in vision_options.NAMES.items()}
        def packet():
            return struct.pack("<d",time.time()) + json.dumps(dict(version=1, mac_settings_parked=True,
                                                                   params=params)).encode()
        web = vision_options.WebSettings()
        with tempfile.TemporaryDirectory() as folder, patch.object(vision_options,"STATE",Path(folder)), \
             patch.object(vision_options.subprocess, "Popen") as launch:
            self.assertFalse(web.refresh(packet(),formosa.OPTIONS,Mock()))
            launch.assert_not_called()
            params["ClusterMacVisionOccupancy"] = "MQ=="
            web.next_check = 0.
            self.assertFalse(web.refresh(packet(),formosa.OPTIONS,Mock()))
            launch.assert_called_once()
            launch.return_value.poll.return_value = 0
            launch.return_value.returncode = 0
            web.next_check = 0.
            with patch.object(vision_options, "verified",return_value=True):
                self.assertTrue(web.refresh(packet(),formosa.OPTIONS,Mock()))
            self.assertTrue(json.loads((Path(folder)/"vision-web-v1.json").read_text())["occupancy"])

    def test_dual_capture(self):
        geometry = dict(road=LENS,wide=WIDE)
        key = (7,10.,"capture")
        cameras = {"wide":dict(capture_time=10.08,jpeg=base64.b64encode(b"a").decode())}
        self.assertEqual(formosa.wide_frame(cameras,key,10.1,geometry)[0],b"a")
        self.assertIsNone(formosa.wide_frame(cameras,key,10.1,{}))
        cameras["wide"]["capture_time"] = 10.081
        self.assertIsNone(formosa.wide_frame(cameras,key,10.1,geometry))
        self.assertIsNone(formosa.wide_frame({},key,10.1,geometry))

    def test_project_and_match(self):
        point = ["person",.5+.1*WIDE[2]/1344,.5+.15*WIDE[2]/760,.05,.12]
        rows = formosa.project_wide([point,["car",.95,.66,.08,.12]],WIDE)
        self.assertEqual(len(rows),1)
        self.assertTrue(np.allclose(rows[0][1:],[1.,10.]))
        self.assertEqual(len(scene_cells.merge_objects([["person",1,10]],rows)),1)
        self.assertEqual(len(scene_cells.merge_objects([["person",-1,10]],rows)),2)
        self.assertEqual(len(scene_cells.merge_objects([["truck",0,12]],[["car",.2,12.3]])),1)
        with self.assertRaises(ValueError):
            formosa.project_wide([point],LENS)

    def test_crop_and_channels(self):
        image = np.zeros((240,384,3),np.uint8)
        image[:,:,2] = 255
        data = formosa.prepare(image,LENS)
        self.assertEqual(data.shape,(1,3,126,224))
        self.assertEqual(data.dtype,np.float32)
        self.assertTrue(np.allclose(data[0,:,0,0],[(1-.485)/.229,-.456/.224,-.406/.225]))
        with self.assertRaises(ValueError):
            formosa.prepare(image,[100,100,1000,*LENS[3:]])

    def test_hits_unknown_and_ranges(self):
        occ = np.zeros((1,43,36,64),np.float32)
        free = np.ones_like(occ)
        self.assertFalse(formosa.surfaces(occ,free,LENS))
        occ[0,7,18,32] = .5
        occ[0,7,14,30] = .12
        free[0,6:,14,30] = .58
        free[0,9:,14,30] = .04
        cells, intervals = scene_cells.unpack_surface(formosa.surfaces(occ,free,LENS))
        self.assertEqual(cells,[(0,9,1)])
        self.assertEqual(len(intervals),1)
        occ[0,7,18,32] = np.nan
        with self.assertRaises(ValueError):
            formosa.surfaces(occ,free,LENS)

    def test_sigmoid_subtraction_roundoff(self):
        eps = np.finfo(np.float32).eps
        occ = np.zeros((1,43,36,64),np.float32)
        free = np.ones_like(occ)
        occ[0,7,18,32] = .5
        expected = formosa.surfaces(occ, free, LENS)
        self.assertTrue(expected)
        occ[0,0,0,0], free[0,0,0,0] = -eps, 1. + eps
        self.assertEqual(formosa.surfaces(occ, free, LENS), expected)
        self.assertEqual(occ[0,0,0,0], -eps)
        for bad in (-2*eps, 1. + 2*eps, np.inf, -np.inf, np.nan):
            for array in (occ, free):
                old = array[0,0,0,0]
                array[0,0,0,0] = bad
                with self.assertRaises(ValueError):
                    formosa.surfaces(occ, free, LENS)
                array[0,0,0,0] = old
        with self.assertRaises(ValueError):
            formosa.surfaces(occ[:,:42], free, LENS)

    def test_packing_and_mac_output(self):
        surface = scene_cells.pack_surface([(0,9,1),(-1,11,0)],[(1,12,1,1,17,1)])
        with tempfile.TemporaryDirectory() as folder, patch.object(overlay,"RESULT",Path(folder)/"vision.json"), \
             patch.object(overlay,"return_scene") as send:
            now = time.time()
            state = NS(camera_calibration_euler=(0.,0.,0.),road_transform_trans=None)
            renderer = NS(_camera_overlay_projection=lambda s: NS(wide_camera=False))
            rl = Mock()
            with patch.dict(sys.modules,{"pyray":rl,"cluster_scene":NS(render_scene_forward_m=lambda d,s:d)}):
                for mac,c4 in [(True,False),(False,True)]:
                    extra = dict(wide=[],surface=surface,mac=mac,c4=c4)
                    vision.publish_results(Path(folder),(4,2.,"capture"),now,[],[],extra=extra)
                    overlay.draw(renderer,state,0.,0.)
                    self.assertEqual(rl.draw_cube_wires.called,mac)
                    self.assertEqual(rl.draw_line_3d.called,mac)
                    self.assertEqual(send.called,c4)
                    rl.reset_mock()
            send.assert_called_once_with(now,(),surface)

    def test_backend_selection(self):
        ort = Mock()
        ort.get_available_providers.return_value = ["CoreMLExecutionProvider","CPUExecutionProvider"]
        with patch.dict(sys.modules,{"onnxruntime":ort}):
            formosa.session("test.onnx", True, lambda msg:None)
            ort.disable_telemetry_events.assert_called_once_with()
            args = ort.InferenceSession.call_args.kwargs["providers"]
            self.assertEqual(args[0][1]["MLComputeUnits"],"CPUAndGPU")
            formosa.session("test.onnx", False, lambda msg:None)
            self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"],["CPUExecutionProvider"])

    def test_no_bad_ticket(self):
        self.assertFalse(overlay.return_scene(time.time()-2,[]))
        for bad in ["AA==","wrong",scene_cells.pack_surface([(0,3,7)],[])]:
            with self.assertRaises(ValueError):
                scene_cells.unpack_surface(bad)


if __name__ == "__main__":
    unittest.main()
