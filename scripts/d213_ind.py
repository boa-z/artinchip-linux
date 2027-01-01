#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build D213ECV FITs and full NAND firmware from the current source outputs."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

from components import revision
from aic_firmware import require, sha256
from d213_aicfw import encode
from d213_falcon_audit import audit
from d213_firmware import BOARD, ROOT, UPDATER, check_env, check_rootfs, partitions
from d213_tpl import nand_image
from d213_tpl_wdt import _Tree, WDT

SRC = BOARD / 'mainline'
LOCK = json.loads((BOARD / 'ind.lock.json').read_text())
BUNDLE = 'd213ecv-full-brom.img'
BOOTCMD = 'bootcmd=bootflow scan -lb; bootm 41200000'


def updater_files(directory):
    require(set(LOCK['updater']) == {'image.updater.' + k for k in UPDATER}, 'Wrong updater set')
    parts = {key: (directory / key).read_bytes() for key in LOCK['updater']}
    check_updater(parts)
    check_env(directory / 'image.updater.env')
    return parts


def check_updater(parts):
    for name, digest in LOCK['updater'].items():
        require(hashlib.sha256(parts[name]).hexdigest() == digest, f'Unexpected {name}')


def check_targets(parts):
    outer = _Tree(parts['image.target.kernel'])
    standalone = _Tree(parts['image.target.uboot'])
    for key in ('opensbi', 'uboot', 'fdt-1'):
        require(standalone.image(key) == outer.image(key), f'Inconsistent {key}')
    require(_Tree(parts['image.target.logo']).image('boot').startswith(b'\x89PNG\r\n\x1a\n'),
            'Invalid boot logo')
    env = parts['image.target.env']
    require(len(env) == 0x20000 and env[4] == 1 and zlib.crc32(env[5:]) == int.from_bytes(env[:4], 'little')
            and BOOTCMD.encode() in env[5:].split(b'\0'), 'Invalid Proper environment')


def boot_logo():
    # A small D213 wordmark. Use truecolour RGBA like the panel's boot PNG.
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    glyphs = [(30, 17, 17, 17, 17, 17, 30), (14, 17, 1, 2, 4, 8, 31),
              (4, 12, 4, 4, 4, 4, 14), (30, 1, 1, 14, 1, 1, 30)]
    rows = []
    for y in range(9):
        line = bytearray(b'\x00')
        for x in range(25):
            i, col = divmod(x - 1, 6)
            lit = 0 <= i < 4 and col < 5 and 1 <= y <= 7 and glyphs[i][y - 1] & (16 >> col)
            line.extend((b'\x41\xd8\xbd\xff' if lit else b'\x10\x20\x33\xff') * 16)
        rows.append(line * 16)
    header = struct.pack('>IIBBBBB', 400, 144, 8, 6, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b''))


def trees(out, linux):
    layout = ''.join(f'partition@{p["offset"]:x} {{ label = "{n}"; '
                     f'reg = <0x{p["offset"]:x} 0x{p["size"]:x}>; read-only; }};\n'
                     for n, p in partitions().items())
    (out / 'nand-layout.dtsi').write_text(layout)
    features = ('SPI_DMA', 'TOUCH', 'BOARD_IO', 'GE', 'VE', 'PM', 'LVDS')
    dts = subprocess.check_output(['cpp', '-nostdinc', '-undef', '-D__DTS__', '-x', 'assembler-with-cpp',
                                   *['-DD21X_' + flag for flag in features], '-I', out, '-I', linux / 'include',
                                   '-I', linux / 'arch/riscv/boot/dts/artinchip', SRC / 'd213ecv.dts'])
    dtb = out / 'd213ecv.dtb'
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', dtb], input=dts, check=True)
    legacy = out / 'spl.dtb'
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', legacy, SRC / 'firmware.dts'], check=True)
    for path in (dtb, legacy, out / 'opensbi.dtb'):
        # OpenSBI reserves its resident memory. Keep the existing LVDS framebuffer carveout.
        subprocess.run(['fdtput', '-r', path, '/reserved-memory/firmware@40000000',
                        '/reserved-memory/firmware@47fe0000'], check=True)
        subprocess.run(['fdtput', '-p', '-t', 'x', path, '/reserved-memory/aic-logo@47700000',
                        'reg', '0', '47700000', '0', '258000'], check=True)
    subprocess.run(['fdtput', '-t', 's', legacy, '/soc/clint@24000000', 'compatible', 'thead,c900-clint'], check=True)
    rw = out / 'd213ecv-rw.dtb'
    shutil.copyfile(dtb, rw)
    subprocess.run(['fdtput', '-d', rw, '/soc/spi@10400000/flash@0/partitions/partition@2000000',
                    'read-only'], check=True)
    subprocess.run(['fdtput', '-t', 's', dtb, WDT, 'status', 'okay'], check=True)

