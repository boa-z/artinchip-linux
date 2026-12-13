#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare two readbench runs and retain failed attempts in the denominator."""
import argparse
import csv
from pathlib import Path


def read_run(path):
    board, system, workload, source = (path / 'run').read_text().splitlines()
    with (path / 'read.csv').open(newline='') as stream:
        rows = csv.reader(stream)
        version, *fields = next(rows, [''])
        if version != 'read-v1':
            raise ValueError(f'{path}: missing or unknown header')
        size, blocks, count, elapsed, user, kernel, rss = map(int, fields)
        if min(size, blocks, count, elapsed) <= 0 or count % blocks:
            raise ValueError(f'{path}: invalid dimensions')
        latencies = []
        attempts = 0
        for row in rows:
            index, ns, length, error = map(int, row)
            if (index != attempts or ns < 0 or not -1 <= length <= size or
                    error < 0 or (length == -1) != bool(error)):
                raise ValueError(f'{path}: invalid sample {attempts}')
            attempts += 1
            if length == size:
                latencies.append(ns)
        if attempts != count:
            raise ValueError(f'{path}: expected {count} attempts, got {attempts}')

    latencies.sort()
    valid = len(latencies)
    p99 = latencies[(99 * valid - 1) // 100] / 1000 if valid else None
    metrics = {
        'Completed MiB/s': size * valid * 1e9 / elapsed / (1024 ** 2),
        'Read P99 (us)': p99,
        'Wall (ms)': elapsed / 1e6,
        'User CPU (ms)': user / 1000,
        'System CPU (ms)': kernel / 1000,
        'Process CPU (%)': (user + kernel) * 100000 / elapsed,
        'Process peak RSS (KiB)': rss,
        'Failed or short reads': attempts - valid,
        'Error rate (%)': 100 * (attempts - valid) / attempts,
    }
    return (board, workload, size, blocks, count // blocks), system, source, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    try:
        spec, first, src1, a = read_run(args.baseline)
        other, second, src2, b = read_run(args.candidate)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    if spec != other:
        parser.error(f'workloads differ: {spec} vs {other}')
    board, workload, size, blocks, passes = spec
    print(f'## {board} / {workload}\n')
    print(f'{blocks} × {size} bytes, {passes} pass(es). Sources `{src1}` and `{src2}`.\n')
    print(f'| Metric | {first} | {second} | Change (%) |')
    print('|---|---:|---:|---:|')
    for name, base in a.items():
        new = b[name]
        delta = (new / base - 1) * 100 if base and new is not None else None
        values = ['N/A' if v is None else f'{v:.3f}' for v in (base, new, delta)]
        print(f'| {name} | ' + ' | '.join(values) + ' |')
    if a['Failed or short reads'] or b['Failed or short reads']:
        print('\nRead failures detected. Discard this performance comparison.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
