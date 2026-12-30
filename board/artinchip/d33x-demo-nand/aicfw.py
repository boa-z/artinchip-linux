# SPDX-License-Identifier: MIT
"""Build and check a D33x Demo NAND full-disk image with the stock USB updater."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

from aic_firmware import check_aic, encode_aiburn, parse_aiburn, require, sha256
from boot_image import PAGE, aic_image, check_resource, page_table, private_data, resource
from verify import BLOCK, LAYOUT, boot_nand, check_rootfs, read_fit


LOCK = json.loads(Path(__file__).with_name('stock.lock.json').read_text())
STOCK = Path(__file__).with_name('stock')
UPDATER = {'ddr': 0x30044000, 'env': 0x41000000, 'uboot': 0x41800000,
           'logo': 0x42400000, 'spl': 0x40060000}
TARGETS = {'spl': 'spl', 'uboot': 'uboot', 'env': 'env;env_r', 'logo': 'logo',
           'kernel': 'kernel', 'recovery': 'recovery', 'rootfs': 'ubiroot:rootfs'}
FILES = {'ddr': 'usbupg-ddr-init.aic', 'spl': 'u-boot-spl-dtb.aic', 'env': 'env.bin',
         'uboot': 'u-boot.itb', 'logo': 'logo.itb', 'kernel': 'kernel.itb',
         'recovery': 'recovery.itb', 'rootfs': 'rootfs_page_2k_block_128k.ubifs'}
NAME = 'd33x-demo-nand.img'


def records():
    for key, address in UPDATER.items():
        flags = 'required;run' if key in ('ddr', 'spl') else 'required'
        yield 'image.updater.' + key, '', address, flags, FILES[key]
    yield 'image.info', '', 0xffffffff, 'required', 'info.bin'
    for key, partition in TARGETS.items():
        flags = 'ubi;required' if key == 'rootfs' else 'mtd;required'
        yield 'image.target.' + key, partition, 0xffffffff, flags, FILES[key]


def encode(payloads, version):
    return encode_aiburn(payloads, version, records(), platform='d33x', product='demo_nand',
                         media='spi-nand', page=PAGE // 1024, block=BLOCK // 1024, layout=LAYOUT)


def decode(data):
    media, parts = parse_aiburn(data)
    require(media == 'spi-nand', 'Expected SPI NAND')
    payloads = {c.name: c.payload for c in parts if c.name != 'image.info'}
    version = data[136:200].rstrip(bytes(1)).decode('ascii')
    # Re-encoding also checks board identity, addresses, order, flags and padding.
    require(encode(payloads, version) == data, 'Unexpected D33x Demo NAND metadata or layout')
    for name, digest in LOCK['components'].items():
        require(hashlib.sha256(payloads[name]).hexdigest() == digest, f'Stock mismatch: {name}')
    return parts, payloads


def stock_pbp(payloads):
    ddr = payloads['image.updater.ddr']
    check_aic(ddr)
    offset, size = struct.unpack_from('<II', ddr, 72)
    pbp = ddr[offset:offset + size]
    check_resource(pbp, b'PBP2')
    return pbp


def stock_components(directory=STOCK):
    payloads = {}
    for name, digest in LOCK['components'].items():
        path = directory / FILES[name.split('.')[-1]]
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f'Stock mismatch: {path.name}')
        payloads[name] = data
    return payloads


def target_spl(out, payloads):
    private = resource(b'PDAT', private_data())
    require(private == (out / 'ddr_init.bin').read_bytes(), 'Stale D33x DDR parameters')
    return aic_image(stock_pbp(payloads), private, (out / 'u-boot-spl.bin').read_bytes())


def assemble(out):
    payloads = stock_components()
    payloads['image.target.spl'] = target_spl(out, payloads)
    payloads['image.target.uboot'] = (out / 'u-boot.itb').read_bytes()
    payloads['image.target.kernel'] = (out / 'kernel.itb').read_bytes()
    payloads['image.target.rootfs'] = (out / 'images/rootfs.ubifs').read_bytes()
    return encode(payloads, '1.0.0')


def validate(data, out):
    parts, payloads = decode(data)
    check_rootfs(out)
    spl = payloads['image.target.spl']
    check_aic(spl)
    require(spl == target_spl(out, payloads), 'Mismatched SPL or DDR resources')
    require(payloads['image.target.rootfs'] == (out / 'images/rootfs.ubifs').read_bytes(),
            'Mismatched UBIFS')
    for key, binary in [('kernel', 'Image.gz'), ('uboot', 'u-boot.bin')]:
        fit = out / FILES[key]
        require(fit.read_bytes() == payloads['image.target.' + key], f'Stale {key} FIT')
        images = read_fit(fit, key)
        for name, file in [(key, binary), ('opensbi', 'fw_dynamic.bin'), ('fdt-1', 'd33x-demo-nand.dtb')]:
            require(images[name] == (out / file).read_bytes(), f'Mismatched {key} FIT {name}')
    return parts


def check_plan(flash, image, parts):
    command = [flash, 'burn', image, '--plan', '--json']
    plan = json.loads(subprocess.check_output(command))
    require(plan['mode'] == 0 and len(plan['components']) == len(parts), 'Expected full-disk plan')
    for item, part in zip(plan['components'], parts):
        require(item['selected'] and item['name'] == part.name and item['partition'] == part.partition
                and item['size'] == len(part.payload) and int(item['crc'], 16) == zlib.crc32(part.payload),
                f'Flash plan mismatch: {part.name}')
    print(f'Full-disk plan validated for {len(parts)} components')


def report(data, parts):
    return {'target': 'd33x-demo-nand', 'stock': LOCK['source'], 'stock_sha256': LOCK['sha256'],
            'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data),
            'hardware_flash': 'not_verified',
            'components': [dict(c.record(), ram=hex(c.ram), attributes=c.attributes.decode(),
                                stock=c.name in LOCK['components']) for c in parts]}


def boot_package(qemu, out, tmp, parts):
    regions = {}
    for part in parts:
        if not part.name.startswith('image.target.'):
            continue
        payload = part.payload
        if part.partition == 'ubiroot:rootfs':
            # The updater creates a UBI volume and writes the UBIFS component.
            (tmp / 'rootfs.ubifs').write_bytes(payload)
            (tmp / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nvol_id=0\nvol_type=dynamic\nvol_name=rootfs\n'
                                         'vol_flags=autoresize\nimage=rootfs.ubifs\n')
            subprocess.run([out.resolve() / 'host/sbin/ubinize', '-m', str(PAGE), '-p', str(BLOCK),
                            '-s', str(PAGE), '-o', 'rootfs.ubi', 'ubi.cfg'], cwd=tmp, check=True)
            regions['ubiroot'] = tmp / 'rootfs.ubi'
            continue
        if part.partition == 'spl':
            payload = page_table(payload) + payload
        for name in part.partition.split(';'):
            regions[name] = tmp / name
            regions[name].write_bytes(payload)
    boot_nand(qemu, out, tmp, regions, stock_ddr=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--boot-images', action='store_true')
    parser.add_argument('--assemble', action='store_true', help='Use the bundled factory components')
    parser.add_argument('--flash', help='Check the offline artinchip-flash plan')
    parser.add_argument('--qemu', help='Boot the packaged targets on disposable NAND')
    args = parser.parse_args()
    if args.boot_images:
        payloads = stock_components()
        (args.out / FILES['spl']).write_bytes(target_spl(args.out, payloads))
        (args.out / FILES['ddr']).write_bytes(payloads['image.updater.ddr'])
        return
    image = args.dest / NAME
    data = assemble(args.out) if args.assemble else image.read_bytes()
    parts = validate(data, args.out)
    manifest = json.dumps(report(data, parts), indent=2) + chr(10)
    if args.assemble:
        args.dest.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.dest) as folder:
            staged = Path(folder) / NAME
            staged.write_bytes(data)
            meta = staged.with_suffix('.json')
            meta.write_text(manifest)
            sums = staged.parent / 'SHA256SUMS'
            sums.write_text(''.join(f'{sha256(p)}  {p.name}\n' for p in (staged, meta)))
            for path in (staged, meta, sums):
                path.replace(args.dest / path.name)
    require(image.with_suffix('.json').read_text() == manifest, 'Manifest mismatch')
    print(f'{image}  {len(data)} bytes  SHA256 {sha256(image)}', flush=True)
    if args.flash:
        check_plan(args.flash, image, parts)
    if args.qemu:
        with tempfile.TemporaryDirectory() as folder:
            boot_package(args.qemu, args.out, Path(folder), parts)


if __name__ == '__main__':
    main()
