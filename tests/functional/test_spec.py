"""Family B: the cluster specification fields, their boundaries and their rejections."""
import json

import pytest

pytestmark = [pytest.mark.needs_offline]
DURATIONS = ['sleepInterval', 'requestTimeout', 'convergenceTimeout', 'initTimeout', 'syncTimeout', 'dbWaitReadyTimeout', 'failInterval', 'deadKeeperRemovalInterval', 'proxyCheckInterval']
STANDBY = {'role': 'standby', 'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': 'true'}}
PITR = {'initMode': 'pitr', 'pitrConfig': {'dataRestoreCommand': 'cp -r /backup %d; echo 100%%'}}

ACCEPTED = {
    **{f'{d} zero': {d: '0s'} for d in DURATIONS},
    **{f'{d} compound': {d: '1h2m3.5s', 'proxyTimeout': '3h0m0s'} for d in DURATIONS},
    'proxyTimeout just above': {'proxyCheckInterval': '4s', 'proxyTimeout': '4.001s'},
    'maxStandbys low': {'maxStandbys': 1}, 'maxStandbys high': {'maxStandbys': 65535},
    'maxStandbysPerSender low': {'maxStandbysPerSender': 1}, 'maxStandbysPerSender high': {'maxStandbysPerSender': 65535},
    'maxStandbyLag low': {'maxStandbyLag': 0}, 'maxStandbyLag high': {'maxStandbyLag': 4294967295},
    'synchronousReplication': {'synchronousReplication': True, 'minSynchronousStandbys': 2, 'maxSynchronousStandbys': 2},
    'synchronous standbys high': {'minSynchronousStandbys': 1, 'maxSynchronousStandbys': 65535},
    'additionalWalSenders low': {'additionalWalSenders': 0}, 'additionalWalSenders high': {'additionalWalSenders': 65535},
    'additionalMasterReplicationSlots': {'additionalMasterReplicationSlots': ['a', 'slot_01']},
    'usePgrewind': {'usePgrewind': True}, 'mergePgParameters': {'mergePgParameters': False}, 'automaticPgRestart': {'automaticPgRestart': True},
    'existing': {'initMode': 'existing', 'existingConfig': {'keeperUID': 'keeper0'}},
    'newConfig': {'newConfig': {'locale': 'C', 'encoding': 'UTF8', 'dataChecksums': True}},
    'pitr': {**PITR, 'pitrConfig': {**PITR['pitrConfig'], 'archiveRecoverySettings': {'restoreCommand': 'cp /archive/%f %p'}, 'recoveryTargetSettings': {
        'recoveryTarget': 'immediate', 'recoveryTargetLsn': '0/1', 'recoveryTargetName': 'n', 'recoveryTargetTime': '2026-01-01 00:00:00', 'recoveryTargetXid': '1', 'recoveryTargetTimeline': 'latest'}}},
    'standby': {**STANDBY, 'standbyConfig': {'standbySettings': {'primaryConninfo': 'host=h', 'primarySlotName': 's', 'recoveryMinApplyDelay': '1min'}, 'archiveRecoverySettings': {'restoreCommand': 'false'}}},
    'defaultSUReplAccessMode': {'defaultSUReplAccessMode': 'strict'},
    'pgParameters': {'pgParameters': {'log_line_prefix': "it's %m", 'listen_addresses': 'ignored'}},
    'pgHBA': {'pgHBA': ['host all all 0.0.0.0/0 md5', 'not a rule']},
}
REJECTED = {
    **{f'{d} negative': ({d: '-1s'}, f'{d} must be positive', None) for d in DURATIONS + ['proxyTimeout']},
    **{f'{d} without unit': ({d: '5'}, 'failed to unmarshal cluster spec', None) for d in DURATIONS + ['proxyTimeout']},
    'proxyTimeout equal': ({'proxyCheckInterval': '5s', 'proxyTimeout': '5s'}, 'proxyCheckInterval should be less than proxyTimeout', None),
    'maxStandbys zero': ({'maxStandbys': 0}, 'maxStandbys must be at least 1', None), 'maxStandbys overflow': ({'maxStandbys': 65536}, 'failed to unmarshal cluster spec', None),
    'maxStandbysPerSender zero': ({'maxStandbysPerSender': 0}, 'maxStandbysPerSender must be at least 1', None),
    'maxStandbyLag negative': ({'maxStandbyLag': -1}, 'failed to unmarshal cluster spec', None),
    'minSynchronousStandbys zero': ({'minSynchronousStandbys': 0}, 'minSynchronousStandbys must be at least 1', None),
    'maxSynchronousStandbys zero': ({'maxSynchronousStandbys': 0}, 'maxSynchronousStandbys must be at least 1', None),
    'synchronous standbys crossed': ({'minSynchronousStandbys': 3, 'maxSynchronousStandbys': 2}, 'maxSynchronousStandbys must be greater or equal to minSynchronousStandbys', None),
    'additionalWalSenders negative': ({'additionalWalSenders': -1}, 'failed to unmarshal cluster spec', None),
    'slot name': ({'additionalMasterReplicationSlots': ['Bad-Name']}, 'wrong replication slot name: "Bad-Name"', None),
    'slot reserved': ({'additionalMasterReplicationSlots': ['stolon_a']}, 'replication slot name is reserved: "stolon_a"', None),
    **{f'{f} not boolean': ({f: 'yes'}, 'failed to unmarshal cluster spec', None) for f in ('synchronousReplication', 'usePgrewind', 'mergePgParameters', 'automaticPgRestart')},
    'initMode unknown': ({'initMode': 'other'}, 'unknown initMode: "other"', None), 'initMode missing': ({'initMode': None}, 'initMode undefined', None),
    'existing without configuration': ({'initMode': 'existing'}, 'existingConfig undefined. Required when initMode is "existing"', None),
    'existing without keeper': ({'initMode': 'existing', 'existingConfig': {}}, 'existingConfig.keeperUID undefined', None),
    'pitr without configuration': ({'initMode': 'pitr'}, 'pitrConfig undefined. Required when initMode is "pitr"', None),
    'pitr without command': ({'initMode': 'pitr', 'pitrConfig': {'archiveRecoverySettings': {'restoreCommand': 'x'}}}, 'pitrConfig.DataRestoreCommand undefined', None),
    'newConfig type': ({'newConfig': 'C'}, 'failed to unmarshal cluster spec', None),
    'recovery target on standby': ({**STANDBY, 'standbyConfig': {}, 'pitrConfig': {'dataRestoreCommand': 'x', 'recoveryTargetSettings': {}}}, 'cannot define pitrConfig.RecoveryTargetSettings when required cluster role is standby', None),
    'recovery target type': ({**PITR, 'pitrConfig': {'dataRestoreCommand': 'x', 'recoveryTargetSettings': {'recoveryTargetXid': 5}}}, 'failed to unmarshal cluster spec', None),
    'restore command type': ({**PITR, 'pitrConfig': {'dataRestoreCommand': 'x', 'archiveRecoverySettings': {'restoreCommand': 5}}}, 'failed to unmarshal cluster spec', None),
    'role unknown': ({'role': 'other'}, 'unknown role: ', 'D-007'), 'standby with new': ({'role': 'standby'}, 'invalid cluster role standby when initMode is "new"', None),
    'standby without configuration': (STANDBY, 'standbyConfig undefined. Required when cluster role is "standby"', None),
    'standby settings type': ({**STANDBY, 'standbyConfig': {'standbySettings': 'x'}}, 'failed to unmarshal cluster spec', None),
    'standby archive type': ({**STANDBY, 'standbyConfig': {'archiveRecoverySettings': 'x'}}, 'failed to unmarshal cluster spec', None),
    'access mode unknown': ({'defaultSUReplAccessMode': 'some'}, 'unknown defaultSUReplAccessMode: "some"', None),
    'pgParameters number': ({'pgParameters': {'max_connections': 100}}, 'failed to unmarshal cluster spec', None),
    'pgHBA newline': ({'pgHBA': ['a\nb']}, 'pgHBA entries cannot contain newline characters', None),
}


