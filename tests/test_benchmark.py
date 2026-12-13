# SPDX-License-Identifier: MIT
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPORT = Path(__file__).resolve().parents[1] / 'tools/benchmark/report.py'


class PairedReadReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def sample(self, name, latency, length=512):
        path = self.root / name
        path.mkdir()
        (path / 'run').write_text(f'fixture\n{name[0]}\nseq\n/input\n')
        (path / 'read.csv').write_text(f'read-v1,512,1,1,1000000,0,0,64\n0,{latency},{length},0\n')
        return path

    def compare(self, *args):
        return subprocess.run([sys.executable, REPORT, *args], text=True, capture_output=True)

    def test_change_uses_pairs(self):
        result = self.compare(self.sample('a1', 1000), self.sample('b1', 2000),
                              '--pair', self.sample('a2', 10000), self.sample('b2', 5000))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('25.000 [-50.000, 100.000]', result.stdout)

    def test_short_read_and_invalid_pairs(self):
        a, b = self.sample('a1', 1000), self.sample('b1', 1000)
        c, d = self.sample('a2', 1000), self.sample('b2', 1000, 511)
        self.assertEqual(self.compare(a, b, '--pair', c, d).returncode, 1)
        self.assertEqual(self.compare(a, b, '--pair', a, d).returncode, 2)
        self.assertEqual(self.compare(a, b, '--pair', d, c).returncode, 2)
