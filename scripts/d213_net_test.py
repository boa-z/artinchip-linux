# SPDX-License-Identifier: MIT
"""Exercise the optional D213 RMII port using QEMU user networking."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import time

from aic_firmware import require
from d213_bundle import components
from d213_proper import proper_fit, _pack, _expand
from d213_spl_test import install_root, spl_entry
from d213_tpl_wdt import _Tree, watchdog_fit
from d21x_console import console


@contextmanager
def network(args, root):
    service = f'user,restrict=on,tftp={root}'
    if not args.relay:
        yield service
        return
    # Builds without libslirp can use a second QEMU as an isolated network hub.
    sock = root.parent / 'link.sock'
    link = f'addr.type=unix,addr.path={sock}'
    cmd = [args.relay, '-M', 'none', '-display', 'none', '-monitor', 'none',
           '-netdev', f'stream,id=link,server=on,{link}', '-netdev', service + ',id=lan',
           '-netdev', 'hubport,id=a,hubid=0,netdev=link', '-netdev', 'hubport,id=b,hubid=0,netdev=lan']
    with subprocess.Popen(cmd) as proc:
        try:
            for _ in range(100):
                if sock.exists() or proc.poll() is not None:
                    break
                time.sleep(.02)
            require(sock.exists(), 'Network relay did not start')
            yield f'type=stream,server=off,{link}'
        finally:
            proc.terminate()
            proc.wait(timeout=5)


def run(args, folder):
    parts = components(args.image)
    fit = parts['image.target.kernel']
    if not args.bundle:
        tree = _Tree((args.build / 'u-boot.dtb').read_bytes())
        node = '/soc/ethernet@10280000'
        require(tree.get(node, 'status') == b'disabled\0', 'Physical GMAC should be disabled')
        _expand(tree, len(tree.buf) + 256)
        tree.set(node, 'status', b'okay\0')
        tree.set(node, 'local-mac-address', bytes.fromhex('525400123456'))
        fit = proper_fit(watchdog_fit(fit), (args.build / 'u-boot.bin').read_bytes(), _pack(tree))
    raw = folder / 'nand.raw'
    with raw.open('wb') as out:
        for _ in range(128):
            out.write(b'\xff' * (1024 * 1024 + 32768))
        out.seek(4096 * 1024 // 2048 * 2112)
        for offset in range(0, len(fit), 2048):
            out.write(fit[offset:offset + 2048])
            out.seek(64, 1)
        if args.bundle:
            install_root(folder, out, parts['image.target.rootfs'])
    entry = spl_entry(folder)
    root = folder / 'tftp'
    root.mkdir()
    payload = bytes(range(256)) * 128
    (root / 'probe.bin').write_bytes(payload)
    if args.bundle:
        (root / 'd213ecv.itb').write_bytes(_Tree(fit).image('linux-fit'))
    with network(args, root) as nic:
        cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none',
               '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
               '-drive', f'if=none,id=nand,format=raw,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-device', f'loader,file={args.spl},addr=0x42000100,force-raw=on',
               '-device', f'loader,file={entry},cpu-num=0',
               '-netdev', nic + ',id=net0', '-net', 'nic,netdev=net0,model=artinchip-gmac,macaddr=52:54:00:12:34:56']
        with console(cmd, timeout=150) as (expect, serial):
            expect(b'Hit any key')
            serial.write(b' ')
            expect(b'\n=> ')
            for command, marker in [('setenv autoload no', b''), ('dhcp', b'DHCP client bound to address'),
                                    ('ping 10.0.2.2', b'host 10.0.2.2 is alive'),
                                    ('tftpboot 43000000 10.0.2.2:probe.bin', b'Bytes transferred = 32768'),
                                    ('hash sha256 43000000 8000', sha256(payload).hexdigest().encode())]:
                serial.write(command.encode() + b'\r')
                expect(marker)
                expect(b'\n=> ')
            if args.bundle:
                serial.write(b'run netboot\r')
                expect(b'Media FIT verified')
                expect(b'FIT Image at 43000000')
            else:
                serial.write(b'run bootcmd\r')
            expect(b'Linux version')
            if args.bundle:
                expect(b'artinchip-linux login:')
    print('\nD213 QEMU RMII PASS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='store_true', help='Boot the packaged FIT over TFTP')
    parser.add_argument('--relay', help='QEMU binary with libslirp for builds without user networking')
    parser.add_argument('qemu')
    parser.add_argument('spl', type=Path)
    parser.add_argument('build', type=Path)
    parser.add_argument('image', type=Path, help='P10 recovery image')
    with tempfile.TemporaryDirectory() as folder:
        run(parser.parse_args(), Path(folder))
