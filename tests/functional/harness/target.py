"""The implementation under test, read from tests/targets/<TARGET>.toml."""
import os
import pathlib
import tomllib

from . import stores


class Target:
    def __init__(self, name=None):
        self.name = name or os.environ.get('TARGET', 'local')
        root = pathlib.Path(__file__).resolve().parents[2]
        path = next(p for d in ('targets', 'functional/private/targets') if (p := root / d / f'{self.name}.toml').exists())
        self.config = tomllib.loads(path.read_text())
        self.kind = self.config['kind']
        self.stores = self.config.get('stores', {})
        self._kube = None

    def kube(self):
        if self._kube is None:
            self._kube = stores.Kube(self.stores['kubeconfig'])
        return self._kube
