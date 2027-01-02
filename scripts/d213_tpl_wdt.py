# SPDX-License-Identifier: MIT
"""Enable the D213 watchdog on the default P10 Linux boot path only."""
import ctypes as ct
from ctypes.util import find_library
from hashlib import sha256
import sys

from firmware_api import require

P10_SHA256 = 'e8c9d699e47ea59865933c367210fe99ad3737382959f2b3f5125282baab54c7'
WDT = '/soc/watchdog@19000000'


class _Tree:
    """Use libfdt (from dtc) without recompiling a FIT or changing its size."""

    def __init__(self, data):
        self.buf = ct.create_string_buffer(data, len(data))
        library = 'libfdt.so.1'
        if sys.platform == 'darwin':
            library = find_library('fdt') or 'libfdt.dylib'
        self.lib = ct.CDLL(library)
        self.lib.fdt_getprop.restype = ct.c_void_p
        require(self.lib.fdt_check_full(self.buf, ct.c_size_t(len(data))) == 0,
                'Invalid flattened device tree')

    def node(self, path):
        offset = self.lib.fdt_path_offset(self.buf, path.encode())
        require(offset >= 0, f'Missing node {path}')
        return offset

    def get(self, path, key):
        size = ct.c_int()
        ptr = self.lib.fdt_getprop(self.buf, self.node(path), key.encode(), ct.byref(size))
        require(ptr and size.value >= 0, f'Missing property {path}:{key}')
        return ct.string_at(ptr, size.value)

    def set(self, path, key, value):
        rc = self.lib.fdt_setprop(self.buf, self.node(path), key.encode(), value, len(value))
        require(rc == 0, f'Cannot update {path}:{key} ({rc})')

    def image(self, name):
        path = '/images/' + name
        data = self.get(path, 'data')
        require(self.get(path + '/hash-1', 'algo') == b'sha256\0' and
                self.get(path + '/hash-1', 'value') == sha256(data).digest(),
                f'Invalid {name} hash')
        return data

    def replace(self, name, data):
        path = '/images/' + name
        self.set(path, 'data', data)
        self.set(path + '/hash-1', 'value', sha256(data).digest())
        require(self.image(name) == data, f'Failed to update {name}')


def _change_status(original, before, after):
    outer = _Tree(original)
    require(outer.get('/configurations', 'default') == b'conf-1\0' and
            outer.get('/configurations/conf-1', 'kernel') == b'linux-fit\0',
            'Unexpected P10 outer boot path')
    inner = _Tree(outer.image('linux-fit'))
    require(inner.get('/configurations', 'default') == b'conf-2\0' and
            inner.get('/configurations/conf-2', 'fdt') == b'fdt-1\0',
            'Unexpected P10 Linux boot path')
    dtb = _Tree(inner.image('fdt-1'))
    require(dtb.get(WDT, 'compatible') == b'artinchip,d213-wdt\0' and
            dtb.get(WDT, 'status') == before, 'Unexpected P10 watchdog node')
    # libfdt retains existing bytes in the property alignment padding.
    dtb.set(WDT, 'status', after + bytes(-len(after) % 4))
    dtb.set(WDT, 'status', after)
    # Shrinking the property frees one cell at the end of the packed DTB.
    # Clear stale strings there so the output is independent of libfdt padding.
    if after == b'okay\0':
        dtb.buf[-4:] = bytes(4)
    inner.replace('fdt-1', dtb.buf.raw)
    outer.replace('linux-fit', inner.buf.raw)
    return outer.buf.raw


def watchdog_fit(original: bytes) -> bytes:
    """Derive the WDT trial FIT from the exact, unmodified P10 Falcon FIT."""
    require(sha256(original).hexdigest() == P10_SHA256, 'Expected the original P10 Falcon FIT')
    updated = _change_status(original, b'disabled\0', b'okay\0')
    # Reverse only the selected property and its two hashes. This also checks
    # the updated nested hashes and byte identity of every unrelated payload.
    require(_change_status(updated, b'okay\0', b'disabled\0') == original,
            'Unexpected changes outside the watchdog boot path')
    return updated
