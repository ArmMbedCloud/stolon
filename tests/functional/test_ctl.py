"""Family A: stolonctl."""
import copy
import json
import re

import pytest

from .harness import stores
from .harness.cluster import SU, run

pytestmark = [pytest.mark.needs_offline]
COMMANDS = ['init', 'status', 'spec', 'update', 'promote', 'failkeeper', 'removekeeper', 'clusterdata', 'clusterdata read', 'clusterdata write', 'register', 'version']
TIME = '2026-01-02T03:04:05Z'


def rejected(rec, name, r, contains, rc=1, discrepancy=None):
    rec.record(name, r.summary(), discrepancy=discrepancy)
    assert r.rc == rc, (r.rc, r.err)
    assert contains in r.err


def populate(cluster):
    """Clusterdata with a master on keeper0 and a standby on keeper1, without any running component."""
    cluster.init({'maxStandbys': 5})
    cd = cluster.clusterdata()
    cd['cluster']['status'] = {'currentGeneration': 1, 'phase': 'normal', 'master': 'aaaaaaa0'}
    db = lambda uid, n, **spec: {'uid': uid, 'generation': 1, 'changeTime': TIME, 'status': {'healthy': True, 'currentGeneration': 1, 'listenAddress': f'192.0.2.{n}', 'port': '5432', 'synchronousStandbys': None},
                                 'spec': {'keeperUID': f'keeper{n}', 'requestTimeout': '10s', 'maxStandbys': 5, 'additionalWalSenders': 5, 'additionalReplicationSlots': None, 'initMode': 'none',
                                          'pgHBA': None, 'synchronousStandbys': None, 'externalSynchronousStandbys': None, 'followers': [], **spec}}
    cd['keepers'] = {f'keeper{n}': {'uid': f'keeper{n}', 'generation': 1, 'changeTime': TIME, 'spec': {}, 'status': {'healthy': True, 'lastHealthyTime': TIME, 'postgresBinaryVersion': {'Maj': 12, 'Min': 8}}} for n in (0, 1)}
    cd['dbs'] = {'aaaaaaa0': db('aaaaaaa0', 0, role='master', followers=['aaaaaaa1']), 'aaaaaaa1': db('aaaaaaa1', 1, role='standby', followConfig={'type': 'internal', 'dbuid': 'aaaaaaa0'})}
    cd['proxy'] = {'generation': 1, 'changeTime': TIME, 'spec': {'masterDbUid': 'aaaaaaa0'}, 'status': {}}
    cluster.ok('clusterdata', 'write', '--yes', input=json.dumps(cd))
    return cluster.name_uids()


@pytest.mark.parametrize('command', ['', 'help'] + COMMANDS)
def test_ctl_help(rec, command):
    if command == 'help':
        r = run(['stolonctl', 'help'])
        rec.record('without cluster options', r.summary(), discrepancy='D-009')
        assert r.rc == 1 and r.err == 'cluster name required\n'
        r = run(['stolonctl', 'help', '--cluster-name=x', '--store-backend=etcdv3'])
    else:
        r = run(['stolonctl', *command.split(), '--help'])
    rec.record('help', r.summary())
    assert r.rc == 0 and 'Usage:' in r.out and r.err == ''


def test_ctl_no_arguments(rec):
    r = run(['stolonctl'])
    rec.record('output', r.summary())
    assert r.rc == 0 and r.out == run(['stolonctl', '--help']).out


@pytest.mark.parametrize('args', ['version', '--version', 'register --version'])
def test_ctl_version(rec, args):
    r = run(['stolonctl', *args.split()])
    rec.record('version', r.summary())
    assert r.rc == 0 and 'version v0.16.0' in r.out


@pytest.mark.parametrize('args', ['nosuchcommand', '--no-such-flag', 'init --no-such-flag', 'clusterdata nosuchcommand', '--store-skip-tls-verify=maybe version'])
def test_ctl_unknown_command(rec, args):
    r = run(['stolonctl', *args.split()])
    rec.record('output', r.summary())
    if args == 'clusterdata nosuchcommand':
        assert 'Usage:' in r.out
    else:
        assert r.rc == 1 and args.split()[-1 if 'maybe' not in args else 0].split('=')[0].lstrip('-') in r.err


