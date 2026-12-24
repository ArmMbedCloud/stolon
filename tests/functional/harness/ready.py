"""Wait until every store of the stack answers its health request."""
import requests

from .cluster import wait
from .target import Target


def main():
    t = Target()
    tls = {'verify': '/certs/ca.pem', 'cert': ('/certs/client.pem', '/certs/client.key')}
    ok = lambda url, text='', **kw: (lambda r: r.status_code == 200 and text in r.text)(requests.get(url, timeout=5, **kw))
    checks = {
        'etcd': lambda: ok(t.stores['etcdv3'] + '/health', 'true') and ok(t.stores['etcdv2'] + '/v2/keys/'),
        'etcd with TLS': lambda: ok(t.stores['etcdv3-tls'] + '/health', 'true', **tls),
        'Consul': lambda: ok(t.stores['consul'] + '/v1/status/leader', ':'),
        'Consul with TLS': lambda: ok(t.stores['consul-tls'] + '/v1/status/leader', ':', **tls),
        'S3': lambda: requests.get(t.stores['s3'], timeout=5).status_code in (200, 403),
        'Kubernetes': lambda: t.kube().call('GET', '/readyz').text == 'ok' and t.kube().get('/api/v1/namespaces/default/serviceaccounts/default')
        and any(c['type'] == 'Ready' and c['status'] == 'True' for n in t.kube().get('/api/v1/nodes')['items'] for c in n['status']['conditions']),
    }
    for name, check in checks.items():
        wait(check, 180, name, 1)
        print(f'{name}: ready')


if __name__ == '__main__':
    main()
