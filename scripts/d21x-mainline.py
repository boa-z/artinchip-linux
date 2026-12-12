# SPDX-License-Identifier: MIT
"""Build and verify the mainline FIT and kernel-only BROM package."""
import gzip
import os
import hashlib
import json
import shutil
import struct
import zlib
import subprocess
import sys
import tempfile
from pathlib import Path

from boot_contract import check_dtb
from brom import UPDATER
from firmware import BOARD, ROOT, check_env, check_fit, fdtget, nand_config, partitions, require, sha256, verify_image, write_image
from riscv_image import check_layout, parse_image

DMA = os.environ.get('D21X_SPI_DMA') == '1'
PROFILE = 'm35-sample-dma' if DMA else 'm35-sample'
OUT = ROOT / f'artifacts/d21x-{PROFILE}-initramfs'
BUILD = ROOT / 'output/m35-nand/build'
FIT = OUT / 'mainline.itb'
IMG = OUT / 'd213ecv-m3-brom.img'
DTB = OUT / 'd213ecv.dtb'
CONFIG = OUT / 'linux.config'
IMAGE = OUT / 'Image'
RELEASE = '7.4.0-rc6'
UBOOT = 'b3fe1d5cf190f1bd8aa49b2096c57ac9de2e1700'
OPENSBI = 'cbf9f6734dd85a982c63e3cb5db7ffe09da839ca'
ARGS = 'console=ttyS0,115200n8 earlycon rdinit=/init'