def test_ctl_init_default(cluster, rec):
    r = cluster.ok('init', '--yes')
    rec.record('init', r.summary())
    cd = cluster.clusterdata()
    assert re.match(r'^[0-9a-f]{8}$', cd['cluster']['uid'])
    rec.uid(cd['cluster']['uid'], '<cluster-uid>')
    rec.record('clusterdata', cd)
    assert cd['cluster']['spec']['initMode'] == 'new' and cd['cluster']['status'] == {'phase': 'initializing'}
    assert cluster.records() == {'clusterdata': cd}


def test_ctl_init_argument(cluster, rec):
    spec = {'initMode': 'new', 'maxStandbys': 7, 'pgParameters': {'log_min_messages': 'info'}}
    rec.record('init', cluster.ok('init', '-y', json.dumps(spec)).summary())
    assert rec.record('spec', cluster.spec()) == spec


def test_ctl_init_file(cluster, rec):
    path = cluster.dir / 'spec.json'
    path.write_text('{"initMode": "new", "maxStandbys": 8}')
    for flag in ('--file', '-f'):
        rec.record(f'init {flag}', cluster.ok('init', '--yes', flag, str(path)).summary())
        assert cluster.spec() == {'initMode': 'new', 'maxStandbys': 8}


def test_ctl_init_stdin(cluster, rec):
    rec.record('init', cluster.ok('init', '--yes', '--file', '-', input='{"initMode": "new", "maxStandbys": 9}').summary())
    assert rec.record('spec', cluster.spec()) == {'initMode': 'new', 'maxStandbys': 9}
    # Without --yes the specification uses up stdin, so the confirmation finds none.
    r = cluster.ctl('init', '--file', '-', input='{"initMode": "new", "maxStandbys": 10}')
    rejected(rec, 'without --yes', r, 'error reading input')
    assert cluster.spec()['maxStandbys'] == 9


def test_ctl_init_answers_yes(cluster, rec):
    r = cluster.ok('init', input='y\nYES\nyes\n')
    rec.record('init', r.summary())
    assert r.out.count('Are you sure') == 3 and r.out.count("Please enter 'yes' or 'no'") == 2
    assert cluster.spec() == {'initMode': 'new'}


def test_ctl_init_answers_no(cluster, rec):
    cluster.init()
    key = f'stolon/cluster/{cluster.name}/'
    before = cluster.observer.read(key)
    r = cluster.ctl('init', '{"initMode": "new", "maxStandbys": 3}', input='no\n')
    rec.record('init', r.summary())
    assert r.rc == 0 and 'exiting' in r.out
    assert len(before) == 1 and cluster.observer.read(key) == before


def test_ctl_init_no_input(cluster, rec):
    rejected(rec, 'init', cluster.ctl('init'), 'error reading input: EOF')
    assert cluster.records() == {}


def test_ctl_init_replaces_cluster(cluster, rec):
    cluster.init({'maxStandbys': 3})
    first = cluster.clusterdata()
    r = cluster.ok('init', '--yes')
    rec.record('init', r.summary())
    second = cluster.clusterdata()
    assert 'WARNING: The current cluster data will be removed' in r.out
    assert first['cluster']['uid'] != second['cluster']['uid'] and cluster.spec() == {'initMode': 'new'}


