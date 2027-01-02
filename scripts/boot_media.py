# SPDX-License-Identifier: MIT
"""Export a Linux FIT as a Standard Boot partition tree."""
import argparse
import hashlib
from pathlib import Path


def write_media(root: Path, payload: bytes):
    config = root / 'extlinux/extlinux.conf'
    config.parent.mkdir(parents=True, exist_ok=True)
    image = root / 'linux.itb'
    image.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    image.with_suffix('.itb.sha256').write_text(f'{digest}  {image.name}\n')
    config.write_text('default linux\nlabel linux\n    linux /linux.itb\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fit', type=Path)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    write_media(args.directory, args.fit.read_bytes())