def output(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def validate():
    report = check_fit(FIT, True)
    require(report['default_configuration'] == 'conf-1' and
            [item['name'] for item in report['images']] == ['kernel', 'fdt-1'], 'Unexpected FIT configuration')
    for prop, name, path, record in zip(['kernel', 'fdt'], ['kernel', 'fdt-1'], [OUT / "Image.gz", DTB], report['images']):
        require(fdtget(FIT, '/configurations/conf-1', prop) == name and record['sha256'] == sha256(path)
                and fdtget(FIT, f'/images/{name}/hash-1', 'algo') == 'sha256', 'Wrong FIT payload')
    require(report['images'][0]['release'] == RELEASE, 'Unexpected Linux release')
    require(gzip.decompress((OUT / "Image.gz").read_bytes()) == IMAGE.read_bytes(), "Wrong compressed Image")
    header = parse_image(IMAGE.read_bytes())
    dt = check_dtb(DTB)
    spi = '/soc/spi@10400000'
    dma = '/soc/dma-controller@10000000'
    sd = '/soc/mmc@10450000'
    require(fdtget(DTB, sd, 'status') == 'okay' and fdtget(DTB, sd, 'bus-width', 'u') == '4'
            and fdtget(DTB, sd, 'max-frequency', 'u') == '12500000', 'Unexpected SDMC1 configuration')
    require(fdtget(DTB, dma, 'status') == ('okay' if DMA else 'disabled') and
            ('dmas' in output('fdtget', '-p', DTB, spi).splitlines()) == DMA, 'Wrong DMA profile')
    if DMA:
        phandle = fdtget(DTB, dma, 'phandle', 'u')
        require(fdtget(DTB, spi, 'dmas', 'u') == f'{phandle} 10 {phandle} 10' and
                fdtget(DTB, spi, 'dma-names') == 'rx tx', 'Wrong SPI0 DMA routing')
    base = spi + '/flash@0/partitions'
    for name, part in partitions().items():
        node = f'{base}/partition@{part["offset"]:x}'
        require(fdtget(DTB, node, 'label') == name and
                fdtget(DTB, node, 'reg', 'x') == f'{part["offset"]:x} {part["size"]:x}' and
                'read-only' in output('fdtget', '-p', DTB, node).splitlines(),
                'Incorrect or writable partition ' + name)
    load, entry = [int(fdtget(FIT, '/images/kernel', k, 'x'), 16) for k in ('load', 'entry')]
    layout = check_layout(header, load, entry, FIT.stat().st_size, extra_reserved=dt['reserved'])
    lines = set(CONFIG.read_text().splitlines())
    for key in ('CMODEL_MEDANY', 'MMU', 'RISCV_SBI', 'RISCV_ALTERNATIVE_EARLY', 'ERRATA_THEAD_MAE',
                'ERRATA_THEAD_CMO', 'ERRATA_THEAD_GHOSTWRITE', 'SERIAL_8250_CONSOLE', 'SERIAL_OF_PLATFORM',
                'BLK_DEV_INITRD', 'CMDLINE_FORCE', 'DEVTMPFS', 'BINFMT_SCRIPT',
                'COMMON_CLK_D21X', 'PINCTRL_D21X', 'KEYBOARD_GPIO', 'SPI_SUN6I', 'DMA_SUN6I',
                'RISCV_DMA_NONCOHERENT', 'MMC_D21X', 'MMC_BLOCK', 'MTD_SPI_NAND', 'MTD_UBI', 'UBIFS_FS', 'DEBUG_FS'):
        require('CONFIG_' + key + '=y' in lines, 'Missing ' + key)
    require(f'CONFIG_CMDLINE="{ARGS}"' in lines and dt['bootargs_in_file'] == ARGS and
            not any(line.startswith(('CONFIG_MTD_PARTITIONED_MASTER=')) for line in lines), 'Unexpected root configuration')
    return report, {'header': header, 'layout': layout, 'dt': dt}


def pack(rev):
    for name, path in [('arch/riscv/boot/Image', IMAGE), ('System.map', OUT / 'System.map'), ('.config', CONFIG)]:
        shutil.copyfile(BUILD / name, path)
    (OUT / "Image.gz").write_bytes(gzip.compress(IMAGE.read_bytes(), mtime=0))
    src = BUILD.parent / ("linux-" + rev)
    layout = OUT / 'nand-layout.dtsi'
    layout.write_text(''.join(
        f'partition@{part["offset"]:x} {{ label = "{name}"; '
        f'reg = <0x{part["offset"]:x} 0x{part["size"]:x}>; read-only; }};\n'
        for name, part in partitions().items()))
    dts = subprocess.check_output(['cpp', '-nostdinc', '-undef', '-D__DTS__', *(['-DD21X_SPI_DMA'] if DMA else []), '-x', 'assembler-with-cpp',
                                   '-I', OUT, '-I', src / 'include', '-I', src / 'arch/riscv/boot/dts/artinchip',
                                   BOARD / 'mainline/d213ecv.dts'])
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', DTB], input=dts, check=True)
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
                    profile=PROFILE, linux=rev, release=RELEASE, buildroot=json.loads((ROOT / 'sources.lock.json').read_text())['buildroot'],
                    compiler=output('riscv64-linux-gcc', '-dumpfullversion'), busybox=sha256(BUILD / 'busybox'),
                    libc=sha256(BUILD / 'libc.so'), fit=fit, fit_sha256=sha256(FIT), physical_boot='unverified')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


V7 = ROOT / 'artifacts/d21x-brom-daily-pio'
V7_HASH = '2391b82e76b8bb5d6ec0994e27c7d296c220f077251d6ceb11e2755e33d45d1e'


def check_brom(img=IMG, fit=FIT, extra=None):
    records = verify_image(img, kernel_only=not extra, falcon_update=bool(extra))
    parts = 'kernel,falcon,env' if extra else 'kernel'
    plan = json.loads(output('artinchip-flash', 'burn', img, '--partition', parts, '--plan', '--json'))
    expected = [('image.updater.' + key, '') for key in UPDATER] + [('image.info', ''), ('image.target.kernel', 'kernel')]
    if extra:
        expected += [('image.target.falcon', 'falcon'), ('image.target.env', 'env;env_r')]
    require(plan['mode'] == 1 and [(c['name'], c['partition']) for c in plan['components'] if c['selected']] == expected,
            'Unexpected BROM flash plan')
    require([r['sha256'] for r in records['components'][6:]] ==
            [sha256(fit)] + [sha256(file) for file in (extra or {}).values()], 'Unexpected NAND contents')
    return records


