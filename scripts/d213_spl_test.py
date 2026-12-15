# SPDX-License-Identifier: MIT
"""Exercise the real SPL with a disposable W25N01GV image, bypassing DDR training."""
import argparse
import hashlib
import os
from pathlib import Path
import runpy
import struct
import subprocess
import tempfile

from d213_bundle import components
from d213_falcon_audit import audit
from d21x_console import console
from firmware import require, sha256


def spl_entry(folder: Path) -> Path:
    # Program the same GTC divider and SPI parent as the cold TPL.
    entry = Path(folder) / 'entry.elf'
    subprocess.run([os.getenv('CROSS_COMPILE', 'riscv64-linux-') + 'gcc',
                    '-nostdlib', '-static', '-Wl,-Ttext=0x103000', '-x', 'assembler',
                    '-o', entry, '-'], check=True, text=True, input="""
    .global _start
    _start:
        li t0, 0x18020000
        li t1, 0x80151800
        sw t1, 0x20(t0)
        li t0, 0x1802090c
        li t1, 0x3100
        sw t1, 0(t0)
        li t0, 0x19050000
        li t1, 0x600
        sw t1, 0xc0(t0)
        li t1, 1
        sw t1, 0(t0)
        li t0, 0x42000100
        jr t0
    """)
    return entry


SD_PATTERN = b''.join(hashlib.sha256(bytes([i])).digest() * 16 for i in range(9))


def sd_fixture(folder, sdhc, media=None):
    tree = folder / 'root'
    (tree / 'extlinux').mkdir(parents=True)
    (tree / 'extlinux/extlinux.conf').write_text('default test\nlabel test\n linux /Image\n')
    (tree / 'Image').write_bytes(b'discovery only')
    if media:
        (tree / 'd213ecv.itb').write_bytes(media)
        (tree / 'short.itb').write_bytes(media[:4096])
        damaged = bytearray(media)
        damaged[1048576] ^= 1
        (tree / 'bad.itb').write_bytes(damaged)
    fs = folder / 'fs'
    subprocess.run(['/sbin/mkfs.ext2', '-q', '-F', '-d', tree, fs, '32M'], check=True)
    card = folder / 'card.raw'
    with card.open('wb') as disk:
        disk.write(bytes(446) + struct.pack('<B3xB3xII', 0x80, 0x83, 2048, 65536))
        disk.seek(510)
        disk.write(b'\x55\xaa')
        disk.seek(16 * 512)
        disk.write(SD_PATTERN)
        disk.seek(2048 * 512)
        disk.write(fs.read_bytes())
        disk.truncate((4 << 30) if sdhc else (64 << 20))
    return card


def check_proper(expect, serial, peripherals, card, sdhc):
    def check(command, token=None):
        serial.write(command.encode() + b'\r')
        if token:
            expect(token.encode())
        expect(b'\n=> ')

    expect(b'Hit any key')
    serial.write(b' ')
    expect(b'\n=> ')
    check('version', 'U-Boot 2026.')
    check('dm tree', 'bootmeth_extlinux')
    check('wdt list', 'watchdog@19000000 (d21x_wdt)')
    check('pinmux list', 'd21x_pinctrl')
    check('mtd list', 'ECC step size: 512 bytes')
    check('bootflow list', 'Showing all bootflows')
    if peripherals:
        from d21x_display import USB_PATTERN
        check('misc list', 'd213_sid')
        check('misc read efuse@19010000 10 43000000 10')
        check('md.b 43000000 10', '01 23 45 67 89 ab cd ef 12 34 56 78 21 43 a5 03')
        check('misc read efuse@19010000 13 43000000 5')
        check('md.b 43000000 5', '67 89 ab cd ef')
        check('misc read efuse@19010000 2f 43000000 2', 'Error -22')
        check('mmc dev 0', 'mmc0 is current device')
        check('mmc info', 'High Capacity: ' + ('Yes' if sdhc else 'No'))
        check('mmc info', 'Bus Width: 4-bit')
        with card.open('rb') as disk:
            start = disk.read(9 * 512)
        for blocks in (1, 8, 9):
            check(f'mmc read 43000000 0 {blocks}', f'{blocks} blocks read: OK')
            size = blocks * 512
            check(f'hash sha256 43000000 {size:x}', hashlib.sha256(start[:size]).hexdigest())
        for blocks in (1, 9):
            check(f'mmc read 43000000 10 {blocks}', 'read: OK')
            size = blocks * 512
            check(f'hash sha256 43000000 {size:x}', hashlib.sha256(SD_PATTERN[:size]).hexdigest())
        check('bootflow scan -l mmc0', '1 valid')
        for _ in range(2):
            check('usb start', '1 Storage Device(s) found')
            check('usb storage', 'QEMU HARDDISK')
            check('usb read 43000000 0 10', 'read: OK')
            check('hash sha256 43000000 2000', hashlib.sha256(USB_PATTERN).hexdigest())
            check('usb stop', 'stopping USB')
    serial.write(b'run bootcmd\r')
    expect(b'Starting kernel')
    expect(b'Linux version')