@pytest.mark.parametrize('name', ACCEPTED)
def test_spec_accepts(cluster, rec, name):
    spec = {'initMode': 'new', **ACCEPTED[name]}
    cluster.ok('init', '--yes', json.dumps(spec))
    got = rec.record('spec', cluster.spec())
    assert got == spec
    assert {**cluster.ok('spec', '--defaults').json(), **spec} == cluster.ok('spec', '--defaults').json()


@pytest.mark.parametrize('name', REJECTED)
def test_spec_rejects(cluster, rec, name):
    change, text, known = REJECTED[name]
    spec = {'initMode': 'new', **change}
    r = cluster.ctl('init', '--yes', json.dumps(spec))
    rec.record('init', r.summary(), discrepancy=known)
    assert r.rc == 1 and text in r.err and cluster.records() == {}
    if 'initMode' in change:
        return
    cluster.ok('init', '--yes')
    r = cluster.ctl('update', '--patch', json.dumps(change))
    rec.record('update', r.summary(), discrepancy=known)
    assert r.rc == 1 and cluster.spec() == {'initMode': 'new'}


def test_spec_unknown_field(cluster, rec):
    rec.record('init', cluster.ok('init', '--yes', '{"initMode": "new", "noSuchField": 1}').summary())
    assert rec.record('spec', cluster.spec()) == {'initMode': 'new'}


def test_spec_field_name_case(cluster, rec):
    spec = {**STANDBY, 'standbyConfig': {'standbySettings': {'primaryConnInfo': 'host=h'}}}
    cluster.ok('init', '--yes', json.dumps(spec))
    got = rec.record('spec', cluster.spec(), discrepancy='D-008')
    assert got['standbyConfig']['standbySettings'] == {'primaryConninfo': 'host=h'}
