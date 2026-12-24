"""Family H: the records in each store backend, and the options that reach a store."""
import json
import secrets
import signal
import subprocess
import time

import pytest

from .harness.cluster import run, wait
from .test_keeper import rows, table

pytestmark = [pytest.mark.needs_offline]
BACKENDS = ['etcdv2', 'etcd', 'etcdv3', 'consul', 'kubernetes']


def settled(c):
    """The records once every component has published with the timers of the specification."""
    def check():
        r = c.records()
        proxies = [v for k, v in r.items() if k.startswith('proxies/info/')]
        assert any(k.startswith('sentinel-leader') for k in r) and r['clusterdata']['proxy']['spec'].get('enabledProxies') and proxies and proxies[0]['ProxyTimeout'] == 4_000_000_000, sorted(r)
        assert all(d['status'].get('olderWalFile') for d in r['clusterdata']['dbs'].values())
        return r
    return wait(check, 60, 'settled records')


@pytest.mark.parametrize('backend', BACKENDS)
def test_stores_lifecycle(clusters, rec, backend):
    c = clusters(backend=backend)
    c.start(keepers=2)
    c.name_uids()
    r = settled(c)
    rec.record('layout', r)
    table(c.via_proxy, 1)
    wait(lambda: rows(c.keepers[1].sql) == [1], 30, 'replication')
    c.keepers[0].crash()
    c.wait_healthy(1, 'keeper1', 120)
    wait(lambda: c.served_by() == 'keeper1', 60, 'the new master through the proxy')
    c.via_proxy('INSERT INTO t VALUES (2)')
    rec.record('rows', rows(c.via_proxy))
    rec.record('status', [[k['uid'], k['healthy']] for k in c.status()['keepers']])


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_records_expire(clusters, rec, backend):
    c = clusters(backend=backend)
    c.start()
    settled(c)
    for p in (*c.sentinels, *c.proxies, *c.keepers.values()):
        p.send(signal.SIGTERM)
    # Consul releases the leader record and keeps it, the etcd stores delete it.
    left = ['clusterdata'] + (['sentinel-leader'] if backend == 'consul' else [])
    wait(lambda: sorted(c.records()) == left, 100, 'the records of the components to leave', 1)
    rec.record('records left', left, discrepancy='D-025' if backend == 'consul' else None)
    st = c.status()
    rec.record('status', {'sentinels': st['sentinels'], 'proxies': st['proxies'], 'keepers': [k['uid'] for k in st['keepers']]})
    assert st['sentinels'] == [] and st['proxies'] == []


def test_stores_kubernetes_layout(clusters, rec):
    c = clusters(backend='kubernetes')
    c.start()
    c.name_uids()
    settled(c)
    cm = c.configmap()
    rec.record('configmap', {'name': cm['metadata']['name'], 'labels': cm['metadata'].get('labels'), 'annotations': sorted(cm['metadata']['annotations']), 'data': cm.get('data')})
    leader = json.loads(cm['metadata']['annotations']['control-plane.alpha.kubernetes.io/leader'])
    rec.record('leader', leader)
    assert leader['holderIdentity'] == c.status()['sentinels'][0]['uid']
    rec.record('pods', [{'name': p['metadata']['name'], 'labels': p['metadata']['labels'], 'annotations': sorted(p['metadata']['annotations'])} for p in c.pods()])


@pytest.mark.parametrize('component', ['keeper', 'sentinel', 'proxy'])
def test_stores_kubernetes_pod_name(clusters, rec, component):
    c = clusters(backend='kubernetes')
    c.init()
    start = lambda i, name: getattr(c, component)(*([i] if component == 'keeper' else []), env={'POD_NAME': name})
    p = start(0, '')
    assert wait(lambda: p.p.poll() is not None and [p.p.returncode], 30, 'the process to refuse') == [1]
    assert 'missing required env variable "POD_NAME"' in p.text()
    rec.record('without POD_NAME', p.p.returncode)
    p = start(1, 'nosuchpod')
    wait(lambda: 'failed to get latest version of pod' in p.text(), 40, 'the reason')
    rec.record('missing pod', {'running': p.alive()})


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_isolation(clusters, rec, backend):
    a = clusters(backend=backend)
    b, c = clusters(backend=backend), clusters(backend=backend, prefix='func/elsewhere', name=a.name)
    for i, x in enumerate((a, b, c)):
        x.ok('init', '--yes', json.dumps({'initMode': 'new', 'maxStandbys': 30 + i}))
    before = [b.records(), c.records()]
    a.patch({'maxStandbys': 40})
    a.ok('init', '--yes')
    assert [b.records(), c.records()] == before
    rec.record('maxStandbys', [x.spec().get('maxStandbys') for x in (a, b, c)])


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_endpoints_list(clusters, rec, backend):
    c = clusters(backend=backend)
    c.ok('init', '--yes')
    live = c.options['store-endpoints']
    r = c.ctl('spec', options={'store-endpoints': f'http://{c.network}.250:1,{live}'}, timeout=90)
    rec.record('dead and live', {'exit': r.rc, 'stderr': r.err.splitlines()}, discrepancy='D-016' if backend == 'consul' else None)
    assert r.rc == (1 if backend == 'consul' else 0)
    r = c.ctl('spec', options={'store-endpoints': live.removeprefix('http://')})
    rec.record('without a scheme', r.summary())
    assert r.rc == 0


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_tls(clusters, rec, backend):
    c, by_address = clusters(backend=backend, tls=True), clusters(backend=backend, tls=True, gate=True)
    c.ok('init', '--yes')
    by_address.ok('init', '--yes', options={'store-skip-tls-verify': 'true'})
    none = {'store-ca-file': None, 'store-cert-file': None, 'store-key': None}
    other = {'store-cert-file': '/certs/other-client.pem', 'store-key': '/certs/other-client.key'}
    cases = [('complete', c, {}, True), ('no client certificate', c, {'store-cert-file': None, 'store-key': None}, False), ('client certificate of another CA', c, other, False),
             ('no CA', c, {'store-ca-file': None}, False), ('another CA', c, {'store-ca-file': '/certs/other-ca.pem'}, False), ('nothing', c, none, False),
             ('no CA, skip', c, {'store-ca-file': None, 'store-skip-tls-verify': 'true'}, True), ('certificate without key', c, {'store-key': None}, False), ('missing file', c, {'store-ca-file': '/nonexistent'}, False),
             ('wrong server name', by_address, {}, False), ('wrong server name, skip', by_address, {'store-skip-tls-verify': 'true'}, True)]
    got = {}
    for name, x, options, accepted in cases:
        r = x.ctl('spec', options=options, timeout=90)
        got[name] = r.rc
        assert (r.rc == 0) is accepted, (name, r.rc, r.err)
    rec.record('exit codes', got)


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_tls_cluster(clusters, rec, backend):
    c = clusters(backend=backend, tls=True)
    c.start()
    rec.record('master', c.status()['cluster']['master_keeper_uid'])


