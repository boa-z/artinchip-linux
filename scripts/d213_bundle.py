# SPDX-License-Identifier: MIT
"""Assemble and verify the full D213ECV mode-0 BROM bundle."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from boot_media import write_media
from brom import TARGETS, UPDATER, read_components
from firmware import ROOT, nand_config, require, sha256, verify_image, write_image

P10 = '3b01f53829e3736ea373c255e5363dd534d3132ad30c0748952306325a8cad60'


def components(path):
    verified = verify_image(path, allow_system_update=True, full_falcon=True)
    return read_components(path, verified, 'artinchip-flash', falcon=True)


def publish(stage, parts, base, info):
    cfg = nand_config({}, '7.4.0-rc6')
    for key, addr in UPDATER.items():
        name = key + '.bin'
        (stage / name).write_bytes(parts['image.updater.' + key])
        attrs = ['required', 'run'] if key in ('ddr', 'spl') else ['required']
        cfg['image']['updater'][key] = dict(file=name, ram=f'0x{addr:08x}', attr=attrs)
    for key, part in dict(TARGETS, falcon='falcon').items():
        root = key == 'rootfs'
        name = 'rootfs_page_2k_block_128k.ubifs' if root else 'target-' + key + '.bin'
        (stage / name).write_bytes(parts['image.target.' + key])
        cfg['image']['target'][key] = dict(file='rootfs*.ubifs' if root else name,
                                           part=part.split(';'), attr=['ubi' if root else 'mtd', 'required'])
    image, _ = write_image(stage, cfg, system_update=True, full_falcon=True)
    actual = components(image)
    for key in parts:
        if key != 'image.info':
            require(actual[key] == parts[key], f'Unexpected change to {key}')
    plan = json.loads(subprocess.check_output(['artinchip-flash', 'burn', image, '--plan', '--json']))
    require(plan['mode'] == 0 and len(plan['components']) == len(parts) and
            all(c['selected'] for c in plan['components']) and
            {c['name'] for c in plan['components']} == set(parts), 'Expected complete BROM plan')
    digest = sha256(image)
    info.update(image_sha256=digest, brom_components=len(parts))
    (stage / 'current.json').write_text(json.dumps(info, indent=2) + '\n')
    (stage / 'current.sha256').write_text(f'{digest}  {base.name}\n')
    for suffix in ('.json', '.sha256'):
        (stage / ('current' + suffix)).replace(base.with_suffix(suffix))
    image.replace(base)
    return digest


def main():
    import argparse
    import struct
    from d213_tpl import nand_image, tpl_version

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proper', action='store_true', help='Embed built U-Boot and its control DTB')
    parser.add_argument('--media', action='store_true', help='Export verified Linux FIT for SD/USB')
    parser.add_argument('--linux-build', type=Path, help='Embed the d213-linux.sh kernel and SID cells')
    parser.add_argument('build', type=Path)
    parser.add_argument('revision')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/d213ecv-full-brom.img')
    args = parser.parse_args()
    outputs = {args.output.name, args.output.with_suffix('.sha256').name}
    if args.media and (not args.linux_build or outputs & {'linux.itb', 'linux.itb.sha256', 'extlinux'}):
        parser.error('--media requires --linux-build and a separate BROM image path')
    if args.linux_build and not args.proper:
        parser.error('--linux-build requires --proper')
    tpl = args.build / 'tpl/u-boot-tpl.bin'
    spl = args.build / 'spl/u-boot-spl.bin'
    cold = nand_image(tpl.read_bytes(), spl.read_bytes())
    require(cold == (args.build / 'nand.aic').read_bytes(), 'Stale NAND image')
    fallback = ROOT / 'output/d213-ddr/p10/d213ecv-full-brom.img'
    require(sha256(fallback) == P10, 'Expected P10 recovery bundle')
    parts = components(fallback)
    parts['image.target.spl'] = cold
    meta = json.loads(fallback.with_suffix('.json').read_text())
    info = {k: meta[k] for k in ('profile', 'linux', 'fit_bytes', 'fit_sha256')}
    info.update(version=tpl_version(tpl.read_bytes()), recovery_base_sha256=P10, tpl_revision=args.revision,
                tpl_sha256=sha256(tpl), spl_sha256=sha256(spl),
                nand_sha256=sha256(args.build / 'nand.aic'),
                extension=struct.unpack_from('<I', cold, 80)[0])
    if info['version'] == 'TPL-05':
        from d213_tpl_wdt import watchdog_fit
        fit = watchdog_fit(parts['image.target.kernel'])
        if args.proper:
            from d213_proper import proper_fit
            binary = args.build / 'u-boot.bin'
            dtb = args.build / 'u-boot.dtb'
            fit = proper_fit(fit, binary.read_bytes(), dtb.read_bytes())
            info.update(proper_sha256=sha256(binary), control_source_sha256=sha256(dtb))
        if args.linux_build:
            from d213_linux import BOOT, REVISION, linux_fit
            fit = linux_fit(fit, args.linux_build)
            info.update(linux=REVISION, linux_sha256=sha256(args.linux_build / BOOT / 'Image'))
        parts['image.target.kernel'] = fit
        info.update(fit_bytes=len(fit), fit_sha256=hashlib.sha256(fit).hexdigest(),
                    watchdog=True)
    require(not args.proper or 'proper_sha256' in info, 'Proper requires the TPL-05 profile')
    if args.media:
        from d213_falcon_audit import audit
        from d213_tpl_wdt import _Tree
        outer = parts['image.target.kernel']
        audit(outer)
        payload = _Tree(outer).image('linux-fit')
        require(len(payload) <= 12 << 20 and struct.unpack_from('>I', payload, 4)[0] == len(payload),
                'Media FIT length out of range')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent.resolve()) as folder:
        if args.proper:
            from d213_ind import proper_env
            parts['image.target.env'] = proper_env(Path(folder))
        digest = publish(Path(folder), parts, args.output, info)
    if args.media:
        write_media(args.output.parent, payload)
        print('Linux FIT', args.output.parent / 'linux.itb')
    print(info['version'], digest, args.output)


if __name__ == '__main__':
    main()