@pytest.mark.parametrize('problem', ['malformed', 'wrong-type', 'invalid', 'no-init-mode', 'extra-argument', 'missing-file', 'null'])
def test_ctl_init_rejects(cluster, rec, problem):
    args, text, rc, known = {
        'malformed': (['{'], 'failed to unmarshal cluster spec', 1, None),
        'wrong-type': (['[]'], 'failed to unmarshal cluster spec', 1, None),
        'invalid': (['{"initMode": "new", "maxStandbys": 0}'], 'invalid cluster spec: maxStandbys must be at least 1', 1, None),
        'no-init-mode': (['{}'], 'invalid cluster spec: initMode undefined', 1, None),
        'extra-argument': (['{}', '{}'], 'too many arguments', 1, None),
        'missing-file': (['--file', '/nonexistent'], 'cannot read file', 1, None),
        'null': (['null'], 'panic:', 2, 'D-001'),
    }[problem]
    rejected(rec, 'init', cluster.ctl('init', '--yes', *args), text, rc, known)
    assert cluster.records() == {}


@pytest.mark.parametrize('format', ['text', 'json'])
def test_ctl_status_uninitialized(cluster, rec, format):
    r = cluster.ctl('status', '--format', format)
    if format == 'text':
        rejected(rec, 'status', r, 'nil cluster data', discrepancy='D-002')
    else:
        rec.record('status', r.summary(), discrepancy='D-003')
        assert r.rc == 0 and r.json() == {}


def test_ctl_status_without_components(cluster, rec):
    cluster.init()
    rec.record('text', cluster.ok('status').summary())
    st = rec.record('json', cluster.status())
    assert st == {'sentinels': [], 'proxies': [], 'keepers': [], 'cluster': {'available': True, 'master_keeper_uid': '', 'master_db_uid': ''}}
    assert cluster.ok('status', '-f', 'text').out == cluster.ok('status').out


def test_ctl_status_healthy(cluster, rec):
    cluster.start(keepers=2)
    cluster.name_uids()
    st, _ = cluster.consistent()
    r = cluster.ok('status', '--format', 'json')
    rec.record('json', st, raw=r.out)
    text = cluster.ok('status')
    # Generations depend on how many changes the sentinel grouped together; columns depend on UID and address widths.
    lines = [re.sub(r'\s+', ' ', re.sub(r'\t\d+\t\d+\t', '\t<generation>\t<generation>\t', x)).rstrip() for x in text.out.splitlines()]
    rec.record('text', {'exit': text.rc, 'stdout': [re.sub(r'(true|false) \d+ \d+$', r'\1 <generation> <generation>', x) for x in lines], 'stderr': text.err})
    assert [k['uid'] for k in st['keepers']] == ['keeper0', 'keeper1'] and len(st['proxies']) == 1 and st['sentinels'][0]['leader'] is True
    assert 'Master Keeper: keeper0' in text.out and text.out.rstrip().endswith('keeper0 (master)\n└─keeper1')


def test_ctl_status_tree(cluster, rec):
    """The tree of the text report draws every standby under the master."""
    cluster.start(keepers=3, proxies=0)
    text = cluster.ok('status').out.rstrip()
    tree = text[text.index('Keepers/DB tree ====='):].splitlines()[2:]
    rec.record('tree', {'master': tree[0], 'lines': [x[:2] for x in tree[1:]], 'standbys': sorted(x[2:] for x in tree[1:])})
    assert tree[0] == 'keeper0 (master)' and sorted(x[2:] for x in tree[1:]) == ['keeper1', 'keeper2']


def test_ctl_status_unknown_format(cluster, rec):
    cluster.init()
    rejected(rec, 'status', cluster.ctl('status', '--format', 'yaml'), 'unrecognised output format yaml')


def test_ctl_spec(cluster, rec):
    spec = {'initMode': 'new', 'synchronousReplication': True, 'pgHBA': ['host all all 0.0.0.0/0 md5']}
    cluster.ok('init', '--yes', json.dumps(spec))
    r = cluster.ok('spec')
    rec.record('spec', r.json(), raw=r.out)
    assert r.json() == spec