@pytest.mark.parametrize('backend', ['etcdv2', 'etcdv3', 'consul'])
def test_stores_outage(clusters, rec, backend):
    c = clusters(backend=backend, gate=True)
    c.start(keepers=2)
    k = c.keepers[0]
    table(k.sql, 1)
    started = k.sql('SELECT pg_postmaster_start_time()')
    c.gate.close()
    closed = time.monotonic()
    try:
        rec.record('status during the outage', c.ctl('status', timeout=15).rc)
    except subprocess.TimeoutExpired:
        rec.record('status during the outage', 'no answer', discrepancy='D-024')
    assert c.ctl('spec', timeout=30).rc == 1
    time.sleep(max(0, 35 - (time.monotonic() - closed)))
    alive = c.sentinels[0].alive()
    rec.record('sentinel survives the outage', alive, discrepancy=None if alive else 'D-022')
    k.sql('INSERT INTO t VALUES (2)')
    wait(lambda: rows(c.keepers[1].sql) == [1, 2], 20, 'replication without the store')
    assert all(p.alive() for p in (*c.keepers.values(), *c.proxies))
    c.gate.reopen()
    if not alive:
        c.sentinel()
    c.wait_healthy(2, 'keeper0', 120)
    wait(lambda: rows(c.via_proxy) == [1, 2], 60, 'the rows through the proxy')
    assert k.sql('SELECT pg_postmaster_start_time()') == started
    rec.record('after the outage', {'master': 'keeper0', 'rows': rows(c.via_proxy), 'PostgreSQL restarted': False})


def test_stores_kubeconfig(clusters, rec):
    c = clusters(backend='kubernetes', namespace=f'fn-{secrets.token_hex(4)}')
    c.ok('init', '--yes', '{"initMode": "new", "maxStandbys": 21}')
    path, wrong = c.dir / 'contexts', c.dir / 'refused'
    cfg = json.loads(c.kubeconfig.read_text())
    elsewhere = json.loads(json.dumps(cfg['contexts'][0]))
    elsewhere['name'], elsewhere['context']['namespace'] = 'elsewhere', 'default'
    cfg['contexts'].append(elsewhere)
    cfg['current-context'] = 'elsewhere'
    path.write_text(json.dumps(cfg))
    c.write_kubeconfig(wrong, server=f'https://{c.network}.250:1')
    base = [f'--{k}={v}' for k, v in c.options.items()]
    got = {}
    for name, args, env, accepted in [
            ('--kubeconfig, current context', [f'--kubeconfig={path}'], {}, False), ('--kube-context', [f'--kubeconfig={path}', '--kube-context=main'], {}, True),
            ('--kube-namespace', [f'--kubeconfig={path}', f'--kube-namespace={c.namespace}'], {}, True), ('KUBECONFIG', ['--kube-context=main'], {'KUBECONFIG': str(path)}, True),
            ('--kubeconfig over KUBECONFIG', [f'--kubeconfig={path}', '--kube-context=main'], {'KUBECONFIG': str(wrong)}, True), ('unknown context', [f'--kubeconfig={path}', '--kube-context=nosuch'], {}, False),
            ('missing file', ['--kubeconfig=/nonexistent'], {}, False), ('unreachable server', [f'--kubeconfig={wrong}'], {}, False)]:
        r = run(['stolonctl', *base, *args, 'spec'], env=env, timeout=90)
        got[name] = r.rc
        assert (r.rc == 0) is accepted, (name, r.err)
        assert not accepted or r.json()['maxStandbys'] == 21
    rec.record('exit codes', got)
