# SPDX-License-Identifier: MIT
import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import d213_pdat


class PdatTests(unittest.TestCase):
    def test_linux_pbp_parameters(self):
        data = d213_pdat.generate()
        # P10 PBP and nested SPL carry identical PDAT sections.
        self.assertEqual(len(data), 392)
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         'f2313e71319769a6690def2c943666d7363805c63e171d25a03aa0ec754be2a5')

    def test_board_config_order_and_units(self):
        config = json.loads(d213_pdat.CONFIG.read_text())
        config['ddr3']['frequency_hz'] = 540000000
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            path.write_text(json.dumps(config, sort_keys=True))
            data = d213_pdat.generate(path)
        expected = bytearray(d213_pdat.generate())
        struct.pack_into('<I', expected, 0x98, 540000000)
        self.assertEqual(data, expected)

    def test_reject_invalid_layout_or_values(self):
        cases = [('ddr3', 'mr', [0] * 8), ('ddr2', 'tpr', [0] * 18),
                 ('ddr3', 'size_mib', 4096), ('ddr2', 'frequency_hz', 0),
                 ('upgrade', 'input_value', -1), ('uart', 'tx_reg', '0x100000000'),
                 ('jtag', 'wrong_key', 0)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            for profile, key, value in cases:
                with self.subTest(profile=profile, key=key):
                    config = json.loads(d213_pdat.CONFIG.read_text())
                    config[profile][key] = value
                    path.write_text(json.dumps(config))
                    with self.assertRaises(ValueError):
                        d213_pdat.generate(path)
