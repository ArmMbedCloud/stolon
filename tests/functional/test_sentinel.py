"""Family G: the decisions of the sentinel."""
import json
import os
import pathlib
import signal
import time

import pytest

from .harness.cluster import FAST, REPL, REPL_PASSWORD, gauge, run, wait
from .test_keeper import rows, standby_of, table

pytestmark = [pytest.mark.needs_offline]


def leaders(cluster):
    return [s['uid'] for s in cluster.status()['sentinels'] if s['leader']]


def test_sentinel_leader_change(cluster, rec):
    cluster.start(proxies=0)
    second = cluster.sentinel()
    wait(lambda: len(cluster.status()['sentinels']) == 2, 30, 'two sentinels')
    first = leaders(cluster)
    assert len(first) == 1 and gauge(second.metrics, 'stolon_sentinel_is_leader') == 0
    assert cluster.sentinels[0].end() == 0
    wait(lambda: len(leaders(cluster)) == 1 and leaders(cluster) != first, 60, 'the other leader')
    wait(lambda: gauge(second.metrics, 'stolon_sentinel_is_leader') == 1, 20, 'the metric')
    cluster.wait_healthy(1, 'keeper0')
    rec.record('leader changed', {'leaders': len(leaders(cluster)), 'elections': gauge(second.metrics, 'stolon_sentinel_leader_count')})


def test_sentinel_failover_and_rejoin(cluster, rec):
    cluster.start(keepers=2)
    table(cluster.via_proxy, 1)
    wait(lambda: rows(cluster.keepers[1].sql) == [1], 30, 'replication')
    cluster.keepers[0].crash()
    st = cluster.wait_healthy(1, 'keeper1')
    rec.record('after the failure', [[k['uid'], k['healthy'], k['pg_healthy']] for k in st['keepers']])
    wait(lambda: cluster.served_by() == 'keeper1', 30, 'the new master through the proxy')
    cluster.via_proxy('INSERT INTO t VALUES (2)')
    cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    cluster.wait_streaming(1)
    wait(lambda: rows(cluster.keepers[0].sql) == [1, 2], 40, 'the rows on the old master')
    cluster.name_uids()
    rec.record('after the return', cluster.consistent()[0])
    assert cluster.keepers[0].sql('SELECT pg_is_in_recovery()') == [[True]]


def test_sentinel_lag_limit(cluster, rec):
    cluster.start(keepers=2, proxies=0, spec={'maxStandbyLag': 10000})
    k = cluster.keepers[0]
    table(k.sql, 1)
    cluster.keepers[1].crash()
    k.sql('INSERT INTO t SELECT generate_series(2, 20000)')
    time.sleep(4)
    k.crash()
    cluster.keeper(1)
    wait(lambda: [x['healthy'] for x in cluster.status()['keepers']] == [False, True], 60, 'the standby healthy and the master failed')
    end = time.monotonic() + 15
    while time.monotonic() < end:
        assert cluster.status()['cluster']['master_keeper_uid'] == 'keeper0'
        time.sleep(1)
    rec.record('lagging standby', 'not elected')
    k = cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper0')
    rec.record('rows', k.sql('SELECT count(*) FROM t'))
    assert k.sql('SELECT count(*) FROM t') == [[20000]]


def test_sentinel_choice_of_standby(cluster, rec):
    cluster.start(keepers=3, proxies=0)
    master, behind, current = (cluster.keepers[i] for i in range(3))
    table(master.sql, 1)
    wait(lambda: rows(behind.sql) == [1] and rows(current.sql) == [1], 30, 'replication')
    # The master's sender to keeper1 stops, so that standby stays in service without the later rows.
    dbs = {db['spec']['keeperUID']: uid for uid, db in cluster.clusterdata()['dbs'].items()}
    sender = master.sql(f"SELECT pid FROM pg_stat_replication WHERE application_name LIKE '%{dbs['keeper1']}'")[0][0]
    os.kill(sender, signal.SIGSTOP)
    try:
        master.sql('INSERT INTO t SELECT generate_series(2, 2000)')
        wait(lambda: current.sql('SELECT count(*) FROM t') == [[2000]], 30, 'the rows on the current standby')

        def reported():
            at = {db['spec']['keeperUID']: db['status']['xLogPos'] for db in cluster.clusterdata()['dbs'].values()}
            return 0 < at['keeper0'] - at['keeper1'] < 1232896 and at['keeper2'] == at['keeper0']
        wait(reported, 30, 'the positions in clusterdata')
        assert behind.sql('SELECT count(*) FROM t') == [[1]]
        master.crash()
    finally:
        os.kill(sender, signal.SIGKILL)
    uid = wait(lambda: cluster.status()['cluster']['master_keeper_uid'].replace('keeper0', ''), 60, 'a new master')
    cluster.wait_healthy(2, uid)
    k = cluster.keepers[int(uid[-1])]
    rec.record('choice', {'elected': 'the standby that is behind' if k is behind else 'the current standby',
                          'rows of 2000': k.sql('SELECT count(*) FROM t')[0][0]}, discrepancy='D-026')


