#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble the D213ECV nightly from the default PIO build and stock USB inputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from firmware_api import D213_PROFILE, parse_aiburn, require, sha256
from build import D213, target_info
from components import revision
from d213_firmware import ROOT, check_env, verify_image
from d213_ind import LOCK, check_updater, nand_targets, updater_files

OUTPUT = ROOT / 'output'
BOOT = OUTPUT / ('nand-' + revision('u-boot'))
TARGET = target_info(D213)
NAME = TARGET['board'] + '-spinand'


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
    rootfs = ROOT / TARGET['output'] / 'images/rootfs.ubifs'
    meta = json.loads((fit / 'manifest.json').read_text())
    require(meta['profile'] == 'd213-p0' and meta['linux_commit'] == revision('linux') and
            meta['linux'] == sha256(linux / 'arch/riscv/boot/Image'), 'Rebuild default Linux FIT')
    require(meta['opensbi'] == revision('opensbi') and
            meta['firmware']['fw_dynamic.bin'] == sha256(sbi / 'fw_dynamic.bin'), 'Stale OpenSBI')
    package(linux, fit, sbi, boot, rootfs, revision('linux'), NAME, 'nightly')


def package(linux, fit, sbi, boot, rootfs, kernel_commit, name, profile):
    release = (boot / 'include/config/uboot.release').read_text().strip()
    require(revision('u-boot')[:12] in release and 'dirty' not in release, 'Stale NAND U-Boot')
    files = stock()
    files.update(nand_targets(ROOT, boot, linux, sbi, rootfs, fit))
    image = D213_PROFILE.encode(files, '1.0.0')
    D213_PROFILE.verify(image)
    dest = ROOT / 'artifacts' / profile
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / (name + '.img')
        path.write_bytes(image)
        report = verify_image(path, allow_system_update=True, full_falcon=True)
        sources = json.loads((ROOT / 'sources.lock.json').read_text())
        project = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        report.update(board=TARGET['board'].upper(), project=project, uboot_release=release,
                      family=TARGET['family'], soc=TARGET['soc'], media=TARGET['media'], target=D213,
                      kernel_release=(linux / 'include/config/kernel.release').read_text().strip(),
                      profile=profile, updater=LOCK['updater'],
                      source=dict(linux=kernel_commit, uboot=revision('u-boot'),
                                  opensbi=revision('opensbi'), buildroot=sources['buildroot']['commit']))
        path.with_suffix('.json').write_text(json.dumps(report, indent=2) + chr(10))
        checksums = ''.join(f'{sha256(f)}  {f.name}'+chr(10) for f in (path, path.with_suffix('.json')))
        (path.parent / 'SHA256SUMS').write_text(checksums)
        for file in path.parent.iterdir():
            file.replace(dest / file.name)
    print(checksums)


def p0_image():
    pin = json.loads((ROOT / 'upstream.lock.json').read_text())
    linux = OUTPUT / 'upstream' / ('p0-' + pin['tip'])
    sbi = OUTPUT / 'd21x-modern-spl'
    meta = json.loads((sbi / 'opensbi.json').read_text())
    require(meta['revision'] == revision('opensbi') and
            meta['sha256']['fw_dynamic.bin'] == sha256(sbi / 'fw_dynamic.bin'), 'Stale OpenSBI')
    require((linux / 'include/config/kernel.release').read_text().strip().endswith('-d213-p0'),
            'Expected the D213 P0 initramfs kernel')
    package(linux, None, sbi, BOOT / 'obj', ROOT / TARGET['output'] / 'images/rootfs.ubifs',
            pin['tip'], 'd213ecv-p0', 'p0')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--p0', action='store_true')
    if parser.parse_args().p0:
        p0_image()
    else:
        build()