def test_ctl_spec_defaults(cluster, rec):
    cluster.ok('init', '--yes')
    r = cluster.ok('spec', '--defaults')
    spec = r.json()
    lag = spec.pop('maxStandbyLag')
    rec.record('defaults', spec, raw=r.out)
    rec.record('maxStandbyLag', lag, discrepancy='D-004')
    documented = {'sleepInterval': '5s', 'requestTimeout': '10s', 'failInterval': '20s', 'proxyCheckInterval': '5s', 'proxyTimeout': '15s', 'deadKeeperRemovalInterval': '48h0m0s',
                  'maxStandbys': 20, 'maxStandbysPerSender': 3, 'synchronousReplication': False, 'minSynchronousStandbys': 1, 'maxSynchronousStandbys': 1, 'additionalWalSenders': 5,
                  'usePgrewind': False, 'initMode': 'new', 'mergePgParameters': True, 'role': 'master', 'defaultSUReplAccessMode': 'all', 'pgHBA': None, 'automaticPgRestart': False,
                  'dbWaitReadyTimeout': '1m0s', 'syncTimeout': '0s', 'pgParameters': None, 'additionalMasterReplicationSlots': None}
    assert {k: spec[k] for k in documented} == documented
    assert lag == 1024 * 1204  # the documentation says 1 MiB


@pytest.mark.parametrize('command', ['spec', 'spec --defaults', 'update --patch {}', 'update {"initMode":"new"}', 'promote --yes', 'failkeeper keeper0', 'removekeeper keeper0', 'clusterdata read'])
def test_ctl_uninitialized(cluster, rec, command):
    rejected(rec, 'output', cluster.ctl(*command.split()), 'nil cluster data', discrepancy='D-002')
    assert cluster.records() == {}


def test_ctl_update_replace(cluster, rec):
    cluster.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 7, "synchronousReplication": true}')
    before = cluster.clusterdata()
    rec.record('update', cluster.ok('update', '{"initMode": "new", "sleepInterval": "7s"}').summary())
    assert rec.record('spec', cluster.spec()) == {'initMode': 'new', 'sleepInterval': '7s'}
    assert cluster.clusterdata()['cluster']['uid'] == before['cluster']['uid']
    rec.record('documented example', cluster.ctl('update', '{ "requestTimeout": "10s", "sleepInterval": "10s" }').summary(), discrepancy='D-005')


def test_ctl_update_patch(cluster, rec):
    cluster.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 7, "pgParameters": {"a": "1", "b": "2"}}')
    rec.record('update', cluster.ok('update', '-p', '{"sleepInterval": "7s", "pgParameters": {"b": "3", "c": "4"}, "pgHBA": ["host all all all md5"]}').summary())
    expected = {'initMode': 'new', 'maxStandbys': 7, 'sleepInterval': '7s', 'pgParameters': {'a': '1', 'b': '3', 'c': '4'}, 'pgHBA': ['host all all all md5']}
    assert rec.record('spec', cluster.spec()) == expected
    stored = cluster.records()['clusterdata']['cluster']['spec']
    assert {k: stored[k] for k in expected} == expected


def test_ctl_update_patch_null(cluster, rec):
    cluster.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 7, "pgParameters": {"a": "1", "b": "2"}}')
    cluster.patch({'pgParameters': {'a': None}})
    assert rec.record('one removed', cluster.spec()) == {'initMode': 'new', 'maxStandbys': 7, 'pgParameters': {'b': '2'}}
    cluster.patch({'pgParameters': None, 'maxStandbys': None})
    assert rec.record('all removed', cluster.spec()) == {'initMode': 'new'}


def test_ctl_update_file(cluster, rec):
    cluster.ok('init', '--yes')
    path = cluster.dir / 'patch.json'
    path.write_text('{"maxStandbys": 11}')
    rec.record('file', cluster.ok('update', '--patch', '--file', str(path)).summary())
    assert cluster.spec() == {'initMode': 'new', 'maxStandbys': 11}
    rec.record('stdin', cluster.ok('update', '--patch', '-f', '-', input='{"maxStandbys": 12}').summary())
    assert cluster.spec() == {'initMode': 'new', 'maxStandbys': 12}