def test_sentinel_force_fail(cluster, rec):
    cluster.start(keepers=2)
    table(cluster.via_proxy, 1)
    wait(lambda: rows(cluster.keepers[1].sql) == [1], 30, 'replication')
    rec.record('failkeeper', cluster.ok('failkeeper', 'keeper0').summary())
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: cluster.served_by() == 'keeper1', 30, 'the new master through the proxy')
    wait(lambda: 'forceFail' not in json.dumps(cluster.clusterdata()['keepers']), 20, 'the mark to clear')
    rec.record('rows', rows(cluster.via_proxy))


def test_sentinel_force_fail_alone(cluster, rec):
    cluster.start()
    table(cluster.via_proxy, 1)
    cluster.ok('failkeeper', 'keeper0')
    wait(lambda: 'forceFail' not in json.dumps(cluster.clusterdata()['keepers']), 30, 'the mark to clear')
    cluster.wait_healthy(1, 'keeper0')
    wait(lambda: rows(cluster.via_proxy) == [1], 30, 'the rows through the proxy')
    rec.record('master', 'keeper0')


def test_sentinel_dead_keeper_removal(cluster, rec):
    # A spare keeper takes over from the dead standby, which is then removed.
    cluster.start(keepers=3, proxies=0, spec={'deadKeeperRemovalInterval': '8s'})
    cluster.patch({'maxStandbysPerSender': 1})
    owners = lambda: sorted(d['spec']['keeperUID'] for d in cluster.clusterdata()['dbs'].values())
    wait(lambda: len(owners()) == 2, 60, 'one standby to lose its database')
    dead = owners()[1]
    cluster.keepers[int(dead[-1])].crash()
    wait(lambda: dead not in cluster.clusterdata()['keepers'], 80, 'the removal')
    left = cluster.clusterdata()
    assert len(left['keepers']) == 2 and dead not in owners()
    cluster.keeper(int(dead[-1]))
    wait(lambda: dead in cluster.clusterdata()['keepers'], 40, 'the keeper to register again')
    rec.record('keepers', {'left': len(left['keepers']), 'after the return': len(cluster.clusterdata()['keepers'])})


def test_sentinel_dead_keeper_kept(cluster, rec):
    cluster.start(keepers=2, proxies=0, spec={'deadKeeperRemovalInterval': '3s'})
    cluster.keepers[1].crash()
    wait(lambda: [k['healthy'] for k in cluster.status()['keepers']] == [True, False], 40, 'the failure')
    time.sleep(12)
    cd = cluster.clusterdata()
    rec.record('remaining', {'keepers': list(cd['keepers']), 'databases': sorted(d['spec']['keeperUID'] for d in cd['dbs'].values())}, discrepancy='D-019')


def test_sentinel_remove_live_keeper(cluster, rec):
    cluster.start(keepers=2, proxies=0)
    old = {d['spec']['keeperUID']: u for u, d in cluster.clusterdata()['dbs'].items()}
    rec.record('removekeeper', cluster.ok('removekeeper', 'keeper1').summary())

    def replaced():
        now = {d['spec']['keeperUID']: u for u, d in cluster.clusterdata()['dbs'].items()}
        return now.get('keeper1') not in (None, old['keeper1']) and now['keeper0'] == old['keeper0']
    wait(replaced, 60, 'a new database on keeper1')
    cluster.wait_healthy(2, 'keeper0')
    rec.record('new database', True)


def test_sentinel_enabled_proxies(cluster, rec):
    cluster.start()
    enabled = lambda: len(cluster.clusterdata()['proxy']['spec'].get('enabledProxies') or [])
    counts = [wait(lambda: enabled() == 1 and [1], 30, 'one proxy')[0]]
    second = cluster.proxy()
    counts.append(wait(lambda: enabled() == 2 and [2], 30, 'two proxies')[0])
    second.end()
    counts.append(wait(lambda: enabled() == 1 and [1], 60, 'one proxy again')[0])
    rec.record('enabled proxies', counts)
    assert cluster.via_proxy('SELECT 1') == [[1]]