def fit_images(out, linux, uboot, fit_dir=None):
    image = linux / 'arch/riscv/boot/Image'
    if fit_dir:
        # Use the board DTs with the NAND layout and rootfs policy.
        for name in ('Image.gz', 'd213ecv.dtb', 'd213ecv-rw.dtb'):
            shutil.copyfile(fit_dir / name, out / name)
        require(gzip.decompress((out / 'Image.gz').read_bytes()) == image.read_bytes(),
                'Board FIT and Linux build differ')
    else:
        (out / 'Image.gz').write_bytes(gzip.compress(image.read_bytes(), compresslevel=9, mtime=0))
        shutil.copyfile(linux / 'arch/riscv/boot/dts/artinchip/d213ecv-demo-v4-0.dtb', out / 'd213ecv.dtb')
        shutil.copyfile(out / 'd213ecv.dtb', out / 'd213ecv-rw.dtb')
    (out / 'linux.its').write_text((SRC / 'linux.its').read_text())
    subprocess.run(['mkimage', '-f', out / 'linux.its', out / 'linux.itb'], cwd=out, check=True)
    shutil.copyfile(uboot / 'u-boot.dtb', out / 'opensbi.dtb')
    subprocess.run(['fdtput', '-t', 's', out / 'opensbi.dtb',
                    '/soc/interrupt-controller@20000000', 'compatible', 'thead,c900-plic'], check=True)
    if fit_dir:
        from d213_proper import _control_dtb
        control = out / 'opensbi.dtb'
        control.write_bytes(_control_dtb(control.read_bytes(), _Tree((fit_dir / 'opensbi.dtb').read_bytes())))
    else:
        # OpenSBI inserts its actual firmware reservations during handoff.
        control = out / 'opensbi.dtb'
        tree = _Tree(control.read_bytes())
        for node in ('/reserved-memory/firmware@40000000', '/reserved-memory/firmware@47fe0000'):
            if tree.lib.fdt_path_offset(tree.buf, node.encode()) >= 0:
                subprocess.run(['fdtput', '-r', control, node], check=True)
        subprocess.run(['fdtput', '-p', '-t', 'x', control, '/reserved-memory/aic-logo@47700000',
                        'reg', '0', '47700000', '0', '258000'], check=True)
    shutil.copyfile(uboot / 'u-boot.bin', out / 'u-boot.bin')
    shutil.copyfile(uboot / 'u-boot.dtb', out / 'u-boot-control.dtb')
    (out / 'standalone.its').write_text((SRC / 'standalone.its').read_text())
    subprocess.run(['mkimage', '-f', out / 'standalone.its', out / 'u-boot.itb'], cwd=out, check=True)
    (out / 'boot.png').write_bytes(boot_logo())
    (out / 'logo.its').write_text((SRC / 'logo.its').read_text())
    subprocess.run(['mkimage', '-f', out / 'logo.its', out / 'logo.itb'], cwd=out, check=True)
    outer = out / 'outer.its'
    outer.write_text('''// SPDX-License-Identifier: MIT
/dts-v1/;
/ { description = "D213ECV autonomous OpenSBI and U-Boot"; #address-cells = <1>;
 images {
  opensbi { description = "OpenSBI generic"; data = /incbin/("fw_dynamic.bin"); type = "firmware"; arch = "riscv"; os = "opensbi"; compression = "none"; load = <0x40000000>; entry = <0x40000000>; hash-1 { algo = "sha256"; }; };
  linux-fit { description = "Linux FIT for bootm"; data = /incbin/("linux.itb"); type = "firmware"; arch = "riscv"; os = "linux"; compression = "none"; load = <0x41200000>; hash-1 { algo = "sha256"; }; };
  uboot { description = "U-Boot Proper"; data = /incbin/("u-boot.bin"); type = "standalone"; arch = "riscv"; os = "u-boot"; compression = "none"; load = <0x40200000>; entry = <0x40200000>; hash-1 { algo = "sha256"; }; };
  fdt-1 { description = "OpenSBI control DTB"; data = /incbin/("opensbi.dtb"); type = "flat_dt"; arch = "riscv"; compression = "none"; load = <0x44000000>; hash-1 { algo = "sha256"; };
  };
 };
 configurations { default = "conf-1"; conf-1 { description = "Load Linux and U-Boot"; firmware = "opensbi"; kernel = "linux-fit"; loadables = "linux-fit", "uboot"; fdt = "fdt-1"; }; };
};
''')
    subprocess.run(['mkimage', '-f', outer, out / 'kernel.itb'], cwd=out, check=True)
    audit((out / 'kernel.itb').read_bytes())


