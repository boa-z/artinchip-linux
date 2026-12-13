#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the independent D213 NAND TPL up to QEMU's first PHY timeout."""
import argparse
import hashlib
from pathlib import Path
import struct
import tempfile

from aic_firmware import check_aic, require
from d213_brom import spl_table
from d213_ddrc_trace import DDRC, PHY, WRITE, check
from d213_firmware import nand_config
from d213_pdat import generate
from d21x_console import console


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
        reject = [b'TPL-02 jump SPL']
        if case not in ('trap', 'download'):
            reject.append(b'TPL-02 trap')
        with console(cmd, reject=reject, timeout=10) as (expect, serial):
            if case == 'download':
                expect(b'TPL-02 ROM download')
                expect(b'TPL-02 trap mcause=00000002 mepc=00005c08')
            elif case == 'trap':
                expect(b'TPL-02 SRAM')
                expect(b'TPL-02 trap mcause=00000002 mepc=000005ea')
            else:
                expect(b'TPL-02 cold DDR3')
                expect(b'TPL-02 SID DDR=0000000c')
                if case == 'bad-pdat':
                    expect(b'TPL-02 profile/cache rejected')
                else:
                    expect(b'TPL-02 PDAT OK 600 MHz 128 MiB')
                    expect(b'TPL-02 2s:')
                    if case == 'full':
                        serial.write(b'T')
                    expect(b'TPL-02 ' + case.encode() + b'\r\n')
                    expect(b'TPL-02 PLL rc=00000000')
                    expect(b'TPL-02 result=00000002 PGSR0=00000000')
                expect(b'TPL-02 DDR failed')
        if case in ('sample', 'full'):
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
    run(args.qemu, image, 'trap')
    run(args.qemu, image, 'download')
    run(args.qemu, image, 'sample')
    run(args.qemu, image, 'full')
    run(args.qemu, invalid, 'bad-pdat')
