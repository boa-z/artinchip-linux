# SPDX-License-Identifier: MIT
"""Publish one build with its source revision, then verify board outputs."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from components import revision


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def publish(out, component, src, staging):
    # Fail if the lock changed while make was running. Hash only staged files.
    rev = revision(component)
    if src.name != f'{component}-{rev}':
        raise ValueError(f'{component}: build source differs from the lock')
    hashes = {file.name: digest(file) for file in sorted(staging.iterdir())}
    manifest = staging / f'{component}.json'
    manifest.write_text(json.dumps(dict(revision=rev, sha256=hashes), indent=2) + '\n')
    for name in hashes:
        (staging / name).replace(out / name)
    manifest.replace(out / manifest.name)


def board_checksums(out, selected):
    hashes = {}
    for component, files in [('opensbi', {'fw_dynamic.bin', 'opensbi.config'}),
                             ('u-boot', {'u-boot.bin', 'u-boot.dtb', 'u-boot-spl.bin', 'uboot.config'})]:
        manifest = out / f'{component}.json'
        if not manifest.exists() and selected not in ('all', component):
            continue
        record = json.loads(manifest.read_text())
        if record['revision'] != revision(component):
            if selected not in ('all', component):
                continue
            raise ValueError(f'{component}: stale firmware revision')
        if set(record['sha256']) != files:
            raise ValueError(f'{component}: incomplete board firmware')
        for name, value in record['sha256'].items():
            if digest(out / name) != value:
                raise ValueError(f'{name}: SHA256 mismatch')
            hashes[name] = value
    order = ('fw_dynamic.bin', 'u-boot.bin', 'u-boot.dtb', 'u-boot-spl.bin', 'opensbi.config', 'uboot.config')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        sums = Path(tmp) / 'SHA256SUMS'
        sums.write_text(''.join(f'{hashes[name]}  {name}\n' for name in order if name in hashes))
        sums.replace(out / sums.name)


if __name__ == '__main__':
    _, out, component, *paths = sys.argv
    if paths:
        publish(Path(out), component, *map(Path, paths))
    else:
        board_checksums(Path(out), component)
