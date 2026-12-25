"""Family D: the /metrics endpoints."""
import signal
import time

import pytest
import requests

from .harness.cluster import gauge, metrics, wait

pytestmark = [pytest.mark.needs_offline]


def components(cluster):
    return {'keeper': cluster.keepers[0].metrics, 'sentinel': cluster.sentinels[0].metrics, 'proxy': cluster.proxies[0].metrics}


def test_metrics_identifier(cluster, rec):
    cluster.start()
    for component, address in components(cluster).items():
        samples = metrics(address)['stolon_cluster_identifier']['samples']
        rec.record(component, [[labels, value] for labels, value in samples])
        assert samples == [({'cluster_name': cluster.name, 'component': component}, 1.0)]
        assert requests.get(f'http://{address}/', timeout=5).status_code == 404


def test_metrics_families(cluster, rec):
    cluster.start(keepers=2)
    wait(lambda: gauge(cluster.keepers[0].metrics, 'stolon_keeper_target_role', role='master') == 1, what='the target role')
    for component, address in components(cluster).items():
        served = {name: {'type': f['type'], 'help': f['help'], 'labels': sorted({k for labels, _ in f['samples'] for k in labels})} for name, f in metrics(address).items()}
        rec.record(component, served)
        assert set(served) >= {'stolon_cluster_identifier'}
        assert all(n == 'stolon_cluster_identifier' or n.startswith(f'stolon_{component}_') for n in served)


def test_metrics_role_change(cluster, rec):
    cluster.start(keepers=2, proxies=0)
    first, second, sentinel = cluster.keepers[0], cluster.keepers[1], cluster.sentinels[0]
    roles = lambda k, kind: {labels['role']: value for labels, value in metrics(k.metrics)[f'stolon_keeper_{kind}_role']['samples']}
    current = lambda k: {'local': {r for r, v in roles(k, 'local').items() if v == 1}, 'target': {r for r, v in roles(k, 'target').items() if v == 1}}
    wait(lambda: current(second) == {'local': {'standby'}, 'target': {'standby'}} and current(first) == {'local': {'master'}, 'target': {'master'}}, 30, 'the roles')
    rec.record('before', {'keeper0': [roles(first, 'local'), roles(first, 'target')], 'keeper1': [roles(second, 'local'), roles(second, 'target')]})
    rec.record('sentinel', {'is_leader': gauge(sentinel.metrics, 'stolon_sentinel_is_leader'), 'leader_count': gauge(sentinel.metrics, 'stolon_sentinel_leader_count')})
    assert gauge(sentinel.metrics, 'stolon_sentinel_is_leader') == 1
    first.crash()
    cluster.wait_healthy(1, 'keeper1')
    wait(lambda: current(second) == {'local': {'master'}, 'target': {'master'}}, 30, 'the new roles')
    rec.record('after', {'keeper1': [roles(second, 'local'), roles(second, 'target')]})
    assert gauge(sentinel.metrics, 'stolon_sentinel_is_leader') == 1
    cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: current(cluster.keepers[0]) == {'local': {'standby'}, 'target': {'standby'}}, 40, 'the old master to report standby')


def test_metrics_reload_restart(cluster, rec):
    cluster.start(proxies=0)
    k = cluster.keepers[0]
    state = lambda: {'reload': gauge(k.metrics, 'stolon_keeper_needs_reload'), 'restart': gauge(k.metrics, 'stolon_keeper_needs_restart')}
    rec.record('before', state())
    cluster.patch({'pgParameters': {'max_connections': '150'}})
    wait(lambda: state() == {'reload': 0, 'restart': 1}, 40, 'needs_restart')
    rec.record('pending', state())
    assert k.sql('SHOW max_connections') != [['150']]
    k.end()
    k = cluster.keeper(0)
    cluster.wait_healthy(1, 'keeper0')
    wait(lambda: k.sql('SHOW max_connections') == [['150']] and state()['restart'] == 0, 40, 'the restart')
    rec.record('after the restart', state())


def test_metrics_times(cluster, rec):
    cluster.start(spec={'sleepInterval': '2s'})
    keeper, sentinel = cluster.keepers[0].metrics, cluster.sentinels[0].metrics
    times = lambda: [gauge(keeper, 'stolon_keeper_clusterdata_last_valid_update_seconds'), gauge(keeper, 'stolon_keeper_last_sync_success_seconds'), gauge(sentinel, 'stolon_sentinel_last_cluster_check_success_seconds')]
    first = times()
    assert all(abs(time.time() - t) < 30 for t in first), first
    wait(lambda: all(b > a for a, b in zip(first, times())), 30, 'the times to advance')
    rec.record('sleep_interval', gauge(keeper, 'stolon_keeper_sleep_interval'))
    rec.record('shutdown_seconds', gauge(keeper, 'stolon_keeper_shutdown_seconds'))
    assert gauge(keeper, 'stolon_keeper_sleep_interval') == 2 and not gauge(keeper, 'stolon_keeper_shutdown_seconds')


def test_metrics_shutdown(cluster, rec):
    """A PostgreSQL that does not stop keeps the keeper in its shutdown, where the metric tells when it began."""
    cluster.start(proxies=0, spec={'sleepInterval': '4s'})
    k = cluster.keepers[0]
    assert not gauge(k.metrics, 'stolon_keeper_shutdown_seconds')
    size = len(k.text())
    wait(lambda: 'postgres hba entries not changed' in k.text()[size:], 30, 'the end of a pass', 0.05)
    k.freeze_postgres(signal.SIGSTOP)
    try:
        sent = time.time()
        k.send(signal.SIGTERM)
        at = wait(lambda: gauge(k.metrics, 'stolon_keeper_shutdown_seconds'), 20, 'the shutdown time')
        rec.record('during the shutdown', {'running': k.alive(), 'seconds after the signal': round(abs(at - sent) // 5)})
        assert abs(at - sent) < 5 and k.alive()
    finally:
        k.freeze_postgres(signal.SIGCONT)
    rec.record('exit', k.p.wait(60))
    assert k.p.returncode == 0 and k.postmaster() is None
