"""Family C: the component processes, their options, variables, signals and exit codes."""
import re
import signal
import socket
import time

import pytest

from .harness import cluster as h
from .harness.cluster import PG_BIN, REPL, REPL_PASSWORD, SU, SU_PASSWORD, gauge, run, wait

pytestmark = [pytest.mark.needs_offline]
COMPONENTS = ['keeper', 'sentinel', 'proxy']


def fatal(log):
    """The recorded text of a process that refused to start: its fatal messages, or stderr without log lines."""
    lines = h.reasons(log)
    return [x for x in lines if x.startswith('FATAL')] or lines


def start(cluster, component, i=0, **kw):
    return cluster.keeper(i, **kw) if component == 'keeper' else getattr(cluster, component)(**kw)


def refuse(rec, name, process, text, discrepancy=None, rc=1):
    """The process ends by itself; its exit status and reason are recorded."""
    got = wait(lambda: process.p.poll() is not None and [process.p.returncode], 40, f'{process.name} to refuse')[0]
    lines = fatal(process.text())
    rec.record(name, {'exit': got, 'stderr': lines}, discrepancy=discrepancy)
    assert got == rc and any(text in x for x in lines), (got, lines)


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_help_and_version(rec, component):
    for flag in ('--help', '--version'):
        r = run([f'stolon-{component}', flag])
        rec.record(flag, r.summary())
        assert r.rc == 0 and r.err == '' and (f'stolon-{component} version v0.16.0\n' == r.out if flag == '--version' else 'Usage:' in r.out)


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_store_options(cluster, rec, component):
    n = 0
    for name, options, text, known in [
            ('no cluster name', {'cluster-name': None}, 'cluster name required', None), ('no backend', {'store-backend': None}, 'store backend type required', None),
            ('unknown backend', {'store-backend': 'zookeeper'}, 'store backend: "zookeeper"', 'D-006'),
            ('no resource kind', {'store-backend': 'kubernetes'}, 'unspecified kubernetes resource kind', None),
            ('wrong resource kind', {'store-backend': 'kubernetes', 'kube-resource-kind': 'secret'}, 'wrong kubernetes resource kind: "secret"', None),
            ('mixed schemes', {'store-endpoints': 'http://a:1,https://b:1'}, 'all the endpoints must have the same scheme', None)]:
        refuse(rec, name, start(cluster, component, i=n, options=options), text, known) if component == 'keeper' else refuse(rec, name, start(cluster, component, options=options), text, known)
        n += 1


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_log_level(cluster, rec, component):
    cluster.init()
    seen = {}
    for i, level in enumerate(['debug', 'info', 'warn', 'error']):
        kw = {'i': i} if component == 'keeper' else {}
        p = start(cluster, component, options={'log-level': level}, **kw)
        wait(lambda: gauge(p.metrics, 'stolon_cluster_identifier', cluster_name=cluster.name, component=component) == 1, what='metrics')
        if level in ('debug', 'info'):
            wait(lambda: re.search(rf'\t{level.upper()}\t', p.text()), what=f'{level} lines')
        seen[level] = sorted({m for m in re.findall(r'^\S+Z\t(\w+)\t', p.text(), re.M)} & {'DEBUG', 'INFO'})
        assert p.end() in (0, -signal.SIGTERM)
    rec.record('levels', seen)
    assert seen == {'debug': ['DEBUG', 'INFO'], 'info': ['INFO'], 'warn': [], 'error': []}
    kw = {'i': 9} if component == 'keeper' else {}
    refuse(rec, 'unknown level', start(cluster, component, options={'log-level': 'loud'}, **kw), 'invalid log level: loud')


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_log_color(cluster, rec, component):
    cluster.init()
    kw = ({'i': 0}, {'i': 1}) if component == 'keeper' else ({}, {})
    plain, color = start(cluster, component, **kw[0]), start(cluster, component, options={'log-color': True}, **kw[1])
    wait(lambda: 'INFO' in plain.text() and '\x1b[' in color.text(), what='log lines')
    rec.record('color codes', {'default': '\x1b[' in plain.text(), '--log-color': '\x1b[' in color.text()})
    assert '\x1b[' not in plain.text()


