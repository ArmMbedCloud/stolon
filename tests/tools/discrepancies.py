#!/usr/bin/env python3
"""Check tests/docs/discrepancies.md against the IDs in tests/expected/ and the case list."""
import json
import pathlib
import re
import sys

import inventory

# Entries whose behavior no result can show; the page says why.
UNPINNED = {'D-023'}


def main():
    entries, problems, used = {}, [], {}
    for line in (inventory.ROOT / 'tests/docs/discrepancies.md').read_text().splitlines():
        if re.match(r'^\| D-\d{3} \|', line):
            cells = [c.strip() for c in line.strip('|').split('|')]
            if cells[0] in entries:
                problems.append(f'{cells[0]}: listed twice')
            entries[cells[0]] = cells
            if len(cells) != 5 or not all(cells):
                problems.append(f'{cells[0]}: an entry has a contract, an observation, evidence and cases')
    for path in sorted((inventory.ROOT / 'tests/expected').glob('*.json')):
        r = json.loads(path.read_text())
        for o in r['observations'].values():
            if 'discrepancy' in o:
                used.setdefault(o['discrepancy'], set()).add(r['case'])
    known = inventory.cases()
    for d, cells in entries.items():
        listed = set(re.findall(r'`([^`]+)`', cells[-1]))
        problems += [f'{d}: unknown case {c}' for c in sorted(listed - set(known))]
        if not listed:
            problems.append(f'{d}: no case')
        if d not in UNPINNED and listed != used.get(d, set()):
            problems.append(f'{d}: the page lists {sorted(listed)}, the expected results show {sorted(used.get(d, []))}')
    problems += [f'{d}: in the expected results of {sorted(c)} without an entry' for d, c in used.items() if d not in entries]
    for p in problems:
        print('FAIL', p)
    print(f'{len(entries)} discrepancies, {len(problems)} problems')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
