import os
import pathlib
import re

import pytest

from .harness.cluster import Cluster
from .harness.record import ROOT, Recorder
from .harness.target import Target

LOGS = pathlib.Path(os.environ.get('RESULTS_DIR', ROOT / 'tests/results')) / 'logs'


@pytest.fixture(scope='session')
def target():
    return Target()


def pytest_make_parametrize_id(val):
    """Ids without spaces: a test runner that lists node ids one per line can use them."""
    return re.sub(r'[^\w.-]+', '_', val) if isinstance(val, str) else None


def pytest_collection_modifyitems(items):
    kind = Target().kind
    for item in items:
        live = item.path.name == 'test_live.py'
        if kind == 'local' and live:
            item.add_marker(pytest.mark.skip(reason='needs a running cluster: select an attached target with TARGET='))
        if kind != 'local' and not live:
            item.add_marker(pytest.mark.skip(reason='needs the local stack: the case starts and stops its own components'))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if call.when == 'call':
        item.outcome_of_call = report.outcome


@pytest.fixture
def rec(request, target):
    """The recorder of this case; its result file is written whatever the outcome."""
    r = Recorder(request.function.__name__.removeprefix('test_'), getattr(getattr(request.node, 'callspec', None), 'id', ''), target.name)
    yield r
    r.outcome = getattr(request.node, 'outcome_of_call', 'failed')
    r.write()


@pytest.fixture
def clusters(request, target, rec):
    """A factory of clusters that end with the case. The logs of a failed case are kept."""
    made = []

    def make(**kw):
        c = Cluster(target, rec, rec.case, **kw)
        made.append(c)
        return c
    yield make
    failed = getattr(request.node, 'outcome_of_call', 'failed') == 'failed'
    for c in reversed(made):
        c.stop()
        c.remove(LOGS / rec.case if failed else None)


@pytest.fixture
def cluster(clusters):
    return clusters()
