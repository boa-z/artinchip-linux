# SPDX-License-Identifier: MIT
"""Exercise the real SPL with a disposable W25N01GV image, bypassing DDR training."""
import argparse
from pathlib import Path
import os
import subprocess
import tempfile

from d213_bundle import components
from d21x_console import console


def run(args, fit, case):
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
        spl = args.spl
        if case == 'pio':
            dtb = Path(folder) / 'spl.dtb'
            dtb.write_bytes(spl.with_suffix('.dtb').read_bytes())
            subprocess.run(['fdtput', '-t', 's', dtb, '/soc/dma-controller@10000000',
                            'status', 'disabled'], check=True)
            spl = Path(folder) / 'pio.bin'
            spl.write_bytes(args.spl.with_name('u-boot-spl-nodtb.bin').read_bytes() + dtb.read_bytes())
        cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none',
               '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
               '-drive', f'if=none,id=nand,format=raw,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-device', f'loader,file={spl},addr=0x42000100,force-raw=on',
               '-device', f'loader,file={entry},cpu-num=0']
        with console(cmd, timeout=40) as (expect, _):
            path = b'PIO' if case == 'pio' else b'DMA'
            expect(b'SPI read opcode=6b width=4 ' + path + b' bytes=2048')
            expect(b'SPL: verifying FIT')
            if case == 'corrupt':
                expect(b"Bad hash value for 'hash-1' hash node in 'linux-fit'")
                expect(b'failed to boot')
            else:
                expect(b'SPL: probe_us=')
                expect(b'sha_bytes=5525864')
                expect(b'copy_bytes=5525864')
                expect(b'SPL: fit_us=')
                expect(b'U-Boot 2026.')
        print('\n', case, 'PASS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qemu')
    parser.add_argument('spl', type=Path)
    parser.add_argument('image', type=Path)
    args = parser.parse_args()
    fit = components(args.image)['image.target.kernel']
    for case in ('normal', 'bad', 'corrupt', 'pio'):
        run(args, fit, case)
