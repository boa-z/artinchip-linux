#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Prepare a raw LZ4 block from the known P10 SPL, including its DTB."""
import ctypes
import hashlib
from pathlib import Path
import sys
import zlib

spl = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(spl).hexdigest() != '422fe22c69bb25e459f624735ae7f2e6dc6f5ecb66b8580fa6f6d97963c1cb08':
    sys.exit('Expected pristine P10 SPL')
out = Path(sys.argv[2])
lib = ctypes.CDLL('liblz4.so.1')
buf = ctypes.create_string_buffer(len(spl))
size = lib.LZ4_compress_HC(spl, buf, len(spl), len(buf), 12)
if size <= 0:
    sys.exit('LZ4 compression failed')
(out / 'spl.lz4').write_bytes(buf.raw[:size])
(out / 'spl-info.h').write_text(f'#define SPL_SIZE {len(spl)}U\n#define SPL_CRC {zlib.crc32(spl):#x}U\n')
