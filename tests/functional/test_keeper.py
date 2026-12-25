"""Family F: the PostgreSQL instances that keepers manage."""
import pathlib
import shutil
import threading
import time

import pytest

from .harness import cluster as h
from .harness.cluster import PG_BIN, REPL, REPL_PASSWORD, SU, SU_PASSWORD, wait
from .harness.stores import Gate

pytestmark = [pytest.mark.needs_offline]


def show(k, name):
    return k.sql(f'SHOW {name}')[0][0]


def settles(k, name, value, timeout=40):
    wait(lambda: show(k, name) == value, timeout, f'{name} = {value}')


def table(run, *rows):
    run('CREATE TABLE IF NOT EXISTS t (id int PRIMARY KEY)')
    for r in rows:
        run(f'INSERT INTO t VALUES ({r})')


def rows(run):
    return [r[0] for r in run('SELECT id FROM t ORDER BY id')]


def archive(c):
    """Parameters that archive WAL into the case's directory, and that directory."""
    d = c.dir / 'archive'
    d.mkdir()
    return {'archive_mode': 'on', 'archive_command': f'test ! -f {d}/%f && cp %p {d}/.%f && mv {d}/.%f {d}/%f'}, d


def base_backup(c, k):
    d = c.dir / 'backup'
    r = h.run([f'{PG_BIN}/pg_basebackup', '-D', str(d), '-h', k.address, '-p', str(k.port), '-U', REPL, '-X', 'none'], env={'PGPASSWORD': REPL_PASSWORD}, timeout=90)
    assert r.rc == 0, r.err
    return d


def archived(k, d):
    """Close the current WAL segment and wait until the archive holds it."""
    name = k.sql('SELECT pg_walfile_name(pg_switch_wal())')[0][0]
    wait(lambda: (d / name).exists(), 40, f'{name} in the archive')


