import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('maintenance', Path(__file__).resolve().parents[1] / 'scripts/mac_maintenance.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / 'CarrotMacHUD'
        self.state = self.base / 'update'
        self.state.mkdir(parents=True)
        self.pointer = self.state / 'last-backup.json'
        self.release = self.base / 'overlay-releases/update.Abc123'
        self.candidate = self.release / 'candidate-jetlink'
        for name in ('overlay/scripts/update_mac.py', 'candidate-jetlink/JetlinkKit/Package.swift',
                     'candidate-jetlink/macos/Makefile', 'keep'):
            path = self.release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.cache = self.candidate / 'JetlinkKit/.build'
        self.cache.mkdir()
        self.backups = []
        for i in range(5):
            p = self.base / 'backups' / f'20261217-15250{i}-123456'
            contents = p / 'Jetlink.app/Contents'
            contents.mkdir(parents=True)
            (contents / 'Info.plist').touch()
            (p / m.MARKER).touch()
            self.backups.append(p)
        self.pin(0)

    def pin(self, index):
        self.pointer.write_text(json.dumps({'backup': str(self.backups[index])}))

    def test_preview_cancel_and_confirm(self):
        with patch.object(m, 'idle'), patch('builtins.input', side_effect=['', 'CLEAN']) as prompt:
            m.cleanup(self.base, True)
            prompt.assert_not_called()
            m.cleanup(self.base, False)
            self.assertTrue(self.cache.exists())
            self.assertTrue(all(b.exists() for b in self.backups))
            m.cleanup(self.base, False)
        self.assertFalse(self.cache.exists())
        self.assertTrue((self.release / 'keep').exists())
        self.assertEqual([b.exists() for b in self.backups], [True, False, False, True, True])

    def test_invalid_pointer_and_unknown_files(self):
        self.pointer.write_text('not-json')
        self.assertEqual(m.old_backups(self.base, True), [])
        self.pin(0)
        (self.backups[1] / 'private.txt').touch()
        (self.backups[2] / 'Jetlink.app/Contents/Info.plist').unlink()
        self.assertEqual(m.old_backups(self.base, True), [])

    def test_symlinks_and_impostors(self):
        outside = self.base / 'carrot'
        (outside / 'DerivedData').mkdir(parents=True)
        (self.candidate / 'macos/build').symlink_to(outside)
        self.cache.rmdir()
        self.cache.symlink_to(outside)
        (self.base / 'overlay-releases/update.Foo123').symlink_to(self.release)
        self.assertEqual(list(m.build_paths(self.base)), [])
        self.assertTrue(outside.exists())

    def test_revalidate_after_prompt(self):
        def changed(_):
            self.pin(1)
            return 'CLEAN'
        with patch.object(m, 'idle'), patch('builtins.input', side_effect=changed):
            with self.assertRaises(ValueError):
                m.cleanup(self.base, False)
        self.assertTrue(self.cache.exists())
        self.assertTrue(all(b.exists() for b in self.backups))

    def test_active_update_locks_out_cleanup(self):
        with m.exclusive(self.state / 'update.lock'), self.assertRaises(ValueError):
            m.cleanup(self.base, True)

    def test_insufficient_space_never_builds(self):
        with patch.object(m.shutil, 'disk_usage') as usage, patch.object(m, 'run_build') as build:
            usage.return_value.free = m.MIN_FREE - 1
            with self.assertRaises(ValueError):
                m.update(self.base)
            build.assert_not_called()

    def test_success_sweeps_only_owned_workspace_and_old_marked_backups(self):
        (self.backups[1] / m.MARKER).unlink()
        with patch.object(m.shutil, 'disk_usage') as usage, patch.object(m, 'run_build') as build:
            usage.return_value.free = 10 * m.GIB
            m.update(self.base)
            self.assertFalse(build.call_args.args[0].exists())
        self.assertTrue(self.cache.exists())
        self.assertEqual([b.exists() for b in self.backups], [True, True, False, True, True])

    def test_failed_build_keeps_work_and_last_log(self):
        script = self.state / 'run_mac_update.sh'
        script.write_text('echo failed-stage >&2\nexit 7\n')
        with patch.object(m.shutil, 'disk_usage') as usage, patch.object(m, '__file__', str(script)), \
                patch.object(m.sys, 'stdout', io.TextIOWrapper(io.BytesIO())):
            usage.return_value.free = 10 * m.GIB
            with self.assertRaises(subprocess.CalledProcessError):
                m.update(self.base)
        self.assertIn('failed-stage', (self.state / 'last-failure.log').read_text())
        self.assertEqual(len(list(self.release.parent.iterdir())), 2)
        self.assertTrue(all(b.exists() for b in self.backups))
