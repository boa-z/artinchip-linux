#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble the D213ECV nightly from the default PIO build and stock USB inputs."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from aic_firmware import parse_aiburn, require, sha256
from components import LOCK as COMPONENTS, revision
from d213_aicfw import encode
from d213_firmware import ROOT, check_env, verify_image
from d213_ind import LOCK, check_updater, nand_targets, updater_files

OUTPUT = ROOT / 'output'
BOOT = OUTPUT / ('nand-' + LOCK['u-boot'])
NAME = 'd213ecv-demo-v4-0-spinand'


def stock():
    if 'D213_UPDATERS' in os.environ:
        return updater_files(Path(os.environ['D213_UPDATERS']))
    pin = LOCK['baseline']
    cache = ROOT / '.cache/dl/d213'
    cache.mkdir(parents=True, exist_ok=True)
    image = cache / (pin['sha256'] + '.img')
    if not image.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / 'baseline.img'
            subprocess.run(['curl', '-fsSL', '--retry', '4', '-o', part, pin['url']], check=True)
            require(sha256(part) == pin['sha256'], 'Baseline download mismatch')
            part.replace(image)
    require(sha256(image) == pin['sha256'], 'Baseline cache mismatch')
    files = {c.name: c.payload for c in parse_aiburn(image.read_bytes())[1]
             if c.name.startswith('image.updater.')}
    require(files.keys() == LOCK['updater'].keys(), 'Wrong stock component set')
    check_updater(files)
    with tempfile.TemporaryDirectory() as temp:
        env = Path(temp) / 'env.bin'
        env.write_bytes(files['image.updater.env'])
        check_env(env)
    return files


def build():
    linux = OUTPUT / 'd213-p0' / ('build-' + revision('linux'))
    fit = OUTPUT / 'd21x-d213-p0-falcon'
    sbi = OUTPUT / 'd21x-modern-spl'
    boot = BOOT / 'obj'
    rootfs = OUTPUT / 'd213ecv-demo128-nand/images/rootfs.ubifs'
    meta = json.loads((fit / 'manifest.json').read_text())
    require(meta['profile'] == 'd213-p0' and meta['linux_commit'] == revision('linux') and
            meta['linux'] == sha256(linux / 'arch/riscv/boot/Image'), 'Rebuild default Linux FIT')
    require(meta['opensbi'] == revision('opensbi') and
            meta['firmware']['fw_dynamic.bin'] == sha256(sbi / 'fw_dynamic.bin'), 'Stale OpenSBI')
    release = (boot / 'include/config/uboot.release').read_text().strip()
    require(LOCK['u-boot'][:12] in release and 'dirty' not in release, 'Stale NAND U-Boot')
    files = stock()
    files.update(nand_targets(ROOT, boot, linux, sbi, rootfs, fit))
    image = encode(files, '1.0.0')
    dest = ROOT / 'artifacts/nightly'
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / (NAME + '.img')
        path.write_bytes(image)
        report = verify_image(path, allow_system_update=True, full_falcon=True)
        sources = json.loads((ROOT / 'sources.lock.json').read_text())
        project = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        report.update(board='D213ECV-DEMO-V4-0', project=project, uboot_release=release,
                      kernel_release=COMPONENTS['linux']['release'], updater=LOCK['updater'],
                      source=dict(linux=revision('linux'), uboot=LOCK['u-boot'],
                                  opensbi=revision('opensbi'), buildroot=sources['buildroot']['commit']))
        path.with_suffix('.json').write_text(json.dumps(report, indent=2) + chr(10))
        checksums = ''.join(f'{sha256(f)}  {f.name}'+chr(10) for f in (path, path.with_suffix('.json')))
        (path.parent / 'SHA256SUMS').write_text(checksums)
        for file in path.parent.iterdir():
            file.replace(dest / file.name)
    print(checksums)


if __name__ == '__main__':
    build()
