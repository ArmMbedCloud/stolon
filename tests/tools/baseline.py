#!/usr/bin/env python3
"""Replace the expected results: baseline.py <results dir> <expected dir>. Every case must have passed."""
import json
import pathlib
import shutil
import sys

import inventory


def main(source, target):
    published, taken = inventory.cases(published=True), []
    for path in sorted(pathlib.Path(source).glob('*.json')):
        r = json.loads(path.read_text())
        if r['case'] not in published:
            continue
        if r['outcome'] != 'passed':
            raise SystemExit(f'error: {path.stem} {r["outcome"]}')
        taken.append(path)
    missing = set(published) - {json.loads(p.read_text())['case'] for p in taken}
    if missing:
        raise SystemExit(f'error: no result for {sorted(missing)}')
    shutil.rmtree(target, ignore_errors=True)
    pathlib.Path(target).mkdir(parents=True)
    for path in taken:
        shutil.copy(path, target)
    print(f'{len(taken)} expected results')


if __name__ == '__main__':
    main(*sys.argv[1:])
