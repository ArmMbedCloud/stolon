"""The harness itself: the smoke cases that prove the stack, the recorder and the normalizer."""
import copy

import pytest

from .harness import cluster as h
from .harness.record import NormalizationError, Recorder, check_status

pytestmark = [pytest.mark.needs_offline]


def test_harness_version(rec):
    r = h.run(['stolonctl', 'version'])
    rec.record('version', r.summary())
    assert (r.rc, r.out) == (0, 'stolonctl version v0.16.0\n')


def test_harness_lifecycle(cluster, rec):
    cluster.start()
    cluster.name_uids()
    st, _ = cluster.consistent()
    rec.record('status', st)
    assert st['cluster']['master_keeper_uid'] == 'keeper0' and st['keepers'][0]['healthy']
    assert cluster.via_proxy('SELECT 1') == [[1]]
    for component, p in (('keeper', cluster.keepers[0]), ('sentinel', cluster.sentinels[0]), ('proxy', cluster.proxies[0])):
        assert h.gauge(p.metrics, 'stolon_cluster_identifier', cluster_name=cluster.name, component=component) == 1


def test_harness_normalizer(cluster, rec):
    cluster.start(proxies=0)
    st, cd = cluster.consistent()
    fresh = lambda: Recorder('x', '', 'local')
    wrong = copy.deepcopy(st)
    wrong['cluster']['master_keeper_uid'] = 'keeper9'
    with pytest.raises(NormalizationError):
        check_status(wrong, cd)
    wrong = copy.deepcopy(st)
    wrong['cluster']['master_db_uid'] = '00000000'
    with pytest.raises(NormalizationError):
        check_status(wrong, cd)
    for value in ({'changeTime': '24/12/2026 07:00'}, {'changeTime': 1766560000}, {'generation': '1'}, {'generation': -1},
                  {'systemdID': 'abc'}, {'xLogPos': -4}, {'uid': 'deadbeef'}):
        with pytest.raises(NormalizationError):
            fresh().record('value', value)
    with pytest.raises(NormalizationError):
        fresh().uid('not-a-uid', '<x>')
    accepted = fresh()
    accepted.uid('deadbeef', '<db:keeper0>')
    accepted.record('value', {'changeTime': '2026-12-24T07:00:00.123456789Z', 'uid': 'deadbeef', 'generation': 3, 'systemdID': '7331234567890123456'})
    assert accepted.observations['value']['value'] == {'changeTime': '<time>', 'uid': '<db:keeper0>', 'generation': '<generation>', 'systemdID': '<system-id>'}
    rec.record('refused', 'wrong relationships, times, generations, identifiers and unknown UIDs')
