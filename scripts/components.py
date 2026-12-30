#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Resolve, download and unpack pinned source archives for independent builds."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'components.lock.json').read_text())
# Both D33x boards share one pinned upstream archive.
LOCK['u-boot-d33x'] = LOCK['u-boot-demo132']


def revision(component):
    return LOCK[component]['revision']


def verify(archive, expected):
    with archive.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise ValueError(f'{archive}: SHA256 mismatch')


def export_linux(part, url, rev):
    # Keep the archive identical for CI and local Git checkouts.
    source = os.environ.get('LINUX_SOURCE')
    if not source:
        source = part.parent / 'git'
        subprocess.run(['git', 'init', '-q', '--bare', source], check=True)
        subprocess.run(['git', '-C', source, 'fetch', '--depth=1', '--no-tags', url, rev], check=True)
    cmd = ['git', '-C', source, 'archive', '--format=tar', f'--prefix=linux-{rev}/', rev]
    with part.open('wb') as dst, subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        subprocess.run(['gzip', '-n'], stdin=proc.stdout, stdout=dst, check=True)
        if proc.wait():
            raise ValueError(f'Cannot export Linux commit {rev}')


def fetch(component):
    if component == 'u-boot-d33x':
        return fetch('u-boot-demo132')
    pin = LOCK[component]
    rev = revision(component)
    cache = Path(os.environ.get('COMPONENT_CACHE', ROOT / '.cache/dl')).resolve()
    archive = cache / component / f'{rev}.tar.gz'
    if archive.exists():
        verify(archive, pin['sha256'])
        return archive

    archive.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://codeload.github.com/{pin['repo']}/tar.gz/{rev}"
    with tempfile.TemporaryDirectory(dir=archive.parent) as staging:
        part = Path(staging) / archive.name
        if component == 'linux':
            export_linux(part, f"https://github.com/{pin['repo']}.git", rev)
        else:
            subprocess.run(['curl', '-fsSL', '--retry', '5', '-o', part, url], check=True)
        verify(part, pin['sha256'])
        part.replace(archive)
    return archive


def prepare(component, work):
    archive = fetch(component)
    work = Path(work).resolve()
    if component == 'u-boot-d33x':
        board = ROOT / 'board/artinchip/d33x-demo-nand'
        digest = hashlib.sha256()
        for path in [board / 'target.patch', *sorted((board / 'uboot').rglob('*'))]:
            if path.is_file():
                digest.update(path.relative_to(board).as_posix().encode())
                digest.update(hashlib.sha256(path.read_bytes()).digest())
        work /= digest.hexdigest()[:16]
    src = work / f'{component}-{revision(component)}'
    if not src.exists():
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as staging:
            tree = Path(staging) / 'src'
            tree.mkdir()
            subprocess.run(['tar', '-xzf', archive, '--strip-components=1', '-C', tree], check=True)
            if not (tree / 'Makefile').is_file():
                raise ValueError(f'{archive}: missing source Makefile')
            if component == 'u-boot-d33x':
                subprocess.run(['patch', '--batch', '--silent', '--fuzz=0', '-p1', '-i',
                                board / 'target.patch'], cwd=tree, check=True, stdout=subprocess.DEVNULL)
                shutil.copytree(board / 'uboot', tree, dirs_exist_ok=True)
            try:
                tree.rename(src)
            except FileExistsError:
                # A parallel build published the same prepared tree first.
                if not (src / 'Makefile').is_file():
                    raise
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