def test_process_environment(clusters, rec):
    c = clusters(prefix='func/other')  # start() passes every option as a variable
    c.start()
    k = c.keepers[0]
    assert k.args == ['stolon-keeper'] and c.sentinels[0].args == ['stolon-sentinel'] and c.proxies[0].args == ['stolon-proxy']
    assert (k.data / 'keeperstate').exists() and c.via_proxy('SELECT 1') == [[1]]
    rec.record('records', sorted(re.sub(r'[0-9a-f]{8}$', '<uid>', key) for key in c.records()))
    # A flag wins over its variable: each second instance moves its metrics listener.
    for component, i in (('keeper', 1), ('sentinel', None), ('proxy', None)):
        address = f'{c.network}.{240 + COMPONENTS.index(component)}:18080'
        p = start(c, component, args=[f'--metrics-listen-address={address}'], **({'i': i} if i else {}))
        wait(lambda: gauge(address, 'stolon_cluster_identifier', cluster_name=c.name, component=component) == 1, what=f'{component} metrics at the flag address')
        with pytest.raises(OSError):
            socket.create_connection(p.metrics.rsplit(':', 1), timeout=2)
    rec.record('flags win', COMPONENTS)


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_environment_invalid(cluster, rec, component):
    refuse(rec, 'store-skip-tls-verify', start(cluster, component, options={'store-skip-tls-verify': 'maybe'}), f'invalid value "maybe" for ST{component.upper()}_STORE_SKIP_TLS_VERIFY')
    if component == 'proxy':
        refuse(rec, 'tcp-keepalive-idle', cluster.proxy(options={'tcp-keepalive-idle': 'x'}), 'invalid value "x" for STPROXY_TCP_KEEPALIVE_IDLE')


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_deprecated_flags(cluster, rec, component):
    cluster.init()
    for i, args in enumerate([['--debug']] + ([['--id=keeper7']] if component == 'keeper' else [])):
        kw = {'i': i, 'options': {'uid': None}} if '--id=keeper7' in args else ({'i': i} if component == 'keeper' else {})
        p = start(cluster, component, args=args, **kw)
        notice = wait(lambda: [x for x in p.text().splitlines() if 'has been deprecated' in x], what='the notice')
        wait(lambda: gauge(p.metrics, 'stolon_cluster_identifier', cluster_name=cluster.name, component=component) == 1, what='metrics')
        debug = bool(re.search(r'\tDEBUG\t', p.text())) if args == ['--debug'] else None
        rec.record(args[0], {'notice': notice, 'debug log': debug})
        if args == ['--id=keeper7']:
            wait(lambda: 'keeper7' in (p.data / 'keeperstate').read_text(), what='the saved UID')


@pytest.mark.parametrize('component', COMPONENTS)
def test_process_metrics_address_in_use(cluster, rec, component):
    cluster.init()
    with socket.create_server((f'{cluster.network}.230', 18080)):
        p = start(cluster, component, options={'metrics-listen-address': f'{cluster.network}.230:18080'})
        rc = wait(lambda: p.p.poll() is not None and [p.p.returncode], 60, 'the process to end')[0]
    rec.record('exit', rc, discrepancy='D-010' if component != 'proxy' else None)
    text = next(x for x in p.text().splitlines() if 'metrics http server error' in x)
    rec.record('message', re.sub(r'^\S+\t(\w+)\t\S+\t(metrics http server error).*', r'\1: \2', text) + (' %!(EXTRA …)' if 'EXTRA' in text else ''), discrepancy='D-011' if component == 'proxy' else None)
    assert rc == (1 if component == 'proxy' else 0)


@pytest.mark.parametrize('component', COMPONENTS)
@pytest.mark.parametrize('sig', ['SIGTERM', 'SIGINT'])
def test_process_signals(cluster, rec, component, sig):
    cluster.start()
    p = {'keeper': cluster.keepers[0], 'sentinel': cluster.sentinels[0], 'proxy': cluster.proxies[0]}[component]
    session = h.connect(cluster.proxies[0].address, 5432) if component == 'proxy' else None
    pid = cluster.keepers[0].postmaster()
    rc = p.end(getattr(signal, sig))
    rec.record('exit', rc if rc >= 0 else signal.Signals(-rc).name, discrepancy='D-012' if component == 'proxy' else None)
    assert rc == (-getattr(signal, sig) if component == 'proxy' else 0)
    if component == 'keeper':
        assert cluster.keepers[0].postmaster() is None  # PostgreSQL removed its pid file: a clean stop
    else:
        assert cluster.keepers[0].postmaster() == pid
    if session:
        with pytest.raises(Exception):
            session.run('SELECT 1')


