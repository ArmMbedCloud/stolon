"""Family E: sessions through the proxy."""
import socket
import time

import pytest

from .harness.cluster import connect, wait

pytestmark = [pytest.mark.needs_offline]


def refused(cluster, i=0):
    """How the proxy turns a client away: a refused connection, or an accepted one that closes at once."""
    p = cluster.proxies[i]
    try:
        with socket.create_connection((p.address, p.port), timeout=5) as s:
            s.settimeout(5)
            try:
                return 'closed' if s.recv(1) == b'' else 'answered'
            except ConnectionResetError:
                return 'closed'
            except TimeoutError:
                return 'open'
    except OSError:
        return 'refused'


def ended(session):
    try:
        session.run('SELECT 1')
        return False
    except Exception:
        return True


def test_proxy_serves_master(cluster, rec):
    cluster.start(keepers=2)
    cluster.via_proxy('CREATE TABLE t (id int)')
    cluster.via_proxy('INSERT INTO t VALUES (1)')
    rec.record('session', {'keeper': cluster.served_by(), 'recovery': cluster.via_proxy('SELECT pg_is_in_recovery()'), 'rows': cluster.keepers[0].sql('SELECT id FROM t')})
    assert cluster.served_by() == 'keeper0' and cluster.keepers[0].sql('SELECT id FROM t') == [[1]]


def test_proxy_master_change(cluster, rec):
    cluster.start(keepers=2)
    cluster.via_proxy('CREATE TABLE t (id int)')
    cluster.via_proxy('INSERT INTO t VALUES (1)')
    wait(lambda: cluster.keepers[1].sql('SELECT id FROM t') == [[1]], 30, 'replication')
    session = connect(cluster.proxies[0].address, 5432)
    assert session.run('SELECT 1') == [[1]]
    cluster.keepers[0].crash()
    cluster.wait_healthy(1, 'keeper1')
    rec.record('old session ended', ended(session))
    wait(lambda: cluster.served_by() == 'keeper1', 30, 'the new master through the proxy')
    cluster.via_proxy('INSERT INTO t VALUES (2)')
    rec.record('rows', cluster.via_proxy('SELECT id FROM t ORDER BY id'))
    assert rec.observations['old session ended']['value'] is True and cluster.via_proxy('SELECT id FROM t ORDER BY id') == [[1], [2]]


def test_proxy_no_clusterdata(cluster, rec):
    p = cluster.proxy()
    time.sleep(3)
    rec.record('uninitialized', refused(cluster))
    assert p.alive() and refused(cluster) in ('refused', 'closed')
    cluster.init()
    cluster.sentinel()
    cluster.keeper(0)
    wait(lambda: cluster.via_proxy('SELECT 1') == [[1]], what='a session after initialization')
    rec.record('initialized', cluster.served_by())


def test_proxy_waits_for_sentinel(cluster, rec):
    cluster.start(proxies=0)
    assert cluster.sentinels[0].end() == 0
    cluster.proxy()
    wait(lambda: refused(cluster) == 'closed', 20, 'the proxy to listen')
    time.sleep(4)
    rec.record('without sentinel', refused(cluster))
    assert refused(cluster) == 'closed'
    cluster.sentinel()
    wait(lambda: cluster.via_proxy('SELECT 1') == [[1]], 60, 'a session once the sentinel runs')
    enabled = cluster.clusterdata()['proxy']['spec']['enabledProxies']
    assert enabled == [x['uid'] for x in cluster.status()['proxies']]
    rec.record('with sentinel', len(enabled))


def lose_store(cluster, rec, options, state):
    cluster.start(proxies=0)
    cluster.proxy(options=options)
    session = wait(lambda: connect(cluster.proxies[0].address, 5432), what='a session')
    cluster.gate.close()
    wait(lambda: refused(cluster) == state, 40, f'connections to be {state}')
    rec.record('store lost', {'connection': refused(cluster), 'session ended': ended(session)})
    assert rec.observations['store lost']['value']['session ended']
    assert cluster.keepers[0].sql('SELECT 1') == [[1]]
    cluster.gate.reopen()
    wait(lambda: cluster.via_proxy('SELECT 1') == [[1]], 60, 'a session once the store returns')
    rec.record('store returned', cluster.served_by())


def test_proxy_store_loss_stops(clusters, rec):
    lose_store(clusters(gate=True), rec, {}, 'refused')


def test_proxy_store_loss_listens(clusters, rec):
    lose_store(clusters(gate=True), rec, {'stop-listening': False}, 'closed')


def test_proxy_wrong_password(cluster, rec):
    cluster.start()
    for name, kw in (('wrong password', {'password': 'wrong'}), ('unknown role', {'user': 'nobody', 'password': 'x'}), ('unknown database', {'database': 'nosuchdb'})):
        with pytest.raises(ConnectionError) as e:
            cluster.via_proxy('SELECT 1', **kw)
        code = next(c for c in ('28P01', '3D000', '28000') if c in str(e.value))
        rec.record(name, code)
