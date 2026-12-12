#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Package a BROM diagnostic with the same boot chain as the tested candidate."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from boot_contract import check_config
from firmware import ROOT, check_fit, fdtget, require, sha256


def main():
    base = ROOT / 'artifacts/d21x-brom'
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ('rescue', 'rescue-dmaengine', 'rescue-pio', 'nand-pio', 'daily-pio'):
        mode.add_argument('--' + name, action='store_const', dest='variant', const=name)
    variant = parser.parse_args().variant or 'medany'
    debug = ROOT / f'artifacts/d21x-{variant}-trace'
    for directory in (base, debug):
        subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=directory, check=True)
    original = json.loads((base / 'firmware-manifest.json').read_text())
    source = original['kernel_source'].copy()
    fit = debug / 'trace.itb'
    baseline = debug / 'base.itb'
    require(check_fit(baseline, True) == source['fit'], 'Wrong BROM baseline')
    report = check_fit(fit, True)
    images = report['images']
    require(images[1:] == source['fit']['images'][1:] and images[0]['release'] == source['linux']
            and images[0]['sha256'] != source['fit']['images'][0]['sha256'], 'Expected only Linux to change')
    for prop in ('load', 'entry'):
        require(fdtget(fit, '/images/kernel', prop, 'x') == '40000000', 'Unexpected trace address')
    config = debug / 'trace.config'
    patches = {p.name: sha256(p) for p in sorted(debug.glob('*.patch'))}
    daily = variant == 'daily-pio'
    if daily:
        require(set(patches) == {'d21x-spi0-pio.patch'} and 'CONFIG_D213ECV_EARLY_DEBUG=y' not in config.read_text(),
                'Unexpected instrumentation in daily build')
    else:
        require('d21x-vm-trace.patch' in patches, 'Missing VM instrumentation')
    source.pop('firmware')  # Stage 1 container belongs to the uninstrumented build.
    source.update(fit=report, config=check_config(config, diagnostic=not daily),
                  diagnostic={'base_brom': original['firmware']['sha256'], 'patches': patches,
                              'symbols': sha256(debug / 'System.map'),
                              'config': sha256(config), 'fit': sha256(fit),
                              'revision': (debug / 'trace-source.txt').read_text().strip()})
    if variant.endswith('-pio'):
        require('d21x-spi0-pio.patch' in patches, 'Missing SPI0 PIO patch')
        source['diagnostic']['spi0_pio'] = True
    if daily:
        source['profile'] = variant
    if variant in ('nand-pio', 'daily-pio'):
        require('# CONFIG_BLK_DEV_INITRD is not set' in config.read_text().splitlines(), 'Expected NAND root only')
        source['diagnostic']['nand_root'] = True
    if variant == 'rescue-dmaengine':
        require({'CONFIG_ARTINCHIP_DMA=y', '# CONFIG_ARTINCHIP_DDMA is not set'} <= set(config.read_text().splitlines())
                and 'd21x-dmaengine.patch' in patches and 'd21x-spi0-pio.patch' not in patches,
                'Expected the generic DMAengine path')
        source['diagnostic']['dmaengine'] = True
    if variant.startswith('rescue'):
        require('CONFIG_INITRAMFS_SOURCE="d21x-rescue/list"' in config.read_text(), 'Missing rescue initramfs')
        source['diagnostic']['rescue'] = True
    with tempfile.TemporaryDirectory(dir=base.parent) as tmp:
        stage = Path(tmp) / 'package'
        manifest = Path(tmp) / 'trace.json'
        manifest.write_text(json.dumps(source))
        subprocess.run([sys.executable, 'scripts/firmware.py', 'pack', '--components',
                        '.cache/vendor-boot/d21x-components', '--rootfs',
                        'output/d213ecv-demo128-nand/images/rootfs.ubifs', '--kernel', fit,
                        '--output', stage, '--system-update', '--d21x-brom', manifest], cwd=ROOT, check=True)
        result = json.loads((stage / 'firmware-manifest.json').read_text())

        allowed = {'image.info', 'image.target.kernel'}
        if daily:
            allowed.add('image.target.env')

        def unchanged(build):
            return [c for c in build['firmware']['components'] if c['name'] not in allowed]

        require(unchanged(original) == unchanged(result), 'Unexpected change outside profile')
        dest = base.with_name(f'd21x-brom-{variant}')
        dest.mkdir(exist_ok=True)
        for item in stage.iterdir():
            item.replace(dest / item.name)
        print(sha256(dest / 'd213ecv-brom.img'), dest.name + '/d213ecv-brom.img')


if __name__ == '__main__':
    main()