KEEPER = {
    'no data dir': ({'data-dir': ''}, 'data dir required', None), 'no listen address': ({'pg-listen-address': None}, '--pg-listen-address is required', None),
    'no replication user': ({'pg-repl-username': None}, '--pg-repl-username is required', None),
    'replication method': ({'pg-repl-auth-method': 'peer'}, '--pg-repl-auth-method must be one of: md5, trust', None),
    'superuser method': ({'pg-su-auth-method': 'peer'}, '--pg-su-auth-method must be one of: ', 'D-013'),
    'superuser method password': ({'pg-su-auth-method': 'password'}, '--pg-su-auth-method must be one of: md5, password, trust', 'D-013'),
    'no replication password': ({'pg-repl-password': None}, 'one of --pg-repl-password or --pg-repl-passwordfile is required', None),
    'no superuser password': ({'pg-su-password': None}, 'one of --pg-su-password or --pg-su-passwordfile is required', None),
    'both replication passwords': ({'pg-repl-passwordfile': '/etc/hostname'}, 'only one of --pg-repl-password or --pg-repl-passwordfile must be provided', None),
    'both superuser passwords': ({'pg-su-passwordfile': '/etc/hostname'}, 'only one of --pg-su-password or --pg-su-passwordfile must be provided', None),
    'replication trust with password': ({'pg-repl-auth-method': 'trust'}, 'can not utilize --pg-repl-auth-method trust together with', None),
    'superuser trust with password': ({'pg-su-auth-method': 'trust'}, 'can not utilize --pg-su-auth-method trust together with', None),
    'one role, two methods': ({'pg-repl-username': SU, 'pg-repl-auth-method': 'trust', 'pg-repl-password': None}, 'do not support different auth methods when utilizing superuser for replication', None),
    'one role, two passwords': ({'pg-repl-username': SU}, 'provided superuser name and replication user name are the same but provided passwords are different', None),
}


@pytest.mark.parametrize('name', KEEPER)
def test_process_keeper_required(cluster, rec, name):
    options, text, known = KEEPER[name]
    refuse(rec, name, cluster.keeper(options=options), text, known)


def test_process_keeper_uid(cluster, rec):
    refuse(rec, 'invalid', cluster.keeper(uid='Keeper-0'), 'keeper uid "Keeper-0" not valid')
    cluster.init()
    k = cluster.keeper(1)
    wait(lambda: 'keeper1' in (k.data / 'keeperstate').read_text(), what='the saved UID')
    assert k.end() == 0
    refuse(rec, 'different', cluster.keeper(2, data=k.data), 'saved uid "keeper1" differs from configuration uid: "keeper2"')


def test_process_keeper_uid_generated(cluster, rec):
    cluster.init()
    cluster.sentinel()
    k = cluster.keeper(uid='')
    uid = cluster.wait_healthy()['cluster']['master_keeper_uid']
    rec.record('format', bool(re.match(r'^[0-9a-f]{8}$', uid)))
    assert re.match(r'^[0-9a-f]{8}$', uid) and k.end() == 0
    cluster.keeper(uid='', data=k.data)
    cluster.wait_healthy(1, uid)
    assert list(cluster.clusterdata()['keepers']) == [uid]


def test_process_keeper_lock(cluster, rec):
    cluster.start(proxies=0)
    first = cluster.keepers[0]
    refuse(rec, 'second keeper', cluster.keeper(1, uid='keeper0', data=first.data), 'cannot take exclusive lock on data dir')
    assert first.alive() and first.sql('SELECT 1') == [[1]]
    rec.record('data directory', sorted(p.name for p in first.data.iterdir()))


def password_files(cluster, su, repl):
    for name, text in (('su', su), ('repl', repl)):
        (cluster.dir / name).write_text(text)
    return {'pg-su-password': None, 'pg-repl-password': None, 'pg-su-passwordfile': cluster.dir / 'su', 'pg-repl-passwordfile': cluster.dir / 'repl'}


def test_process_keeper_password_files(cluster, rec):
    cluster.start(options=password_files(cluster, SU_PASSWORD + '\n', REPL_PASSWORD + '\r\n\n'))
    k = cluster.keepers[0]
    warnings = sorted({x for x in h.messages(k.text()) if 'trailing new line' in x})
    rec.record('warnings', warnings)
    assert len(warnings) == 2 and k.sql('SELECT 1') == [[1]] and k.sql('SELECT 1', user=REPL, password=REPL_PASSWORD) == [[1]]
    with pytest.raises(ConnectionError):
        k.sql('SELECT 1', password=SU_PASSWORD + '\n')


