#!/usr/bin/env python3
"""Check tests/docs/api-inventory.md against the build, the documentation and the cases.

  inventory.py sync                      fill the Cases column from cases.tsv
  inventory.py check --help-file F       help output of the binaries, as `func.sh help-dump` prints it
        [--metrics-file F] [--defaults-file F]   served metrics and `spec --defaults` output
        [--matrix-file F]                another page than case-matrix.md
  inventory.py matrix [--matrix-file F]  check case-matrix.md alone
  inventory.py ops-coverage --results D  operations with at least one passing case
"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
INVENTORY = ROOT / 'tests/docs/api-inventory.md'
MATRIX = ROOT / 'tests/docs/case-matrix.md'
CLASSES = ['ID', 'Success', 'Invalid input', 'Authorization', 'Boundary', 'Error response']
FUNCTIONAL = ROOT / 'tests/functional'
CASES = ROOT / 'tests/docs/cases.tsv'
EXTRA = FUNCTIONAL / 'private/cases.tsv'  # cases that are not part of the published suite
ROW = re.compile(r'^\| ([A-I]\d\d) \|')


def expand(text):
    m = re.search(r'\{([^{}]*)\}', text)
    if not m:
        return [text]
    return [e for alt in m.group(1).split(',') for e in expand(text[:m.start()] + alt + text[m.end():])]


def rows():
    out = {}
    for line in INVENTORY.read_text().splitlines():
        if ROW.match(line):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if len(cells) != 6:
                raise SystemExit(f'malformed row: {line}')
            names = [e for t in re.findall(r'`([^`]+)`', cells[1]) for e in expand(t)]
            out[cells[0]] = {'interfaces': names, 'hidden': 'deprecated' in cells[2], 'source': cells[4], 'cases': re.findall(r'`([^`]+)`', cells[5])}
    return out


def cases(published=False):
    out = {}
    text = CASES.read_text() + ('' if published or not EXTRA.exists() else EXTRA.read_text())
    for line in text.splitlines():
        if line and not line.startswith('#'):
            case, path, kind, ops, spec = line.split('\t')
            if case in out:
                raise SystemExit(f'duplicate case {case}')
            out[case] = {'file': path, 'kind': kind, 'ops': ops.split(','), 'spec': spec}
    return out


def by_operation():
    ops = {}
    for case, c in cases(published=True).items():
        for op in c['ops']:
            ops.setdefault(op, []).append(case)
    return ops


def sync():
    ops, lines = by_operation(), []
    for line in INVENTORY.read_text().splitlines():
        m = ROW.match(line)
        if m:
            cells = line.rstrip().rstrip('|').split('|')
            cells[-1] = ' ' + ', '.join(f'`{c}`' for c in ops.get(m.group(1), [])) + ' '
            line = '|'.join(cells) + '|'
        lines.append(line)
    INVENTORY.write_text('\n'.join(lines) + '\n')


def help_interfaces(text):
    """{'stolonctl init --yes', …} from `=== <command>` sections of help output."""
    found, command = set(), None
    for line in text.splitlines():
        if line.startswith('=== '):
            command, section = line[4:].strip(), None
            found.add(command)
            continue
        if re.match(r'^(Flags|Global Flags|Available Commands|Usage):', line):
            section = line.split(':')[0]
            continue
        if command is None:
            continue
        m = re.match(r'^\s+(?:-\w, )?--([\w-]+)', line)
        if m and section == 'Flags':
            found.add(f'{command} --{m.group(1)}')
        m = re.match(r'^  (\w+)\s{2,}', line)
        if m and section == 'Available Commands':
            found.add(f'{command} {m.group(1)}')
    return found


def doc_fields():
    parents = {'ExistingConfig': 'existingConfig', 'NewConfig': 'newConfig', 'PITRConfig': 'pitrConfig',
               'StandbyConfig': 'standbyConfig', 'ArchiveRecoverySettings': 'pitrConfig.archiveRecoverySettings',
               'RecoveryTargetSettings': 'pitrConfig.recoveryTargetSettings', 'StandbySettings': 'standbyConfig.standbySettings'}
    prefix, out = '', []
    for line in (ROOT / 'doc/cluster_spec.md').read_text().splitlines():
        if line.startswith('#### '):
            prefix = parents.get(line[5:].strip(), '?')
        m = re.match(r'^\| (\w+)\s+\|', line)
        if m and m.group(1) != 'Name' and prefix != '?':
            out.append('spec.' + (prefix + '.' if prefix else '') + m.group(1))
    return out


def matrix(path):
    """(problems, open gaps) of the case matrix: every operation has a row, and every cell holds tests, `n/a: <reason>` or `gap: <what>`."""
    problems, gaps, seen, known, inv = [], 0, set(), cases(published=True), rows()
    lines = pathlib.Path(path).read_text().splitlines()
    if '| ' + ' | '.join(CLASSES) + ' |' not in lines:
        problems.append(f'matrix: no header {CLASSES}')
    for line in lines:
        if not ROW.match(line):
            continue
        op, *cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if op in seen:
            problems.append(f'matrix {op}: listed twice')
        seen.add(op)
        if op not in inv:
            problems.append(f'matrix {op}: unknown operation')
        if len(cells) != len(CLASSES) - 1:
            problems.append(f'matrix {op}: {len(cells)} classes instead of {len(CLASSES) - 1}')
        for name, cell in zip(CLASSES[1:], cells):
            tests = re.findall(r'`([^`]+)`', cell)
            if re.match(r'^gap: \S', cell):
                gaps += 1
            elif not re.match(r'^n/a: \S', cell) and (not tests or re.sub(r'`[^`]+`', '', cell).strip(', ')):
                problems.append(f'matrix {op}, {name}: no test, reason or gap: {cell!r}')
            else:
                for t in tests:
                    case, _, params = t.rstrip(']').partition('[')
                    if case not in known:
                        problems.append(f'matrix {op}, {name}: no case {case}')
                    elif op not in known[case]['ops']:
                        problems.append(f'matrix {op}, {name}: cases.tsv does not list {op} for {case}')
                    elif params and not (ROOT / f'tests/expected/{case}.{params}.json').exists():
                        problems.append(f'matrix {op}, {name}: no expected result for {t}')
    problems += [f'matrix: no row for {op}' for op in inv if op not in seen]
    return problems, gaps


def check(args):
    problems, inv, known = [], rows(), cases()
    found, gaps = matrix(args.matrix_file)
    problems += found
    names = {n for r in inv.values() for n in r['interfaces']}
    for op, r in inv.items():
        if not r['source']:
            problems.append(f'{op}: no contract source')
    help_names = help_interfaces(pathlib.Path(args.help_file).read_text())
    if len(help_names) < 100:
        problems.append(f'help output lists only {len(help_names)} interfaces')
    for n in sorted(help_names):
        if n not in names and n != 'stolonctl clusterdata' and not any(x == n or x.startswith(n + ' ') for x in names):
            problems.append(f'no row for {n}')
    hidden = {n for r in inv.values() if r['hidden'] for n in r['interfaces']}  # the help output omits deprecated flags
    for n in sorted(names - hidden):
        if re.match(r'stolon', n) and n not in help_names and not n.endswith('--help'):
            problems.append(f'the build has no {n}')
    for n in doc_fields():
        if n not in names:
            problems.append(f'no row for documented field {n}')
    if args.metrics_file:
        served = set(re.findall(r'^# TYPE (stolon_\w+)', pathlib.Path(args.metrics_file).read_text(), re.M))
        if not served:
            problems.append('no stolon_ metric was served')
        problems += [f'no row for metric {m}' for m in sorted(served) if f'metric:{m}' not in names]
    if args.defaults_file:
        fields = json.loads(pathlib.Path(args.defaults_file).read_text())
        problems += [f'no row for field {f}' for f in fields if f'spec.{f}' not in names]
    without = [op for op, r in inv.items() if not r['cases']]
    ops = by_operation()
    for op, r in inv.items():
        if sorted(r['cases']) != sorted(ops.get(op, [])):
            problems.append(f'{op}: the Cases column differs from cases.tsv; run make func-inventory-sync')
    problems += [f'{c}: unknown operation {op}' for c, x in known.items() for op in x['ops'] if op not in inv]
    written = {}
    for path in FUNCTIONAL.rglob('test_*.py'):
        for name in re.findall(r'^def test_(\w+)\(', path.read_text(), re.M):
            written[name] = str(path.relative_to(FUNCTIONAL))
    problems += [f'test_{n} has no specification in cases.tsv' for n in written if n not in known]
    problems += [f'{n}: specified in {known[n]["file"]}, written in {p}' for n, p in written.items()
                 if n in known and known[n]['file'] != p]
    unwritten = [c for c in known if c not in written]
    if args.complete:
        problems += [f'{c}: specified and not written' for c in unwritten]
    for p in problems:
        print('FAIL', p)
    print(f'{len(inv)} operations, {len(names)} interfaces, {len(known)} cases ({len(unwritten)} not written), '
          f'{len(without)} operations without a case ID, {gaps} open gaps, {len(problems)} problems')
    return 1 if problems or without else 0


def check_matrix(args):
    problems, gaps = matrix(args.matrix_file)
    for p in problems:
        print('FAIL', p)
    print(f'{gaps} open gaps, {len(problems)} problems')
    return 1 if problems else 0


def ops_coverage(args):
    passed, failed = set(), set()
    for path in pathlib.Path(args.results).glob('*.json'):
        r = json.loads(path.read_text())
        (passed if r['outcome'] == 'passed' else failed).add(r['case'])
    ops, known = by_operation(), cases()
    covered = {op: [c for c in ops.get(op, []) if c in passed and c not in failed and known[c]['kind'] != 'control'] for op in rows()}
    for op, cs in covered.items():
        if not cs or args.verbose:
            print(f'{op}  {"covered " + str(len(cs)) if cs else "NOT COVERED"}')
    n = sum(1 for cs in covered.values() if cs)
    print(f'operations covered: {n} of {len(covered)}')
    return 0 if n == len(covered) else 1


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('sync')
    c = sub.add_parser('check')
    c.add_argument('--help-file', required=True)
    c.add_argument('--metrics-file')
    c.add_argument('--defaults-file')
    c.add_argument('--complete', action='store_true')
    m = sub.add_parser('matrix')
    for x in (c, m):
        x.add_argument('--matrix-file', default=MATRIX)
    o = sub.add_parser('ops-coverage')
    o.add_argument('--results', required=True)
    o.add_argument('--verbose', action='store_true')
    args = p.parse_args()
    return {'sync': lambda a: sync(), 'check': check, 'matrix': check_matrix, 'ops-coverage': ops_coverage}[args.cmd](args) or 0


if __name__ == '__main__':
    sys.exit(main())