@pytest.mark.parametrize('problem', ['both-sources', 'no-source', 'extra-argument', 'malformed', 'malformed-patch', 'missing-file', 'init-mode', 'role', 'invalid', 'invalid-patch', 'null'])
def test_ctl_update_rejects(cluster, rec, problem):
    cluster.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 7}')
    standby = '{"role": "standby", "initMode": "pitr", "pitrConfig": {"dataRestoreCommand": "true"}, "standbyConfig": {}}'
    args, text, rc, known = {
        'both-sources': (['--file', '-', '{}'], 'only one of cluster spec provided as argument or file must provided', 1, None),
        'no-source': ([], 'no cluster spec provided as argument and no file provided', 1, None),
        'extra-argument': (['{}', '{}'], 'too many arguments', 1, None),
        'malformed': (['{'], 'failed to unmarshal cluster spec', 1, None),
        'malformed-patch': (['--patch', '{'], 'failed to patch cluster spec', 1, None),
        'missing-file': (['--file', '/nonexistent'], 'cannot read file', 1, None),
        'init-mode': (['{"initMode": "existing", "existingConfig": {"keeperUID": "keeper0"}}'], 'cannot change cluster init mode', 1, None),
        'role': ([standby], 'cannot change cluster init mode', 1, None),
        'invalid': (['{"initMode": "new", "sleepInterval": "-1s"}'], 'invalid cluster spec: sleepInterval must be positive', 1, None),
        'invalid-patch': (['--patch', '{"maxStandbysPerSender": 0}'], 'maxStandbysPerSender must be at least 1', 1, None),
        'null': (['null'], 'panic:', 2, 'D-001'),
    }[problem]
    before = cluster.records()
    rejected(rec, 'update', cluster.ctl('update', *args), text, rc, known)
    assert cluster.records() == before


def test_ctl_promote_master(cluster, rec):
    cluster.ok('init', '--yes')
    before = cluster.records()
    r = cluster.ctl('promote', '--yes')
    rec.record('promote', r.summary())
    assert r.rc == 0 and r.err == 'cluster spec role already set to master\n' and cluster.records() == before


def test_ctl_promote_standby(cluster, rec):
    spec = {'role': 'standby', 'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': 'true'}, 'standbyConfig': {'standbySettings': {'primaryConninfo': 'host=192.0.2.1'}}}
    cluster.ok('init', '--yes', json.dumps(spec))
    r = cluster.ctl('promote', input='no\n')
    rec.record('answered no', r.summary())
    assert r.rc == 0 and cluster.spec()['role'] == 'standby'
    rec.record('answered yes', cluster.ok('promote', input='yes\n').summary())
    assert rec.record('spec', cluster.spec()) == {**spec, 'role': 'master'}
    r = cluster.ctl('update', '--patch', '{"role": "standby"}')
    rejected(rec, 'back to standby', r, 'cannot update a cluster from master role to standby role')


@pytest.mark.parametrize('problem', ['extra-argument', 'no-input'])
def test_ctl_promote_rejects(cluster, rec, problem):
    cluster.ok('init', '--yes')
    args, text = {'extra-argument': (['--yes', 'x'], 'too many arguments'), 'no-input': ([], 'error reading input: EOF')}[problem]
    rejected(rec, 'promote', cluster.ctl('promote', *args), text)


def test_ctl_failkeeper(cluster, rec):
    before = populate(cluster)
    r = cluster.ok('failkeeper', 'keeper1')
    rec.record('failkeeper', r.summary())
    after = cluster.clusterdata()
    assert after['keepers']['keeper1']['status'].pop('forceFail') is True
    after['changeTime'] = before['changeTime']
    assert after == before


@pytest.mark.parametrize('command', ['failkeeper', 'failkeeper keeper9', 'failkeeper keeper0 keeper1'])
def test_ctl_failkeeper_rejects(cluster, rec, command):
    populate(cluster)
    before = cluster.records()
    text = {1: 'keeper uid required', 2: "keeper doesn't exist", 3: 'too many arguments'}[len(command.split())]
    rejected(rec, 'output', cluster.ctl(*command.split()), text)
    assert cluster.records() == before


