"""Cluster topologies as processes: every case gets its own addresses, data directories and cluster name."""
import json
import os
import pathlib
import re
import secrets
import shutil
import signal
import subprocess
import time

import pg8000.native
import requests
from prometheus_client.parser import text_string_to_metric_families

from . import record, stores

DATA = pathlib.Path(os.environ.get('FUNC_DATA', '/data'))
SU, SU_PASSWORD, REPL, REPL_PASSWORD = 'stolon', 'su-secret', 'repluser', 'repl-secret'
# Short timers, so that a failover case ends in seconds.
FAST = {'sleepInterval': '1s', 'requestTimeout': '5s', 'failInterval': '5s', 'proxyCheckInterval': '1s', 'proxyTimeout': '4s'}
PG_BIN = '/usr/lib/postgresql/12/bin'
PREFIX = {'stolonctl': 'STOLONCTL_', 'stolon-keeper': 'STKEEPER_', 'stolon-sentinel': 'STSENTINEL_', 'stolon-proxy': 'STPROXY_'}
_networks = iter(range(1, 65000))
# A background shell ignores SIGINT and children inherit that; a handler here gives them the default disposition.
signal.signal(signal.SIGINT, signal.default_int_handler)


def wait(check, timeout=90, what='condition', interval=0.25):
    """Poll until check() returns a true value; an AssertionError or a connection error counts as not yet."""
    end, last = time.monotonic() + timeout, None
    while True:
        try:
            last = check()
            if last:
                return last
        except (AssertionError, OSError, KeyError, requests.RequestException, pg8000.Error) as e:
            last = f'{type(e).__name__}: {e}'
        if time.monotonic() > end:
            raise AssertionError(f'{what}: not reached in {timeout} s; last: {str(last)[:600]}')
        time.sleep(interval)


def variables(prefix, options):
    out = {}
    for k, v in options.items():
        if v is not None:
            out[prefix + k.upper().replace('-', '_')] = {True: 'true', False: 'false'}.get(v, str(v))
    return out


def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ST', 'POD_', 'KUBECONFIG', 'PG'))}
    env['PATH'] = f'/usr/local/bin:/usr/bin:/bin:{PG_BIN}'
    return env


class Result:
    def __init__(self, args, rc, out, err):
        self.args, self.rc, self.out, self.err = args, rc, out, err

    def json(self):
        return json.loads(self.out)

    def summary(self):
        """Exit code, stdout and stderr lines; log lines keep their message only."""
        return {'exit': self.rc, 'stdout': self.out.splitlines(), 'stderr': reasons(self.err)}


# What follows these prefixes is the text of a library or of the operating system, not of stolon.
LIBRARY = re.compile(r'(failed to unmarshal cluster spec|failed to patch cluster spec|invalid cluster data|cannot read file|cannot parse provided initial cluster config|'
                     r'cannot read provided initial cluster config file|invalid value ".*?" for \w+|invalid argument ".*?" for "[^"]+" flag|cannot read pg \w+(?: user)? password|'
                     r'cannot create store tls config|metrics http server error|cannot get cluster data(?=: (?!nil|unsupported|clusterdata)))(: .+)$')


def reasons(text):
    """stderr as recorded: library text is replaced by <detail>, and a crash by its first line."""
    lines = messages(text)
    if lines and lines[0].startswith('panic:'):
        return [lines[0], '<stack trace>']
    return [LIBRARY.sub(r'\1: <detail>', x) for x in lines]


def messages(text):
    """The lines of stderr; a structured log line is reduced to its level and message."""
    out = []
    for line in text.splitlines():
        if line.startswith('{"level":'):  # a log line of the etcd client library
            continue
        m = re.match(r'^\d{4}-\d\d-\d\dT\S+\t(\w+)\t\S+?:\d+\t(.*)$', line)
        out.append(f'{m.group(1)}: {m.group(2)}' if m else line)
    return out


def run(args, input=None, env=None, timeout=60, stdin=None):
    kw = {'input': input} if input is not None else {'stdin': stdin or subprocess.DEVNULL}
    p = subprocess.run(args, capture_output=True, text=True, env={**clean_env(), **(env or {})}, timeout=timeout, **kw)
    return Result(args, p.returncode, p.stdout, p.stderr)


