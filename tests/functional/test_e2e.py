"""End-to-end workflows over whole topologies."""
import secrets
import threading

import pytest

from .harness.cluster import run, sql, text_string_to_metric_families, wait
from .harness.record import ROOT, shape
from .test_keeper import rows, standby_of, table

pytestmark = [pytest.mark.needs_offline]


def test_e2e_kubernetes_pods(clusters, rec):
    """Pods from the target image, composed as examples/kubernetes composes them."""
    c = clusters(backend='kubernetes', name='kube-stolon', namespace=f'fn-{secrets.token_hex(4)}')
    base = f'/api/v1/namespaces/{c.namespace}'
    manifest = (ROOT / 'tests/fixtures/kubernetes.yaml').read_text().replace('@NAMESPACE@', c.namespace).replace('@NAME@', c.name).replace('@IMAGE@', 'docker.io/stolon-func/runtime:local')
    r = run(['kubectl', '--kubeconfig', str(c.kubeconfig), 'apply', '-f', '-'], input=manifest, timeout=90)
    assert r.rc == 0, r.err
    c.init({'usePgrewind': True, 'automaticPgRestart': True, 'pgParameters': {'log_statement': 'ddl'}})
    c.wait_healthy(1, 'keeper0', 120)
    port = c.kube.get(f'{base}/services/{c.name}-proxy')['spec']['ports'][0]['nodePort']
    ask = lambda q: sql('k3s', port, q)
    wait(lambda: ask('SELECT 1') == [[1]], 60, 'a session through the proxy service')
    table(ask, 1)
    pods = {p['metadata']['labels']['component']: p['metadata']['name'] for p in c.pods()}
    assert sorted(pods) == ['stolon-keeper', 'stolon-proxy', 'stolon-sentinel'] and pods['stolon-keeper'] == 'kube-stolon-keeper-0'
    inside = lambda *a: run(['kubectl', '--kubeconfig', str(c.kubeconfig), 'exec', 'kube-stolon-keeper-0', '-c', 'stolon-keeper', '--', 'stolonctl', *[f'--{k}={v}' for k, v in c.options.items()], *a], timeout=60)
    for name, args in (('status', ['status', '--format', 'json']), ('spec', ['spec']), ('spec --defaults', ['spec', '--defaults']), ('clusterdata', ['clusterdata', 'read'])):
        r = inside(*args)
        assert r.rc == 0, r.err
        rec.record(f'shape of {name}', shape(uniform(r.json())), normalize=False)
    for component, pod in pods.items():
        text = c.kube.call('GET', f'{base}/pods/{pod}:8080/proxy/metrics').text
        rec.record(f'metrics of {component}', sorted(f.name for f in text_string_to_metric_families(text) if f.name.startswith('stolon_')))
    for component in ('stolon-keeper', 'stolon-proxy'):
        c.kube.call('DELETE', f'{base}/pods/{pods[component]}')
        wait(lambda: [p for p in c.pods() if p['metadata']['labels']['component'] == component and p['status']['phase'] == 'Running' and not p['metadata'].get('deletionTimestamp')
                      and p['metadata']['name'] + p['metadata']['creationTimestamp'] and p['status']['containerStatuses'][0]['ready']], 60, f'a new {component} pod')
        wait(lambda: rows(ask), 90, f'the rows after the {component} restart')
    c.wait_healthy(1, 'keeper0', 90)
    ask('INSERT INTO t VALUES (2)')
    rec.record('rows', rows(ask))
    assert rows(ask) == [1, 2]


def uniform(value):
    """Replace UID keys, so that the shape of maps does not depend on generated names."""
    if isinstance(value, dict) and 'dbs' in value:
        value = {**value, 'dbs': {'<db>': next(iter(value['dbs'].values()))}, 'keepers': {'<keeper>': next(iter(value['keepers'].values()))}}
    return value


def test_e2e_three_keepers(cluster, rec):
    cluster.start(keepers=3)
    table(cluster.via_proxy, 1)
    everywhere = lambda want: wait(lambda: all(rows(k.sql) == want for k in cluster.keepers.values()), 60, f'rows {want} on every keeper')
    everywhere([1])
    cluster.keepers[0].crash()
    wait(lambda: cluster.status()['cluster']['master_keeper_uid'] not in ('', 'keeper0'), 40, 'the election')
    second = cluster.wait_healthy(2, timeout=60)['cluster']['master_keeper_uid']
    assert second in ('keeper1', 'keeper2')
    wait(lambda: cluster.served_by() == second, 30, 'the new master through the proxy')
    cluster.via_proxy('INSERT INTO t VALUES (2)')
    cluster.keeper(0)
    cluster.wait_healthy(3, second)
    cluster.wait_streaming(2)
    everywhere([1, 2])
    cluster.ok('failkeeper', second)
    third = wait(lambda: (lambda m: m not in ('', second) and m)(cluster.status()['cluster']['master_keeper_uid']), 40, 'the switchover')
    cluster.wait_healthy(3, third)
    wait(lambda: cluster.served_by() == third, 30, 'the third master through the proxy')
    cluster.via_proxy('INSERT INTO t VALUES (3)')
    everywhere([1, 2, 3])
    rec.record('rows on every keeper', [1, 2, 3])


def test_e2e_synchronous(cluster, rec):
    cluster.start(keepers=2, spec={'synchronousReplication': True})
    wait(lambda: cluster.keepers[0].sql('SELECT sync_state FROM pg_stat_replication') == [['sync']], 60, 'a synchronous standby')
    table(cluster.via_proxy, 1)
    cluster.keepers[1].crash()
    done = []
    t = threading.Thread(target=lambda: done.append(cluster.via_proxy('INSERT INTO t VALUES (2)', timeout=110)), daemon=True)
    t.start()
    t.join(8)
    assert not done
    cluster.keeper(1)
    t.join(80)
    assert done, 'the commit did not finish after the standby returned'
    synced = lambda: next(d for d in cluster.clusterdata()['dbs'].values() if d['spec']['role'] == 'master')['status'].get('synchronousStandbys')
    wait(synced, 40, 'the store to list the synchronous standby')
    cluster.keepers[0].crash()
    cluster.wait_healthy(1, 'keeper1')
    rec.record('rows', rows(cluster.keepers[1].sql))
    assert rows(cluster.keepers[1].sql) == [1, 2]


def test_e2e_standby_promotion(clusters, rec):
    primary, c = clusters(), clusters()
    primary.start()
    table(primary.via_proxy, 1)
    p = primary.keepers[0]
    conninfo = f'host={p.address} port={p.port} user=repluser password=repl-secret sslmode=disable'
    c.start(spec=standby_of(primary, c, standbySettings={'primaryConninfo': conninfo}))
    primary.via_proxy('INSERT INTO t VALUES (2)')
    wait(lambda: rows(c.via_proxy) == [1, 2], 40, 'the rows through the proxy of the standby cluster')
    p.crash()
    rec.record('promote', c.ok('promote', '--yes').summary())
    wait(lambda: c.via_proxy('SELECT pg_is_in_recovery()') == [[False]], 60, 'promotion')
    c.via_proxy('INSERT INTO t VALUES (3)')
    rec.record('rows', rows(c.via_proxy))
    assert rows(c.via_proxy) == [1, 2, 3] and c.spec()['role'] == 'master'