@pytest.mark.parametrize('problem', ['missing', 'superuser-empty', 'replication-empty', 'zero-bytes'])
def test_process_keeper_password_file_rejects(cluster, rec, problem):
    options, text = {'missing': ({'pg-su-password': None, 'pg-su-passwordfile': '/nonexistent'}, 'cannot read pg superuser password'),
                     'superuser-empty': (('\n', 'x'), 'superuser password is empty after removing trailing new line'),
                     'replication-empty': (('x', '\r\n'), 'replication user password is empty after removing trailing new line'),
                     'zero-bytes': ({'pg-su-password': None, 'pg-su-passwordfile': '/dev/null'}, None)}[problem]
    k = cluster.keeper(options=password_files(cluster, *options) if isinstance(options, tuple) else options)
    if text:
        refuse(rec, problem, k, text)
        return
    # A zero-byte file passes every check: the keeper runs with an empty superuser password.
    wait(lambda: gauge(k.metrics, 'stolon_cluster_identifier', cluster_name=cluster.name, component='keeper') == 1, what='metrics')
    rec.record(problem, {'running': k.alive()}, discrepancy='D-014')


def test_process_keeper_bin_path(cluster, rec):
    cluster.start(proxies=0)
    program = (cluster.keepers[0].data / 'postgres/postmaster.opts').read_text().split()[0]
    rec.record('program', program)
    assert program == f'{PG_BIN}/postgres'
    wrong = cluster.keeper(1, options={'pg-bin-path': '/nonexistent'})
    message = wait(lambda: [x for x in h.messages(wrong.text()) if '/nonexistent' in x], 30, 'an error that names the path')[0]
    rec.record('wrong path', {'level': message.split(':')[0], 'running': wrong.alive()})
    keepers = wait(lambda: len(cluster.status()['keepers']) == 2 and cluster.status()['keepers'], 30, 'the keeper to register')
    assert keepers[1]['pg_healthy'] is False


def test_process_keeper_trust(cluster, rec):
    trust = {'pg-su-auth-method': 'trust', 'pg-repl-auth-method': 'trust', 'pg-su-password': None, 'pg-repl-password': None}
    cluster.start(keepers=2, proxies=0, options=trust, spec={'pgHBA': []})
    k = cluster.keepers[0]
    rec.record('pg_hba.conf', (k.data / 'postgres/pg_hba.conf').read_text().splitlines())
    assert k.sql('SELECT 1', password=None) == [[1]]


def test_process_keeper_default_superuser(cluster, rec):
    # The keeper runs as the user stolon. Without --pg-su-username that user is the superuser, here for replication too.
    one = {'pg-su-username': None, 'pg-repl-username': SU, 'pg-su-auth-method': 'trust', 'pg-repl-auth-method': 'trust', 'pg-su-password': None, 'pg-repl-password': None}
    cluster.start(keepers=2, proxies=0, options=one, spec={'pgHBA': []})
    k = cluster.keepers[0]
    rec.record('roles', k.sql("SELECT rolname, rolsuper, rolreplication FROM pg_roles WHERE rolname NOT LIKE 'pg\\_%' ORDER BY 1", password=None))
    rec.record('pg_hba.conf', (k.data / 'postgres/pg_hba.conf').read_text().splitlines())


@pytest.mark.parametrize('problem', ['missing', 'malformed', 'invalid'])
def test_process_sentinel_initial_spec_rejects(cluster, rec, problem):
    path = cluster.dir / 'initial.json'
    if problem != 'missing':
        path.write_text({'malformed': '{', 'invalid': '{"initMode": "new", "maxStandbys": 0}'}[problem])
    s = cluster.sentinel(options={'initial-cluster-spec': path})
    if problem == 'invalid':
        line = wait(lambda: [x for x in h.messages(s.text()) if 'maxStandbys must be at least 1' in x], 40, 'the reason')[0]
        rec.record('outcome', {'level': line.split(':')[0], 'running': s.alive(), 'records': [k for k in cluster.records() if k == 'clusterdata']})
    else:
        refuse(rec, problem, s, 'initial cluster')
    assert 'clusterdata' not in cluster.records()