class Process:
    def __init__(self, name, args, env, log):
        self.name, self.args, self.log = name, args, log
        with open(log, 'ab') as f:
            self.p = subprocess.Popen(args, env={**clean_env(), **env}, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)

    def alive(self):
        return self.p.poll() is None

    def send(self, sig):
        if self.alive():
            self.p.send_signal(sig)

    def end(self, sig=signal.SIGTERM, timeout=40):
        self.send(sig)
        try:
            return self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait(10)
            raise AssertionError(f'{self.name} did not end within {timeout} s after {signal.Signals(sig).name}')

    def text(self):
        return pathlib.Path(self.log).read_text(errors='replace')


class Keeper(Process):
    uid = data = address = port = metrics = None

    def postmaster(self):
        try:
            return int((self.data / 'postgres/postmaster.pid').read_text().split()[0])
        except (OSError, IndexError, ValueError):
            return None

    def end(self, sig=signal.SIGTERM, timeout=75):
        """End between two passes of the keeper's loop: a pass that overlaps the shutdown starts PostgreSQL again (D-023)."""
        size, until = len(self.text()), time.monotonic() + 4
        while time.monotonic() < until and 'postgres hba entries not changed' not in self.text()[size:]:
            time.sleep(0.05)
        return super().end(sig, timeout)

    def crash(self):
        """The keeper and its PostgreSQL disappear at once, as on a lost machine."""
        self.p.kill()
        self.p.wait(10)
        self.kill_postgres()

    def kill_postgres(self, sig=signal.SIGKILL):
        pid = self.postmaster()
        if pid:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                return
            wait(lambda: not pathlib.Path(f'/proc/{pid}').exists(), 20, 'PostgreSQL to end')

    def freeze(self, sig):
        """SIGSTOP or SIGCONT to the keeper and to every process of its PostgreSQL."""
        self.send(sig)
        self.freeze_postgres(sig)

    def freeze_postgres(self, sig):
        """SIGSTOP or SIGCONT to every process of the keeper's PostgreSQL."""
        pid = self.postmaster()
        children = subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True).stdout.split()
        for p in (pid, *map(int, children)):
            try:
                os.kill(p, sig)
            except ProcessLookupError:
                pass

    def sql(self, query, user=SU, password=SU_PASSWORD, database='postgres', **kw):
        return sql(self.address, self.port, query, user, password, database, **kw)


def connect(host, port, user=SU, password=SU_PASSWORD, database='postgres', timeout=8, **kw):
    try:
        return pg8000.native.Connection(user, host=host, port=int(port), password=password, database=database, timeout=timeout, **kw)
    except pg8000.Error as e:
        raise ConnectionError(str(e)) from e


def sql(host, port, query, user=SU, password=SU_PASSWORD, database='postgres', timeout=8, **kw):
    c = connect(host, port, user, password, database, timeout, **kw)
    try:
        return c.run(query)
    finally:
        try:
            c.close()
        except (pg8000.Error, OSError):
            pass


