# SPDX-License-Identifier: MIT
"""Bounded serial interaction with an ArtInChip QEMU process."""
from contextlib import contextmanager
import os
import selectors
import subprocess
import time

from firmware_api import require


@contextmanager
def console(cmd, *, reject=(), timeout=120):
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0) as proc, selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        pending = bytearray()
        deadline = time.monotonic() + timeout

        def expect(token):
            while token not in pending:
                if not sel.select(max(0, deadline - time.monotonic())):
                    raise TimeoutError(f'Waiting for {token!r}')
                data = os.read(proc.stdout.fileno(), 4096)
                require(data, f'QEMU exited before {token!r}')
                print(data.decode(errors='replace'), end='', flush=True)
                pending.extend(data)
                for marker in reject:
                    require(marker not in pending, f"Unexpected serial output {marker!r}")
            del pending[:pending.index(token) + len(token)]

        try:
            yield expect, proc.stdin
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
