"""Archive/manifest admission tests; all payloads are synthetic."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from DualCamera.boundary_replay import expected_digest, inspect_archive, manifest_entries, read_timing, route_segment

H = 'a' * 64


class BoundaryInputTests(unittest.TestCase):
    def test_manifest_accepts_standard_formats(self):
        self.assertEqual(manifest_entries(H+'  ./a\n'+('b'*64)+' *b\n'), {'a':H,'b':'b'*64})

    def test_manifest_rejects_duplicates_and_malformed(self):
        for text in (H+' a\n'+H+' a', 'bogus a', 'a'*63+' a'):
            with self.subTest(text=text), self.assertRaises(ValueError): manifest_entries(text)

    def test_checksum_requires_unique_resolution(self):
        self.assertEqual(expected_digest({'a':H}, 'root/a'), H)
        self.assertEqual(expected_digest({'root/a':H}, 'root/a'), H)
        for entries in ({}, {'first/a':H, 'second/a':H}):
            with self.assertRaises(ValueError): expected_digest(entries, 'a')

    def test_route_layout_and_number(self):
        source, n = route_segment('root/synthetic--capture--28/rlog.zst')
        self.assertEqual((source, n), (('root','synthetic--capture'),28))

    def test_unsafe_or_ambiguous_names_rejected(self):
        for name in ('/s--1/rlog.zst','../s--1/rlog.zst','x\\s--1/rlog.zst',
                     's/rlog.zst','s--x/rlog.zst','s--1/qcamera.ts'):
            with self.subTest(name=name), self.assertRaises(ValueError): route_segment(name)

    def test_checksum_failure_stops_before_decoder(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'synthetic.zip'
            with zipfile.ZipFile(path,'w') as z: z.writestr('s--0/rlog.zst', b'not zstd')
            with zipfile.ZipFile(path) as z, patch('DualCamera.boundary_replay.subprocess.Popen') as process:
                with self.assertRaises(ValueError): read_timing(z,z.getinfo('s--0/rlog.zst'),H)
                process.assert_not_called()

    def test_missing_manifest_stops_before_reader(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'synthetic.zip'
            with zipfile.ZipFile(path,'w') as z: z.writestr('s--0/rlog.zst',b'x')
            with self.assertRaises(ValueError): inspect_archive(path,stitch=True)

    def test_checksum_list_alone_is_not_log_data(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'synthetic.zip'
            with zipfile.ZipFile(path,'w') as z: z.writestr('SHA256SUMS', H+' s--0/rlog.zst')
            with self.assertRaises(ValueError): inspect_archive(path,stitch=True)

    def test_two_manifests_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'synthetic.zip'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('a/SHA256SUMS','');z.writestr('b/SHA256SUMS','')
            with self.assertRaises(ValueError): inspect_archive(path,stitch=True)

    def test_error_messages_do_not_echo_private_paths(self):
        name='/PRIVATE_SOURCE_IDENTIFIER/s--1/rlog.zst'
        with self.assertRaises(ValueError) as caught: route_segment(name)
        self.assertNotIn('PRIVATE_SOURCE_IDENTIFIER',str(caught.exception))


if __name__ == '__main__':
    unittest.main()
