#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the independent D213 NAND TPL up to QEMU's first PHY timeout."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from aic_firmware import check_aic, require
from d213_brom import spl_table
from d213_ddrc_trace import DDRC, PHY, WRITE, check
from d213_firmware import nand_config
from d213_pdat import generate
from d21x_console import console
from d21x_pm import connect
from d213_tpl import tpl_version


def bad_pdat(data):
    # Corrupt the DDR3 frequency only. Preserve the AIC digest and sum rules
    # so that the TPL profile validator, rather than the ROM, rejects it.
    length = check_aic(data)
    private, size = struct.unpack_from('<II', data, 64)
    profile = data[private:private + size]
    require(profile == generate(), 'Expected D213ECV PDAT')
    marker = struct.pack('<III', 3, 128 << 20, 600000000)
    require(profile.count(marker) == 1, 'Expected one DDR3 profile')
    copy = bytearray(data)
    copy[private + profile.index(marker) + 8] ^= 1
    copy[length-16:length] = hashlib.md5(copy[8:length-16], usedforsecurity=False).digest()
    struct.pack_into('<I', copy, 4, 0)
    total = sum(word for word, in struct.iter_unpack('<I', copy[:length]))
    struct.pack_into('<I', copy, 4, ~total & 0xffffffff)
    check_aic(copy)
    return copy


def run(qemu, data, case):
    offset, size = struct.unpack_from('<II', data, 72)
    tag = tpl_version(data[offset + 32:offset + size]).encode() + b' '
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        spl = tmp / 'nand.aic'
        spl.write_bytes(data)
        payload = spl_table(tmp, nand_config({'spl': {}}, 'probe'), spl) + data
        raw = tmp / 'nand.raw'
        with raw.open('wb') as stream:
            for i in range(0, len(payload), 2048):
                stream.write(payload[i:i + 2048].ljust(2112, b'\xff'))
            stream.truncate(65536 * 2112)
        trace = tmp / 'writes.log'
        cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo,boot-nand=on,boot-pbp=on',
               '-nic', 'none', '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
               '-drive', f'if=none,id=nand,format=raw,snapshot=on,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-trace', 'enable=memory_region_ops_write', '-D', str(trace)]
        if case == 'download':
            # Seed the one-shot upgrade request in the RTC backup register.
            for address, value in ((0x18020908, 0x3100), (0x190300fc, 0xac),
                                   (0x19030100, 0x40), (0x190300fc, 0)):
                cmd += ['-device', f'loader,addr={address:#x},data={value:#x},data-len=4']
        elif case != 'trap':
            # QEMU has a boot trampoline but no ROM query or trim services.
            # Simulate a board with no trim data using c.li a0,0; c.jr ra.
            stub = tmp / 'rom.bin'
            stub.write_bytes(struct.pack('<HH', 0x4501, 0x8082))
            for address in (0x5ea, 0x42c):
                cmd += ['-device', f'loader,file={stub},addr={address:#x},force-raw=on']
        if case in ('watchdog', 'partial'):
            cmd += ['-action', 'watchdog=reset', '-qtest', f'unix:{tmp}/qtest,server=on,wait=off',
                    '-qtest-log', '/dev/null']
        if case == 'partial':
            cmd += ['-S', '-qmp', f'unix:{tmp}/qmp,server=on,wait=off']
        reject = [tag + b'jump SPL']
        if case not in ('trap', 'download'):
            reject.append(tag + b'trap')
        with console(cmd, reject=reject, timeout=10) as (expect, serial):
            if case == 'download':
                expect(tag + b'ROM download')
                expect(tag + b'trap mcause=00000002 mepc=00005c08')
            elif case == 'partial':
                with connect(tmp / 'qtest') as sock, sock.makefile('rb') as replies:
                    sock.sendall(b'writel 0x18020210 0x55501\n')
                    require(replies.readline().strip() == b'OK', 'DDR fixture failed')
                with connect(tmp / 'qmp') as sock, sock.makefile('rb') as replies:
                    require('QMP' in json.loads(replies.readline()), 'Missing QMP greeting')
                    for op in ('qmp_capabilities', 'cont'):
                        sock.sendall(json.dumps({'execute': op}).encode() + b'\n')
                        while 'event' in (reply := json.loads(replies.readline())):
                            pass
                        require('return' in reply, str(reply))
                expect(tag + b'DDR state rejected')
            elif case == 'watchdog':
                expect(tag + b'WRI=00000001')
                # Arm the model after machine reset, not the host or board.
                with connect(tmp / 'qtest') as sock, sock.makefile('rb') as replies:
                    # Enable the WDT bus and module clocks and release reset.
                    sock.sendall(b"writel 0x1802020c 0x3100\n")
                    require(replies.readline().strip() == b"OK", "WDT clock setup failed")
                    for offset, value in ((0x40, 1), (0x44, 2), (0x48, 3200), (0, 0x10000001)):
                        sock.sendall(f'writel {0x19000000 + offset:#x} {value:#x}\n'.encode())
                        require(replies.readline().strip() == b'OK', 'WDT setup failed')
                    expect(tag + b'WRI=00000401')
                expect(tag + b'cold DDR3')
                expect(tag + b'PDAT OK')
            elif case == 'trap':
                expect(tag + b'SRAM')
                expect(tag + b'trap mcause=00000002 mepc=000005ea')
            else:
                expect(tag + b'SRAM')
                if case == 'full':
                    serial.write(b'T')
                elif case == 'noise':
                    serial.write(b'tX')
                expect(tag + b'cold DDR3')
                expect(tag + b'SID DDR=0000000c')
                if case == 'bad-pdat':
                    expect(tag + b'profile/cache rejected')
                else:
                    expect(tag + b'PDAT OK 600 MHz 128 MiB')
                    expect(tag + (b'full' if case == 'full' else b'sample') + b'\r\n')
                    expect(tag + b'PLL rc=00000000')
                    expect(tag + b'result=00000002 PGSR0=00000000')
                expect(tag + b'DDR failed')
        if case == 'watchdog':
            with trace.open() as stream:
                require(not any(int(m[1], 16) == 0x1900f000 for line in stream
                                if (m := WRITE.search(line))), 'TPL cleared WRI')
        elif case in ('sample', 'full', 'noise'):
            check(trace, False)
        else:
            with trace.open() as stream:
                writes = [(int(m[1], 16), int(m[2], 16)) for line in stream
                          if (m := WRITE.search(line))]
            require(writes, 'Missing CPU write trace')
            require(all((addr & ~0xffff) not in (DDRC, PHY) for addr, _ in writes),
                    f'Unexpected DDR write during {case}')
            if case == 'download':
                require((0x19030100, 0) in writes, 'RTC upgrade request not cleared')
        print(f'TPL {case} OK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qemu')
    parser.add_argument('aic', type=Path)
    args = parser.parse_args()
    image = args.aic.read_bytes()
    invalid = bad_pdat(image)
    if b'TPL-05 SRAM' in image:
        run(args.qemu, image, 'watchdog')
        run(args.qemu, image, 'partial')
    run(args.qemu, image, 'trap')
    run(args.qemu, image, 'download')
    run(args.qemu, image, 'sample')
    run(args.qemu, image, 'noise')
    run(args.qemu, image, 'full')
    run(args.qemu, invalid, 'bad-pdat')