def test_ctl_removekeeper(cluster, rec):
    populate(cluster)
    rec.record('removekeeper', cluster.ok('removekeeper', 'keeper1').summary())
    cd = cluster.clusterdata()
    rec.record('clusterdata', cd)
    assert list(cd['keepers']) == ['keeper0'] and list(cd['dbs']) == ['aaaaaaa0']
    # The removed database stays listed as a follower until a sentinel runs, and the tree skips it.
    assert cd['dbs']['aaaaaaa0']['spec']['followers'] == ['aaaaaaa1']
    assert cluster.ok('status').out.rstrip().endswith('keeper0 (master)')


@pytest.mark.parametrize('command', ['removekeeper', 'removekeeper keeper0', 'removekeeper keeper9', 'removekeeper keeper0 keeper1'])
def test_ctl_removekeeper_rejects(cluster, rec, command):
    populate(cluster)
    before = cluster.records()
    text = {'removekeeper': 'keeper uid required', 'removekeeper keeper0': 'keeper assigned db is the current cluster master db.', 'removekeeper keeper9': "keeper doesn't exist"}.get(command, 'too many arguments')
    rejected(rec, 'output', cluster.ctl(*command.split()), text)
    assert cluster.records() == before


def test_ctl_clusterdata_read(cluster, rec):
    populate(cluster)
    compact, pretty = cluster.ok('clusterdata', 'read'), cluster.ok('clusterdata', 'read', '--pretty')
    rec.record('clusterdata', compact.json(), raw=pretty.out)
    assert compact.out.count('\n') == 1 and pretty.out.count('\n') > 50 and '\n\t"cluster": {' in pretty.out
    assert compact.json() == pretty.json() == cluster.records()['clusterdata']


def test_ctl_clusterdata_write(clusters, rec):
    source = clusters()
    populate(source)
    saved = source.ok('clusterdata', 'read').out
    want = json.loads(saved)
    for how in ('file', 'dash', 'stdin'):
        c = clusters()
        path = c.dir / 'clusterdata.json'
        path.write_text(saved)
        args, text = {'file': (['--file', str(path)], None), 'dash': (['-f', '-'], saved), 'stdin': ([], saved)}[how]
        r = c.ok('clusterdata', 'write', *args, input=text)
        rec.record(how, r.summary())
        got = c.clusterdata()
        got['changeTime'] = want['changeTime']
        assert got == want


def test_ctl_clusterdata_write_existing(cluster, rec):
    cluster.ok('init', '--yes')
    cd = cluster.clusterdata()
    cd['cluster']['spec']['maxStandbys'] = 4
    before = cluster.records()
    rejected(rec, 'without --yes', cluster.ctl('clusterdata', 'write', input=json.dumps(cd)), 'cluster data already available use --yes to override')
    assert cluster.records() == before
    rec.record('with --yes', cluster.ok('clusterdata', 'write', '-y', input=json.dumps(cd)).summary())
    assert cluster.spec()['maxStandbys'] == 4


@pytest.mark.parametrize('problem', ['malformed', 'empty', 'missing-file'])
def test_ctl_clusterdata_write_rejects(cluster, rec, problem):
    args, text, message = {'malformed': ([], '{"cluster": ', 'invalid cluster data'), 'empty': ([], '', 'invalid cluster data'), 'missing-file': (['--file', '/nonexistent'], None, 'cannot read file')}[problem]
    rejected(rec, 'write', cluster.ctl('clusterdata', 'write', *args, input=text), message)
    assert cluster.records() == {}


def test_ctl_clusterdata_format_version(cluster, rec):
    cluster.ok('init', '--yes')
    cd = copy.deepcopy(cluster.clusterdata())
    cd['formatVersion'] = 99
    rec.record('write', cluster.ok('clusterdata', 'write', '--yes', input=json.dumps(cd)).summary())
    for command in ('spec', 'status', 'update --patch {}'):
        rejected(rec, command, cluster.ctl(*command.split()), 'unsupported cluster data format version 99')


