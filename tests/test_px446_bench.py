"""Offline checks for the dedicated Mac bench package. No App launch or USB."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mac_maintenance as maintenance
import update_mac as updater

CAP = "carrot_parallax_v446_ready1"
WEIGHTS = "b339df9b9a148a5cd162af8d749e124679d18f6e7848a74629746888d76ce60a"
SCRIPT = (ROOT / "06-Parallax-Mac.command").read_text()


def copy_app(*args):
    if args[0] == "ditto":
        shutil.copytree(args[1], args[2])
    elif args[:4] != ("codesign", "--verify", "--deep", "--strict"):
        raise AssertionError(args)


class MacBench(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.original = self.base / "px-1221/launcher.command"
        self.original.parent.mkdir()
        self.original.write_text("v444")
        self.app = self.base / "build/Jetlink.app"
        self.app.mkdir(parents=True)
        (self.app / "version").write_text("446")
        self.launcher = ROOT / "06-Parallax-Mac.command"
        self.target = self.base / "px-446-bench"

    def publish(self):
        return updater.publish_bench(self.base, self.base / "stage", self.app, self.launcher)

    def test_shell_and_protocol(self):
        for path in ("03-Update.command", "04-Rollback.command", "06-Parallax-Mac.command", "scripts/run_mac_update.sh"):
            subprocess.run(["bash", "-n", ROOT / path], check=True)
        swift = (ROOT / "overlays/protocol3/jetlink-mac-px-app.patch").read_text()
        for text in (SCRIPT, swift):
            self.assertIn(CAP, text)
            self.assertIn(WEIGHTS, text)
        self.assertRegex(SCRIPT, r"(?m)^rev='[0-9a-f]{40}'$")
        self.assertIn('Data("P446".utf8)', swift)
        self.assertIn("px-446-bench/launcher.command", swift)
        self.assertIn("now - started < 0.050", swift)
        self.assertNotIn("px-1221/", SCRIPT + swift)

    @patch.object(updater, "run", side_effect=copy_app)
    def test_pair_and_replacement_are_separate_from_existing_app(self, run):
        path = self.publish()
        self.assertEqual(path, self.target)
        self.assertEqual((path / "launcher.command").read_bytes(), self.launcher.read_bytes())
        self.assertEqual((path / "launcher.command").stat().st_mode & 0o777, 0o700)
        (self.app / "version").write_text("446b")
        self.publish()
        previous, = self.base.glob("px-446-bench-previous-*")
        self.assertEqual((previous / "Jetlink.app/version").read_text(), "446")
        self.assertEqual((path / "Jetlink.app/version").read_text(), "446b")
        self.assertEqual(self.original.read_text(), "v444")

    @patch.object(updater, "run", side_effect=copy_app)
    def test_publish_failure_restores_pair(self, run):
        self.publish()
        rename = Path.rename

        def fail_stage(src, dst):
            if src == self.base / "stage":
                raise OSError("simulated failure")
            return rename(src, dst)

        with patch.object(Path, "rename", fail_stage), self.assertRaises(OSError):
            self.publish()
        self.assertEqual((self.target / "Jetlink.app/version").read_text(), "446")
        self.assertEqual((self.target / "launcher.command").read_bytes(), self.launcher.read_bytes())

    def test_unknown_directory_and_symlink_are_not_replaced(self):
        self.target.mkdir()
        with self.assertRaises(ValueError):
            self.publish()
        self.target.rmdir()
        self.target.symlink_to(self.original.parent)
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.original.read_text(), "v444")

    def test_build_does_not_prune_original_backups(self):
        (self.base / "update").mkdir()
        with patch.object(maintenance.shutil, "disk_usage") as usage, patch.object(maintenance, "run_build"), \
             patch.object(maintenance, "old_backups") as backups:
            usage.return_value.free = 10 * maintenance.GIB
            maintenance.update(self.base, preserve_backups=True)
            backups.assert_not_called()

    def test_report_rejects_cross_version_and_real_vehicle_claims(self):
        script = SCRIPT.split("<<'PYREPORT'\n", 1)[1].split("\nPYREPORT", 1)[0]
        report = self.base / "report.json"
        good = dict(profile=CAP, weights=WEIGHTS, bench_only=True, synthetic=True, ready_for_driving=False,
                    reset_verified=True, disengage_verified=True, mode1_frames=20, mode2_frames=20,
                    median_ms=10, max_ms=20, late_frames=0, machine={"physical_mac_confirmed": False})
        for changes in ({}, {"profile": "carrot_parallax_v444_bsd"}, {"weights": "incorrect"},
                        {"bench_only": False}, {"synthetic": False}, {"ready_for_driving": True},
                        {"mode2_frames": 19}, {"reset_verified": False}, {"disengage_verified": False}):
            with self.subTest(changes=changes):
                report.write_text(json.dumps({**good, **changes}))
                rc = subprocess.run([sys.executable, "-I", "-", str(report)], input=script,
                                    capture_output=True, text=True)
                self.assertEqual(rc.returncode == 0, not changes, rc.stderr)


if __name__ == "__main__":
    unittest.main()
