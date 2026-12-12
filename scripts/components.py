#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Resolve, download and unpack pinned source archives for independent builds."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'components.lock.json').read_text())


def revision(component):
    return LOCK[component]['revision']


def verify(archive, expected):
    with archive.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise ValueError(f'{archive}: SHA256 mismatch')


def fetch(component):
    pin = LOCK[component]
    rev = revision(component)
    cache = Path(os.environ.get('COMPONENT_CACHE', ROOT / '.cache/dl')).resolve()
    archive = cache / component / f'{rev}.tar.gz'
    # Allow offline use of archives from the original firmware build script.
    legacy = ROOT / '.cache/d21x' / f'{component}-{rev}.tar.gz'
    if 'COMPONENT_CACHE' not in os.environ and not archive.exists() and legacy.is_file():
        archive = legacy
    if archive.exists():
        verify(archive, pin['sha256'])
        return archive

    archive.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://codeload.github.com/{pin['repo']}/tar.gz/{rev}"
    with tempfile.TemporaryDirectory(dir=archive.parent) as staging:
        part = Path(staging) / archive.name
        subprocess.run(['curl', '-fsSL', '--retry', '5', '-o', part, url], check=True)
        verify(part, pin['sha256'])
        part.replace(archive)
    return archive


def prepare(component, work):
    archive = fetch(component)
    work = Path(work).resolve()
    src = work / f'{component}-{revision(component)}'
    if not src.exists():
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as staging:
            tree = Path(staging) / 'src'
            tree.mkdir()
            subprocess.run(['tar', '-xzf', archive, '--strip-components=1', '-C', tree], check=True)
            if not (tree / 'Makefile').is_file():
                raise ValueError(f'{archive}: missing source Makefile')
            tree.rename(src)
    if not (src / 'Makefile').is_file():
        raise ValueError(f'{src}: incomplete source tree')
    return src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for command in (revision, fetch, prepare):
        sub = commands.add_parser(command.__name__)
        sub.add_argument('component', choices=LOCK)
        if command is prepare:
            sub.add_argument('work', type=Path)
        sub.set_defaults(command=command)
    opts = vars(parser.parse_args())
    command = opts.pop('command')
    try:
        print(command(**opts))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
