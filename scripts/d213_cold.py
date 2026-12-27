# SPDX-License-Identifier: MIT
"""Compose the board-specific DDR-19 test PBP from a pinned P10 image."""
import hashlib
from pathlib import Path
import struct

from aic_firmware import check_aic
from firmware import require


def checksum(data):
    struct.pack_into('<I', data, 4, 0)
    total = sum(word for word, in struct.iter_unpack('<I', data))
    struct.pack_into('<I', data, 4, ~total & 0xffffffff)


TPL_REVISION = 'b19eb36ebd24553d114118d9e3a93bafb7ff5ad7'
TPL_SHA256 = 'aa7a326aab43016bc787250139298524ed4a3969bdceb1d38c4f3f49ccf9c229'


def cold_image(spl, folder, tpl=None):
    # PBP-relative offsets. Keep upgrade checks and ROM callbacks.
    length = check_aic(spl)
    require(length == 0x7d10 and hashlib.sha256(spl[:length]).hexdigest() ==
            'cbf7dc8a020e2ded0bd6e36ea2d043273b98d76bb9e8b9e1eff96e34a936e54b',
            'DDR-19 requires the original D213ECV P10 PBP and PDAT')
    image = bytearray(spl)
    pbp = memoryview(image)[0x100:0x7aa0]
    code = (Path(folder) / 'cold.bin').read_bytes()
    require(0x4050 - 0xe20 < len(code) <= 0x428a - 0xe20, 'DDR-19 section size invalid')
    require(pbp[0x4a0e:0x4a12] == bytes.fromhex('eff03f96'), 'Unexpected media call')
    require(0x56d0 + struct.unpack_from('<i', pbp, 0x56d0 + 4 * 4)[0] == 0x4448,
            'Unexpected SPI NAND medium')
    # Skip the binary padding between the two linker regions.
    pbp[0xe20:0x2d70] = code[:0x2d70 - 0xe20]
    pbp[0x4050:0xe20 + len(code)] = code[0x4050 - 0xe20:]
    # Enter before P10 SID dispatch, so unknown parts cannot reach the old
    # DDR2/DDR3 probe routines whose storage now holds the cold image.
    require(pbp[0x48f4:0x48fe] == bytes.fromhex('b707011983a747223147'), 'Unexpected SID dispatch')
    pbp[0x48f4:0x48f6] = bytes.fromhex('2685')  # c.mv a0,s1 (PDAT)
    # Enter only after the P10 upgrade decision. Errors return at 0x49a4.
    require(pbp[0x4a00:0x4a04] == bytes.fromhex('efe06fd1'), 'Unexpected boot entry')
    require(pbp[0x4048:0x404c] == bytes.fromhex('5571a2e1'), 'Unexpected NAND setup')
    require(struct.unpack_from('<Q', pbp, 0x5ab8)[0] == 0x72b0 and
            struct.unpack_from('<Q', pbp, 0x5ba8)[0] == 0x73b8, 'Unexpected ROM lists')
    for pc, target, rd in [(0x4a00, 0xe34, 0), (0x4048, 0x2400, 0),
                           (0x48f6, 0xe20, 1), (0x48fa, 0x49e6, 0)]:
        delta = target - pc
        jal = (delta >> 20 & 1) << 31 | (delta >> 1 & 1023) << 21
        jal |= (delta >> 11 & 1) << 20 | (delta & 0xff000) | rd << 7 | 0x6f
        struct.pack_into('<I', pbp, pc, jal)
    if tpl is not None:
        require(len(tpl) <= 0xc0 and hashlib.sha256(tpl).hexdigest() == TPL_SHA256,
                'Expected the pinned D213ECV TPL entry')
        require(pbp[0x56f1:0x5701] == b'Pre-Boot Program', 'Unexpected P10 banner')
        pbp[0x20:0x20 + len(tpl)] = tpl
        pbp[0x56f1:0x5701] = b'TPL-01 + P10 PBP'
    checksum(pbp)
    image[length-16:length] = hashlib.md5(image[8:length-16], usedforsecurity=False).digest()
    checksum(memoryview(image)[:length])
    check_aic(image)
    return bytes(image)