def brom(img=IMG, fit=FIT, extra=None):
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
        for key, file in (extra or {}).items():
            shutil.copyfile(file, stage / file.name)
            cfg['image']['target'][key] = dict(file=file.name, attr=['mtd', 'required'],
                                             part=['env', 'env_r'] if key == 'env' else [key])
        shutil.copyfile(fit, stage / fit.name)
        image, result = write_image(stage, cfg, kernel_only=not extra, falcon_update=bool(extra))
        require(result['components'][:5] == original['components'][:5], 'V7 updater changed')
        image.replace(img)
    manifest = {'v7_sha256': V7_HASH, 'firmware': check_brom(img, fit, extra), 'physical_boot': 'unverified'}
    metadata = img.with_suffix('.json') if img.parent == FALCON else img.parent / 'brom.json'
    metadata.write_text(json.dumps(manifest, indent=2) + '\n')
    print(sha256(img), img.name)


def check_board_handoff(cmd, tmp):
    """Exercise the board console and reject a damaged kernel in a private FIT copy."""
    from d21x_console import console
    fit = FALCON / 'linux.itb'
    data = bytearray(fit.read_bytes())
    kernel = (FALCON / 'Image.gz').read_bytes()
    data[data.index(kernel) + len(kernel) // 2] ^= 1
    damaged = tmp / 'damaged.itb'
    damaged.write_bytes(data)
    probe = [str(arg).replace(str(fit), str(damaged)) for arg in cmd]
    with console(probe, reject=(b'Starting kernel', b'Kernel panic')) as (expect, serial):
        expect(b'0x0000000040040000-0x000000004005ffff M: (F,R,W) S/U: ()')
        expect(b'0x0000000040000000-0x000000004003ffff M: (F,R,X) S/U: ()')
        expect(b'Domain0 Next Address        : 0x0000000040200000')
        expect(b'Domain0 Next Mode           : S-mode')
        expect(b'Hit any key')
        serial.write(b' ')
        expect(b'=> ')
        for command, markers in [
                (b'sbi', (b'SBI 3.0', b'OpenSBI 1.9', b'Vendor ID 5b7', b'Timer Extension',
                          b'IPI Extension', b'RFENCE Extension', b'Debug Console Extension')),
                (b'dm tree', (b'ns16550_serial', b'serial@18710000', b'riscv_cpu', b'riscv_timer')),
                (b'bdinfo', (b'0x0000000040000000', b'0x0000000008000000', b'115200 bps',
                             b'[0x40000000-0x4005ffff]', b'[0x47700000-0x47957fff]')),
                (b'nandfit', (b'NAND FIT differs from SPL preload',)),
                (b'bootm 41200000#conf-2', (b'sha256 error!', b'Bad Data Hash'))]:
            serial.write(command + b'\r')
            for marker in markers:
                expect(marker)
            expect(b'=> ')
    print('D213ECV firmware handoff and damaged FIT rejection passed')


def smoke(mode, qemu, rom=None):
    from d21x_console import console
    import runpy
    import socket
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
            fw = FW
            subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=fw, check=True)
            check_falcon()
            trace = d / 'mmio.log'
            cmd += ['-M', machine, '-bios', fw / 'fw_dynamic.bin', '-dtb', SBI_DTB, '-kernel', fw / 'u-boot.bin',
                    '-trace', 'enable=memory_region_ops_write', '-D', trace,
                    '-device', f'loader,file={FALCON}/linux.itb,addr=0x41200000,force-raw=on']
        elif mode in ('nand', 'chain', 'falcon', 'restore'):
            fit = FIT
            extra = {}
            if mode in ('falcon', 'restore'):
                restore = mode == 'restore'
                extra = falcon_files(restore)
                check_falcon()
                fit = FIT if restore else FALCON_FIT
                check_brom(RESTORE_IMG if restore else MODERN_IMG, fit, extra)
                if not restore:
                    check_brom(KERNEL_IMG, fit)
                check_env(extra['env'])
            elif mode == 'chain':
                fit = CHAIN_FIT
                check_chain()
                check_brom(CHAIN_IMG, fit)
            else:
                check_brom()
            args = SimpleNamespace(brom=V7, flash='artinchip-flash', trace=False, pio=True, qemu=qemu)
            usb, (_, root, _, parts) = prepare(args, d)
            with console(usb) as (expect, _):
                expect(b'Init UPGMODE')
            if extra:
                parts['env'] = parts['env_r'] = extra['env'].read_bytes()
                parts['falcon'] = extra['falcon'].read_bytes()
            cmd += ['-M', machine + ',boot-nand=on', '-bios', rom]
        else:
            raise ValueError(mode)
        if mode != 'virt':
            if mode == 'modern':
                parts = {}
                shutil.copyfile(ROOT / 'output/d213ecv-demo128-nand/images/rootfs.ubifs', d / 'root.ubifs')
            (d / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nimage=root.ubifs\nvol_id=0\n'
                                       'vol_type=dynamic\nvol_name=rootfs\nvol_size=63234048\n')
            subprocess.run(['ubinize', '-m', '2048', '-p', '128KiB', '-s', '2048', '-o', 'root.ubi',
                            'ubi.cfg'], cwd=d, check=True)
            raw = d / 'nand.raw'
            install = runpy.run_path(str(ROOT / 'scripts/d21x-smoke.py'))['install']
            with raw.open('wb') as stream:
                for _ in range(128):
                    stream.write(b'\xff' * (1024 * 1024 + 32768))
                for key, data in parts.items():
                    install(stream, key, data)
                payload = (FALCON_FIT if mode == 'modern' else fit).read_bytes()
                states = bytearray([1]) * 1024
                if mode == 'modern' and not DMA:
                    # The direct boot fixture can test MTD bad-block skipping independently
                    # of the vendor SPL. Leave a hole inside the embedded Linux FIT.
                    erase = 128 * 1024
                    hole = 4 * erase
                    require(len(payload) > hole, 'Kernel fixture too short for bad-block test')
                    install(stream, 'kernel', payload[:hole] + b'\xff' * erase + payload[hole:])
                    offset = partitions()['kernel']['offset'] + hole
                    states[offset // erase] = 4
                    stream.seek(offset // 2048 * 2112 + 2048)
                    stream.write(b'\x00\x00')
                    print('Synthetic factory bad block in kernel slot at', hex(offset))
                else:
                    install(stream, 'kernel', payload)
                bbt = struct.pack('<HHBB', 0xaa55, len(states), sum(states) & 255, 0) + states
                install(stream, 'bbt', bbt.ljust(8190, b'\0') + struct.pack('<H', 0x55aa))
                install(stream, 'ubiroot', (d / 'root.ubi').read_bytes())
            if DMA:
                if mode != 'modern':
                    trace = d / 'dma.log'
                    cmd += ['-D', trace]
                cmd += ['-trace', 'enable=artinchip_dma_task*']
            with_card = os.environ.get('D21X_NO_SD') != '1'
            if with_card:
                card = d / 'card.raw'
                with card.open('wb') as stream:
                    stream.write(bytes(range(256)) * 16)
                    stream.truncate(64 * 1024 * 1024)
                card_before = sha256(card)
                cmd += ['-drive', f'if=none,id=card,format=raw,file={card}',
                        '-device', 'sd-card,bus=sdmc1,drive=card']
            before = sha256(raw)
            cmd += ['-drive', f'if=none,id=nand,format=raw,file={raw}',
                    '-device', 'w25n01gv,bus=qspi0,drive=nand']
        if mode in ('modern', 'falcon'):
            cmd += ['-qtest', f'unix:{d}/gpio.sock,server=on,wait=off', '-qtest-log', '/dev/null']
        with console(cmd, reject=(b'OVERLAP DETECTED', b'ERROR: reserving fdt', b'Kernel panic', b'job control turned off', b'WARNING:', b'timeout transferring', b'RX DMA timeout')) as (expect, serial):
            if mode == 'modern':
                expect(b'OpenSBI v1.9')
            if mode == 'falcon':
                expect(b'U-Boot SPL 2021.10')
                expect(b'Jumping to Linux via RISC-V OpenSBI')
            if mode in ('modern', 'falcon'):
                expect(b'U-Boot 2026.10-d213ecv')
                expect(b'DRAM:  112 MiB (total 128 MiB)')
                expect(b'In:    serial@18710000')
                if os.environ.get('D21X_PRELOAD_ONLY') != '1':
                    expect(b'Hit any key')
                    serial.write(b' ')
                    expect(b'=> ')
                    serial.write(b'nandfit\r')
                    length = (FALCON / 'linux.itb').stat().st_size
                    expect(f'NAND FIT matches SPL preload ({length} bytes)'.encode())
                    expect(b'FIT Image at 43000000')
                else:
                    expect(b'FIT Image at 41200000')
                expect(b"Using 'conf-2' configuration")
                expect(b'Verifying Hash Integrity ... sha256+ OK')
                expect(b'Verifying Hash Integrity ... sha256+ OK')
            if mode in ('nand', 'chain', 'restore'):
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
                if mode in ('modern', 'falcon'):
                    expect(b'SBI specification v3.0 detected')
                    expect(b'SBI implementation ID=0x1 Version=0x10009')
                else:
                    expect(b'SBI specification v0.3 detected')
            if mode in ('modern', 'falcon'):
                expect(b'riscv-plic: interrupt-controller@20000000: mapped 160 interrupts')
            if mode != 'virt':
                expect(b'Winbond SPI NAND was found. ID: efaa21')
                expect(b'Creating 12 MTD partitions')
            expect(b'D213ECV mainline RAM diagnostics')
            expect(ARGS.encode() + b'\r')
            expect(b'rootfs / rootfs rw')
            if mode != 'virt':
                for token in (b'sv39', b'0x5b7', b'marchid', b'0x0', b'mimpid', b'0x0'):
                    expect(token)
            if mode in ('modern', 'falcon'):
                expect(b'D21x M3.4 clocks and GPIO')
                if mode == 'falcon':
                    expect(b'uart0 ')
                    expect(b'48000000 ')
                expect(b'112 GPIOs')
                expect(b'gpio-95 ')
                expect(b'IRQ ACTIVE LOW')
                expect(b'd21x-gpio')
            if mode != 'virt':
                expect(b'RX DMA requested' if DMA else b'(PIO)')
                expect(b'BBT checksum OK, ubiroot blocks=512 bad=0 unknown=0 conflicts=0')
                expect(b'MTD device 10 is write-protected, attach in read-only mode')
                expect(b'ubi0:rootfs /mnt ubifs ro,')
                expect(b'/mnt/bin/busybox')
                expect(b'Use exit 33')
                expect(b'ecc_strength=1')
                expect(b'ecc_step_size=512')
                expect(b'ecc_failures=0')
                expect(b'M3.4 SDMC1 read-only diagnostics')
                if with_card:
                    expect(b'mmcblk0 ro=1 sectors=131072')
                    expect(hashlib.sha256(bytes(range(256)) * 16).hexdigest().encode())
                else:
                    expect(b'No microSD block device')
            expect(b'm3-ram# ')
            if mode in ('modern', 'falcon'):
                # QEMU numbers each bank in strides of 32. Linux uses compact offsets.
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(5)
                    sock.connect(str(d / 'gpio.sock'))
                    with sock.makefile('rb') as reply:
                        for count, level in enumerate((0, 1), 1):
                            sock.sendall(f'set_irq_in /machine/soc/gpio pin-in 175 {level}\n'.encode())
                            require(reply.readline().strip() == b'OK', 'PF15 injection failed')
                            serial.write(b'grep d21x-gpio /proc/interrupts\r')
                            expect(f' {count}  d21x-gpio'.encode())
                            expect(b'95 Edge')
                            expect(b'm3-ram# ')

            serial.write(b'uname -r\r')
            expect(b'\n' + RELEASE.encode() + b'\r')
            if mode != 'virt':
                serial.write(b'exit 33\r')
                expect(b'm3-ubifs-ro# ')
                serial.write(b'cat /proc/mounts\r')
                expect(b'ubi0:rootfs / ubifs ro,')
        if mode != 'virt':
            if DMA:
                pages = 0
                with trace.open() as log:
                    for line in log:
                        require('artinchip_dma_task_error' not in line, 'DMA descriptor error')
                        if 'artinchip_dma_task_done channel 0 ' in line and 'length 2048 mode 0x4' in line:
                            pages += 1
                require(pages >= 512, 'Too few SPI0 RX DMA completions')
                print('RX DMA 2048-byte descriptors completed:', pages)
            if with_card:
                require(sha256(card) == card_before, 'SD card contents changed')
            require(sha256(raw) == before, 'NAND changed during read-only boot')
            print('Read-only NAND root passed, raw NAND including OOB unchanged')
        if mode == 'modern':
            # Verify the delegation write, then repeat with only the firmware match removed.
            with trace.open() as log:
                require(any('addr 0x201ffffc value 0x1 size 4 ' in line for line in log),
                        'Missing T-Head supervisor PLIC delegation write')
            if not DMA:
                check_board_handoff(cmd, d)
                require(sha256(raw) == before, 'NAND changed during mismatch test')
            control = d / 'no-delegation.dtb'
            shutil.copyfile(SBI_DTB, control)
            subprocess.run(['fdtput', '-t', 's', control, '/soc/interrupt-controller@20000000',
                            'compatible', 'riscv,plic0'], check=True)
            cmd[cmd.index('-dtb') + 1] = control
            cmd += ['-d', 'invalid_mem']
            with console(cmd, reject=(b'm3-ram#', b'mapped 160 interrupts')) as (expect, _):
                expect(b'Linux version ' + RELEASE.encode())
                expect(b'load access fault')
                expect(b'cause: 0000000000000005')
            with trace.open() as log:
                require(any('Invalid read at addr 0x2080, size 4' in line and 'plic' in line for line in log),
                        'Expected denial at PLIC context 1 enable register')
            print('Expected PLIC fault confirmed without delegation')
        print(mode, 'RAM shell passed')


CHAIN = OUT.parent / 'd21x-mainline-uboot'
CHAIN_IMG = CHAIN / 'd213ecv-m3-uboot-brom.img'
CHAIN_FIT = CHAIN / 'chain.itb'
FW = ROOT / 'output/d21x-modern35-nand'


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
                    uboot=UBOOT, fit=report,
                    sbi='resident vendor 0.9', physical_boot='unverified')
    (CHAIN / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if sys.argv[1] == 'chain':
        brom(CHAIN_IMG, CHAIN_FIT)


FALCON = OUT.parent / f'd21x-{PROFILE}-falcon'
FALCON_FIT = FALCON / 'falcon.itb'
SBI_DTB = FALCON / 'opensbi.dtb'
KERNEL_IMG = FALCON / f'd213ecv-{PROFILE}-kernel-brom.img'
MODERN_IMG = FALCON / f'd213ecv-{PROFILE}-modern-brom.img'
RESTORE_IMG = FALCON / f'd213ecv-{PROFILE}-restore-brom.img'


def falcon_files(restore):
    return {'falcon': FALCON / 'spl.dtb', 'env': FALCON / ('normal.env' if restore else 'falcon.env')}


def check_falcon():
    cfg = set((FW / 'uboot.config').read_text().splitlines())
    require({'CONFIG_TARGET_D213ECV=y', 'CONFIG_RISCV_SMODE=y', 'CONFIG_OF_BOARD=y',
             'CONFIG_ENV_IS_NOWHERE=y', 'CONFIG_DM_SERIAL=y', 'CONFIG_RISCV_TIMER=y',
             'CONFIG_SYS_MEM_TOP_HIDE=0x1000000', 'CONFIG_TEXT_BASE=0x40200000',
             'CONFIG_BOOTCOMMAND="bootm 41200000#conf-2"', 'CONFIG_SYS_BOOTM_LEN=0x1000000',
             'CONFIG_SPI_SUNXI=y', 'CONFIG_MTD_SPI_NAND=y', 'CONFIG_DM_MTD=y', 'CONFIG_DM_RESET=y',
             'CONFIG_SHA256=y', 'CONFIG_FIT_FULL_CHECK=y'} <= cfg, 'Wrong D213ECV U-Boot configuration')
    require((FW / 'u-boot.bin').stat().st_size < 0x1000000, 'U-Boot overlaps the preloaded FIT')
    require(not cfg.intersection({'CONFIG_CMD_SF=y', 'CONFIG_CMD_MTD=y', 'CONFIG_CMD_NAND=y'}),
            'Unexpected flash commands')
    slot = partitions()['kernel']
    require((slot['offset'], slot['size']) == (0x400000, 0xc00000), 'Unexpected nandfit slot')
    spi = '/soc/spi@10400000'
    cmu = fdtget(SBI_DTB, '/soc/clock-controller@18020000', 'phandle', 'u')
    require(fdtget(SBI_DTB, spi, 'clocks', 'u') == f'{cmu} 2' and
            fdtget(SBI_DTB, spi, 'resets', 'u') == f'{cmu} 2' and
            fdtget(SBI_DTB, spi, 'compatible') == 'artinchip,d21x-spi' and
            fdtget(SBI_DTB, spi + '/flash@0', 'compatible') == 'spi-nand' and
            fdtget(SBI_DTB, spi + '/flash@0', 'spi-max-frequency', 'u') == '20000000' and
            fdtget(SBI_DTB, '/clock-24000000', 'clock-frequency', 'u') == '24000000',
            'Unexpected U-Boot SPI topology')
    inner = FALCON / 'linux.itb'
    dtb = FALCON / DTB.name
    require(check_dtb(dtb)['reserved'] == [('aic-logo@47700000', 0x47700000, 0x47958000)], 'Missing SPL framebuffer')
    require(gzip.decompress((FALCON / 'Image.gz').read_bytes()) == IMAGE.read_bytes(), 'Wrong Linux image')
    plic = '/soc/interrupt-controller@20000000'
    require(fdtget(SBI_DTB, plic, 'compatible') == 'thead,c900-plic' and
            fdtget(dtb, plic, 'compatible') == 'riscv,plic0', 'Unexpected PLIC delegation contract')
    reports = []
    for fit, default, refs, blobs in [
        (inner, 'conf-2', {'kernel': 'kernel', 'fdt': 'fdt-1'},
         [('kernel', FALCON / 'Image.gz', '40200000'), ('fdt-1', dtb, None)]),
        (FALCON_FIT, 'conf-1', {'kernel': 'linux-fit', 'firmware': 'opensbi', 'loadables': 'uboot', 'fdt': 'fdt-1'},
         [('opensbi', FW / 'fw_dynamic.bin', '40000000'), ('linux-fit', inner, '41200000'),
          ('uboot', FW / 'u-boot.bin', '40200000'), ('fdt-1', SBI_DTB, '44000000')])]:
        report = check_fit(fit, True)
        require(report['default_configuration'] == default and len(report['images']) == len(blobs), 'Wrong FIT')
        for key, value in refs.items():
            require(fdtget(fit, '/configurations/' + default, key) == value, 'Bad boot reference')
        for record, (name, path, address) in zip(report['images'], blobs):
            node = '/images/' + name
            require(record['name'] == name and record['sha256'] == sha256(path) and
                    fdtget(fit, node + '/hash-1', 'algo') == 'sha256', 'Wrong FIT payload')
            if address:
                require(fdtget(fit, node, 'load', 'x') == address, 'Wrong FIT load')
            if name in ('opensbi', 'uboot', 'kernel'):
                require(fdtget(fit, node, 'entry', 'x') == address, 'Wrong FIT entry')
        reports.append(report)
    require((FW / 'fw_dynamic.bin').stat().st_size < 0x200000 and inner.stat().st_size < 0xe00000,
            'Payload collides with U-Boot or SPL')
    return reports


def falcon(package):
    validate()
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=FW, check=True)
    FALCON.mkdir(exist_ok=True)
    for name in ('fw_dynamic.bin', 'u-boot.bin', 'opensbi.config', 'uboot.config'):
        shutil.copyfile(FW / name, FALCON / name)
    linux_dtb = FALCON / DTB.name
    shutil.copyfile(DTB, linux_dtb)
    spl = FALCON / 'spl.dtb'
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', spl, BOARD / 'mainline/firmware.dts'], check=True)
    source = (BOARD / 'mainline/firmware.dts').read_bytes()
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', SBI_DTB], check=True,
                   input=source + (BOARD / 'mainline/uboot.dtsi').read_bytes())
    for dtb in (spl, linux_dtb, SBI_DTB):
        subprocess.run(['fdtput', '-r', dtb, '/reserved-memory/firmware@40000000',
                        '/reserved-memory/firmware@47fe0000'], check=True)
        # D211 CLINT needs 32-bit MMIO. OpenSBI 1.9 selects these accesses by compatible.
        subprocess.run(['fdtput', '-t', 's', dtb, '/soc/clint@24000000', 'compatible', 'thead,c900-clint'], check=True)
        # SPL's display driver reads this property from NAND before OpenSBI runs.
        subprocess.run(['fdtput', '-p', '-t', 'x', dtb, '/reserved-memory/aic-logo@47700000',
                        'reg', '0', '47700000', '0', '258000'], check=True)
    (FALCON / 'Image.gz').write_bytes(gzip.compress(IMAGE.read_bytes(), mtime=0))
    # OpenSBI enables supervisor PLIC access only for the T-Head compatible.
    # Keep the Linux DTB unchanged to isolate this from Linux's edge IRQ quirk.
    subprocess.run(['fdtput', '-t', 's', SBI_DTB, '/soc/interrupt-controller@20000000',
                    'compatible', 'thead,c900-plic'], check=True)
    for name in ('linux', 'falcon'):
        shutil.copyfile(BOARD / 'mainline' / (name + '.its'), FALCON / (name + '.its'))
        subprocess.run(['mkimage', '-f', name + '.its', name + '.itb'], cwd=FALCON, check=True)
    manifest = dict(project=output('git', 'rev-parse', 'HEAD'), dirty=bool(output('git', 'status', '--porcelain')),
                    profile=PROFILE, uboot=UBOOT, opensbi=OPENSBI,
                    linux_commit=json.loads((OUT / 'manifest.json').read_text())['linux'],
                    linux=sha256(IMAGE), fits=check_falcon(), physical_boot='unverified')
    (FALCON / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if not package:
        return
    brom(KERNEL_IMG, FALCON_FIT)
    from brom import extract
    payloads = extract(V7 / 'd213ecv-brom.img', json.loads((V7 / 'firmware-manifest.json').read_text()), 'artinchip-flash')
    normal = payloads['image.target.env']
    require(normal.count(b'\0boot_os=no\0') == 1 and normal.endswith(b'\xff'), 'Unexpected V7 environment')
    body = normal[5:].replace(b'\0boot_os=no\0', b'\0boot_os=yes\0')[:-1]
    fast = struct.pack('<I', zlib.crc32(body)) + normal[4:5] + body
    for restore, img, fit in [(True, RESTORE_IMG, FIT), (False, MODERN_IMG, FALCON_FIT)]:
        extra = falcon_files(restore)
        extra['env'].write_bytes(normal if restore else fast)
        check_env(extra['env'])
        brom(img, fit, extra)


if __name__ == '__main__':
    if sys.argv[1] in ('falcon', 'falcon-fit'):
        falcon(sys.argv[1] == 'falcon')
    elif sys.argv[1] in ('chain', 'chain-fit'):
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
