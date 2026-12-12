# SPDX-License-Identifier: MIT
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import components


class ArchiveChecks(unittest.TestCase):
    def test_reject_corrupt_download_and_cache(self):
        def download(cmd, check):
            Path(cmd[cmd.index('-o') + 1]).write_bytes(b'truncated')

        with tempfile.TemporaryDirectory() as cache, patch.dict(os.environ, COMPONENT_CACHE=cache):
            path = Path(cache) / 'linux' / (components.revision('linux') + '.tar.gz')
            with patch('components.subprocess.run', side_effect=download) as curl:
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    components.fetch('linux')
                self.assertFalse(path.exists())
                path.write_bytes(b'damaged')
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    components.fetch('linux')
                curl.assert_called_once()

    def test_extraction_failure_does_not_publish_a_source_tree(self):
        with tempfile.TemporaryDirectory() as cache, patch.dict(os.environ, COMPONENT_CACHE=cache):
            name = 'opensbi'
            archive = Path(cache) / name / (components.revision(name) + '.tar.gz')
            archive.parent.mkdir()
            archive.write_bytes(b'fixture')
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            work = Path(cache) / 'work'
            with patch.dict(components.LOCK[name], sha256=digest), patch('components.subprocess.run'):
                with self.assertRaisesRegex(ValueError, 'missing source Makefile'):
                    components.prepare(name, work)
                self.assertEqual(list(work.iterdir()), [])
