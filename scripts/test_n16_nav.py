import io
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import n16_nav as nav


class Download(io.BytesIO):
    def geturl(self):
        return 'https://example.org/file'


class TestStage(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.enterContext(patch.multiple(nav, SHA=sha256(b'good').hexdigest(), SIZE=4))
        self.enterContext(patch.object(nav.shutil, 'disk_usage', return_value=type('Disk', (), {'free': 1 << 30})))
        self.enterContext(patch.object(nav, 'addresses', return_value=['first', 'second']))

    def test_fallback_verified_and_reused(self):
        with patch.object(nav, 'urlopen', side_effect=[Download(b'evil'), Download(b'good')]) as fetch:
            p = nav.stage(self.folder)
            self.assertEqual(p.read_bytes(), b'good')
            self.assertEqual(nav.stage(self.folder), p)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(list(self.folder.iterdir()), [p])

    def test_partial_and_oversize(self):
        with patch.object(nav, 'urlopen', side_effect=[Download(b'go'), Download(b'good!')]):
            with self.assertRaises(ValueError):
                nav.stage(self.folder)
        self.assertFalse(list(self.folder.iterdir()))

    def test_never_overwrite(self):
        p = self.folder / 'N16-Nav-96244b1f.onnx'
        p.write_bytes(b'evil')
        with patch.object(nav, 'urlopen') as fetch:
            with self.assertRaises(ValueError):
                nav.stage(self.folder)
            fetch.assert_not_called()
        self.assertEqual(p.read_bytes(), b'evil')
