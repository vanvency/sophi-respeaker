from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recording_storage import RecordingArchive


class RecordingStorageTests(unittest.TestCase):
    def test_evicts_oldest_managed_file_and_keeps_other_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / 'chunk-001.wav'
            other = root / 'reference.wav'
            old.write_bytes(b'1234')
            other.write_bytes(b'123456')
            archive = RecordingArchive(root, 6)
            archive.open()
            self.assertFalse(archive.reserve(7))
            self.assertTrue(old.exists())
            self.assertTrue(archive.reserve(5))
            recent = root / 'chunk-002.wav'
            recent.write_bytes(b'12345')
            archive.add(recent)
            self.assertFalse(old.exists())
            self.assertTrue(other.exists())
            self.assertEqual(archive.status(), {'bytes': 5, 'limit': 6, 'files': 1, 'evicted': 1})
