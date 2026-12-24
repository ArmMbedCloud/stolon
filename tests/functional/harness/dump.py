"""Print what a running cluster serves: `metrics` (all components) or `defaults` (spec --defaults)."""
import sys

import requests

from .cluster import Cluster
from .record import Recorder
from .target import Target


def main(what):
    c = Cluster(Target(), Recorder('dump', '', 'local'), 'dump')
    try:
        if what == 'defaults':
            c.init()
            print(c.ok('spec', '--defaults').out)
        else:
            c.start()
            for p in (c.keepers[0], c.sentinels[0], c.proxies[0]):
                print(requests.get(f'http://{p.metrics}/metrics', timeout=8).text)
    finally:
        c.stop()
        c.remove()


if __name__ == '__main__':
    main(sys.argv[1])
