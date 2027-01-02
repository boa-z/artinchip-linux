# SPDX-License-Identifier: MIT
import json
import os
from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import build


class BuildrootTargets(unittest.TestCase):
    @patch.dict(os.environ, AIC_TOOLCHAIN='bootlin')
    def test_cli_paths_and_identity(self):
        cli = build.ROOT / 'scripts/build.sh'
        with tempfile.TemporaryDirectory() as cwd:
            names = subprocess.check_output([cli, 'targets'], cwd=cwd, text=True).splitlines()
            infos = [json.loads(subprocess.check_output([cli, 'show-target', n], cwd=cwd)) for n in names]
        self.assertEqual({i['defconfig'] for i in infos},
                         {str(p.relative_to(build.ROOT)) for p in (build.ROOT / 'configs').glob('*_defconfig')})
        self.assertEqual(len(infos), len({i['output'] for i in infos}))
        board = next(i for i in infos if i['target'] == 'd213ecv-demo128-nand')
        self.assertEqual((board['family'], board['soc'], board['board'], board['media']),
                         ('d21x', 'd213', 'd213ecv-demo-v4-0', 'spi-nand'))
        self.assertEqual(board['output'], 'output/d213ecv-demo128-nand')
        self.assertEqual(board['defconfig'], 'configs/d213ecv_demo128_nand_defconfig')

    @patch.dict(os.environ, AIC_TOOLCHAIN='buildroot')
    def test_internal_toolchain_is_scoped_to_d213(self):
        info = build.target_info(build.D213)
        self.assertEqual(info['defconfig'], info['output'] + '/d213-buildroot_defconfig')
        self.assertIn('configs/soc/d213-buildroot.config', build.selected_target(build.D213).fragments)
        for name, target in build.TARGETS.items():
            if name != build.D213:
                self.assertIs(build.selected_target(name), target)

    @patch.dict(os.environ, AIC_TOOLCHAIN='buildroot')
    def test_reject_mixed_toolchain_outputs(self):
        internal = build.selected_target(build.D213)
        external = build.TARGETS[build.D213]
        for target, other in ((internal, external), (external, internal)):
            config = build.ROOT / target.soc_fragment
            build.check_toolchain(target, config)
            with self.assertRaisesRegex(RuntimeError, 'AIC_TOOLCHAIN=' + other.toolchain):
                build.check_toolchain(other, config)

    @patch.dict(os.environ, AIC_TOOLCHAIN='unknown')
    def test_invalid_d213_toolchain(self):
        with self.assertRaisesRegex(RuntimeError, 'Invalid AIC_TOOLCHAIN'):
            build.target_info(build.D213)

    def test_build_dispatch_rejects_unregistered_boards(self):
        result = subprocess.run(['make', '-n', 'TARGET=unknown-board', 'image'],
                                cwd=build.ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unsupported TARGET', result.stderr)
        self.assertNotIn('nightly.sh', result.stdout)

    def test_ci_targets_have_board_recipes(self):
        boards = json.loads(subprocess.check_output([build.ROOT / 'scripts/build.sh', 'ci-boards']))
        self.assertTrue(boards)
        for entry in boards:
            info = build.target_info(entry['target'])
            self.assertEqual(entry['board'], info['board'])
            for path in (entry['build'], entry['firmware'], info['directory'] + '/build.mk',
                         info['directory'] + '/ci.sh'):
                self.assertTrue((build.ROOT / path).is_file(), path)

    def test_release_matrix(self):
        cli = build.ROOT / 'scripts/build.sh'
        jobs = json.loads(subprocess.check_output([cli, 'ci-jobs', '--full']))
        self.assertEqual([(job['soc'], job['mode']) for job in jobs],
                         [('d213', 'pio'), ('d213', 'rx-dma'), ('d33x', 'nand')])
        target = 'd33x-demo-nand'
        boards = json.loads(subprocess.check_output([cli, 'ci-boards', target]))
        self.assertEqual([board['target'] for board in boards], [target])
        self.assertEqual(json.loads(subprocess.check_output([cli, 'ci-jobs', target, '--full'])),
                         [dict(boards[0], mode='nand')])

    def test_ci_profiles_are_scoped_to_the_target(self):
        target = replace(build.TARGETS['d33x-demo-nand'], ci_modes=('smp',))
        with patch.dict(build.TARGETS, {'demo': target, 'disabled': replace(target, ci_modes=())}):
            full = build.ci_jobs(full=True)
            quick = build.ci_jobs(full=False)
        self.assertEqual([job['mode'] for job in full if job['target'] == 'demo'], ['smp'])
        self.assertEqual([job['mode'] for job in full if job['target'] == build.D213], ['pio', 'rx-dma'])
        self.assertEqual([job['machine'] for job in quick if job['target'] == 'demo'],
                         ['artinchip-d33x-demo'])
        self.assertTrue(all(job['mode'] == 'kernel' for job in quick))
        self.assertFalse(any(job['target'] == 'disabled' for job in full + quick))

    def test_rootfs_is_independent_of_linux(self):
        target = build.TARGETS[build.D213]
        cfg = build.config_values(build.ROOT / 'configs' / target.defconfig)
        self.assertNotIn('BR2_TARGET_ROOTFS_EXT2', cfg)
        self.assertEqual(cfg['BR2_TARGET_ROOTFS_UBIFS_LEBSIZE'], '0x1f000')
        self.assertNotIn('BR2_LINUX_KERNEL', cfg)
        self.assertNotIn('BR2_GLOBAL_PATCH_DIR', cfg)

    @unittest.skipUnless((build.SOURCE / 'support/kconfig/merge_config.sh').is_file(),
                         'fetch pinned Buildroot to exercise the native merge')
    def test_drift_and_scoped_regeneration(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, 'ROOT', Path(tmp)):
            shutil.copytree(Path(__file__).resolve().parents[1] / 'configs', Path(tmp) / 'configs')
            target = build.TARGETS['d213ecv-demo128-nand']
            board = Path(tmp) / 'configs/board/d213ecv-demo-v4-0.config'
            board.write_text(board.read_text().replace('0x1f000', '0x1e000'))
            with self.assertRaisesRegex(RuntimeError, 'Stale configs'):
                build.check_target(target)
            build.check_target(target, sync=True)
            build.check_target(target)
