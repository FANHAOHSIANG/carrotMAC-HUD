"""Simulate both generations of 03 and per-user SR services without touching launchd or a device."""
from pathlib import Path
import os
import plistlib
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, call

import sr_install as inst


class Installer(unittest.TestCase):
    def setUp(self):
        old = Path.cwd()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, old)
        home = Path(tmp.name).resolve() / "sample home"
        state = home / "Application Support/CarrotMacVision"
        self.paths = dict(STATE=state, RUNTIME=state / "sr-runtime", LAUNCHER=home / "CarrotMacHUD" / inst.START,
                          PLIST=home / "LaunchAgents" / (inst.LABEL + ".plist"),
                          WEIGHTS=state / "yolo11n.pt", PRIVATE_WEIGHTS=state / "sr-model/yolo11n.pt")
        self.enterContext(patch.multiple(inst, **self.paths))
        self.enterContext(patch.dict(os.environ, PYTHONPATH="local test"))
        self.ctl = self.enterContext(patch.object(inst, "ctl", return_value=True))

    def test_existing_03_update(self):
        root = inst.SOURCE.parent
        # Installed 03 uses a local shell runner but executes the cloned main's update_mac.py.
        self.assertIn("overlay/scripts/update_mac.py", (root / "scripts/run_mac_update.sh").read_text())
        update = (root / "scripts/update_mac.py").read_text()
        self.assertIn("root / 'MacVision/sr_install.py', '--update'", update)
        self.assertGreater(update.index("sr_install.py"), update.index("install_pair(new_app"))
        with patch.object(inst.subprocess, "run") as invoke:
            inst.perform("update")
            self.assertTrue(os.access(inst.LAUNCHER, os.X_OK))
            self.assertEqual(inst.LAUNCHER.read_bytes(), (inst.SOURCE / inst.START).read_bytes())
            files = {f: f.stat().st_mtime_ns for f in inst.RUNTIME.iterdir()}
            self.assertEqual({p.name for p in files}, {"sr_accel.py", "sr_install.py", "SR-ACCEL.md"})
            inst.perform("update")
            self.assertEqual(files, {f: f.stat().st_mtime_ns for f in inst.RUNTIME.iterdir()})
            self.assertFalse(inst.PLIST.exists())
            invoke.assert_not_called()
            self.ctl.assert_not_called()

    def test_enabled_only(self):
        command = ["fake-venv/python", str(inst.RUNTIME / "sr_accel.py")]
        with patch.object(inst, "prepare", return_value=command), patch.object(inst.subprocess, "run") as run:
            inst.perform("enable")
            run.assert_called_once_with([*command, "--prepare-key"], check=True)
            spec = plistlib.loads(inst.PLIST.read_bytes())
            self.assertEqual(spec["ProgramArguments"], [*command, "--background"])
            self.assertNotIn(str(inst.SOURCE), str(spec))
            self.ctl.assert_called_once_with("bootstrap", inst.DOMAIN, str(inst.PLIST))
            self.ctl.reset_mock()
            inst.perform("update")
            self.assertEqual(self.ctl.call_args_list, [call("print", inst.TARGET, check=False), call("kickstart", "-k", inst.TARGET)])
            inst.perform("disable")
            self.assertFalse(inst.PLIST.exists())
            self.ctl.assert_called_with("bootout", inst.TARGET)

    def test_cancelled_pair_never_enables(self):
        with patch.object(inst, "prepare", return_value=["python", "test"]), patch.object(
                inst.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "test")):
            with self.assertRaises(subprocess.CalledProcessError):
                inst.perform("enable")
            self.assertFalse(inst.PLIST.exists())
            self.ctl.assert_not_called()

    def test_corrupt_download_preserves_model(self):
        inst.STATE.mkdir(parents=True)
        inst.WEIGHTS.write_bytes(b"existing unrelated model")
        with patch.object(inst.subprocess, "run") as run, self.assertRaises(ValueError):
            inst.ensure_model()
        self.assertIn(inst.MODEL_URL, run.call_args.args[0])
        self.assertEqual(inst.WEIGHTS.read_bytes(), b"existing unrelated model")
        self.assertFalse(inst.PRIVATE_WEIGHTS.exists())
        self.assertFalse(list(inst.PRIVATE_WEIGHTS.parent.iterdir()))

    def test_reuse_environment_offline(self):
        python = inst.STATE / "env/bin/python"
        python.parent.mkdir(parents=True)
        python.touch()
        with patch.object(inst, "modules", return_value=True), patch.object(inst, "model_ok", return_value=True), \
             patch.object(inst.subprocess, "check_output", return_value="cpython-312"), patch.object(inst.subprocess, "run") as run:
            self.assertEqual(inst.prepare(), [str(python), str(inst.RUNTIME / "sr_accel.py")])
            run.assert_not_called()

    def test_bootstrap_independent_environment(self):
        inst.STATE.mkdir(parents=True)
        with patch.object(inst, "modules", side_effect=[False, False, True]), patch.object(inst, "model_ok", return_value=True), \
             patch.object(inst.subprocess, "check_output", return_value="cpython-312"), patch.object(inst.subprocess, "run") as run:
            self.assertEqual(inst.prepare()[0], str(inst.STATE / "sr-env/bin/python"))
            self.assertEqual(run.call_count, 3)
            self.assertIn("venv", run.call_args_list[0].args[0])
            self.assertIn("ultralytics==8.4.114", run.call_args_list[1].args[0])
            self.assertIn("--target", run.call_args_list[2].args[0])