def proper_env(out):
    env = out / 'default.env'
    env.write_text(f'''arch=riscv
baudrate=115200
board=d213ecv-demo-v4-0
board_name=d213ecv-demo-v4-0
{BOOTCMD}
bootdelay=3
boot_targets=mmc0 usb0
kernel_addr_r=43000000
fdtfile=artinchip/d213ecv-demo-v4-0.dtb
fdt_addr_r=44000000
scriptaddr=44100000
pxefile_addr_r=44200000
ramdisk_addr_r=44400000
''')
    subprocess.run(['mkenvimage', '-r', '-s', '0x20000', '-o', out / 'env.bin', env], check=True)
    data = (out / 'env.bin').read_bytes()
    require(len(data) == 0x20000 and data[4] in (0, 1), 'Invalid generated environment')
    return data


def build(args):
    root = Path(args.root).resolve()
    uboot_bin = Path(args.uboot).resolve()
    uboot = uboot_bin.parent
    linux = Path(args.linux).resolve()
    sbi = Path(args.sbi).resolve()
    rootfs = Path(args.rootfs).resolve()
    payloads = nand_targets(root, uboot, linux, sbi, rootfs, args.linux_fit_dir)
    payloads.update(updater_files(Path(args.updaters)))
    image = encode(payloads, args.version)
    destination = root / args.output
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(image)
    manifest = {'version': args.version, 'image': sha256(destination),
                'components': {k: {'bytes': len(v), 'sha256': hashlib.sha256(v).hexdigest()}
                               for k, v in payloads.items()},
                'source': {'uboot': args.uboot_rev, 'linux': args.linux_rev,
                           'opensbi': args.opensbi_rev, 'buildroot': args.buildroot_rev},
                'updater_source': LOCK['updater']}
    destination.with_suffix('.json').write_text(json.dumps(manifest, indent=2) + '\n')
    destination.with_suffix('.sha256').write_text(f'{manifest["image"]}  {destination.name}\n')
    print(manifest['image'], destination)


def nand_targets(root, uboot, linux, sbi, rootfs, fit_dir):
    with tempfile.TemporaryDirectory(dir=root / 'output') as temp:
        out = Path(temp)
        shutil.copyfile(sbi / 'fw_dynamic.bin', out / 'fw_dynamic.bin')
        fit_images(out, linux, uboot, fit_dir)
        proper_env(out)
        payloads = {
            'image.target.rootfs': rootfs.read_bytes(),
            'image.target.kernel': (out / 'kernel.itb').read_bytes(),
            'image.target.spl': nand_image((uboot / 'tpl/u-boot-tpl.bin').read_bytes(),
                                          (uboot / 'spl/u-boot-spl.bin').read_bytes()),
            'image.target.uboot': (out / 'u-boot.itb').read_bytes(),
            'image.target.env': (out / 'env.bin').read_bytes(),
            'image.target.logo': (out / 'logo.itb').read_bytes(),
            'image.target.falcon': (out / 'd213ecv.dtb').read_bytes(),
        }
        check_rootfs(rootfs)
        check_targets(payloads)
        return payloads


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--uboot', required=True)
    parser.add_argument('--linux', required=True)
    parser.add_argument('--linux-fit-dir', type=Path, help='Board Falcon FIT directory')
    parser.add_argument('--sbi', required=True)
    parser.add_argument('--rootfs', required=True)
    parser.add_argument('--updaters', required=True)
    parser.add_argument('--root', default=ROOT)
    parser.add_argument('--output', default='artifacts/d213ecv-independent.img')
    parser.add_argument('--version', default='ind-01-07')
    parser.add_argument('--uboot-rev', default=LOCK['u-boot'])
    parser.add_argument('--linux-rev', default=revision('linux'))
    parser.add_argument('--opensbi-rev', default='cbf9f6734dd85a982c63e3cb5db7ffe09da839ca')
    parser.add_argument('--buildroot-rev', default='7fdeadb3b9f12f78e5fccca914d7fef47090ab9a')
    args = parser.parse_args()
    build(args)


if __name__ == '__main__':
    main()