def test_sentinel_initial_spec(cluster, rec):
    first, second = cluster.dir / 'first.json', cluster.dir / 'second.json'
    first.write_text(json.dumps({**FAST, 'initMode': 'new', 'maxStandbys': 6}))
    second.write_text(json.dumps({**FAST, 'initMode': 'new', 'maxStandbys': 7}))
    s = cluster.sentinel(options={'initial-cluster-spec': first})
    cluster.keeper(0)
    cluster.wait_healthy(1, 'keeper0')
    before = cluster.clusterdata()['cluster']['uid']
    assert cluster.spec()['maxStandbys'] == 6 and s.end() == 0
    cluster.sentinel(options={'initial-cluster-spec': second})
    wait(lambda: leaders(cluster), 40, 'a leader')
    time.sleep(3)
    rec.record('maxStandbys', cluster.spec()['maxStandbys'])
    assert cluster.spec()['maxStandbys'] == 6 and cluster.clusterdata()['cluster']['uid'] == before


def test_sentinel_sync_failover(cluster, rec):
    cluster.start(keepers=3, spec={'synchronousReplication': True})
    k = cluster.keepers[0]

    def synchronous():
        cd = cluster.clusterdata()
        master = next(d for d in cd['dbs'].values() if d['spec']['role'] == 'master')
        uids = master['status'].get('synchronousStandbys') or []
        return len(uids) == 1 and uids == master['spec']['synchronousStandbys'] and [cd['dbs'][uids[0]]['spec']['keeperUID']]
    table(k.sql, 1)
    expected = wait(synchronous, 60, 'one synchronous standby')[0]
    k.crash()
    wait(lambda: cluster.status()['cluster']['master_keeper_uid'] not in ('', 'keeper0'), 40, 'the election')
    st = cluster.wait_healthy(2)
    rec.record('elected the synchronous standby', st['cluster']['master_keeper_uid'] == expected)
    assert st['cluster']['master_keeper_uid'] == expected
    wait(lambda: rows(cluster.via_proxy) == [1], 40, 'the row through the proxy')


def test_sentinel_initial_election(cluster, rec):
    cluster.init()
    cluster.sentinel()
    cluster.sentinel()
    for i in range(3):
        cluster.keeper(i)
    st = cluster.wait_healthy(3)
    cd = cluster.clusterdata()
    rec.record('roles', sorted(d['spec']['role'] for d in cd['dbs'].values()))
    assert st['cluster']['master_keeper_uid'] in ('keeper0', 'keeper1', 'keeper2') and len(leaders(cluster)) == 1


@pytest.mark.parametrize('rewind', [False, True])
def test_sentinel_partition(cluster, rec, rewind):
    """The master stops answering without ending, and comes back after another keeper replaced it."""
    cluster.start(keepers=2, spec={'usePgrewind': rewind})
    table(cluster.via_proxy, 1)
    old = cluster.keepers[0]
    wait(lambda: rows(cluster.keepers[1].sql) == [1], 30, 'replication')
    old.freeze(signal.SIGSTOP)
    try:
        cluster.wait_healthy(1, 'keeper1')
        wait(lambda: cluster.served_by() == 'keeper1', 30, 'the new master through the proxy')
        cluster.via_proxy('INSERT INTO t VALUES (2)')
    finally:
        old.freeze(signal.SIGCONT)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: rows(old.sql) == [1, 2], 60, 'the rows on the old master')
    rec.record('old master', {'recovery': old.sql('SELECT pg_is_in_recovery()'), 'rows': rows(old.sql)})
    assert old.sql('SELECT pg_is_in_recovery()') == [[True]] and cluster.served_by() == 'keeper1'


def test_sentinel_standby_misses_wal(cluster, rec):
    """A standby whose WAL the new master no longer has gets a new database."""
    cluster.start(keepers=3, proxies=0, spec={'pgParameters': {'max_wal_size': '64MB', 'min_wal_size': '32MB'}})
    table(cluster.keepers[0].sql, 1)
    uid = lambda: next((u for u, d in cluster.clusterdata()['dbs'].items() if d['spec']['keeperUID'] == 'keeper1'), None)
    before = uid()
    cluster.keepers[1].crash()
    k = cluster.keepers[0]
    for i in range(12):
        k.sql(f'INSERT INTO t VALUES ({i + 2})')
        k.sql('SELECT pg_switch_wal()')
    wait(lambda: len(rows(cluster.keepers[2].sql)) == 13, 40, 'replication to the other standby')
    cluster.keepers[2].sql('CHECKPOINT')
    k.crash()
    wait(lambda: cluster.status()['cluster']['master_keeper_uid'] == 'keeper2', 40, 'the election')
    cluster.wait_healthy(1, 'keeper2')
    cluster.keepers[2].sql('CHECKPOINT')
    cluster.keeper(1)
    wait(lambda: uid() not in (None, before), 60, 'a new database on keeper1')
    wait(lambda: len(rows(cluster.keepers[1].sql)) == 13, 60, 'the rows on keeper1')
    rec.record('new database', True)


