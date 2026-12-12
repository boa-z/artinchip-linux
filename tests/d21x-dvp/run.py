#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise Linux D213 DVP with QEMU's external digital video input."""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent


def device_tree(args, work):
    binding = args.linux / 'Documentation/devicetree/bindings/media'
    schema = work / 'schema'
    schema.mkdir()
    for name in ('artinchip,d213-dvp.yaml', 'video-interfaces.yaml'):
        shutil.copy(binding / name, schema)
    subprocess.run(['dt-doc-validate', binding / 'artinchip,d213-dvp.yaml'], check=True)
    src = subprocess.check_output([
        args.cc, '-E', '-P', '-nostdinc', '-undef', '-D__DTS__', '-x', 'assembler-with-cpp',
        '-I', args.linux / 'include', '-I', args.linux / 'arch/riscv/boot/dts/artinchip',
        HERE / 'test.dts',
    ])
    for bus, width, invalid in [(4, 8, 'bus-type'), (5, 16, 'bus-width'),
                                (6, 8, None), (5, 8, None)]:
        variant = src.replace(b'bus-type = <5>', f'bus-type = <{bus}>'.encode())
        variant = variant.replace(b'bus-width = <8>', f'bus-width = <{width}>'.encode())
        if bus == 6:
            variant = variant.replace(b'hsync-active = <1>;', b'')
            variant = variant.replace(b'vsync-active = <1>;', b'')
        subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', work / 'test.dtb'],
                       input=variant, check=True)
        result = subprocess.run(['dt-validate', '-s', schema, '-l', 'artinchip,d213-dvp',
                                 work / 'test.dtb'], capture_output=True, text=True)
        report = result.stdout + result.stderr
        if invalid:
            if f'port:endpoint:{invalid}:' not in report:
                raise RuntimeError(f'Expected schema rejection for {invalid}: {report}')
        elif report or result.returncode:
            raise RuntimeError(f'Unexpected schema error: {report}')
        if not invalid:
            shutil.copy(work / 'test.dtb', work / f'bus{bus}.dtb')
    print('DVP schema checks passed')


def initramfs(args, work, short):
    subprocess.run([args.cc, '-static', '-O2', '-Wall', '-Werror', HERE / 'capture.c',
                    '-o', work / 'init'], check=True)
    manifest = work / 'manifest'
    manifest.write_text('dir /dev 755 0 0\nnod /dev/console 600 0 0 c 5 1\n'
                        f'file /init {work}/init 755 0 0\n'
                        + ('dir /short-frame 755 0 0\n' if short else ''))
    with (work / 'init.cpio').open('wb') as output:
        subprocess.run([args.obj / 'scripts/gen_init_cpio', manifest], stdout=output, check=True)


def capture(args, work, bus, short=False):
    encoding = {5: 'yuv422', 6: 'bt656'}[bus]
    width = 704 if short else 720
    marker = 'DVP short frame rejected' if short else 'DVP PASS'
    cmdline = 'console=ttyS0,115200n8 earlycon rdinit=/init'
    initramfs(args, work, short)
    path = work / f'video{bus}-{width}.sock'
    log = work / f'boot{bus}-{width}.log'
    cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-display', 'none',
           '-monitor', 'none', '-audio', 'driver=none', '-nic', 'none', '-serial', 'stdio',
           '-bios', args.bios, '-kernel', args.obj / 'arch/riscv/boot/Image',
           '-dtb', work / f'bus{bus}.dtb', '-initrd', work / 'init.cpio', '-append', cmdline,
           '-chardev', f'socket,id=video,path={path},server=on,wait=off',
           '-device', 'digital-video-input,chardev=video,sink=/machine/soc/dvp,'
           f'encoding={encoding},width={width},height=480']
    frames = [b''.join(bytes((seed, y % 256, 238 - seed, 255 - y % 256)) * (width // 2)
                       for y in range(480)) for seed in (17, 39, 85, 111)]
    with log.open('wb') as output, socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(5)
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=output,
                                stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 45
            connected = False
            i = 0
            while proc.poll() is None and time.monotonic() < deadline:
                text = log.read_text(errors='replace')
                if any(s in text for s in ('DVP FAIL', 'Kernel panic', 'Oops', 'WARNING: CPU')):
                    break
                if marker in text:
                    print(f'{encoding}: {marker}')
                    return
                if path.exists() and not connected:
                    sock.connect(str(path))
                    connected = True
                if connected and 'Run /init' in text:
                    sock.sendall(frames[i % len(frames)])
                    i += 1
                time.sleep(.15)
            raise RuntimeError(f'Failed to reach {marker}')
        except Exception:
            print(log.read_text(errors='replace'))
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default=os.getenv('CROSS_COMPILE', 'riscv64-linux-') + 'gcc')
    parser.add_argument('--linux', type=Path, required=True)
    parser.add_argument('--obj', type=Path, required=True)
    parser.add_argument('--qemu', default='qemu-system-riscv64')
    parser.add_argument('--bios', default='default')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='dvp-') as tmp:
        work = Path(tmp)
        device_tree(args, work)
        capture(args, work, 5)
        capture(args, work, 6)
        capture(args, work, 5, short=True)


if __name__ == '__main__':
    main()