def check_media(expect, serial, case, integrated=False):
    expect(b'Hit any key')
    serial.write(b' ')
    expect(b'\n=> ')
    if case == 'reject':
        for name in ('short', 'bad'):
            serial.write(f'setenv mediafile /{name}.itb; run sdboot\r'.encode())
            expect(b'Invalid media FIT')
            expect(b'\n=> ')
        serial.write(b'run trymedia\r' if integrated else b'run bootcmd\r')
        if integrated:
            expect(b'Invalid media FIT')
        expect(b'FIT Image at 41200000')
    else:
        if integrated and case == 'sdboot':
            pattern = bytes.fromhex('a55a5aa5') * (1 << 18)
            serial.write(b'run cachecheck\r')
            expect(hashlib.sha256(pattern).hexdigest().encode())
            expect(b'\n=> ')
            for mode, hz, addr in [(0, 25000000, '43000000'), (2, 50000000, '43100000')]:
                serial.write(f'mmc dev 0 0 {mode} && mmc info && mmc read {addr} 0 9\r'.encode())
                expect(f'Bus Speed: {hz}'.encode())
                expect(b'9 blocks read: OK')
                expect(b'\n=> ')
            serial.write(b'cmp.b 43000000 43100000 1200\r')
            expect(b'Total of 4608 byte(s) were the same')
            expect(b'\n=> ')
        serial.write(f'run {case}\r'.encode())
        expect(b'Media FIT verified')
        expect(b'FIT Image at 43000000')
    expect(b"Using 'conf-2'")
    expect(b'Starting kernel')
    expect(b'Timer summary in microseconds')
    expect(b'FIT image verify')
    expect(b'OS image load')
    expect(b'Linux version')


def install_root(folder, out, ubifs):
    install = runpy.run_path(str(Path(__file__).with_name('d21x-smoke.py')))['install']
    (folder / 'root.ubifs').write_bytes(ubifs)
    (folder / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nimage=root.ubifs\nvol_id=0\n'
                                    'vol_type=dynamic\nvol_name=rootfs\nvol_size=63234048\n')
    subprocess.run(['ubinize', '-m', '2048', '-p', '128KiB', '-s', '2048', '-o', 'root.ubi',
                    'ubi.cfg'], cwd=folder, check=True)
    install(out, 'ubiroot', (folder / 'root.ubi').read_bytes())
    states = bytes([1]) * 1024
    bbt = struct.pack('<HHBB', 0xaa55, len(states), sum(states) & 255, 0) + states
    install(out, 'bbt', bbt.ljust(8190, b'\0') + struct.pack('<H', 0x55aa))