@pytest.mark.parametrize('option', ['idle', 'count', 'interval'])
def test_process_proxy_keepalive(cluster, rec, option):
    refuse(rec, 'negative', cluster.proxy(options={f'tcp-keepalive-{option}': -1}), f'tcp keepalive {option} value must be greater or equal to 0')
    if option != 'idle':
        return
    cluster.start(proxies=0)
    p = cluster.proxy(options={'tcp-keepalive-idle': 300, 'tcp-keepalive-count': 3, 'tcp-keepalive-interval': 30})
    session = wait(lambda: h.connect(p.address, 5432), what='a session')
    # An idle socket shows the time to its next probe: just under the 300 seconds.
    minutes = wait(lambda: re.findall(r'keepalive,(\d+)min', run(['ss', '-tno', 'state', 'established', f'src {p.address}:5432']).out), 20, 'an idle keepalive timer')
    rec.record('positive', {'keepalive minutes': minutes})
    assert minutes == ['4']
    session.close()


def test_process_proxy_address(cluster, rec):
    cluster.start()
    p = cluster.proxies[0]
    socket.create_connection((p.address, 5432), timeout=5).close()
    with pytest.raises(OSError):
        socket.create_connection((f'{cluster.network}.199', 5432), timeout=2)
    busy = cluster.proxy(options={'listen-address': p.address})
    line = wait(lambda: [x for x in busy.text().splitlines() if 'error listening on tcp addr' in x], 20, 'the reason')[0]
    rec.record('port in use', {'running': busy.alive(), 'address in message': p.address in line.split('error listening')[1].split(':')[0] or p.address in line})
    wrong = cluster.proxy(options={'listen-address': 'nosuchhost.invalid'})
    line = wait(lambda: [x for x in wrong.text().splitlines() if 'error resolving tcp addr' in x], 40, 'the reason')[0]
    rec.record('unresolvable', {'running': wrong.alive(), 'address in message': re.search(r'error resolving tcp addr \\?"(.*?)\\?"', line).group(1)}, discrepancy='D-015')
    assert cluster.via_proxy('SELECT 1') == [[1]]


@pytest.mark.parametrize('option', ['pg-port', 'proxy-port', 'metrics-listen-address'])
def test_process_malformed_address(clusters, rec, option):
    cluster = clusters()
    cluster.init()
    if option == 'pg-port':
        for port, cluster in (('x', cluster), ('70000', clusters())):
            if port != 'x':
                cluster.init()
            cluster.sentinel()
            k = cluster.keeper(0, options={'pg-port': port})
            wait(lambda: 'parameter "port"' in k.text(), 60, 'PostgreSQL to refuse the port')
            # A database counts as healthy until failInterval ends.
            wait(lambda: cluster.status()['keepers'] and not any(x['pg_healthy'] for x in cluster.status()['keepers']), 40, 'the database to count as failed')
            rec.record(f'pg-port {port}', {'running': k.alive()})
            assert k.alive()
    elif option == 'proxy-port':
        for port in ('x', '70000'):
            p = cluster.proxy(options={'port': port})
            wait(lambda: 'error resolving tcp addr' in p.text(), 30, 'the reason')
            rec.record(f'port {port}', {'running': p.alive()})
    else:
        for component in COMPONENTS:
            p = start(cluster, component, options={option: 'nosuchport'})
            rc = wait(lambda: p.p.poll() is not None and [p.p.returncode], 60, 'the process to end')[0]
            assert 'metrics http server error' in p.text()
            rec.record(component, rc, discrepancy='D-010' if component != 'proxy' else None)
            assert rc == (1 if component == 'proxy' else 0)


def test_process_store_unreachable(clusters, rec):
    """Components that start before their store wait for it."""
    c = clusters(gate=True)
    c.gate.close()
    c.sentinel()
    c.keeper(0)
    c.proxy()
    time.sleep(8)
    alive = {p.name: p.alive() for p in (*c.sentinels, *c.keepers.values(), *c.proxies)}
    rec.record('running without the store', alive)
    assert all(alive.values())
    c.gate.reopen()
    c.init()
    c.wait_healthy(1, 'keeper0', 120)
    wait(lambda: c.via_proxy('SELECT 1') == [[1]], 60, 'a session through the proxy')
    rec.record('with the store', c.status()['cluster']['master_keeper_uid'])
