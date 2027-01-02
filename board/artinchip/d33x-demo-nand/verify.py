# SPDX-License-Identifier: MIT
"""Boot the FIT payloads and read the same FIT back through Linux SPI NAND."""
import argparse
import gzip
from pathlib import Path
import tempfile

from aic_firmware import check_ubifs, fdtget, inspect_fit, partition_map, require, sha256
from d21x_console import console
from boot_image import PAGE, aic_image, page_table, private_data, resource


# Luban target/d33x/demo_nand/image_cfg.json, in KiB and MTD order.
PARTITIONS = {
    'spl': 512, 'uboot': 1536, 'userid': 256, 'bbt': 256, 'env': 256, 'env_r': 256,
    'falcon': 256, 'logo': 768, 'kernel': 32768, 'recovery': 16384,
    'ubiroot': 65536, 'ubisystem': 12288,
}
OOB = 64
BLOCK = 128 << 10
NAND_SIZE = 128 << 20
LAYOUT = partition_map({
    'size': NAND_SIZE,
    'eraseblock_size': BLOCK,
    'partitions': [dict(name=name, size=kib * 1024) for name, kib in PARTITIONS.items()],
})


def check_rootfs(out):
    images = out / 'images'
    capacity = LAYOUT['ubiroot']['size']
    check_ubifs(images / 'rootfs.ubifs', page_size=PAGE, leb_size=BLOCK - 2 * PAGE,
                max_leb_count=capacity // BLOCK)
    ubi = images / 'rootfs.ubi'
    size = ubi.stat().st_size
    require(0 < size <= capacity and size % BLOCK == 0, 'Invalid ubiroot image size')
    with ubi.open('rb') as stream:
        require(stream.read(4) == b'UBI#', 'Missing UBI erase counter header')


def read_fit(fit, partition):
    require(fit.stat().st_size <= LAYOUT[partition]['size'], f'{fit.name} exceeds {partition}')
    payloads = {}

    def extract(record, path, properties):
        payloads[record['name']] = path.read_bytes()

    info = inspect_fit(fit, require_hashes=True, inspect_payload=extract)
    conf = '/configurations/' + info['default_configuration']
    executable = 'kernel' if partition == 'kernel' else 'loadables'
    for prop, name in [(executable, partition), ('firmware', 'opensbi'), ('fdt', 'fdt-1')]:
        require(fdtget(fit, conf, prop) == name, f'Unexpected FIT {prop}')
    for name, address in [(partition, '40200000'), ('opensbi', '40000000')]:
        for prop in ('load', 'entry'):
            require(fdtget(fit, '/images/' + name, prop, 'x') == address,
                    f'Wrong {prop} address for {name}')
    return payloads


def verify(qemu, out, tmp, uboot=False, spl=False):
    uboot = uboot or spl
    fit = out / 'kernel.itb'
    payloads = read_fit(fit, 'kernel')
    regions = {'kernel': fit, 'ubiroot': out / 'images/rootfs.ubi'}
    if uboot:
        config = (out / 'uboot.config').read_text().splitlines()
        for setting in ('CONFIG_TARGET_D33X_BGA_DEMO_MB_V1_0=y', 'CONFIG_SYS_BOARD="d33x-bga-demo-mb-v1-0"',
                        'CONFIG_SPL=y', 'CONFIG_SPL_RISCV_MMODE=y', 'CONFIG_RISCV_SMODE=y',
                        'CONFIG_SPL_TEXT_BASE=0x40060100', 'CONFIG_SPL_LOAD_FIT_ADDRESS=0x41800000'):
            require(setting in config, f'Unexpected U-Boot configuration, expected {setting}')
        regions['uboot'] = out / 'u-boot.itb'
        boot = read_fit(regions['uboot'], 'uboot')
        for name in ('opensbi', 'fdt-1'):
            require(boot[name] == payloads[name], f'FITs disagree on {name}')
        if spl:
            regions['spl'] = tmp / 'spl.bin'
            private = (out / 'ddr_init.bin').read_bytes()
            require(private == resource(b'PDAT', private_data()), 'Stale D33x PDAT')
            pbp = resource(b'PBP2', (out / 'qemu-pbp.bin').read_bytes())
            loader = aic_image(pbp, private, (out / 'u-boot-spl.bin').read_bytes())
            regions['spl'].write_bytes(page_table(loader) + loader)
        else:
            image = tmp / 'u-boot.bin'
            image.write_bytes(boot['uboot'])
    else:
        image = tmp / 'Image'
        image.write_bytes(gzip.decompress(payloads['kernel']))
    dtb = tmp / 'board.dtb'
    dtb.write_bytes(payloads['fdt-1'])
    require(fdtget(dtb, '/memory@40000000', 'reg', 'x') == '0 40000000 0 10000000',
            'Expected 256 MiB at 0x40000000')
    require(fdtget(dtb, '/aliases', 'serial8') == '/soc/serial@8710000', 'Expected R_UART0')
    require(fdtget(dtb, '/chosen', 'stdout-path') == 'serial8:115200n8', 'Wrong stdout')
    boot_args = []
    if not spl:
        entry = out / 'entry.bin'
        require(entry.read_bytes()[0x40000:] == payloads['opensbi'], 'OpenSBI mismatch')
        require(entry.stat().st_size <= 1 << 20, 'Entry overlaps E907 reservation')
        boot_args = ['-bios', entry, '-kernel', image, '-dtb', dtb]
    boot_nand(qemu, out, tmp, regions, boot_args)


def boot_nand(qemu, out, tmp, regions, boot_args=(), *, stock_ddr=False):
    fit = regions['kernel']
    uboot = 'uboot' in regions
    spl = 'spl' in regions
    if spl:
        boot_args = ['-bios', out / 'artinchip-d33x-nand-rom.bin']
    if stock_ddr:
        boot_args += ['-global', 'artinchip-d33x-ddr.experimental-demo132-training=on']

    nand = tmp / 'nand.raw'
    with nand.open('wb') as flash:
        erased = b'\xff' * ((PAGE + OOB) * 512)
        for _ in range(NAND_SIZE // (512 * PAGE)):
            flash.write(erased)
        for name, path in regions.items():
            require(path.stat().st_size <= LAYOUT[name]['size'], f'Oversized NAND region {name}')
            flash.seek(LAYOUT[name]['offset'] // PAGE * (PAGE + OOB))
            with path.open('rb') as src:
                while page := src.read(PAGE):
                    flash.write(page)
                    flash.seek(OOB, 1)

    cmd = [qemu, '-machine', 'artinchip-d33x-demo', '-smp', '2', '-m', '256M',
           '-display', 'none', '-monitor', 'none', '-serial', 'null', '-serial', 'stdio',
           *boot_args,
           '-drive', f'if=none,id=nand,format=raw,file={nand}',
           '-device', 'w25n01gv,bus=qspi0,drive=nand']
    reject = (b'Kernel panic', b'BUG:', b'WARNING:', b'UBIFS unavailable', b'job control turned off')
    if uboot:
        reject += (b'=> ', b'Bad Data Hash', b'Wrong Image Format')
    with console(cmd, reject=reject, timeout=240) as (expect, serial):
        if stock_ddr:
            expect(b'DRAM CLK : 936 MHz')
            expect(b'DRAM SIZE: 256 MB')
            expect(b'DDR init done.')
        if spl:
            expect(b'U-Boot SPL')
            expect(b'SPL: D33x DRAM 256 MiB (WRI and DT)')
            expect(b'SPL: reading D33x-BGA-DEMO-MB-V1-0 U-Boot FIT')
            for name in ('opensbi', 'uboot', 'fdt-1'):
                expect(f'Checking hash(es) for Image {name} ... sha256+ OK'.encode())
        if uboot:
            expect(b'Model: ArtInChip D33x-BGA-DEMO-MB-V1-0')
            expect(b'Reading 2048 byte(s)')
            rounded = (fit.stat().st_size + PAGE - 1) // PAGE * PAGE
            expect(f'Reading {rounded} byte(s)'.encode())
            expect(b"Trying 'kernel' kernel subimage")
            expect(b'Verifying Hash Integrity ... sha256+ OK')
            expect(b"Trying 'fdt-1' fdt subimage")
            expect(b'Verifying Hash Integrity ... sha256+ OK')
            expect(b'Starting kernel')
        expect(b'smp: Brought up 1 node, 2 CPUs')
        expect(b'console [ttyS8] enabled')
        expect(b'D33x Demo NAND console ready')
        expect(b'# ')
        serial.write(b'cat /proc/mounts\r')
        expect(b'ubi0:rootfs / ubifs ro,')
        expect(b'# ')
        serial.write(b'hostname\r')
        expect(b'ArtInChip-Device')
        expect(b'# ')
        serial.write(b'cat /proc/mtd\r')
        for index, (name, kib) in enumerate(PARTITIONS.items()):
            expect(f'mtd{index}: {kib * 1024:08x} {BLOCK:08x} "{name}"'.encode())
        expect(b'# ')
        for name in ('uboot', 'kernel') if uboot else ('kernel',):
            path = regions[name]
            index = list(PARTITIONS).index(name)
            serial.write(f'head -c {path.stat().st_size} /dev/mtd{index} | sha256sum\r'.encode())
            expect(sha256(path).encode())
            expect(b'# ')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--qemu')
    parser.add_argument('--uboot', action='store_true')
    parser.add_argument('--spl', action='store_true')
    args = parser.parse_args()
    if (args.uboot or args.spl) and not args.qemu:
        parser.error('Boot verification requires --qemu')
    check_rootfs(args.out)
    if args.qemu:
        with tempfile.TemporaryDirectory() as folder:
            verify(args.qemu, args.out, Path(folder), args.uboot, args.spl)
