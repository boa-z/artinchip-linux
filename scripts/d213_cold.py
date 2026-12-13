# SPDX-License-Identifier: MIT
"""Compose the board-specific DDR-11 test PBP from a pinned P10 image."""
import hashlib
from pathlib import Path
import struct

from aic_firmware import check_aic
from firmware import require


def checksum(data):
    struct.pack_into('<I', data, 4, 0)
    total = sum(word for word, in struct.iter_unpack('<I', data))
    struct.pack_into('<I', data, 4, ~total & 0xffffffff)


def cold_image(spl, folder):
    # PBP-relative offsets. Only the DDR3 call and DDR implementation change.
    length = check_aic(spl)
    require(length == 0x7d10 and hashlib.sha256(spl[:length]).hexdigest() ==
            'cbf7dc8a020e2ded0bd6e36ea2d043273b98d76bb9e8b9e1eff96e34a936e54b',
            'DDR-11 requires the original D213ECV P10 PBP and PDAT')
    image = bytearray(spl)
    pbp = memoryview(image)[0x100:0x7aa0]
    code = (Path(folder) / 'cold.bin').read_bytes()
    require(0 < len(code) <= 0x2710 - 0xe20, 'DDR-11 section size invalid')
    pbp[0xe20:0xe20 + len(code)] = code
    # Enter before P10 SID dispatch, so unknown parts cannot reach the old
    # DDR2/DDR3 probe routines whose storage now holds the cold image.
    require(pbp[0x48f4:0x48fe] == bytes.fromhex('b707011983a747223147'), 'Unexpected SID dispatch')
    pbp[0x48f4:0x48f6] = bytes.fromhex('2685')  # c.mv a0,s1 (PDAT)
    for pc, target, rd in [(0x48f6, 0xe20, 1), (0x48fa, 0x49e6, 0)]:
        delta = target - pc
        jal = (delta >> 20 & 1) << 31 | (delta >> 1 & 1023) << 21
        jal |= (delta >> 11 & 1) << 20 | (delta & 0xff000) | rd << 7 | 0x6f
        struct.pack_into('<I', pbp, pc, jal)
    checksum(pbp)
    image[length-16:length] = hashlib.md5(image[8:length-16], usedforsecurity=False).digest()
    checksum(memoryview(image)[:length])
    check_aic(image)
    return bytes(image)