class Cluster:
    """One stolon cluster: its options, its processes and its store records."""

    def __init__(self, target, rec, label, backend='etcdv3', prefix=None, name=None, tls=False, gate=False, namespace=None):
        self.target, self.rec, self.backend, self.prefix = target, rec, backend, prefix
        worker = int(re.sub(r'\D', '', os.environ.get('PYTEST_XDIST_WORKER', '0')) or 0)
        n = next(_networks)
        self.network = f'127.{10 + worker}.{n % 250 + 1}'
        self.ports = 20000 + worker * 2500 + n * 10 % 2500  # PostgreSQL sockets share /tmp, so ports differ across clusters
        self.name = name or f'fn-{secrets.token_hex(4)}'
        self.dir = DATA / f'{label[:40]}-{self.name}-{worker}.{n}'
        self.dir.mkdir(parents=True)
        self.keepers, self.sentinels, self.proxies, self.others, self.specified = {}, [], [], [], {}
        self.kind = {'etcd': 'etcdv2'}.get(backend, backend)
        self.options = {'cluster-name': self.name, 'store-backend': backend}
        rec.name(self.name, '<cluster>')
        rec.name(str(self.dir), '<dir>')
        self.gate = self.observer = None
        if self.kind == 'kubernetes':
            self.options['kube-resource-kind'] = 'configmap'
            self.namespace, self.own_namespace = namespace or 'default', bool(namespace)
            self.kube = self.observer = target.kube()
            if namespace:
                self.kube.call('POST', '/api/v1/namespaces', {'metadata': {'name': namespace}})
                rec.name(namespace, '<namespace>')
            self.kubeconfig = self.dir / 'kubeconfig'
            self.write_kubeconfig(self.kubeconfig)
        else:
            endpoint = target.stores[self.kind + ('-tls' if tls else '')]
            certs = ('/certs/ca.pem', ('/certs/client.pem', '/certs/client.key')) if tls else None
            self.observer = {'etcdv2': stores.Etcd2, 'etcdv3': stores.Etcd3, 'consul': stores.Consul}[self.kind](endpoint, certs)
            if gate:
                self.gate = stores.Gate((f'{self.network}.200', 2379), endpoint)
                endpoint = self.gate.url
            self.options['store-endpoints'] = endpoint
            if tls:
                self.options.update({'store-ca-file': '/certs/ca.pem', 'store-cert-file': '/certs/client.pem', 'store-key': '/certs/client.key'})
        if prefix:
            self.options['store-prefix'] = prefix

    def write_kubeconfig(self, path, namespace=None, context='main', server=None):
        cfg = json.loads(json.dumps(self.kube.config))
        cfg['contexts'] = [{'name': context, 'context': {'cluster': cfg['clusters'][0]['name'], 'user': cfg['users'][0]['name'], 'namespace': namespace or self.namespace}}]
        cfg['current-context'] = context
        if server:
            cfg['clusters'][0]['cluster']['server'] = server
        path.write_text(json.dumps(cfg))

    # Processes

    def env(self, component, options, pod=True):
        env = variables(PREFIX[component], options)
        if self.kind == 'kubernetes':
            env['KUBECONFIG'] = str(self.kubeconfig)
        return env

    def pod(self, component, name):
        """The pod object whose annotation carries a component's status; it is never scheduled."""
        body = {'apiVersion': 'v1', 'kind': 'Pod',
                'metadata': {'name': name, 'labels': {'component': component, 'stolon-cluster': self.name}},
                'spec': {'schedulerName': 'none', 'terminationGracePeriodSeconds': 0, 'containers': [{'name': 'c', 'image': 'none'}]}}
        self.kube.call('POST', f'/api/v1/namespaces/{self.namespace}/pods', body, ok=(201, 409))
        return {'POD_NAME': name}

    def ctl(self, *args, input=None, env=None, options=None, timeout=60):
        """Run stolonctl with this cluster's options as flags."""
        flags = [f'--{k}={v}' for k, v in {**self.options, **(options or {})}.items() if v is not None]
        e = dict(env or {})
        if self.kind == 'kubernetes':
            e.setdefault('KUBECONFIG', str(self.kubeconfig))
        return run(['stolonctl', *flags, *args], input=input, env=e, timeout=timeout)

    def ok(self, *args, **kw):
        r = self.ctl(*args, **kw)
        assert r.rc == 0, f'{r.args} exited {r.rc}: {r.err[-800:]}'
        return r

    def init(self, spec=None, fast=True):
        s = {**(FAST if fast else {}), 'initMode': 'new', **(spec or {})}
        self.specified = s
        self.ok('init', '--yes', json.dumps(s))
        return s

    def patch(self, spec):
        self.ok('update', '--patch', json.dumps(spec))

    def keeper(self, i=0, wait_ready=False, options=None, uid=None, env=None, args=(), data=None, port=None, address=None):
        uid = uid if uid is not None else f'keeper{i}'
        address, port = address or f'{self.network}.{10 + i}', port or self.ports + i
        data = data or self.dir / f'data{i}'
        metrics = f'{self.network}.{10 + i}:18080'
        opts = {**self.options, 'uid': uid or None, 'data-dir': data, 'pg-listen-address': address, 'pg-port': port, 'pg-bin-path': PG_BIN,
                'pg-su-username': SU, 'pg-su-password': SU_PASSWORD, 'pg-repl-username': REPL, 'pg-repl-password': REPL_PASSWORD,
                'metrics-listen-address': metrics, **(options or {})}
        e = {**self.env('stolon-keeper', opts), **(env or {})}
        if self.kind == 'kubernetes' and 'POD_NAME' not in e:
            e.update(self.pod('stolon-keeper', f'{self.name}-keeper-{i}'))
        k = Keeper(f'keeper{i}', ['stolon-keeper', *args], e, self.dir / f'keeper{i}.log')
        k.uid, k.data, k.address, k.port, k.metrics, k.index = uid, pathlib.Path(data), address, port, metrics, i
        self.rec.name(f'{address}:{port}', f'<address:{k.name}>:<port>')
        self.rec.name(address, f'<address:{k.name}>')
        self.rec.name(str(port), '<port>')
        self.keepers[i] = k
        if wait_ready:
            self.wait_healthy()
        return k

    def sentinel(self, options=None, env=None, args=()):
        i = len(self.sentinels)
        metrics = f'{self.network}.{100 + i}:18080'
        e = {**self.env('stolon-sentinel', {**self.options, 'metrics-listen-address': metrics, **(options or {})}), **(env or {})}
        if self.kind == 'kubernetes' and 'POD_NAME' not in e:
            e.update(self.pod('stolon-sentinel', f'{self.name}-sentinel-{i}'))
        s = Process(f'sentinel{i}', ['stolon-sentinel', *args], e, self.dir / f'sentinel{i}.log')
        s.metrics = metrics
        self.sentinels.append(s)
        return s

    def proxy(self, options=None, env=None, args=()):
        i = len(self.proxies)
        address = f'{self.network}.{150 + i}'
        opts = {**self.options, 'listen-address': address, 'port': 5432, 'metrics-listen-address': f'{address}:18080', **(options or {})}
        e = {**self.env('stolon-proxy', opts), **(env or {})}
        if self.kind == 'kubernetes' and 'POD_NAME' not in e:
            e.update(self.pod('stolon-proxy', f'{self.name}-proxy-{i}'))
        p = Process(f'proxy{i}', ['stolon-proxy', *args], e, self.dir / f'proxy{i}.log')
        p.address, p.port, p.metrics = address, 5432, f'{address}:18080'
        self.rec.name(address, f'<address:proxy{i}>')
        self.proxies.append(p)
        return p

    def start(self, keepers=1, sentinels=1, proxies=1, spec=None, fast=True, **keeper_kw):
        """Initialize the cluster and start it; keeper0 is the master."""
        self.init(spec, fast)
        for _ in range(sentinels):
            self.sentinel()
        self.keeper(0, **keeper_kw)
        self.wait_healthy(1, 'keeper0')
        for i in range(1, keepers):
            self.keeper(i, **keeper_kw)
        for _ in range(proxies):
            self.proxy()
        if keepers > 1:
            self.wait_healthy(keepers, 'keeper0')
            self.wait_streaming(keepers - 1)
        if proxies:
            wait(lambda: self.via_proxy('SELECT 1') == [[1]], what='a session through the proxy')
        return self

    def stop(self):
        if self.gate and not self.gate.open:
            self.gate.reopen()
        everything = [*self.others, *self.sentinels, *self.proxies, *self.keepers.values()]
        for p in everything:
            p.send(signal.SIGCONT)
            p.send(signal.SIGTERM)
        end = time.monotonic() + 25
        for p in everything:
            try:
                p.p.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                p.p.kill()
                p.p.wait(10)
        for k in self.keepers.values():
            try:
                k.kill_postgres()
            except (AssertionError, OSError):
                pass
        if self.gate:
            self.gate.close()
        if self.kind == 'kubernetes':
            base = f'/api/v1/namespaces/{self.namespace}'
            self.kube.call('DELETE', f'{base}/pods', ok=(200, 404), params={'labelSelector': f'stolon-cluster={self.name}'})
            self.kube.call('DELETE', f'{base}/configmaps/stolon-cluster-{self.name}', ok=(200, 404))
            if self.own_namespace:
                self.kube.call('DELETE', f'/api/v1/namespaces/{self.namespace}', ok=(200, 202, 404, 409))

    def remove(self, keep_logs=None):
        if keep_logs:
            keep_logs.mkdir(parents=True, exist_ok=True)
            for log in self.dir.glob('*.log'):
                shutil.copy(log, keep_logs / f'{self.name}-{log.name}')
        shutil.rmtree(self.dir, ignore_errors=True)

    # Observations

    def clusterdata(self):
        return self.ok('clusterdata', 'read').json()

    def spec(self):
        return self.ok('spec').json()

    def status(self):
        return self.ok('status', '--format', 'json').json()

    def name_uids(self, cd=None):
        """Register the generated UIDs of this cluster with the recorder."""
        cd = cd or self.clusterdata()
        self.rec.uid(cd['cluster']['uid'], '<cluster-uid>')
        for uid, db in (cd.get('dbs') or {}).items():
            self.rec.uid(uid, f"<db:{db['spec']['keeperUID']}>")
        st = self.status()
        for i, s in enumerate(st['sentinels']):
            self.rec.uid(s['uid'], '<sentinel:leader>' if s['leader'] else f'<sentinel:{i}>')
        for i, p in enumerate(st['proxies']):
            self.rec.uid(p['uid'], f'<proxy:{i}>')
        return cd

    def consistent(self):
        """Status and clusterdata of one moment, with their relationships checked."""
        def once():
            cd, st = self.clusterdata(), self.status()
            record.check_status(st, cd)
            return st, cd
        return wait(once, 20, 'status and clusterdata to agree')

    def wait_healthy(self, n=1, master=None, timeout=90):
        def check():
            st = self.status()
            healthy = [k for k in st['keepers'] if k['healthy'] and k['pg_healthy'] and k['pg_wanted_generation'] == k['pg_current_generation']]
            uid = st['cluster']['master_keeper_uid']
            assert len(healthy) >= n and uid and (master is None or uid == master) and uid in [k['uid'] for k in healthy], json.dumps(st)
            return st
        try:
            return wait(check, timeout, f'{n} healthy keepers, master {master or "any"}')
        except AssertionError as e:
            raise AssertionError(f'{e}\n{self.tail()}') from None

    def master(self):
        uid = self.status()['cluster']['master_keeper_uid']
        return next(k for k in self.keepers.values() if k.uid == uid)

    def wait_streaming(self, n, timeout=60):
        return wait(lambda: len(self.master().sql("SELECT 1 FROM pg_stat_replication WHERE state = 'streaming' AND application_name LIKE 'stolon_%'")) >= n,
                    timeout, f'{n} streaming standbys')

    def served_by(self, i=0):
        """The keeper that answers a session through proxy i."""
        port = self.via_proxy('SHOW port', i)[0][0]
        return next(k.name for k in self.keepers.values() if str(k.port) == port)

    def via_proxy(self, query, i=0, **kw):
        p = self.proxies[i]
        return sql(p.address, p.port, query, **kw)

    def configmap(self):
        return self.kube.get(f'/api/v1/namespaces/{self.namespace}/configmaps/stolon-cluster-{self.name}', ok=(200, 404))

    def pods(self):
        q = f'/api/v1/namespaces/{self.namespace}/pods?labelSelector=stolon-cluster%3D{self.name}'
        return sorted(self.kube.get(q)['items'], key=lambda p: p['metadata']['name'])

    def records(self):
        """The store records in one layout: Kubernetes annotations appear under the keys the other stores use."""
        if self.kind == 'kubernetes':
            notes = ((self.configmap() or {}).get('metadata') or {}).get('annotations') or {}
            out = {key: json.loads(notes[a]) for key, a in (('clusterdata', 'stolon-clusterdata'), ('sentinel-leader', 'control-plane.alpha.kubernetes.io/leader')) if a in notes}
            for p in self.pods():
                status = (p['metadata'].get('annotations') or {}).get('stolon-status')
                if status:
                    info = json.loads(status)
                    out[{'stolon-proxy': 'proxies'}.get(p['metadata']['labels']['component'], p['metadata']['labels']['component'].removeprefix('stolon-') + 's') + '/info/' + (info.get('UID') or info['uid'])] = info
            return out
        prefix = f"{self.prefix or 'stolon/cluster'}/{self.name}"
        return stores.parse(self.observer.read(prefix + '/'), prefix)

    def tail(self, lines=12):
        out = []
        for log in sorted(self.dir.glob('*.log')):
            out += [f'--- {log.name}', *log.read_text(errors='replace').splitlines()[-lines:]]
        return '\n'.join(x[:400] for x in out)


def metrics(address):
    """{family: {'type', 'help', 'samples': [(labels, value)]}} of the stolon_ families served at address."""
    r = requests.get(f'http://{address}/metrics', timeout=8)
    assert r.status_code == 200, r.status_code
    return {f.name: {'type': f.type, 'help': f.documentation, 'samples': [(dict(s.labels), s.value) for s in f.samples]}
            for f in text_string_to_metric_families(r.text) if f.name.startswith('stolon_')}


def gauge(address, family, **labels):
    return next((v for ls, v in metrics(address)[family]['samples'] if ls == labels), None)
