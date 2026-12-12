import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('prepare', Path(__file__).resolve().parents[1] / 'scripts/prepare_upstream.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class ProtocolTests(unittest.TestCase):
    def test_matching_protocol_allowed(self):
        prepare.check_protocol('public static let protocolVersion: UInt16 = 2', 2)

    def test_protocol_three_blocked(self):
        with self.assertRaisesRegex(prepare.CompatibilityError, '官方 protocol 3'):
            prepare.check_protocol('public static let protocolVersion: UInt16 = 3', 2)

    def test_protocol_three_supported_and_old_server_rejected(self):
        prepare.check_protocol('public static let protocolVersion: UInt16 = 3', 3)
        with self.assertRaisesRegex(prepare.CompatibilityError, '官方 protocol 2'):
            prepare.check_protocol('public static let protocolVersion: UInt16 = 2', 3)

    def test_overlay_preserves_old_release_and_selects_api4_layout(self):
        root = Path(__file__).resolve().parents[1]
        for version, name in [('0.8.10', 'jetlink-mac-hud.patch'),
                              ('0.8.12', 'jetlink-mac-hud.patch'),
                              ('0.9.0', 'jetlink-mac-hud-api4.patch'),
                              ('0.10.2', 'jetlink-mac-hud-api4.patch'),
                              ('0.10.4', 'jetlink-mac-hud-api4-frame-parts.patch'),
                              ('0.11.0', 'jetlink-mac-hud-api4-frame-parts.patch')]:
            patches = prepare.overlay_patches(root, 3, version)
            self.assertEqual(patches[0].name, name)
            self.assertEqual(patches[2].name, 'jetlink-nav-inputs-v0.11.patch' if version == '0.11.0' else 'jetlink-nav-inputs.patch')
            self.assertTrue(all(patch.is_file() for patch in patches))

    def test_missing_constant_blocked(self):
        with self.assertRaises(prepare.CompatibilityError):
            prepare.check_protocol('changed format', 2)


if __name__ == '__main__':
    unittest.main()
