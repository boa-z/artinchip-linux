# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import build


class BuildrootTargets(unittest.TestCase):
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

    def test_profiles_are_isolated(self):
        for name, target in build.TARGETS.items():
            if target.board not in (build.VIRT, build.D213_BOARD):
                continue
            with self.subTest(name=name):
                cfg = build.config_values(build.ROOT / 'configs' / target.defconfig)
                if target.qemu:
                    self.assertNotIn('BR2_TOOLCHAIN_EXTERNAL_BOOTLIN', cfg)
                    self.assertNotIn('BR2_TARGET_ROOTFS_UBIFS', cfg)
                    self.assertEqual(cfg['BR2_TARGET_ROOTFS_EXT2'], 'y')
                else:
                    self.assertNotIn('BR2_TARGET_ROOTFS_EXT2', cfg)
                    self.assertEqual(cfg['BR2_TARGET_ROOTFS_UBIFS_LEBSIZE'], '0x1f000')
                    self.assertTrue((build.ROOT / target.board.directory / 'vendor-sources.json').is_file())
                    if name == 'd213ecv-demo128-nand':
                        self.assertNotIn('BR2_LINUX_KERNEL', cfg)
                        self.assertNotIn('BR2_GLOBAL_PATCH_DIR', cfg)
                    else:
                        self.assertTrue(cfg['BR2_LINUX_KERNEL_CUSTOM_TARBALL_LOCATION'].startswith(
                            'file://$(BR2_EXTERNAL_ARTINCHIP_PATH)/.cache/vendor/'))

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
            build.check_target(build.TARGETS['baseline'])
            with self.assertRaisesRegex(RuntimeError, 'Stale configs'):
                build.check_target(build.TARGETS['d213ecv-demo128-nand-linux510'])