@pytest.mark.parametrize('problem', ['no-cluster-name', 'no-backend', 'unknown-backend', 'no-resource-kind', 'wrong-resource-kind'])
def test_ctl_store_options(rec, problem):
    args, text = {'no-cluster-name': (['--store-backend=etcdv3'], 'cluster name required'), 'no-backend': (['--cluster-name=x'], 'store backend type required'),
                  'unknown-backend': (['--cluster-name=x', '--store-backend=zookeeper'], 'store backend: "zookeeper"'),
                  'no-resource-kind': (['--cluster-name=x', '--store-backend=kubernetes'], 'unspecified kubernetes resource kind'),
                  'wrong-resource-kind': (['--cluster-name=x', '--store-backend=kubernetes', '--kube-resource-kind=secret'], 'wrong kubernetes resource kind: "secret"')}[problem]
    for command in ('status', 'init --yes', 'register'):
        rejected(rec, command, run(['stolonctl', *command.split(), *args]), text, discrepancy='D-006' if problem == 'unknown-backend' else None)


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
@pytest.mark.parametrize('problem', ['unreachable', 'mixed-schemes', 'bad-scheme'])
def test_ctl_store_endpoints(clusters, rec, backend, problem):
    cluster = clusters(backend=backend)
    url, text = {'unreachable': (f'http://{cluster.network}.250:1', 'cannot get cluster data'), 'mixed-schemes': ('http://127.0.0.1:1,https://127.0.0.1:2', 'all the endpoints must have the same scheme'),
                 'bad-scheme': ('ftp://127.0.0.1:1', 'endpoints scheme must be http or https')}[problem]
    rejected(rec, 'spec', cluster.ctl('spec', options={'store-endpoints': url}, timeout=90), text)


def test_ctl_environment(clusters, rec):
    c, other = clusters(prefix='func/prefix'), clusters()
    c.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 13}')
    other.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 14}')
    env = c.env('stolonctl', {**c.options, 'log-level': 'debug', 'metrics-listen-address': f'{c.network}.1:1'})
    r = run(['stolonctl', 'spec'], env=env)
    rec.record('variables', r.summary())
    assert r.json()['maxStandbys'] == 13
    r = run(['stolonctl', f'--cluster-name={other.name}', '--store-prefix=stolon/cluster', 'spec'], env=env)
    rec.record('flags win', r.summary())
    assert r.json()['maxStandbys'] == 14
    assert list(c.observer.read('func/prefix/' + c.name)) == [f'func/prefix/{c.name}/clusterdata']


def test_ctl_environment_invalid(rec):
    r = run(['stolonctl', 'version'], env={'STOLONCTL_STORE_SKIP_TLS_VERIFY': 'maybe'})
    rejected(rec, 'output', r, 'invalid value "maybe" for STOLONCTL_STORE_SKIP_TLS_VERIFY')


STORE_COMMANDS = {'init': ['init', '--yes'], 'status': ['status'], 'spec': ['spec'], 'update': ['update', '{"initMode": "new"}'], 'patch': ['update', '--patch', '{"maxStandbys": 6}'], 'promote': ['promote', '--yes'],
                  'failkeeper': ['failkeeper', 'keeper0'], 'removekeeper': ['removekeeper', 'keeper1'], 'clusterdata-read': ['clusterdata', 'read'], 'clusterdata-write': ['clusterdata', 'write', '--yes']}


def without_store(cluster, rec, command, options):
    """The command exits 1 without output, and the records stay as they were."""
    populate(cluster)
    before = cluster.records()
    r = cluster.ctl(*STORE_COMMANDS[command], options=options, timeout=90, input=json.dumps(before['clusterdata']) if command == 'clusterdata-write' else None)
    rec.record(command, {'exit': r.rc, 'stdout': r.out.splitlines()})
    assert r.rc == 1 and r.err.strip() and not r.out
    if command == 'status':
        # The JSON form prints the store's error in place of the status, and it exits 0.
        r = cluster.ctl('status', '--format', 'json', options=options, timeout=90)
        rec.record('status --format json', {'exit': r.rc, 'status': 'cluster' in (json.loads(r.out) if r.out else {})}, discrepancy='D-028')
        assert 'keeper0' not in r.out
    assert cluster.records() == before


