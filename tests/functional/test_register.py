"""Family I: stolonctl register against Consul."""
import signal
import time

import pytest
import requests

from .harness import stores
from .harness.cluster import Process, reasons, wait

pytestmark = [pytest.mark.needs_offline]


@pytest.fixture
def consul(target):
    c = stores.Consul(target.stores['consul'])
    seen = []
    yield lambda name: seen.append(name) or c.services(name)
    for name in set(seen):
        for s in c.services(name):
            requests.put(f"{target.stores['consul']}/v1/agent/service/deregister/{s['id']}", timeout=10)


def register(cluster, target, *args, endpoint=None, options=None):
    flags = [f'--{k}={v}' for k, v in {**cluster.options, **(options or {})}.items() if v is not None]
    p = Process('register', ['stolonctl', 'register', *flags, f"--register-endpoints={endpoint or target.stores['consul']}", '--sleep-interval=1', *args], {}, cluster.dir / f'register{len(cluster.others)}.log')
    cluster.others.append(p)
    return p


def test_register_standby(cluster, rec, target, consul):
    cluster.start(keepers=2, proxies=0)
    cluster.name_uids()
    register(cluster, target, '--debug')
    got = wait(lambda: consul(cluster.name), 40, 'an entry')
    time.sleep(3)
    assert consul(cluster.name) == got
    rec.record('services', got)
    standby = next(d for d in cluster.clusterdata()['dbs'].values() if d['spec']['role'] == 'standby')
    assert [(s['id'], s['address'], s['port'], s['tags']) for s in got] == [(standby['uid'], cluster.keepers[1].address, cluster.keepers[1].port, ['slave'])]
    check = [{k: c[k] for k in ('Name', 'Type', 'ServiceName')} for c in stores.Consul(target.stores['consul']).checks(cluster.name)]
    rec.record('checks', check)


def test_register_master_and_tags(cluster, rec, target, consul):
    cluster.start(keepers=2, proxies=0)
    cluster.name_uids()
    register(cluster, target, '--register-master', '--tag-master-as=primary,write', '--tag-slave-as=replica,read')
    wait(lambda: len(consul(cluster.name)) == 2, 40, 'two entries')
    got = {s['address']: s['tags'] for s in consul(cluster.name)}
    rec.record('tags', got)
    assert got == {cluster.keepers[0].address: ['primary', 'write'], cluster.keepers[1].address: ['read', 'replica']}


def test_register_follows_change(cluster, rec, target, consul):
    cluster.start(keepers=2, proxies=0)
    register(cluster, target, '--register-master')
    tags = lambda: {s['address']: s['tags'] for s in consul(cluster.name)}
    first, second = cluster.keepers[0], cluster.keepers[1]
    wait(lambda: tags() == {first.address: ['master'], second.address: ['slave']}, 40, 'two entries')
    first.crash()
    cluster.wait_healthy(1, 'keeper1')
    wait(lambda: tags() == {second.address: ['master']}, 40, 'the new master only')
    rec.record('after the failure', tags())
    cluster.keeper(0)
    cluster.wait_healthy(2, 'keeper1')
    wait(lambda: tags() == {first.address: ['slave'], second.address: ['master']}, 40, 'both entries')
    rec.record('after the return', tags())


@pytest.mark.parametrize('sig', ['SIGTERM', 'SIGINT'])
def test_register_ends(cluster, rec, target, consul, sig):
    cluster.start(keepers=2, proxies=0)
    p = register(cluster, target)
    wait(lambda: len(consul(cluster.name)) == 1, 40, 'an entry')
    rec.record('exit', p.end(getattr(signal, sig)))
    time.sleep(3)
    rec.record('entries left in the catalog', len(consul(cluster.name)), discrepancy='D-017')
    assert p.p.returncode == 0