def never_ready(c, rec, seconds=10):
    """For some time no database converges, and the cluster stays in its initializing phase."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        assert not [k for k in c.status()['keepers'] if k['pg_current_generation']]
        time.sleep(1)
    wait(lambda: not c.status()['keepers'][0]['pg_healthy'], 20, 'the database to count as failed')
    rec.record('status of the keeper', {k: v for k, v in c.status()['keepers'][0].items() if k in ('healthy', 'pg_healthy')})
    rec.record('phase', c.clusterdata()['cluster']['status']['phase'])


def test_keeper_init_new(cluster, rec):
    cluster.start(proxies=0, spec={'newConfig': {'locale': 'C', 'encoding': 'UTF8', 'dataChecksums': True}})
    k = cluster.keepers[0]
    got = {n: show(k, n) for n in ('lc_collate', 'lc_ctype', 'server_encoding', 'data_checksums', 'server_version_num', 'data_directory')}
    rec.record('settings', got)
    assert got['lc_collate'] == 'C' and got['server_encoding'] == 'UTF8' and got['data_checksums'] == 'on' and got['data_directory'] == str(k.data / 'postgres')
    assert (k.data / 'postgres/PG_VERSION').read_text() == '12\n'
    rec.record('phase', cluster.clusterdata()['cluster']['status']['phase'])


def test_keeper_init_new_invalid_locale(cluster, rec):
    cluster.init({'newConfig': {'locale': 'xx_XX.nosuch'}})
    cluster.sentinel()
    k = cluster.keeper(0)
    wait(lambda: 'invalid locale name' in k.text(), 60, 'initdb to refuse')
    never_ready(cluster, rec)
    assert k.alive()


def test_keeper_init_timeout(cluster, rec):
    # The sentinel gives up a database that does not start within initTimeout, and it may try the same keeper again.
    cluster.init({'initTimeout': '5s'})
    cluster.sentinel()
    cluster.keeper(0, options={'pg-bin-path': '/nonexistent'})

    def database():
        return [uid for uid, db in (cluster.clusterdata().get('dbs') or {}).items() if db['spec']['role'] == 'master']
    first = wait(database, 30, 'a database for keeper0')
    wait(lambda: database() and database() != first, 60, 'another database')
    rec.record('phase', cluster.clusterdata()['cluster']['status']['phase'])
    cluster.keeper(1)
    cluster.wait_healthy(1, 'keeper1')
    rec.record('phase with a working keeper', cluster.clusterdata()['cluster']['status']['phase'])


@pytest.mark.parametrize('merge', [True, False])
def test_keeper_merge_parameters(cluster, rec, merge):
    cluster.start(proxies=0, spec={'mergePgParameters': merge, 'pgParameters': {'log_min_messages': 'info'}})
    got = cluster.spec()['pgParameters']
    rec.record('pgParameters', got)
    assert got['log_min_messages'] == 'info' and (len(got) > 5) is merge and ('lc_messages' in got) is merge


def test_keeper_init_existing(clusters, rec):
    first = clusters()
    first.start(proxies=0, spec={'pgParameters': {'archive_timeout': '77'}})
    k = first.keepers[0]
    table(k.sql, 1, 2)
    system = k.sql('SELECT system_identifier FROM pg_control_system()')
    assert k.end() == 0
    second = clusters()
    second.init({'initMode': 'existing', 'existingConfig': {'keeperUID': 'keeper0'}})
    second.sentinel()
    k = second.keeper(0, data=k.data)
    second.wait_healthy(1, 'keeper0')
    rec.record('rows', rows(k.sql))
    rec.record('merged archive_timeout', second.spec()['pgParameters']['archive_timeout'])
    assert rows(k.sql) == [1, 2] and k.sql('SELECT system_identifier FROM pg_control_system()') == system


def restore_spec(backup, d, **target):
    return {'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': f'cp -a {backup}/. "%d"', 'archiveRecoverySettings': {'restoreCommand': f'cp {d}/%f "%p"'},
                                               **({'recoveryTargetSettings': target} if target else {})}}


def backed_up(c):
    """A cluster with rows 1 to 3: 1 in the base backup, 2 before the restore point `here`, 3 after it."""
    params, d = archive(c)
    c.start(proxies=0, spec={'pgParameters': params})
    k = c.keepers[0]
    table(k.sql, 1)
    backup = base_backup(c, k)
    k.sql('INSERT INTO t VALUES (2)')
    k.sql("SELECT pg_create_restore_point('here')")
    k.sql('INSERT INTO t VALUES (3)')
    archived(k, d)
    assert k.end() == 0
    return backup, d


def restore(clusters, rec, target, expected):
    source, c = clusters(), clusters()
    backup, d = backed_up(source)
    c.init(restore_spec(backup, d, **({'recoveryTargetName': 'here'} if target else {})))
    c.sentinel()
    k = c.keeper(0)
    c.wait_healthy(1, 'keeper0', 120)
    wait(lambda: k.sql('SELECT pg_is_in_recovery()') == [[False]], 60, 'the end of recovery')
    rec.record('rows', rows(k.sql))
    assert rows(k.sql) == expected
    k.sql('INSERT INTO t VALUES (10)')
    left = sorted(p.name for p in (k.data / 'postgres').glob('*.signal'))
    rec.record('signal files', left, discrepancy='D-018' if left else None)
    return c


def test_keeper_init_pitr(clusters, rec):
    restore(clusters, rec, '', [1, 2, 3])


def test_keeper_init_pitr_target(clusters, rec):
    restore(clusters, rec, 'name', [1, 2])


def test_keeper_init_pitr_failure(cluster, rec):
    cluster.init({'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': 'echo restoring %d 100%% >&2; exit 3'}})
    cluster.sentinel()
    k = cluster.keeper(0)
    wait(lambda: f'restoring {k.data}/postgres 100%' in k.text(), 60, 'the restore command')
    never_ready(cluster, rec)
    assert k.alive()


def test_keeper_roles(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    got = k.sql("SELECT rolname, rolsuper, rolreplication, rolcanlogin, rolcreatedb, rolcreaterole, rolbypassrls, left(rolpassword, 3) FROM pg_authid WHERE rolname NOT LIKE 'pg\\_%' ORDER BY 1")
    rec.record('roles', got)
    assert [r[0] for r in got] == [REPL, SU]
    k.sql("CREATE ROLE app LOGIN PASSWORD 'app-secret'")
    assert k.sql('SELECT current_user', user='app', password='app-secret') == [['app']]
    assert h.sql(k.address, k.port, 'IDENTIFY_SYSTEM', REPL, REPL_PASSWORD, replication='database')
    refusals = {'superuser': {}, 'replication': {'user': REPL}, 'unprivileged replication': {'user': 'app', 'password': 'app-secret', 'replication': 'true'}}
    for name, kw in refusals.items():
        with pytest.raises(ConnectionError) as e:
            h.sql(k.address, k.port, 'SELECT 1', **{'user': SU, 'password': 'wrong', **kw})
        rec.record(name, next(x for x in ('28P01', '28000') if x in str(e.value)))


def test_keeper_same_role(cluster, rec):
    cluster.start(keepers=2, proxies=0, options={'pg-repl-username': SU, 'pg-repl-password': SU_PASSWORD})
    k = cluster.keepers[0]
    rec.record('roles', k.sql("SELECT rolname, rolsuper, rolreplication FROM pg_roles WHERE rolname NOT LIKE 'pg\\_%' ORDER BY 1"))
    other = cluster.keeper(2, options={'pg-repl-username': SU})
    assert wait(lambda: other.p.poll() is not None and [other.p.returncode], 30, 'the keeper to refuse') == [1]


def hba(k):
    return [x for x in (k.data / 'postgres/pg_hba.conf').read_text().splitlines() if x.strip()]


def test_keeper_hba_default(cluster, rec):
    cluster.start(proxies=0)
    got = rec.record('pg_hba.conf', hba(cluster.keepers[0]))
    assert got[-2:] == ['host all all 0.0.0.0/0 md5', 'host all all ::0/0 md5'] and len(got) == 8


def test_keeper_hba_strict(cluster, rec):
    # Loopback clients come from 127.0.0.1, so both keepers advertise that address.
    cluster.init({'defaultSUReplAccessMode': 'strict', 'pgHBA': ['host all app 127.0.0.0/8 md5']})
    cluster.sentinel()
    master = cluster.keeper(0, address='127.0.0.1')
    cluster.wait_healthy(1, 'keeper0')
    standby = cluster.keeper(1, address='127.0.0.1')
    cluster.wait_healthy(2, 'keeper0')
    wait(lambda: any('/32' in x for x in hba(master)), 30, 'the standby rule')
    rec.record('master', hba(master))
    rec.record('standby', hba(standby))
    wait(lambda: standby.data.joinpath('postgres/standby.signal').exists() and master.sql('SELECT count(*) FROM pg_stat_replication') == [[1]], 40, 'streaming')
    assert master.sql('SELECT 1') == [[1]]
    with pytest.raises(ConnectionError):
        master.sql('SELECT 1', source_address=(f'{cluster.network}.5', 0))


def test_keeper_hba_custom(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    k.sql("CREATE ROLE app LOGIN PASSWORD 'app-secret'")

    def login():
        try:
            return k.sql('SELECT 1', user='app', password='app-secret') == [[1]]
        except ConnectionError:
            return False
    assert login()
    for name, value, allowed in (('empty list', [], False), ('reject rule', ['host all app 0.0.0.0/0 reject', 'host all all 0.0.0.0/0 md5'], False), ('md5 rule', ['host postgres app 127.0.0.0/8 md5'], True), ('null', None, True)):
        cluster.patch({'pgHBA': value})
        expected = value if value is not None else ['host all all 0.0.0.0/0 md5', 'host all all ::0/0 md5']
        wait(lambda: hba(k)[6:] == expected and login() is allowed, 40, name)
        rec.record(name, {'rules': hba(k)[6:], 'login': login()})
        assert k.sql('SELECT 1') == [[1]]


def test_keeper_parameters_reload(cluster, rec):
    cluster.start(keepers=2, proxies=0)
    k, standby = cluster.keepers[0], cluster.keepers[1]
    started, default = k.sql('SELECT pg_postmaster_start_time()'), show(k, 'work_mem')
    cluster.patch({'pgParameters': {'work_mem': '7MB', 'log_line_prefix': "it's %m "}})
    for x in (k, standby):
        settles(x, 'work_mem', '7MB')
        settles(x, 'log_line_prefix', "it's %m ")
    cluster.patch({'pgParameters': {'work_mem': None}})
    settles(k, 'work_mem', default)
    rec.record('default', default)
    assert k.sql('SELECT pg_postmaster_start_time()') == started
    cluster.patch({'pgParameters': {'no_such_parameter': 'x'}})
    time.sleep(3)
    assert k.sql('SELECT 1') == [[1]] and cluster.status()['keepers'][0]['pg_healthy']


def test_keeper_parameters_managed(cluster, rec):
    wanted = {'port': '1234', 'listen_addresses': '*', 'unix_socket_directories': '/nonexistent', 'wal_log_hints': 'on', 'hot_standby': 'off', 'max_replication_slots': '3', 'max_wal_senders': '3', 'synchronous_standby_names': '*'}
    cluster.start(proxies=0, spec={'pgParameters': wanted, 'maxStandbys': 4})
    k = cluster.keepers[0]
    got = {n: show(k, n) for n in wanted}
    rec.record('wal_log_hints', got.pop('wal_log_hints'), discrepancy='D-021')
    rec.record('settings', got)
    assert not any(v == wanted[n] for n, v in got.items()), got
    rec.record('specification', {n: cluster.spec()['pgParameters'].get(n) for n in wanted})


def test_keeper_wal_level(cluster, rec):
    cluster.start(proxies=0, spec={'automaticPgRestart': True})
    k = cluster.keepers[0]
    got = {'unset': show(k, 'wal_level')}
    for value, expected in (('logical', 'logical'), ('minimal', 'replica'), ('replica', 'replica'), ('nonsense', 'replica')):
        cluster.patch({'pgParameters': {'wal_level': value, 'work_mem': f'{len(got) + 5}MB'}})
        settles(k, 'work_mem', f'{len(got) + 5}MB')
        settles(k, 'wal_level', expected)
        got[value] = show(k, 'wal_level')
    rec.record('wal_level', got)


def test_keeper_wal_keep_segments(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    got = {'unset': show(k, 'wal_keep_segments')}
    for value, expected in (('5', '8'), ('20', '20'), ('nonsense', '8')):
        cluster.patch({'pgParameters': {'wal_keep_segments': value, 'work_mem': f'{len(got) + 5}MB'}})
        settles(k, 'work_mem', f'{len(got) + 5}MB')
        settles(k, 'wal_keep_segments', expected)
        got[value] = show(k, 'wal_keep_segments')
    rec.record('wal_keep_segments', got)


def test_keeper_automatic_restart(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    before, started = show(k, 'max_connections'), k.sql('SELECT pg_postmaster_start_time()')
    cluster.patch({'pgParameters': {'max_connections': '150'}})
    wait(lambda: k.sql("SELECT pending_restart FROM pg_settings WHERE name = 'max_connections'") == [[True]], 40, 'pending_restart')
    assert show(k, 'max_connections') == before and k.sql('SELECT pg_postmaster_start_time()') == started
    cluster.patch({'automaticPgRestart': True, 'pgParameters': {'max_connections': '160'}})
    settles(k, 'max_connections', '160')
    rec.record('max_connections', [before, show(k, 'max_connections')])
    assert k.sql('SELECT pg_postmaster_start_time()') != started and k.alive()


def test_keeper_alter_system(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    before = show(k, 'work_mem')
    with pytest.raises(Exception) as e:
        k.sql("ALTER SYSTEM SET work_mem = '9MB'")
    rec.record('error', next(x for x in ('58P01', '42501', 'XX000', '58030', '22023', '55006') if x in str(e.value)))
    rec.record('postgresql.auto.conf', str((k.data / 'postgres/postgresql.auto.conf').readlink()))
    assert show(k, 'work_mem') == before


def test_keeper_slots(cluster, rec):
    cluster.start(keepers=2, proxies=0, spec={'additionalMasterReplicationSlots': ['extra1', 'extra2']})
    k = cluster.keepers[0]
    cluster.name_uids()
    uid = next(u for u, db in cluster.clusterdata()['dbs'].items() if db['spec']['keeperUID'] == 'keeper1')
    slots = lambda: sorted(r[0] for r in k.sql("SELECT slot_name FROM pg_replication_slots WHERE slot_type = 'physical'"))
    wait(lambda: slots() == sorted(['stolon_extra1', 'stolon_extra2', f'stolon_{uid}']), 40, 'the slots')
    rec.record('initial', sorted(rec.text(s) for s in slots()))
    k.sql("SELECT pg_create_physical_replication_slot('foreign_slot')")
    k.sql("SELECT pg_create_physical_replication_slot('stolon_unlisted')")
    cluster.patch({'additionalMasterReplicationSlots': ['extra2', 'extra3']})
    wait(lambda: slots() == sorted(['foreign_slot', 'stolon_extra2', 'stolon_extra3', f'stolon_{uid}']), 40, 'the changed slots')
    rec.record('changed', sorted(rec.text(s) for s in slots()))


def test_keeper_senders(cluster, rec):
    cluster.start(proxies=0, spec={'maxStandbys': 6, 'additionalWalSenders': 9})
    k = cluster.keepers[0]
    got = {n: show(k, n) for n in ('max_wal_senders', 'max_replication_slots')}
    rec.record('settings', got)
    assert int(got['max_wal_senders']) >= 6 + 9 and int(got['max_replication_slots']) >= 6


def test_keeper_max_standbys_per_sender(cluster, rec):
    cluster.start(keepers=3, proxies=0)
    cluster.patch({'maxStandbysPerSender': 1})
    wait(lambda: len(cluster.clusterdata()['dbs']) == 2, 60, 'one standby to lose its database')
    cluster.wait_healthy(2, 'keeper0')
    got = [k['listen_address'] == '(no db assigned)' for k in cluster.status()['keepers']]
    rec.record('keepers without database', got.count(True))
    assert got.count(True) == 1 and got[0] is False


def test_keeper_standby(cluster, rec):
    cluster.start(proxies=0)
    table(cluster.keepers[0].sql, 1)
    k = cluster.keeper(1)
    cluster.wait_healthy(2, 'keeper0')
    cluster.wait_streaming(1)
    cluster.keepers[0].sql('INSERT INTO t VALUES (2)')
    wait(lambda: rows(k.sql) == [1, 2], 30, 'the rows on the standby')
    with pytest.raises(Exception) as e:
        k.sql('INSERT INTO t VALUES (3)')
    assert '25006' in str(e.value)
    cluster.name_uids()
    rec.record('replication', cluster.keepers[0].sql('SELECT application_name, state, sync_state, usename::text FROM pg_stat_replication'))
    rec.record('standby', {'recovery': k.sql('SELECT pg_is_in_recovery()'), 'insert': '25006', 'signal': (k.data / 'postgres/standby.signal').exists()})
    same = [x.sql('SELECT system_identifier FROM pg_control_system()') for x in (cluster.keepers[0], k)]
    assert same[0] == same[1]


def test_keeper_sync_replication(cluster, rec):
    cluster.start(keepers=2, proxies=0)
    k = cluster.keepers[0]
    cluster.name_uids()
    rec.record('off', show(k, 'synchronous_standby_names'))
    cluster.patch({'synchronousReplication': True})
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication') == [['sync']], 60, 'a synchronous standby')
    rec.record('on', show(k, 'synchronous_standby_names'))
    wait(lambda: [db['status'].get('synchronousStandbys') for db in cluster.clusterdata()['dbs'].values() if db['spec']['role'] == 'master'][0], 30, 'the store to list it')
    cluster.patch({'synchronousReplication': False})
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication') == [['async']], 60, 'an asynchronous standby')
    assert show(k, 'synchronous_standby_names') == ''


def test_keeper_sync_replication_blocks(cluster, rec):
    cluster.start(keepers=2, proxies=0, spec={'synchronousReplication': True})
    k = cluster.keepers[0]
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication') == [['sync']], 60, 'a synchronous standby')
    table(k.sql, 1)
    cluster.keepers[1].crash()
    done = []
    t = threading.Thread(target=lambda: done.append(k.sql('INSERT INTO t VALUES (2)', timeout=110)), daemon=True)
    t.start()
    t.join(12)
    rec.record('commit without a standby', 'finished' if done else 'waits')
    assert not done and cluster.status()['cluster']['master_keeper_uid'] == 'keeper0'
    cluster.keeper(1)
    t.join(80)
    rec.record('commit after the standby returned', 'finished' if done else 'waits')
    assert done
    wait(lambda: rows(cluster.keepers[1].sql) == [1, 2], 40, 'both rows on the standby')


def test_keeper_sync_bounds(cluster, rec):
    cluster.start(keepers=3, proxies=0, spec={'synchronousReplication': True, 'minSynchronousStandbys': 2, 'maxSynchronousStandbys': 2})
    k = cluster.keepers[0]
    cluster.name_uids()
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication') == [['sync'], ['sync']], 80, 'two synchronous standbys')
    names = show(k, 'synchronous_standby_names')
    rec.record('synchronous_standby_names', {'count': names.split(' ')[0], 'members': sorted(rec.text(x.strip()) for x in names[names.index('(') + 1:-1].split(','))})
    cluster.patch({'minSynchronousStandbys': 1, 'maxSynchronousStandbys': 1})
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication ORDER BY 1') == [['async'], ['sync']], 60, 'one synchronous standby')
    # Either standby can stay.
    left = rec.text(show(k, 'synchronous_standby_names'))
    assert left in ('stolon_<db:keeper1>', 'stolon_<db:keeper2>')
    rec.record('lower bounds', {'names': 1})


def test_keeper_restart(cluster, rec):
    cluster.start()
    table(cluster.via_proxy, 1)
    before = cluster.clusterdata()
    k = cluster.keepers[0]
    assert k.end() == 0 and k.postmaster() is None
    k = cluster.keeper(0)
    wait(lambda: k.sql('SELECT 1') == [[1]], 60, 'PostgreSQL')
    cluster.wait_healthy(1, 'keeper0')
    wait(lambda: rows(cluster.via_proxy) == [1], 40, 'the row through the proxy')
    after = cluster.clusterdata()
    assert list(after['dbs']) == list(before['dbs']) and after['cluster']['uid'] == before['cluster']['uid']
    rec.record('same database', list(after['dbs']) == list(before['dbs']))


def test_keeper_changed_address(cluster, rec):
    cluster.start(keepers=2)
    table(cluster.via_proxy, 1)
    k = cluster.keepers[0]
    assert k.end() == 0
    k = cluster.keeper(0, port=k.port + 5)
    wait(lambda: cluster.status()['keepers'][0]['listen_address'].endswith(f':{k.port}'), 60, 'the new port in the store')
    cluster.wait_healthy(2, 'keeper0')
    wait(lambda: cluster.via_proxy('SHOW port') == [[str(k.port)]], 40, 'the new port through the proxy')
    cluster.via_proxy('INSERT INTO t VALUES (2)')
    wait(lambda: rows(cluster.keepers[1].sql) == [1, 2], 60, 'the row on the standby')
    rec.record('rows on the standby', rows(cluster.keepers[1].sql))


def test_keeper_lost_data(cluster, rec):
    cluster.start(keepers=2)
    table(cluster.via_proxy, 1)
    k = cluster.keepers[0]
    wait(lambda: rows(cluster.keepers[1].sql) == [1], 30, 'replication')
    assert k.end() == 0
    shutil.rmtree(k.data)
    k = cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: rows(k.sql) == [1], 60, 'the row on the keeper with new storage')
    rec.record('returned as', {'recovery': k.sql('SELECT pg_is_in_recovery()'), 'rows': rows(k.sql)})


def test_keeper_advertise(cluster, rec):
    outside = (f'{cluster.network}.77', cluster.ports + 7)
    path = Gate(outside, f'tcp://{cluster.network}.10:{cluster.ports}')
    rec.name(f'{outside[0]}:{outside[1]}', '<address:advertised>:<port>')
    rec.name(outside[0], '<address:advertised>')
    rec.name(str(outside[1]), '<port>')
    try:
        cluster.start(options={'pg-advertise-address': outside[0], 'pg-advertise-port': outside[1]})
        st, cd = cluster.consistent()
        status = next(iter(cd['dbs'].values()))['status']
        rec.record('status', st['keepers'][0]['listen_address'])
        rec.record('store', [status['listenAddress'], status['port']])
        assert st['keepers'][0]['listen_address'] == f'{outside[0]}:{outside[1]}' and cluster.via_proxy('SHOW port') == [[str(cluster.ports)]]
    finally:
        path.close()


def diverge(cluster, clean=True):
    """The master ends with a row that its standby never received, and the standby becomes master."""
    master, standby = cluster.keepers[0], cluster.keepers[1]
    table(master.sql, 1)
    wait(lambda: rows(standby.sql) == [1], 30, 'replication')
    standby.crash()
    master.sql('INSERT INTO t VALUES (2)')
    time.sleep(3)
    if clean:
        assert master.end() == 0
    else:
        master.crash()
    cluster.keeper(1)
    cluster.wait_healthy(1, 'keeper1')
    cluster.keepers[1].sql('INSERT INTO t VALUES (3)')
    cluster.keepers[1].sql('CHECKPOINT')  # pg_rewind reads the new timeline from the control file


@pytest.mark.parametrize('rewind', [True, False])
def test_keeper_pg_rewind(cluster, rec, rewind):
    cluster.start(keepers=2, proxies=0, spec={'usePgrewind': rewind})
    rec.record('wal_log_hints', show(cluster.keepers[0], 'wal_log_hints'))
    diverge(cluster)
    directory = cluster.keepers[0].data / 'postgres'
    inode = directory.stat().st_ino
    k = cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: rows(k.sql) == [1, 3], 60, 'the rows of the new master')
    rec.record('data directory kept', directory.stat().st_ino == inode)
    assert (directory.stat().st_ino == inode) is rewind and show(k, 'wal_log_hints') == ('on' if rewind else 'off')


def test_keeper_pg_rewind_after_crash(cluster, rec):
    cluster.start(keepers=2, proxies=0, spec={'usePgrewind': True})
    diverge(cluster, clean=False)
    directory = cluster.keepers[0].data / 'postgres'
    inode = directory.stat().st_ino
    k = cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: rows(k.sql) == [1, 3], 60, 'the rows of the new master')
    rec.record('data directory kept', directory.stat().st_ino == inode, discrepancy='D-020')


def standby_of(primary, c, **standby):
    k = primary.keepers[0]
    (c.dir / 'pgpass').write_text(f'{k.address}:{k.port}:*:{REPL}:{REPL_PASSWORD}\n')
    (c.dir / 'pgpass').chmod(0o600)
    return {'role': 'standby', 'initMode': 'pitr', 'standbyConfig': standby,
            'pitrConfig': {'dataRestoreCommand': f'PGPASSFILE={c.dir}/pgpass pg_basebackup -D "%d" -h {k.address} -p {k.port} -U {REPL}'}}


def test_keeper_standby_cluster(clusters, rec):
    primary, c = clusters(), clusters()
    primary.start(proxies=0, spec={'additionalMasterReplicationSlots': ['remote']})
    p = primary.keepers[0]
    table(p.sql, 1)
    wait(lambda: p.sql("SELECT 1 FROM pg_replication_slots WHERE slot_name = 'stolon_remote'"), 30, 'the slot')
    conninfo = f'host={p.address} port={p.port} user={REPL} password={REPL_PASSWORD} sslmode=disable'
    c.start(keepers=2, proxies=1, spec=standby_of(primary, c, standbySettings={'primaryConninfo': conninfo, 'primarySlotName': 'stolon_remote', 'recoveryMinApplyDelay': '1ms'}))
    p.sql('INSERT INTO t VALUES (2)')
    k = c.keepers[0]
    for x in c.keepers.values():
        wait(lambda: rows(x.sql) == [1, 2], 40, 'the rows on the standby cluster')
    assert p.sql("SELECT active FROM pg_replication_slots WHERE slot_name = 'stolon_remote'") == [[True]]
    rec.record('standby', {'recovery': k.sql('SELECT pg_is_in_recovery()'), 'slot': show(k, 'primary_slot_name'), 'delay': show(k, 'recovery_min_apply_delay')})
    db = next(d for d in c.clusterdata()['dbs'].values() if d['spec']['keeperUID'] == 'keeper0')
    rec.record('follows', [db['spec']['role'], db['spec']['followConfig']['type']])
    c.ok('promote', '--yes')
    wait(lambda: k.sql('SELECT pg_is_in_recovery()') == [[False]], 60, 'promotion')
    wait(lambda: c.via_proxy('INSERT INTO t VALUES (3)') is not False, 30, 'a write through the proxy')
    wait(lambda: rows(c.keepers[1].sql) == [1, 2, 3], 40, 'the row on the second keeper')
    rec.record('promoted', {'rows': rows(k.sql), 'primary': rows(p.sql)})
    assert rows(p.sql) == [1, 2]


def test_keeper_standby_cluster_archive(clusters, rec):
    primary, c = clusters(), clusters()
    params, d = archive(primary)
    primary.start(proxies=0, spec={'pgParameters': params})
    p = primary.keepers[0]
    table(p.sql, 1)
    c.start(proxies=0, spec=standby_of(primary, c, archiveRecoverySettings={'restoreCommand': f'cp {d}/%f "%p"'}))
    p.sql('INSERT INTO t VALUES (2)')
    archived(p, d)
    k = c.keepers[0]
    wait(lambda: rows(k.sql) == [1, 2], 60, 'the archived row')
    rec.record('standby', {'recovery': k.sql('SELECT pg_is_in_recovery()'), 'primary_conninfo': show(k, 'primary_conninfo'), 'streams': p.sql('SELECT count(*) FROM pg_stat_replication')})
    c.ok('promote', '--yes')
    wait(lambda: k.sql('SELECT pg_is_in_recovery()') == [[False]], 60, 'promotion')
    k.sql('INSERT INTO t VALUES (3)')
    rec.record('promoted', rows(k.sql))


def test_keeper_init_existing_unknown(cluster, rec):
    """The cluster waits for the keeper that existingConfig names and takes no other one."""
    cluster.init({'initMode': 'existing', 'existingConfig': {'keeperUID': 'keeper9'}})
    cluster.sentinel()
    k = cluster.keeper(0)
    wait(lambda: any('keepers/info/' in x for x in cluster.records()), 40, 'keeper0 to announce itself')
    end = time.monotonic() + 8
    while time.monotonic() < end:
        assert not cluster.clusterdata()['dbs']
        time.sleep(1)
    cd = cluster.clusterdata()
    rec.record('without the named keeper', {'phase': cd['cluster']['status']['phase'], 'master': cd['cluster']['status'].get('master', ''), 'databases': len(cd['dbs'])})
    assert k.alive() and not (k.data / 'postgres').exists()


@pytest.mark.parametrize('problem', ['archive', 'target'])
def test_keeper_init_pitr_unusable(clusters, rec, problem):
    """An archive without the WAL of the backup, or a target PostgreSQL cannot parse: no master becomes healthy."""
    source, c = clusters(), clusters()
    backup, d = backed_up(source)
    if problem == 'archive':
        d = c.dir / 'empty'
        d.mkdir()
    c.init(restore_spec(backup, d, **({'recoveryTargetTime': 'not a time'} if problem == 'target' else {})))
    c.sentinel()
    k = c.keeper(0)
    wait(lambda: {'archive': 'could not locate required checkpoint record', 'target': 'recovery_target_time'}[problem] in k.text(), 60, 'PostgreSQL to refuse')
    never_ready(c, rec)
    assert k.alive()


# A postgres that names itself in postmaster.pid and then takes its time, as one with much WAL to replay does.
SLOW_POSTGRES = '''#!/bin/sh
if [ "$1" = -D ] && [ -f {slow} ]; then
    trap 'rm -f "$2/postmaster.pid"; exit 1' INT TERM
    echo $$ >"$2/postmaster.pid"
    echo start >>{attempts}
    sleep 8 &
    wait $!
    rm -f "$2/postmaster.pid"
fi
exec {program} "$@"
'''


@pytest.mark.parametrize('limit', ['dbWaitReadyTimeout', 'syncTimeout'])
def test_keeper_start_limits(clusters, rec, tmp_path, limit):
    """A start or a recovery that exceeds its limit begins again, and it succeeds once it is fast enough."""
    c = clusters()
    slow, attempts = c.dir / 'slow', c.dir / 'attempts'
    slow.touch()
    attempts.touch()
    options = {}
    if limit == 'dbWaitReadyTimeout':
        programs = tmp_path / 'bin'   # the directory of the cluster refuses to run programs
        programs.mkdir()
        for p in pathlib.Path(PG_BIN).iterdir():
            if p.name != 'postgres':
                (programs / p.name).symlink_to(p)
        (programs / 'postgres').write_text(SLOW_POSTGRES.format(slow=slow, attempts=attempts, program=f'{PG_BIN}/postgres'))
        (programs / 'postgres').chmod(0o755)
        options, spec = {'pg-bin-path': programs}, {'dbWaitReadyTimeout': '2s'}
    else:
        backup, d = backed_up(clusters())
        spec = restore_spec(backup, d)
        spec['pitrConfig']['dataRestoreCommand'] = f'echo start >>{attempts}; ' + spec['pitrConfig']['dataRestoreCommand']
        spec['pitrConfig']['archiveRecoverySettings']['restoreCommand'] = f'i=0; while [ -f {slow} ] && [ $i -lt 100 ]; do sleep 0.2; i=$((i+1)); done; cp {d}/%f "%p"'
        spec['syncTimeout'] = '3s'
    c.init(spec)
    c.sentinel()
    k = c.keeper(0, options=options)
    wait(lambda: len(attempts.read_text().split()) >= 2, 60, 'a second attempt')
    assert k.alive() and c.status()['keepers'][0]['pg_current_generation'] == 0
    slow.unlink()
    c.wait_healthy(1, 'keeper0')
    rec.record('attempts', 'repeated')
    if limit == 'syncTimeout':
        rec.record('rows', rows(k.sql))
        assert rows(k.sql) == [1, 2, 3]


def test_keeper_hba_malformed(cluster, rec):
    """PostgreSQL keeps its rules when the new ones hold a line that it cannot parse."""
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    k.sql("CREATE ROLE app LOGIN PASSWORD 'app-secret'")
    login = lambda: k.sql('SELECT 1', user='app', password='app-secret') == [[1]]
    assert login()
    reject = 'host all app 0.0.0.0/0 reject'
    cluster.patch({'pgHBA': [reject, 'not a rule']})
    wait(lambda: 'not a rule' in hba(k) and 'pg_hba.conf was not reloaded' in k.text(), 40, 'PostgreSQL to refuse the file')
    rec.record('malformed line', {'login': login(), 'healthy': cluster.status()['keepers'][0]['pg_healthy']})
    cluster.patch({'pgHBA': [reject, 'host all all 0.0.0.0/0 md5']})

    def refused():
        try:
            return not login()
        except ConnectionError:
            return True
    wait(refused, 40, 'the corrected rules')
    rec.record('corrected', {'login': False})


@pytest.mark.parametrize('follower', ['keeper', 'standby-cluster'])
def test_keeper_standby_refused(clusters, rec, follower):
    """A follower with a wrong replication password gets no row, and it follows once the password is right."""
    primary = clusters()
    primary.start(proxies=0)
    p = primary.keepers[0]
    table(p.sql, 1)
    if follower == 'keeper':
        k = primary.keeper(1, options={'pg-repl-password': 'wrong'})
        wait(lambda: 'password authentication failed' in k.text(), 60, 'the refusal')
        st = primary.status()['keepers'][1]
        rec.record('refused', {'running': k.alive(), 'pg_healthy': st['pg_healthy'], 'master': primary.status()['cluster']['master_keeper_uid']})
        assert not st['pg_healthy'] and p.sql('SELECT count(*) FROM pg_stat_replication') == [[0]]
        assert k.end() == 0
        k = primary.keeper(1)
        primary.wait_healthy(2, 'keeper0')
    else:
        c = clusters()
        conninfo = f'host={p.address} port={p.port} user={REPL} password=%s sslmode=disable'
        c.start(proxies=0, spec=standby_of(primary, c, standbySettings={'primaryConninfo': conninfo % 'wrong'}))
        k = c.keepers[0]
        wait(lambda: 'password authentication failed' in k.text(), 60, 'the refusal')
        p.sql('INSERT INTO t VALUES (2)')
        time.sleep(4)
        rec.record('refused', {'running': k.alive(), 'rows': rows(k.sql)})
        assert rows(k.sql) == [1]
        c.patch({'standbyConfig': {'standbySettings': {'primaryConninfo': conninfo % REPL_PASSWORD}}})
    want = rows(p.sql)
    wait(lambda: rows(k.sql) == want, 60, 'the rows on the follower')
    rec.record('corrected', {'rows': rows(k.sql)})


def test_keeper_sync_restart_internal(cluster, rec):
    """After a restart with synchronous replication, the master admits clients only when its standbys are synchronous (doc/syncrepl.md)."""
    cluster.start(keepers=2, proxies=0, spec={'synchronousReplication': True})
    k = cluster.keepers[0]
    wait(lambda: k.sql('SELECT sync_state FROM pg_stat_replication') == [['sync']], 60, 'a synchronous standby')
    synced = lambda: next(d for d in cluster.clusterdata()['dbs'].values() if d['spec']['role'] == 'master')['status'].get('synchronousStandbys')
    wait(synced, 40, 'the store to list the synchronous standby')
    k.sql("CREATE ROLE app LOGIN PASSWORD 'app-secret'")

    def login():
        try:
            return k.sql('SELECT 1', user='app', password='app-secret') == [[1]]
        except ConnectionError as e:
            return next((x for x in ('28000', '28P01') if x in str(e)), 'no answer')
    assert login() is True
    cluster.keepers[1].crash()
    assert k.end() == 0
    k = cluster.keeper(0)
    wait(lambda: k.sql('SELECT 1') == [[1]], 60, 'the superuser')
    time.sleep(5)
    rec.record('standby down', {'superuser': k.sql('SELECT 1') == [[1]], 'client': login()})
    assert login() == '28000'
    cluster.keeper(1)
    wait(lambda: login() is True, 80, 'the client')
    rec.record('standby back', {'client': login(), 'sync_state': k.sql('SELECT sync_state FROM pg_stat_replication')})


def test_keeper_slots_exhausted(cluster, rec):
    """More additional slots than maxStandbys allows: the master holds as many as fit and stays in service."""
    cluster.start(proxies=0, spec={'maxStandbys': 2, 'additionalMasterReplicationSlots': ['a']})
    k = cluster.keepers[0]
    slots = lambda: k.sql("SELECT count(*) FROM pg_replication_slots WHERE slot_name LIKE 'stolon_%'")[0][0]
    wait(lambda: slots() == 1, 30, 'the first slot')
    cluster.patch({'additionalMasterReplicationSlots': ['a', 'b', 'c'], 'pgParameters': {'work_mem': '9MB'}})
    wait(lambda: 'all replication slots are in use' in k.text(), 40, 'PostgreSQL to refuse a slot')
    time.sleep(5)
    rec.record('too many slots', {'slots': slots(), 'healthy': cluster.status()['keepers'][0]['pg_healthy'], 'work_mem': show(k, 'work_mem')}, discrepancy='D-029')
    cluster.patch({'additionalMasterReplicationSlots': ['a', 'b']})
    settles(k, 'work_mem', '9MB')
    rec.record('slots that fit', {'slots': slots(), 'work_mem': show(k, 'work_mem')})
