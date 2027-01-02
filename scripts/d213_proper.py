# SPDX-License-Identifier: MIT
"""Package D213 U-Boot Proper and its OpenSBI-supplied control tree."""
import ctypes as ct
from hashlib import sha256
import struct

from firmware_api import require
from d213_falcon_audit import audit
from d213_tpl_wdt import _Tree

WDT_FIT_SHA256 = '9732df760f169e6273520f5929fd8534deca4957112c6996851c3df2702b4079'
LOGO = '/reserved-memory/aic-logo@47700000'


def _expand(tree, capacity):
    buf = ct.create_string_buffer(capacity)
    require(tree.lib.fdt_open_into(tree.buf, buf, capacity) == 0, 'Cannot grow FDT')
    tree.buf = buf


def _pack(tree):
    require(tree.lib.fdt_pack(tree.buf) == 0, 'Cannot pack FDT')
    size, = struct.unpack_from('>I', tree.buf, 4)
    return tree.buf[:size]


def _control_dtb(dtb, previous=None):
    """Apply the same OpenSBI memory policy as d21x_mainline.py."""
    tree = _Tree(dtb)
    logo = struct.pack('>QQ', 0x47700000, 0x258000)
    if previous is not None:
        for path, key in [('/', 'compatible'), ('/cpus', 'timebase-frequency'),
                          ('/memory@40000000', 'reg'), ('/soc/clint@24000000', 'compatible'),
                          ('/soc/interrupt-controller@20000000', 'compatible')]:
            require(tree.get(path, key) == previous.get(path, key),
                    f'Incompatible OpenSBI control tree {path}:{key}')
        logo = previous.get(LOGO, 'reg')
    _expand(tree, len(dtb) + 512)
    if tree.lib.fdt_path_offset(tree.buf, b'/reserved-memory') < 0:
        require(tree.lib.fdt_add_subnode(tree.buf, 0, b'reserved-memory') >= 0,
                'Cannot add reserved-memory')
        for key in ('#address-cells', '#size-cells'):
            tree.set('/reserved-memory', key, tree.get('/', key))
        tree.set('/reserved-memory', 'ranges', b'')
    # These two alternative firmware locations are reserved by OpenSBI itself.
    for name in ('firmware@40000000', 'firmware@47fe0000'):
        node = tree.lib.fdt_path_offset(tree.buf, f'/reserved-memory/{name}'.encode())
        if node >= 0:
            require(tree.lib.fdt_del_node(tree.buf, node) == 0, f'Cannot remove {name}')
    if tree.lib.fdt_path_offset(tree.buf, LOGO.encode()) < 0:
        parent = tree.node('/reserved-memory')
        require(tree.lib.fdt_add_subnode(tree.buf, parent, LOGO.split('/')[-1].encode()) >= 0,
                'Cannot add logo reservation')
        tree.set(LOGO, 'reg', logo)
    require(tree.get(LOGO, 'reg') == logo, 'Unexpected logo reservation')
    return _pack(tree)


def proper_fit(fit: bytes, uboot: bytes, dtb: bytes = None) -> bytes:
    """Update the unsigned P10 WDT outer FIT and verify all embedded hashes.

    The D213 OF_BOARD build uses the control DTB passed by OpenSBI. Pass
    u-boot.dtb for board changes or omit it to retain the P10 control tree.
    """
    require(sha256(fit).hexdigest() == WDT_FIT_SHA256, 'Expected the P10 watchdog FIT')
    require(0 < len(uboot) < 0x41200000 - 0x40200000, 'Invalid Proper image size')
    original = _Tree(fit)
    control = original.image('fdt-1')
    if dtb is not None:
        require(len(dtb) <= 1 << 20, 'Oversized control DTB')
        control = _control_dtb(dtb, _Tree(control))
    outer = _Tree(fit)
    _expand(outer, 12 << 20)
    outer.replace('uboot', uboot)
    outer.replace('fdt-1', control)
    result = _pack(outer)
    audit(result)
    checked = _Tree(result)
    for name, payload in [('uboot', uboot), ('fdt-1', control),
                          ('opensbi', original.image('opensbi')),
                          ('linux-fit', original.image('linux-fit'))]:
        require(checked.image(name) == payload, f'Unexpected packed {name} payload')
    return result