def test_sentinel_standby_cluster_failover(clusters, rec):
    primary, c = clusters(), clusters()
    primary.start(proxies=0)
    p = primary.keepers[0]
    table(p.sql, 1)
    conninfo = f'host={p.address} port={p.port} user={REPL} password={REPL_PASSWORD} sslmode=disable'
    c.start(keepers=2, proxies=0, spec=standby_of(primary, c, standbySettings={'primaryConninfo': conninfo}))
    c.keepers[0].crash()
    c.wait_healthy(1, 'keeper1')
    p.sql('INSERT INTO t VALUES (2)')
    k = c.keepers[1]
    wait(lambda: rows(k.sql) == [1, 2], 60, 'the rows of the primary on the new head of the standby cluster')
    rec.record('new head', {'recovery': k.sql('SELECT pg_is_in_recovery()'), 'rows': rows(k.sql)})
    assert k.sql('SELECT pg_is_in_recovery()') == [[True]]


def startup_process(k):
    """The process of a standby's PostgreSQL that replays WAL and finishes a promotion."""
    children = run(['pgrep', '-P', str(k.postmaster())]).out.split()
    return next(int(p) for p in children if b'startup' in pathlib.Path(f'/proc/{p}/cmdline').read_bytes())


def test_sentinel_convergence_timeout(cluster, rec):
    """A new master that does not finish its promotion within convergenceTimeout is replaced by the other standby."""
    cluster.start(keepers=3, proxies=0, spec={'convergenceTimeout': '8s'})
    table(cluster.keepers[0].sql, 1)
    wait(lambda: all(rows(cluster.keepers[i].sql) == [1] for i in (1, 2)), 30, 'replication')
    held = {f'keeper{i}': startup_process(cluster.keepers[i]) for i in (1, 2)}
    for pid in held.values():
        os.kill(pid, signal.SIGSTOP)
    try:
        cluster.keepers[0].crash()
        first = wait(lambda: cluster.status()['cluster']['master_keeper_uid'].replace('keeper0', ''), 40, 'the first election')
        other = next(uid for uid in held if uid != first)
        os.kill(held.pop(other), signal.SIGCONT)
        wait(lambda: cluster.status()['cluster']['master_keeper_uid'] == other, 60, 'the second election')
        cluster.wait_healthy(1, other)
        k = cluster.keepers[int(other[-1])]
        wait(lambda: k.sql('INSERT INTO t VALUES (2)') is not False, 30, 'a write on the second choice')
    finally:
        for pid in held.values():
            os.kill(pid, signal.SIGCONT)
    cluster.wait_healthy(2, other)
    late = cluster.keepers[int(first[-1])]
    wait(lambda: rows(late.sql) == [1, 2] and late.sql('SELECT pg_is_in_recovery()') == [[True]], 60, 'the first choice as a standby')
    rec.record('replaced', {'second choice is master': True, 'rows of the first choice': rows(late.sql)})


def test_sentinel_postgres_frozen(cluster, rec):
    """PostgreSQL stops answering while its keeper runs: the sentinel elects the standby after failInterval."""
    cluster.start(keepers=2, spec={'requestTimeout': '2s'})
    table(cluster.via_proxy, 1)
    old = cluster.keepers[0]
    wait(lambda: rows(cluster.keepers[1].sql) == [1], 30, 'replication')
    old.freeze_postgres(signal.SIGSTOP)
    try:
        cluster.wait_healthy(1, 'keeper1')
        st = {k['uid']: [k['healthy'], k['pg_healthy']] for k in cluster.status()['keepers']}
        # requestTimeout does not end the keeper's query, so the keeper reports nothing and counts as failed too.
        rec.record('keeper and PostgreSQL healthy', st, discrepancy='D-030')
        assert st['keeper0'][1] is False and st['keeper1'] == [True, True]
        wait(lambda: cluster.served_by() == 'keeper1', 30, 'the new master through the proxy')
        cluster.via_proxy('INSERT INTO t VALUES (2)')
    finally:
        old.freeze_postgres(signal.SIGCONT)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: rows(old.sql) == [1, 2], 60, 'the rows on the old master')
    rec.record('old master', {'recovery': old.sql('SELECT pg_is_in_recovery()'), 'rows': rows(old.sql)})
