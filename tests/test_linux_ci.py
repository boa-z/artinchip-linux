# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ci import linux


class LinuxStackTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(['git', '-C', self.repo, *args], text=True).strip()

    def commit(self, name):
        self.git('commit', '-qm', name, '--allow-empty')
        return self.git('rev-parse', 'HEAD')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.com')
        (self.repo / 'Makefile').write_text('''VERSION = 7
PATCHLEVEL = 5
SUBLEVEL = 0
EXTRAVERSION = -rc1
''')
        self.git('add', 'Makefile')
        self.base = self.commit('base')
        self.mainline = self.commit('mainline')
        self.integration = self.commit('integration')

    def test_tracking_freezes_tip_even_after_branch_moves(self):
        self.commit('newer')
        out = self.repo / 'locks'
        with (patch.dict(os.environ, LINUX_SOURCE=str(self.repo), COMPONENT_CACHE=str(self.repo)),
              patch('builtins.print')):
            linux.freeze('tracking', self.base, self.mainline, self.integration, out)
        pin = json.loads((out / 'components.lock.json').read_text())['linux']
        self.assertEqual(pin['revision'], self.integration)
        self.assertEqual(pin['release'], '7.5.0-rc1')
        linux.components.verify(self.repo / 'linux' / f'{self.integration}.tar.gz', pin['sha256'])
        review = json.loads((out / 'upstream.lock.json').read_text())
        self.assertEqual((review['tip'], review['commits']), (self.mainline, 1))

    def test_reject_divergence_and_merge(self):
        self.git('switch', '-qc', 'other', self.base)
        other = self.commit('other')
        with self.assertRaises(subprocess.CalledProcessError):
            linux.check_stack(self.repo, self.base, self.mainline, other)
        self.git('merge', '-q', '--no-edit', self.integration)
        with self.assertRaisesRegex(ValueError, 'Unexpected merge'):
            linux.check_stack(self.repo, self.base, self.mainline, 'HEAD')