@pytest.mark.parametrize('problem', ['backend', 'log-level', 'cluster-name', 'endpoint'])
def test_register_rejects(cluster, rec, target, problem):
    args, options, endpoint, text = {'backend': (['--register-backend=etcd'], {}, None, 'unknown register backend: "etcd"'), 'log-level': (['--log-level=loud'], {}, None, 'invalid log level: loud'),
                                     'cluster-name': ([], {'cluster-name': None}, None, 'cluster name required'), 'endpoint': ([], {}, 'http://a:1,https://b:2', None)}[problem]
    p = register(cluster, target, *args, options=options, endpoint=endpoint)
    rc = wait(lambda: p.p.poll() is not None and [p.p.returncode], 30, 'register to refuse')[0]
    rec.record('refusal', {'exit': rc, 'stderr': reasons(p.text())})
    assert rc == 1 and (text is None or text in p.text())


def test_register_tls(cluster, rec, target):
    cluster.start(keepers=2, proxies=0)
    url = target.stores['consul-tls']
    observer = stores.Consul(url, ('/certs/ca.pem', ('/certs/client.pem', '/certs/client.key')))
    client = ['--register-cert-file=/certs/client.pem', '--register-key=/certs/client.key']
    p = register(cluster, target, endpoint=url)
    wait(lambda: 'unable to get info about existing services' in p.text(), 30, 'the refusal')
    rec.record('without certificates', {'running': p.alive(), 'entries': len(observer.services(cluster.name))})
    assert observer.services(cluster.name) == []
    for name, args in (('certificates', ['--register-ca-file=/certs/ca.pem', *client]), ('skip verification', ['--register-skip-tls-verify', *client])):
        p = register(cluster, target, *args, endpoint=url)
        wait(lambda: len(observer.services(cluster.name)) == 1, 30, f'an entry with {name}')
        assert p.end() == 0
        for s in observer.services(cluster.name):
            assert observer.s.put(f"{url}/v1/agent/service/deregister/{s['id']}", timeout=10).status_code == 200
        rec.record(name, 'registered')


@pytest.mark.parametrize('lost', ['consul', 'store'])
def test_register_unreachable(clusters, rec, target, consul, lost):
    """Register keeps running without Consul or without the store, and goes on when it returns."""
    cluster = clusters(gate=lost == 'store')
    cluster.start(keepers=2, proxies=0)
    gate = cluster.gate or stores.Gate((f'{cluster.network}.202', 8500), target.stores['consul'])
    entries = lambda: [s['address'] for s in consul(cluster.name)]
    standby = [cluster.keepers[1].address]
    try:
        if lost == 'consul':
            gate.close()
        p = register(cluster, target, endpoint=gate.url if lost == 'consul' else None)
        if lost == 'store':
            wait(lambda: entries() == standby, 40, 'an entry')
            gate.close()
        reason = 'unable to get info about existing services' if lost == 'consul' else 'cannot get cluster data'
        size = len(p.text()) if lost == 'store' else 0
        wait(lambda: reason in p.text()[size:], 40, 'the reason')
        rec.record('during the outage', {'running': p.alive(), 'entries': len(entries())})
        assert p.alive()
        gate.reopen()
        if lost == 'store':  # a change after the outage shows that register works again
            cluster.wait_healthy(2, 'keeper0', 120)
            cluster.keepers[1].crash()
        wait(lambda: entries() == ([] if lost == 'store' else standby), 60, 'the entries to follow the cluster')
        rec.record('after the outage', {'running': p.alive(), 'entries': len(entries())})
        assert p.end() == 0
    finally:
        if gate is not cluster.gate and gate.open:
            gate.close()


@pytest.mark.parametrize('problem', ['interval', 'boolean', 'certificate'])
def test_register_malformed_options(cluster, rec, target, problem):
    args = {'interval': ['--sleep-interval=x'], 'boolean': ['--register-master=maybe'], 'certificate': ['--register-ca-file=/nonexistent']}[problem]
    p = register(cluster, target, *args, endpoint=target.stores['consul-tls'])
    rc = wait(lambda: p.p.poll() is not None and [p.p.returncode], 30, 'register to refuse')[0]
    rec.record('refusal', {'exit': rc, 'stderr': [x for x in reasons(p.text()) if 'rror' in x or 'nonexistent' in x or 'invalid' in x][:1]})
    assert rc == 1
