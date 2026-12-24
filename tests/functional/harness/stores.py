"""Read-only observers of the store records, and a switchable path to a store."""
import base64
import json
import re
import select
import socket
import threading
from urllib.parse import urlparse

import requests
import yaml

TIMEOUT = 10


class Etcd3:
    def __init__(self, url, tls=None):
        self.url, self.s = url, requests.Session()
        if tls:
            self.s.verify, self.s.cert = tls

    def read(self, prefix):
        end = prefix[:-1] + chr(ord(prefix[-1]) + 1)
        b = lambda s: base64.b64encode(s.encode()).decode()
        r = self.s.post(f'{self.url}/v3/kv/range', json={'key': b(prefix), 'range_end': b(end)}, timeout=TIMEOUT)
        r.raise_for_status()
        return {base64.b64decode(kv['key']).decode(): base64.b64decode(kv.get('value', '')).decode() for kv in r.json().get('kvs', [])}


class Etcd2(Etcd3):
    def read(self, prefix):
        r = self.s.get(f'{self.url}/v2/keys/{prefix}', params={'recursive': 'true', 'quorum': 'true'}, timeout=TIMEOUT)
        if r.status_code == 404:
            return {}
        r.raise_for_status()
        out, todo = {}, [r.json()['node']]
        while todo:
            node = todo.pop()
            todo += node.get('nodes', [])
            if not node.get('dir'):
                out[node['key'].lstrip('/')] = node['value']
        return out


class Consul(Etcd3):
    def read(self, prefix):
        r = self.s.get(f'{self.url}/v1/kv/{prefix}', params={'recurse': 'true'}, timeout=TIMEOUT)
        if r.status_code == 404:
            return {}
        r.raise_for_status()
        return {e['Key']: base64.b64decode(e['Value'] or '').decode() for e in r.json()}

    def services(self, name):
        r = self.s.get(f'{self.url}/v1/catalog/service/{name}', timeout=TIMEOUT)
        r.raise_for_status()
        return sorted(({'id': e['ServiceID'], 'name': e['ServiceName'], 'address': e['ServiceAddress'], 'port': e['ServicePort'],
                        'tags': sorted(e['ServiceTags'])} for e in r.json()), key=lambda e: e['id'])

    def checks(self, name):
        r = self.s.get(f'{self.url}/v1/health/checks/{name}', timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()


class Kube:
    """The Kubernetes API with the administrator's client certificate."""

    def __init__(self, kubeconfig, server='https://k3s:6443'):
        cfg = yaml.safe_load(open(kubeconfig))
        user, cluster = cfg['users'][0]['user'], cfg['clusters'][0]['cluster']
        self.server, self.config, self.s = server, cfg, requests.Session()
        cluster['server'] = server
        self.files = {}
        for name, data in (('ca', cluster['certificate-authority-data']), ('cert', user['client-certificate-data']), ('key', user['client-key-data'])):
            self.files[name] = f'/tmp/kube-{name}-{threading.get_native_id()}'
            with open(self.files[name], 'wb') as f:
                f.write(base64.b64decode(data))
        self.s.verify, self.s.cert = self.files['ca'], (self.files['cert'], self.files['key'])

    def call(self, method, path, body=None, ok=(200, 201, 202), **kw):
        headers = {'Content-Type': 'application/strategic-merge-patch+json'} if method == 'PATCH' else {}
        r = self.s.request(method, self.server + path, json=body, headers=headers, timeout=TIMEOUT, **kw)
        if r.status_code not in ok:
            raise AssertionError(f'{method} {path}: {r.status_code} {r.text[:300]}')
        return r

    def get(self, path, ok=(200,)):
        r = self.call('GET', path, ok=ok)
        return r.json() if r.status_code == 200 else None


class Gate:
    """A TCP path to a store that a case can close and open."""

    def __init__(self, address, target):
        u = urlparse(target)
        self.address, self.target, self.open, self.pairs, self.lock = address, (u.hostname, u.port), True, set(), threading.Lock()
        self.url = f'{u.scheme}://{address[0]}:{address[1]}'
        self._listen()

    def _listen(self):
        self.listener = socket.create_server(self.address, backlog=128)
        threading.Thread(target=self._accept, args=(self.listener,), daemon=True).start()

    def _accept(self, listener):
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=self._pump, args=(client,), daemon=True).start()

    def _pump(self, client):
        try:
            server = socket.create_connection(self.target, timeout=10)
        except OSError:
            client.close()
            return
        pair = (client, server)
        with self.lock:
            self.pairs.add(pair)
        try:
            while self.open:
                for s in select.select(pair, [], [], 1)[0]:
                    data = s.recv(65536)
                    if not data:
                        return
                    (server if s is client else client).sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            with self.lock:
                self.pairs.discard(pair)
            for s in pair:
                s.close()

    def close(self):
        self.open = False
        try:
            self.listener.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.listener.close()
        with self.lock:
            pairs = list(self.pairs)
        for pair in pairs:
            for s in pair:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def reopen(self):
        self.open = True
        self._listen()


def parse(records, prefix):
    """{relative key: parsed JSON or text} of the records under prefix."""
    out = {}
    for key, value in records.items():
        name = re.sub(r'^(sentinel-leader)/[0-9a-f]{16}$', r'\1/<lease>', key[len(prefix):].lstrip('/'))
        try:
            out[name] = json.loads(value)
        except ValueError:
            out[name] = value
    return out
