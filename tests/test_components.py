# SPDX-License-Identifier: MIT
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import components
import firmware_outputs


class FirmwareChecks(unittest.TestCase):
    def test_component_publication_preserves_stale_peer_and_detects_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            peer = out / 'u-boot.json'
            peer.write_text('{"revision":"old"}')
            (out / 'u-boot.bin').write_bytes(b'old')
            staging = out / '.stage'
            staging.mkdir()
            files = {'fw_dynamic.bin': b'firmware', 'opensbi.config': b'config'}
            for name, content in files.items():
                (staging / name).write_bytes(content)
            rev = components.revision('opensbi')
            with self.assertRaisesRegex(ValueError, 'source differs'):
                firmware_outputs.publish(out, 'opensbi', out / 'opensbi-old', staging)
            self.assertFalse((out / 'opensbi.json').exists())
            firmware_outputs.publish(out, 'opensbi', out / f'opensbi-{rev}', staging)
            firmware_outputs.board_checksums(out, 'opensbi')
            self.assertEqual(json.loads((out / 'opensbi.json').read_text()), {
                'revision': rev,
                'sha256': {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
            })
            self.assertEqual(peer.read_text(), '{"revision":"old"}')
            self.assertNotIn('u-boot', (out / 'SHA256SUMS').read_text())
            with self.assertRaisesRegex(ValueError, 'stale firmware revision'):
                firmware_outputs.board_checksums(out, 'all')
            (out / 'opensbi.config').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                firmware_outputs.board_checksums(out, 'opensbi')


class ArchiveChecks(unittest.TestCase):
    def test_linux_export_uses_committed_tree_and_checks_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(['git', 'init', '-q', repo], check=True)
            (repo / 'Makefile').write_text('original')
            subprocess.run(['git', 'add', 'Makefile'], cwd=repo, check=True)
            subprocess.run(['git', '-c', 'user.name=test', '-c', 'user.email=test@example.org',
                            'commit', '-qm', 'fixture'], cwd=repo, check=True)
            rev = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip()
            (repo / 'Makefile').write_text('local changes')
            cache = repo / 'cache'
            with (patch.dict(os.environ, COMPONENT_CACHE=str(cache), LINUX_SOURCE=tmp),
                  patch.dict(components.LOCK['linux'], revision=rev, sha256='incorrect')):
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    components.fetch('linux')
                self.assertFalse((cache / 'linux' / (rev + '.tar.gz')).exists())
                archive = repo / 'test.tar.gz'
                components.export_linux(archive, '', rev)
                with tarfile.open(archive) as tar:
                    self.assertEqual(tar.extractfile(f'linux-{rev}/Makefile').read(), b'original')

    def test_reject_corrupt_download_and_cache(self):
        def download(cmd, check):
            Path(cmd[cmd.index('-o') + 1]).write_bytes(b'truncated')

        with tempfile.TemporaryDirectory() as cache, patch.dict(os.environ, COMPONENT_CACHE=cache):
            path = Path(cache) / 'opensbi' / (components.revision('opensbi') + '.tar.gz')
            with patch('components.subprocess.run', side_effect=download) as curl:
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    components.fetch('opensbi')
                self.assertFalse(path.exists())
                path.write_bytes(b'damaged')
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    components.fetch('opensbi')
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
