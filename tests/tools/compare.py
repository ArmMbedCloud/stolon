#!/usr/bin/env python3
"""Compare two result sets: compare.py <expected dir> <actual dir> [--all].

A difference in an observation that carries a discrepancy ID on either side is a known discrepancy.
Cases missing from the actual set are differences only with --all; cases that this repository does not publish are left out. Exit 1 on any other difference.
"""
import json
import pathlib
import sys

import inventory


def load(directory):
    out, unpublished = {}, set(inventory.cases()) - set(inventory.cases(published=True))
    for path in sorted(pathlib.Path(directory).glob('*.json')):
        r = json.loads(path.read_text())
        if r['case'] not in unpublished:
            out[path.stem] = r
    if not out:
        raise SystemExit(f'error: no results in {directory}')
    return out


def diff(a, b, path=''):
    if type(a) is not type(b):
        return [(path, a, b)]
    if isinstance(a, dict):
        out = []
        for k in sorted(a.keys() | b.keys()):
            at = f'{path}.{k}' if path else k
            if k not in a or k not in b:
                out.append((at, a.get(k, '<absent>'), b.get(k, '<absent>')))
            else:
                out += diff(a[k], b[k], at)
        return out
    if isinstance(a, list):
        out = [(f'{path}.length', len(a), len(b))] if len(a) != len(b) else []
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f'{path}[{i}]')
        return out
    return [] if a == b else [(path, a, b)]


def main(argv):
    everything = '--all' in argv
    a_dir, b_dir = [x for x in argv if x != '--all']
    a, b = load(a_dir), load(b_dir)
    differences = known = compared = 0
    for case in sorted(a.keys() | b.keys()):
        if case not in a or case not in b:
            if case not in a or everything:
                differences += 1
                print(f'{case}: only in {b_dir if case not in a else a_dir}')
            continue
        compared += 1
        if a[case]['outcome'] != b[case]['outcome']:
            differences += 1
            print(f"{case}: outcome {a[case]['outcome']} != {b[case]['outcome']}")
        ao, bo = a[case]['observations'], b[case]['observations']
        for name in sorted(ao.keys() | bo.keys()):
            if name not in ao or name not in bo:
                differences += 1
                print(f'{case}: observation {name} only in {b_dir if name not in ao else a_dir}')
                continue
            found = diff(ao[name]['value'], bo[name]['value'])
            identifier = ao[name].get('discrepancy') or bo[name].get('discrepancy')
            for path, x, y in found:
                label = f'known discrepancy {identifier}: ' if identifier else ''
                print(f'{label}{case}: {name}{"." + path if path else ""}: {json.dumps(x)[:200]} != {json.dumps(y)[:200]}')
            if identifier:
                known += len(found)
            else:
                differences += len(found)
    print(f'{compared} cases compared, {known} known discrepancies differ')
    print(f'{differences} differences')
    return 1 if differences else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