@pytest.mark.parametrize('command', STORE_COMMANDS)
def test_ctl_store_unreachable(clusters, rec, command):
    cluster = clusters(backend='consul')
    without_store(cluster, rec, command, {'store-endpoints': f'http://{cluster.network}.250:1'})


@pytest.mark.parametrize('command', STORE_COMMANDS)
def test_ctl_store_refused(clusters, rec, command):
    without_store(clusters(backend='consul', tls=True), rec, command, {'store-cert-file': '/certs/other-client.pem', 'store-key': '/certs/other-client.key'})


def interposed(cluster, before):
    """Options and variables that take stolonctl to the store through an Interposer."""
    address = (f'{cluster.network}.201', 8500)
    if cluster.kind == 'kubernetes':
        path = stores.Interposer(address, cluster.kube.server, f'/configmaps/stolon-cluster-{cluster.name}', before, cluster.kube.s)
        cluster.write_kubeconfig(cluster.dir / 'interposed', server=path.url)
        return path, {}, {'KUBECONFIG': str(cluster.dir / 'interposed')}
    path = stores.Interposer(address, cluster.options['store-endpoints'], f'/{cluster.name}/clusterdata', before)
    return path, {'store-endpoints': path.url}, {}


@pytest.mark.parametrize('command', ['update', 'patch', 'promote', 'failkeeper', 'removekeeper'])
def test_ctl_write_conflict(clusters, rec, command):
    """Another client changes maxStandbys between the command's read and its write: once, and then every time."""
    standby = {'role': 'standby', 'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': 'true'}, 'standbyConfig': {'standbySettings': {'primaryConninfo': 'host=192.0.2.1'}}}
    args = {**STORE_COMMANDS, 'update': ['update', '{"initMode": "new", "sleepInterval": "7s"}'], 'patch': ['update', '--patch', '{"sleepInterval": "7s"}']}[command]
    for backend in ('consul', 'kubernetes'):
        for times in (1, 99):
            cluster = clusters(backend=backend)
            if command == 'promote':
                cluster.ok('init', '--yes', json.dumps(standby))
            else:
                populate(cluster)

            def other_client(n):
                if n <= times:
                    cluster.patch({'maxStandbys': 100 + n})
            path, options, env = interposed(cluster, other_client)
            try:
                r = cluster.ctl(*args, options=options, env=env, timeout=90)
            finally:
                path.close()
            cd = cluster.clusterdata()
            spec = cd['cluster']['spec']
            got = {'exit': r.rc, 'stderr': r.err.splitlines(), 'maxStandbys': spec.get('maxStandbys'), 'applied': {
                'update': spec.get('sleepInterval') == '7s', 'patch': spec.get('sleepInterval') == '7s', 'promote': spec.get('role') == 'master',
                'failkeeper': 'forceFail' in cd['keepers'].get('keeper0', {}).get('status', {}), 'removekeeper': 'keeper1' not in cd['keepers']}[command]}
            retried = backend == 'consul' and command in ('update', 'patch', 'promote')
            # The Kubernetes store wraps the error that the command looks for, so the command does not repeat its write.
            known = 'D-027' if backend == 'kubernetes' and command in ('update', 'patch', 'promote') else None
            rec.record(f'{backend}, {"one conflict" if times == 1 else "a conflict every time"}', got, discrepancy=known)
            assert got['applied'] is (r.rc == 0) is (retried and times == 1)
            assert r.rc in (0, 1) and (path.writes > 1) is retried
            if not got['applied']:
                assert spec['maxStandbys'] == 100 + path.writes
