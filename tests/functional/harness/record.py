"""Observations of a case: normalization of generated values, and the result file that compare.py reads."""
import json
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
TIMESTAMP = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,9})?(Z|[+-]\d\d:\d\d)$')
UID = re.compile(r'^[0-9a-f]{8}$')
GENERATIONS = {'generation', 'currentGeneration', 'pg_wanted_generation', 'pg_current_generation', 'Generation'}
TIMES = {'changeTime', 'acquireTime', 'renewTime', 'lastHealthyTime'}
ZERO_TIME = '0001-01-01T00:00:00Z'
UUID = re.compile(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$')
UIDS = {'uid', 'UID', 'holderIdentity', 'master_db_uid', 'master', 'masterDBUID', 'masterDbUid', 'dbuid', 'dbUID', 'clusterUID'}


class NormalizationError(AssertionError):
    pass


def shape(value):
    """The keys and value types of a JSON value."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(v) for v in value[:1]]
    return {bool: 'boolean', int: 'number', float: 'number', str: 'string', type(None): 'null'}[type(value)]


class Recorder:
    """Collects the observations of one case. Only the values documented in tests/README.md are normalized."""

    def __init__(self, case, params, target):
        self.case, self.params, self.target = case, params, target
        self.observations, self.known, self.outcome = {}, {}, 'failed'

    def name(self, literal, placeholder):
        """Replace a generated literal (UID, address, cluster name, path) by a typed placeholder."""
        if literal:
            self.known.setdefault(str(literal), placeholder)

    def uid(self, literal, placeholder):
        if not UID.match(literal or ''):
            raise NormalizationError(f'{placeholder}: {literal!r} is not a generated UID')
        self.name(literal, placeholder)

    def text(self, s):
        for literal in sorted(self.known, key=len, reverse=True):
            s = s.replace(literal, self.known[literal])
        return s

    def normalize(self, value, key=None):
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                out[self.text(k)] = self.normalize(v, k)
            return dict(sorted(out.items()))
        if isinstance(value, (list, tuple)):
            return [self.normalize(v, key) for v in value]
        if key in ('port', 'Port') and str(value) in self.known:
            return self.known[str(value)]
        if key == 'infoUID':
            if not UID.match(value):
                raise NormalizationError(f'{key}: {value!r} is not a generated UID')
            return '<uid>'
        if key in GENERATIONS:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise NormalizationError(f'{key}: {value!r} is not a generation')
            return '<generation>'
        if key in TIMES:
            if not isinstance(value, str) or not TIMESTAMP.match(value):
                raise NormalizationError(f'{key}: {value!r} is not an RFC 3339 time')
            return '<zero-time>' if value == ZERO_TIME else '<time>'
        if key == 'bootUUID':
            if not UUID.match(value):
                raise NormalizationError(f'{key}: {value!r} is not a UUID')
            return '<boot-uuid>'
        if key == 'olderWalFile':
            if value and not re.match(r'^[0-9A-F]{24}$', value):
                raise NormalizationError(f'{key}: {value!r} is not a WAL file name')
            return '<wal-file>'
        if key in ('systemdID', 'systemID'):
            if value and not re.match(r'^\d{15,20}$', value):
                raise NormalizationError(f'{key}: {value!r} is not a system identifier')
            return '<system-id>' if value else value
        if key in ('xLogPos', 'switchPoint'):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise NormalizationError(f'{key}: {value!r} is not a WAL position')
            return '<wal-position>'
        if isinstance(value, str):
            value = self.text(value)
            if key in UIDS and value and not value.startswith('<') and UID.match(value):
                raise NormalizationError(f'{key}: UID {value!r} belongs to no known component')
            return value
        return value

    def record(self, name, value, discrepancy=None, raw=None, normalize=True):
        """Store an observation. `discrepancy` names the entry in discrepancies.md that explains it."""
        if name in self.observations:
            raise AssertionError(f'observation {name} recorded twice')
        o = {'value': self.normalize(value) if normalize else value}
        if discrepancy:
            o['discrepancy'] = discrepancy
        if raw is not None:
            o['raw'] = re.sub(r'\d{4}-\d\d-\d\dT[\d:.]+Z', '<time>', self.text(raw))
        self.observations[name] = o
        return value

    def write(self):
        directory = pathlib.Path(os.environ.get('RESULTS_DIR', ROOT / 'tests/results'))
        directory.mkdir(parents=True, exist_ok=True)
        name = self.case + ('.' + re.sub(r'[^\w.-]+', '_', self.params) if self.params else '')
        data = {'case': self.case, 'params': self.params, 'target': self.target, 'outcome': self.outcome, 'observations': self.observations}
        (directory / f'{name}.json').write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + '\n')


def check_status(status, clusterdata):
    """The relationships between `status --format json` and the clusterdata read in the same case."""
    cluster, master = status['cluster'], clusterdata['cluster']['status'].get('master', '')
    if cluster['master_db_uid'] != master:
        raise NormalizationError(f"status names master database {cluster['master_db_uid']!r}, clusterdata {master!r}")
    keeper = clusterdata['dbs'][master]['spec']['keeperUID'] if master else ''
    if cluster['master_keeper_uid'] != keeper:
        raise NormalizationError(f"status names master keeper {cluster['master_keeper_uid']!r}, clusterdata {keeper!r}")
    listed = sorted(k['uid'] for k in status['keepers'])
    if listed != sorted(clusterdata.get('keepers') or {}):
        raise NormalizationError(f'status lists keepers {listed}, clusterdata {sorted(clusterdata["keepers"])}')
    if sum(1 for s in status['sentinels'] if s['leader']) > 1:
        raise NormalizationError('status shows more than one leader')
