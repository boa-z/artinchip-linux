#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build an OS update for a D213 already running the U-Boot USB updater."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from boot_contract import check_config
from firmware import ROOT, check_fit, check_rootfs, nand_config, require, sha256, write_image


def main(release, base, tip, luban):
    out = ROOT / 'artifacts/d21x'
    work = ROOT / f'output/d21x-{release}'
    linux = work / f'linux-{release}'
    fit = out / 'kernel.itb'
    root = ROOT / 'output/d213ecv-demo128-nand/images/rootfs.ubifs'
    report = check_fit(fit, require_hashes=True)
    records = report['images']
    require([r['type'] for r in records] == ['kernel', 'firmware', 'flat_dt'] and
            records[0].get('release') == release, 'Unexpected kernel or FIT contents')
    config = check_config(linux / '.config')
    require(config['sbi_v01'] == 'y', 'Legacy SBI calls are required')
    for record, source in zip(records, [linux / 'arch/riscv/boot/Image',
                                        work / 'sbi/platform/generic/firmware/fw_dynamic.bin',
                                        linux / 'arch/riscv/boot/dts/artinchip/d213ecv-demo128-nand.dtb']):
        require(record['sha256'] == sha256(source), 'Stale FIT payload')
    filesystem = check_rootfs(root)
    name = 'rootfs_page_2k_block_128k.ubifs'
    cfg = nand_config({
        'kernel': {'file': fit.name, 'attr': ['mtd', 'required'], 'part': ['kernel']},
        'rootfs': {'file': 'rootfs*.ubifs', 'attr': ['ubi', 'required'], 'part': ['ubiroot:rootfs']},
    }, release)
    dest = out / 'd213ecv-stage1.img'
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        shutil.copyfile(fit, stage / fit.name)
        shutil.copyfile(root, stage / name)
        image, firmware = write_image(stage, cfg)
        parts = firmware['components']
        require([r['name'] for r in parts] == ['image.info', 'image.target.kernel', 'image.target.rootfs']
                and [r['sha256'] for r in parts[1:]] == [sha256(fit), sha256(root)], 'Unexpected update plan')
        image.replace(dest)
    shutil.copyfile(linux / '.config', out / 'linux.config')
    shutil.copyfile(work / 'opensbi/COPYING.BSD', out / 'OpenSBI.LICENSE')
    manifest = {'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                'dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                'linux': release, 'reference': [base, tip], 'soc_patch': sha256(work / 'soc.patch'),
                'luban_opensbi': luban, 'fit': report, 'rootfs': filesystem, 'firmware': firmware,
                'config': config, 'hardware_boot': 'not_verified', 'requires_uboot_stage': 1}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    files = [dest, fit, fit.with_suffix('.txt'), fit.with_suffix('.json'), out / 'linux.config',
             out / 'OpenSBI.LICENSE', out / 'manifest.json']
    (out / 'SHA256SUMS').write_text(''.join(f'{sha256(p)}  {p.name}\n' for p in files))
    print(f'{sha256(dest)}  {dest.name}')


if __name__ == '__main__':
    main(*sys.argv[1:])
