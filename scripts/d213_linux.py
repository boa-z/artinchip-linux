# SPDX-License-Identifier: MIT
"""Rebuild the Linux payload of the D213 Proper FIT, preserving P10 board policy."""
import gzip
from hashlib import sha256
from pathlib import Path

from aic_firmware import require
from d213_falcon_audit import audit
from d213_proper import _expand, _pack
from d213_tpl_wdt import _Tree

REVISION = 'eed4d5478bb7e3e6463ce3463fa706b99c0f8d94'
P10_CONFIG = '9611d4965fdf9c446bfb0a0ed819224be7e7002da22d07a2391391f52cd29f3e'
P10_WDT_INNER = '28ba133f709f513e90d28090b4f64ebf42500ff7ba811f67e2d4baee95e4cd56'
BOOT = Path('arch/riscv/boot')
DTB = BOOT / 'dts/artinchip/d213ecv-demo-v4-0.dtb'
LAYOUT = '/soc/efuse@19010000/nvmem-layout'


def _sid_dtb(original, source):
    # Linux's base DTB lacks the P10 panel, DMA and NAND overlays. Copy only
    # the two new fixed-layout cells, which have no phandle dependencies.
    tree = _Tree(original)
    _expand(tree, len(original) + 256)
    for name, keys in [('chipid@10', ('reg',)), ('ddr-config@26', ('reg', 'bits'))]:
        require(tree.lib.fdt_add_subnode(tree.buf, tree.node(LAYOUT), name.encode()) >= 0,
                f'Cannot add SID cell {name}')
        path = LAYOUT + '/' + name
        for key in keys:
            tree.set(path, key, source.get(path, key))
    return _pack(tree)


def linux_fit(fit: bytes, build: Path) -> bytes:
    """Apply a d213-linux.sh build to the result of proper_fit()."""
    outer = _Tree(fit)
    payload = outer.image('linux-fit')
    require(sha256(payload).hexdigest() == P10_WDT_INNER, 'Expected P10 watchdog Linux FIT')
    image = (build / BOOT / 'Image').read_bytes()
    dtb = (build / DTB).read_bytes()
    inputs = [image, dtb, Path(__file__).with_name('d213-sid.sh').read_bytes()]
    expected = [REVISION, P10_CONFIG] + [sha256(data).hexdigest() for data in inputs]
    require((build / 'd213-linux.sha256').read_text().split() == expected and
            sha256((build / '.config').read_bytes()).hexdigest() == P10_CONFIG,
            'Stale Linux build, rerun scripts/d213-linux.sh')
    inner = _Tree(payload)
    _expand(inner, 12 << 20)
    inner.replace('kernel', gzip.compress(image, compresslevel=9, mtime=0))
    source = _Tree(dtb)
    for name in ('fdt-1', 'fdt-rw'):
        inner.replace(name, _sid_dtb(inner.image(name), source))
    _expand(outer, 12 << 20)
    outer.replace('linux-fit', _pack(inner))
    result = _pack(outer)
    require(audit(result)['linux_sha256'] == expected[2], 'Repacked Linux image changed')
    before, after = _Tree(fit), _Tree(result)
    for name in ('opensbi', 'uboot', 'fdt-1'):
        require(after.image(name) == before.image(name), f'Unexpected change to {name}')
    return result