def run(args, fit, case, root=None):
    with tempfile.TemporaryDirectory() as folder:
        raw = Path(folder) / 'nand.raw'
        with raw.open('wb') as out:
            for _ in range(128):
                out.write(b'\xff' * (1024 * 1024 + 32768))
            out.seek(4096 * 1024 // 2048 * 2112)
            for offset in range(0, len(fit), 2048):
                if case == 'bad' and offset == 524288:
                    block = out.tell()
                    out.seek(block + 2048)
                    out.write(b'\0\0')
                    out.seek(block + 64 * 2112)
                page = bytearray(fit[offset:offset + 2048])
                if case == 'corrupt' and offset == 1048576:
                    page[0] ^= 1
                out.write(page)
                out.seek(64, 1)
            if root:
                install_root(Path(folder), out, root)
        before = sha256(raw)
        entry = spl_entry(Path(folder))
        spl = args.spl
        if case in ('pio', 'refused'):
            dtb = Path(folder) / 'spl.dtb'
            dtb.write_bytes(spl.with_suffix('.dtb').read_bytes())
            if case == 'pio':
                subprocess.run(['fdtput', '-t', 's', dtb, '/soc/dma-controller@10000000',
                                'status', 'disabled'], check=True)
            else:
                # Exercise the board rate guard without changing the release DTB.
                subprocess.run(['fdtput', '-t', 'u', dtb, '/soc/spi@10400000/flash@0',
                                'spi-max-frequency', '19000000'], check=True)
            spl = Path(folder) / f'{case}.bin'
            spl.write_bytes(args.spl.with_name('u-boot-spl-nodtb.bin').read_bytes() + dtb.read_bytes())
        cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none',
               '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
               '-drive', f'if=none,id=nand,format=raw,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-device', f'loader,file={spl},addr=0x42000100,force-raw=on',
               '-device', f'loader,file={entry},cpu-num=0']
        if args.icount:
            cmd += ['-icount', 'shift=3,sleep=off']
        card = None
        media_case = case in ('sdboot', 'usbboot', 'reject')
        if media_case:
            from d213_tpl_wdt import _Tree
            media = _Tree(fit).image('linux-fit')
            card = sd_fixture(Path(folder), case != 'usbboot', media)
            cmd += ['-drive', f'if=none,id=media,format=raw,file={card}', '-device',
                    'usb-storage,bus=usb-bus.1,port=1,drive=media' if case == 'usbboot'
                    else 'sd-card,bus=sdmc1,drive=media']
        if args.peripherals and case == 'normal':
            from d21x_display import peripheral_devices
            cmd += peripheral_devices(Path(folder))[:-2]
            card = sd_fixture(Path(folder), args.sdhc)
            cmd += ['-drive', f'if=none,id=sd,format=raw,file={card}',
                    '-device', 'sd-card,bus=sdmc1,drive=sd',
                    '-global', 'artinchip-sid.chipid-word0=0x67452301',
                    '-global', 'artinchip-sid.chipid-word1=0xefcdab89',
                    '-global', 'artinchip-sid.mark-word=0x78563412',
                    '-global', 'artinchip-sid.cp-word=0x03a54321']
        with console(cmd, timeout=300 if root or media_case else 60, reject=(b'Kernel panic', b'RX DMA timeout', b'UBIFS error')) as (expect, serial):
            if args.hash_cache:
                expect(b'U during NAND read')
                if case == 'uncached':
                    serial.write(b'U')
                elif case == 'copy':
                    serial.write(b'C')
            trial = args.nand_trial and case in ('fast', 'bad', 'corrupt', 'refused')
            if args.nand_trial:
                expect(b'F during NAND read')
                if trial:
                    serial.write(b'F')
                expect(b'request=19000000 ' if case == 'refused' else b'request=20000000 ')
            if args.nand_fast:
                expect(b'S during NAND read')
                if case == 'slow':
                    serial.write(b'S')
                if case == 'refused':
                    expect(b'retry NAND at board rate rc=-22')
                    expect(b'request=19000000 ')
                else:
                    expect(b'request=50000000 CCR=00001000 calculated_hz=50000000')
            path = b'PIO' if case == 'pio' else b'DMA'
            expect(b'SPI read opcode=6b width=4 ' + path + b' bytes=2048')
            if case == 'slow':
                expect(b'slow read by request')
                expect(b'retry NAND at board rate')
                expect(b'request=20000000 CCR=00001002 calculated_hz=16666666')
            if trial:
                if case == 'refused':
                    expect(b'NAND trial FAIL rc=-22 ')
                else:
                    expect(b'request=50000000 ')
                    expect(f'NAND trial MATCH rc=0 bytes={len(fit)} '.encode())
                expect(b'using original FIT')
            if args.hash_cache:
                if case == 'uncached':
                    expect(b'SHA256 uncached by request')
                else:
                    expect(b'SHA256 4K plain_us=')
                    expect(b'SHA256 trial match')
            if case == 'copy':
                expect(b'checked copy unavailable')
            expect(b'SPL: verifying FIT')
            if case == 'corrupt':
                expect(b"Bad hash value for 'hash-1' hash node in 'linux-fit'")
                if args.nand_fast:
                    expect(b'retry NAND at board rate')
                    expect(b'request=20000000 ')
                    expect(b"Bad hash value for 'hash-1' hash node in 'linux-fit'")
                expect(b'failed to boot')
            else:
                if args.hash_cache:
                    # The pinned QEMU C906 reads MHCR as zero.
                    expect(b'SHA256 cached_bytes=0 setup_us=')
                expect(b'SPL: probe_us=')
                count = audit(fit)['p10_payload_copy_bytes']
                expect(f'sha_bytes={count}'.encode())
                expect(f'copy_bytes={count}'.encode())
                expect(b'SPL: fit_us=')
                expect(b'U-Boot 2026.')
                if media_case:
                    check_media(expect, serial, case, args.integrated)
                if args.proper and case == 'normal':
                    check_proper(expect, serial, args.peripherals, card, args.sdhc)
                if root:
                    expect(b'Starting Buildroot on read-only ubi0:rootfs')
                    expect(b'artinchip-linux login:')
                    serial.write(b'root\n')
                    expect(b'# ')
                    serial.write(b'sid-check\n')
                    expect(b'calibration cells OK')
                    expect(b'# ')
                    serial.write(b'nand-check --fit\n')
                    expect(hashlib.sha256(fit).hexdigest().encode())
                    expect(f'Kernel FIT readback OK bytes={len(fit)}'.encode())
                    expect(b'# ')
        require(sha256(raw) == before, 'Unexpected write to disposable NAND')
        print('\n', case, 'PASS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proper', action='store_true')
    parser.add_argument('--peripherals', action='store_true')
    parser.add_argument('--sdhc', action='store_true', help='Use a sparse 4 GiB SDHC card')
    parser.add_argument('--hash-cache', action='store_true', help='Check C906 trial and serial opt-out')
    nand = parser.add_mutually_exclusive_group()
    nand.add_argument('--nand-fast', action='store_true', help='Check fast SPL boot and slow retry')
    nand.add_argument('--nand-trial', action='store_true', help='Compare SPI NAND reads with F')
    parser.add_argument('--icount', action='store_true', help='Use instruction-based QEMU virtual time')
    parser.add_argument('--media', action='store_true', help='Test Proper SD/USB FIT boot and rejection')
    parser.add_argument('--integrated', action='store_true', help='Check Proper-15 SD modes and fallback')
    parser.add_argument('--linux', action='store_true')
    parser.add_argument('qemu')
    parser.add_argument('spl', type=Path)
    parser.add_argument('image', type=Path)
    args = parser.parse_args()
    args.media |= args.integrated
    args.peripherals |= args.sdhc
    args.proper |= args.peripherals or args.linux
    parts = components(args.image)
    fit = parts['image.target.kernel']
    cases = ['normal', 'bad', 'corrupt', 'pio']
    if args.nand_fast:
        cases[:0] = ['slow', 'refused']
    if args.nand_trial:
        cases[:0] = ['fast', 'refused']
    if args.hash_cache:
        cases.insert(0, 'uncached')
    if args.media:
        cases[:0] = ['sdboot', 'usbboot', 'reject']
        if args.hash_cache:
            cases.append('copy')
    for case in cases:
        linux = args.linux and case in ('normal', 'sdboot', 'usbboot', 'reject')
        run(args, fit, case, parts['image.target.rootfs'] if linux else None)
