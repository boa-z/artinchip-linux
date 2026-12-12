# SPDX-License-Identifier: MIT
"""Build and verify the mainline FIT and kernel-only BROM package."""
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from boot_contract import check_dtb
from brom import UPDATER
from firmware import BOARD, ROOT, check_env, check_fit, fdtget, nand_config, require, sha256, verify_image, write_image
from riscv_image import check_layout, parse_image

OUT = ROOT / 'artifacts/d21x-mainline-initramfs'
BUILD = ROOT / 'output/m3/build'
FIT = OUT / 'mainline.itb'
IMG = OUT / 'd213ecv-m3-brom.img'
DTB = OUT / 'd213ecv.dtb'
CONFIG = OUT / 'linux.config'
IMAGE = OUT / 'Image'
RELEASE = '7.4.0-rc6'
ARGS = 'console=ttyS0,115200n8 earlycon rdinit=/init'


def output(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def validate():
    report = check_fit(FIT, True)
    require(report['default_configuration'] == 'conf-1' and
            [item['name'] for item in report['images']] == ['kernel', 'fdt-1'], 'Unexpected FIT configuration')
    for prop, name, path, record in zip(['kernel', 'fdt'], ['kernel', 'fdt-1'], [IMAGE, DTB], report['images']):
        require(fdtget(FIT, '/configurations/conf-1', prop) == name and record['sha256'] == sha256(path)
                and fdtget(FIT, f'/images/{name}/hash-1', 'algo') == 'sha256', 'Wrong FIT payload')
    require(report['images'][0]['release'] == RELEASE, 'Unexpected Linux release')
    header = parse_image(IMAGE.read_bytes())
    dt = check_dtb(DTB)
    load, entry = [int(fdtget(FIT, '/images/kernel', k, 'x'), 16) for k in ('load', 'entry')]
    layout = check_layout(header, load, entry, FIT.stat().st_size, extra_reserved=dt['reserved'])
    lines = set(CONFIG.read_text().splitlines())
    for key in ('CMODEL_MEDANY', 'MMU', 'RISCV_SBI', 'RISCV_ALTERNATIVE_EARLY', 'ERRATA_THEAD_MAE',
                'ERRATA_THEAD_CMO', 'ERRATA_THEAD_GHOSTWRITE', 'SERIAL_8250_CONSOLE', 'SERIAL_OF_PLATFORM',
                'BLK_DEV_INITRD', 'CMDLINE_FORCE', 'DEVTMPFS', 'BINFMT_SCRIPT'):
        require('CONFIG_' + key + '=y' in lines, 'Missing ' + key)
    require(f'CONFIG_CMDLINE="{ARGS}"' in lines and dt['bootargs_in_file'] == ARGS and
            not any(line.startswith(('CONFIG_MTD=', 'CONFIG_MMC=')) for line in lines), 'Unexpected root configuration')
    return report, {'header': header, 'layout': layout, 'dt': dt}


def pack(rev):
    for name, path in [('arch/riscv/boot/Image', IMAGE), ('System.map', OUT / 'System.map'), ('.config', CONFIG)]:
        shutil.copyfile(BUILD / name, path)
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', DTB, BOARD / 'mainline/d213ecv.dts'], check=True)
    shutil.copyfile(BOARD / 'mainline/boot.its', OUT / 'boot.its')
    subprocess.run(['mkimage', '-f', 'boot.its', FIT], cwd=OUT, check=True)
    fit, memory = validate()
    elf = output('riscv64-linux-readelf', '-lhW', BUILD / 'vmlinux')
    symbols = {row[2]: int(row[0], 16) for row in (l.split() for l in (OUT / 'System.map').read_text().splitlines())
               if len(row) == 3 and row[2] in ('_start', '_end')}
    require('RISC-V' in elf and 'ELF64' in elf and symbols['_end'] - symbols['_start'] == memory['header']['image_size'],
            'ELF/Image span mismatch')
    reloc = output('riscv64-linux-objdump', '-dr', BUILD / 'arch/riscv/kernel/bugs.o')
    require(any('R_RISCV_PCREL_HI20' in line and 'ghostwrite_state' in line for line in reloc.splitlines()),
            'Expected PC-relative Ghostwrite access')
    (OUT / 'elf.txt').write_text(elf + '\n')
    (OUT / 'memory.json').write_text(json.dumps(memory, indent=2) + '\n')
    manifest = dict(project=output('git', 'rev-parse', 'HEAD'), dirty=bool(output('git', 'status', '--porcelain')),
                    linux=rev, release=RELEASE, buildroot=json.loads((ROOT / 'sources.lock.json').read_text())['buildroot'],
                    compiler=output('riscv64-linux-gcc', '-dumpfullversion'), busybox=sha256(BUILD / 'busybox'),
                    libc=sha256(BUILD / 'libc.so'), fit=fit, fit_sha256=sha256(FIT), physical_boot='unverified')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


V7 = ROOT / 'artifacts/d21x-brom-daily-pio'
V7_HASH = '2391b82e76b8bb5d6ec0994e27c7d296c220f077251d6ceb11e2755e33d45d1e'


def check_brom(img=IMG, fit=FIT):
    records = verify_image(img, kernel_only=True)
    plan = json.loads(output('artinchip-flash', 'burn', img, '--partition', 'kernel', '--plan', '--json'))
    expected = [('image.updater.' + key, '') for key in UPDATER] + [('image.info', ''), ('image.target.kernel', 'kernel')]
    require(plan['mode'] == 1 and [(c['name'], c['partition']) for c in plan['components'] if c['selected']] == expected,
            'Unexpected BROM flash plan')
    require(records['components'][-1]['sha256'] == sha256(fit), 'Wrong kernel in BROM container')
    return records


def brom(img=IMG, fit=FIT):
    import struct
    validate()
    base = V7 / 'd213ecv-brom.img'
    require(sha256(base) == V7_HASH, 'Use the archived V7 Daily PIO container')
    original = verify_image(base, allow_system_update=True)
    data = base.read_bytes()
    cfg = nand_config({'kernel': {'file': fit.name, 'attr': ['mtd', 'required'], 'part': ['kernel']}}, RELEASE)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        stage = Path(tmp)
        for i, (key, address) in enumerate(UPDATER.items()):
            rec = original['components'][i]
            require(rec['name'] == 'image.updater.' + key, 'Wrong updater order')
            start, size, _, ram = struct.unpack_from('<IIII', data, 2048 + 512 * i + 136)
            require(address == ram, 'Unexpected updater address')
            file = stage / (key + '.bin')
            file.write_bytes(data[start:start + size])
            if key == 'env':
                check_env(file)
            cfg['image']['updater'][key] = dict(file=file.name, ram=f'0x{ram:08x}',
                                                attr=['required', 'run'] if key in ('ddr', 'spl') else ['required'])
        shutil.copyfile(fit, stage / fit.name)
        image, result = write_image(stage, cfg, kernel_only=True)
        require(result['components'][:5] == original['components'][:5], 'V7 updater changed')
        image.replace(img)
    manifest = {'v7_sha256': V7_HASH, 'firmware': check_brom(img, fit), 'physical_boot': 'unverified'}
    (img.parent / 'brom.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(sha256(img), img.name)


def smoke(mode, qemu, rom=None):
    from d21x_console import console
    import runpy
    from types import SimpleNamespace
    from brom import prepare
    validate()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        cmd = [qemu, '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-m', '128M']
        machine = 'artinchip-d21x-d213ecv-demo'
        if mode == 'virt':
            cmd += ['-M', 'virt', '-kernel', IMAGE]
        elif mode == 'modern':
            fw = ROOT / 'output/d21x-modern'
            subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=fw, check=True)
            # OpenSBI supplies exact PMP regions via U-Boot's control FDT.
            # Avoid adding the two legacy guard regions a second time.
            for path in (DTB, IMAGE, OUT / 'boot.its'):
                shutil.copyfile(path, d / path.name)
            subprocess.run(['fdtput', '-r', d / DTB.name, '/reserved-memory/firmware@40000000',
                            '/reserved-memory/firmware@47fe0000'], check=True)
            subprocess.run(['mkimage', '-f', 'boot.its', 'modern.itb'], cwd=d, check=True)
            check_fit(d / 'modern.itb', True)
            cmd += ['-M', machine, '-bios', fw / 'fw_dynamic.bin', '-kernel', fw / 'u-boot.bin',
                    '-device', f'loader,file={d}/modern.itb,addr=0x41200000,force-raw=on']
        elif mode in ('nand', 'chain'):
            fit = FIT
            if mode == 'chain':
                fit = CHAIN_FIT
                check_chain()
                check_brom(CHAIN_IMG, fit)
            else:
                check_brom()
            args = SimpleNamespace(brom=V7, flash='artinchip-flash', trace=False, pio=True, qemu=qemu)
            usb, (_, root, _, parts) = prepare(args, d)
            with console(usb) as (expect, _):
                expect(b'Init UPGMODE')
            raw = d / 'nand.raw'
            install = runpy.run_path(str(ROOT / 'scripts/d21x-smoke.py'))['install']
            with raw.open('wb') as stream:
                for _ in range(128):
                    stream.write(b'\xff' * (1024 * 1024 + 32768))
                for key, data in parts.items():
                    install(stream, key, data)
                install(stream, 'kernel', fit.read_bytes())
            cmd += ['-M', machine + ',boot-nand=on', '-bios', rom, '-drive',
                    f'if=none,id=nand,format=raw,file={raw}', '-device', 'w25n01gv,bus=qspi0,drive=nand']
        else:
            raise ValueError(mode)
        with console(cmd, reject=(b'OVERLAP DETECTED', b'ERROR: reserving fdt', b'Kernel panic')) as (expect, serial):
            if mode == 'modern':
                expect(b'OpenSBI v1.9')
                expect(b'U-Boot 2026.10')
                expect(b'Hit any key')
                serial.write(b' ')
                expect(b'=> ')
                serial.write(b'bootm 41200000#conf-1\r')
            if mode in ('nand', 'chain'):
                expect(b'U-Boot SPL 2021.10')
                expect(b'Boot experimental Linux from NAND')
                if mode == 'chain':
                    expect(b'Starting kernel')
                    expect(b'U-Boot 2026.10')
                    expect(b'conf-2')
            if mode != 'virt':
                expect(b'Starting kernel')
            expect(b'Linux version ' + RELEASE.encode())
            if mode != 'virt':
                expect(b'SBI specification v3.0 detected' if mode == 'modern' else b'SBI specification v0.3 detected')
            expect(b'D213ECV mainline RAM diagnostics')
            expect(ARGS.encode() + b'\r')
            expect(b'rootfs / rootfs rw')
            if mode != 'virt':
                for token in (b'sv39', b'0x5b7', b'marchid', b'0x0', b'mimpid', b'0x0'):
                    expect(token)
            expect(b'm3-ram# ')
            serial.write(b'uname -r\r')
            expect(b'\n' + RELEASE.encode() + b'\r')
        print(mode, 'RAM shell passed')


CHAIN = OUT.parent / 'd21x-mainline-uboot'
CHAIN_IMG = CHAIN / 'd213ecv-m3-uboot-brom.img'
CHAIN_FIT = CHAIN / 'chain.itb'
FW = ROOT / 'output/d21x-modern'


def check_chain():
    report = check_fit(CHAIN_FIT, True, chain_binary=FW / 'u-boot.bin')
    require(report['default_configuration'] == 'conf-1' and
            [item['name'] for item in report['images']] == ['uboot', 'kernel', 'fdt-1'], 'Bad chain FIT')
    for record in report['images']:
        node = '/images/' + record['name']
        compression = 'gzip' if record['name'] == 'kernel' else 'none'
        require(fdtget(CHAIN_FIT, node + '/hash-1', 'algo') == 'sha256' and
                fdtget(CHAIN_FIT, node, 'arch') == 'riscv' and
                fdtget(CHAIN_FIT, node, 'compression') == compression, 'Invalid FIT image properties')
    for conf, name in [('conf-1', 'uboot'), ('conf-2', 'kernel')]:
        node = '/configurations/' + conf
        require(fdtget(CHAIN_FIT, node, 'kernel') == name and fdtget(CHAIN_FIT, node, 'fdt') == 'fdt-1', 'Bad boot order')
        for key in ('load', 'entry'):
            require(fdtget(CHAIN_FIT, '/images/' + name, key, 'x') == '40200000', 'Unexpected chain address')
    require(report['images'][1]['sha256'] == sha256(CHAIN / 'Image.gz') and
            report['images'][2]['sha256'] == sha256(DTB), 'Unexpected chain payload')
    require(gzip.decompress((CHAIN / 'Image.gz').read_bytes()) == IMAGE.read_bytes(), 'Different Linux Image')
    cfg = (CHAIN / 'uboot.config').read_text().splitlines()
    require({'CONFIG_SYS_MEM_TOP_HIDE=0x1000000', 'CONFIG_BOOTCOMMAND="bootm 41200000#conf-2"',
             'CONFIG_TEXT_BASE=0x40200000', 'CONFIG_RISCV_SMODE=y'} <= set(cfg), 'Wrong second stage config')
    return report


def chain():
    validate()
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=FW, check=True)
    CHAIN.mkdir(exist_ok=True)
    shutil.copyfile(BOARD / 'mainline/chain.its', CHAIN / 'chain.its')
    shutil.copyfile(DTB, CHAIN / DTB.name)
    for file in ['u-boot.bin', 'uboot.config']:
        shutil.copyfile(FW / file, CHAIN / file)
    (CHAIN / 'Image.gz').write_bytes(gzip.compress(IMAGE.read_bytes(), mtime=0))
    subprocess.run(['mkimage', '-f', 'chain.its', CHAIN_FIT], cwd=CHAIN, check=True)
    report = check_chain()
    manifest = dict(project=output('git', 'rev-parse', 'HEAD'), dirty=bool(output('git', 'status', '--porcelain')),
                    linux=sha256(IMAGE), fit_sha256=sha256(CHAIN_FIT),
                    uboot='5508406582f6f7120dce0c4b3059819a41788db2', fit=report,
                    sbi='resident vendor 0.9', physical_boot='unverified')
    (CHAIN / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if sys.argv[1] == 'chain':
        brom(CHAIN_IMG, CHAIN_FIT)


if __name__ == '__main__':
    if sys.argv[1] in ('chain', 'chain-fit'):
        chain()
    elif sys.argv[1] == 'pack':
        pack(sys.argv[2])
    elif sys.argv[1] == 'brom':
        brom()
    elif sys.argv[1] == 'test':
        smoke(*sys.argv[2:])
    elif sys.argv[1] == 'verify':
        validate()
        if IMG.exists():
            check_brom()
        subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=OUT, check=True)
