import socket
from types import SimpleNamespace

import pytest

import lan
import network_ready as net
import restore
from router_oqc.client import RouterError
from test_restore import Rig
from test_initial_retry106 import Clock


def inventory(monkeypatch, adapters):
    monkeypatch.setattr(net.psutil, 'net_if_addrs', lambda: {
        name: [SimpleNamespace(family=socket.AF_INET, address=ip) for ip in ips]
        for name, (up, ips) in adapters.items()})
    monkeypatch.setattr(net.psutil, 'net_if_stats', lambda: {
        name: SimpleNamespace(isup=up) for name, (up, ips) in adapters.items()})


@pytest.mark.parametrize('ip', sorted(net.RESERVED))
def test_reserved_ip_on_second_adapter(monkeypatch, ip):
    inventory(monkeypatch, {'Ethernet': (True, ['192.168.1.100']), 'Ethernet 2': (True, [ip])})
    logs = []
    with pytest.raises(net.NetworkConfigurationError, match='Ethernet 2: ' + ip):
        net.check_network(logs.append)
    assert any('Ethernet 2' in msg for msg in logs)


def test_disabled_adapter_and_safe_pc(monkeypatch):
    inventory(monkeypatch, {'Ethernet': (True, ['192.168.1.100']), 'Ethernet 2': (False, ['192.168.1.15'])})
    net.check_network(lambda _: None)


def test_secondary_address_conflict(monkeypatch):
    inventory(monkeypatch, {'Ethernet': (True, ['192.168.1.100', '192.168.1.18'])})
    with pytest.raises(net.NetworkConfigurationError, match='192.168.1.18'):
        net.check_network(lambda _: None)


def test_multiple_adapter_warning(monkeypatch):
    inventory(monkeypatch, {'Ethernet': (True, ['192.168.1.100']), 'Wi-Fi': (True, ['192.168.1.99'])})
    logs = []
    net.check_network(logs.append)
    assert any('WARNING' in msg and 'Wi-Fi' in msg for msg in logs)


def test_inventory_failure_blocks(monkeypatch):
    def fail():
        raise OSError('inventory unavailable')
    monkeypatch.setattr(net.psutil, 'net_if_addrs', fail)
    with pytest.raises(net.NetworkConfigurationError, match='BLOCKED'):
        net.check_network(lambda _: None)


def perform(rig, mode, logs, guard=lambda _: None):
    return restore.execute(mode, rig.state, 8, 'root', 'test', logs.append,
                           rig.observed.__setitem__, lambda *args: True, rig.sent.append,
                           factory=rig.factory, probe=lambda ip: ip == rig.ip,
                           sleep=rig.sleep, clock=lambda: rig.t, deferred=True,
                           mark_accepted=lambda p: None, guard=guard)


@pytest.mark.parametrize('mode,empty', [('Web', 1), ('Web', 2), ('Manual', 1), ('Manual', 2)])
def test_first_empty_scan_retries(monkeypatch, mode, empty):
    rig = Rig(monkeypatch, 'PB1', default=mode == 'Manual')
    rounds = [[] for _ in range(empty)] + [[rig.ip]]
    monkeypatch.setattr(restore, 'scan', lambda probe: rounds.pop(0))
    logs = []
    assert perform(rig, mode, logs) == 'PB1'
    assert len(rig.posts) == (1 if mode == 'Web' else 0)
    assert sum('detected []' in msg for msg in logs) == empty
    assert rig.t == empty * 2 + (5 if mode == 'Web' else 0)


@pytest.mark.parametrize('mode', ['Web', 'Manual'])
def test_empty_scan_deadline(monkeypatch, mode):
    rig = Rig(monkeypatch, default=mode == 'Manual')
    monkeypatch.setattr(restore, 'scan', lambda probe: [])
    with pytest.raises(RouterError, match='DUT not detected'):
        perform(rig, mode, [])
    assert rig.t == 30
    assert not rig.posts


def test_multiple_ips_after_empty_blocks(monkeypatch):
    rig = Rig(monkeypatch)
    rounds = [[], ['192.168.1.11', '192.168.1.15']]
    monkeypatch.setattr(restore, 'scan', lambda probe: rounds.pop(0))
    with pytest.raises(ValueError, match='192.168.1.15.*BLOCKED'):
        perform(rig, 'Web', [])
    assert not rig.posts and not rig.sent


@pytest.mark.parametrize('mode', ['Web', 'Manual'])
@pytest.mark.parametrize('code', sorted(lan.TRANSIENT_CONNECTION_CODES))
def test_discovery_then_transient_login(monkeypatch, mode, code):
    rig = Rig(monkeypatch, default=mode == 'Manual')
    base = rig.factory
    sessions, closed = [], []

    class Flaky(base):
        def login(self, *args):
            sessions.append(self.ip)
            if len(sessions) == 1:
                raise RouterError(code, 'temporary failure')
            super().login(*args)

        def close(self):
            closed.append(self.ip)

    rig.factory = Flaky
    logs = []
    assert perform(rig, mode, logs) == 'PB1'
    assert len(sessions) == 2 and sessions == closed
    assert len(rig.posts) == (1 if mode == 'Web' else 0)
    assert any('connection retry 1' in msg for msg in logs)


def test_bad_credentials_not_retried(monkeypatch):
    rig = Rig(monkeypatch)
    calls = []
    base = rig.factory

    class Bad(base):
        def login(self, *args):
            calls.append(self.ip)
            raise RouterError('AUTHENTICATION_FAILED', 'bad login')

    rig.factory = Bad
    with pytest.raises(RouterError, match='bad login'):
        perform(rig, 'Web', [])
    assert len(calls) == 1 and not rig.posts


def test_network_changes_before_reset_blocks(monkeypatch):
    rig = Rig(monkeypatch)
    calls = []

    def guard(log):
        calls.append(1)
        if len(calls) == 2:
            raise net.NetworkConfigurationError('PC IP conflict; BLOCKED')

    with pytest.raises(net.NetworkConfigurationError):
        perform(rig, 'Web', [], guard)
    assert not rig.posts and not rig.sent


def test_lan_conflict_blocks_before_login(monkeypatch):
    def factory(*args, **kwargs):
        pytest.fail('Login must not start')

    def guard(log):
        raise net.NetworkConfigurationError('PC IP conflict; BLOCKED')

    with pytest.raises(net.NetworkConfigurationError):
        lan.run('Setting', '192.168.1.11', ('MAC', 'SN'), 'root', 'test',
                lambda _: None, factory=factory, guard=guard)


def test_login_exceeds_budget_closes(monkeypatch):
    clock = Clock()
    closed = []
    monkeypatch.setattr(restore, 'scan', lambda probe: ['192.168.1.1'])
    monkeypatch.setattr(restore, 'read_actual_identity', lambda c: ('MAC', 'SN'))

    class Slow:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, *args):
            clock.sleep(31)

        def close(self):
            closed.append(True)

    with pytest.raises(RouterError, match='time budget'):
        restore.ready_connection('root', 'test', lambda _: None, lambda *args: None,
                                 Slow, lambda _: True, clock.sleep, clock.monotonic, lambda _: None)
    assert closed == [True]


def test_eight_out_of_order_with_empty_retry(monkeypatch):
    for port in (5, 2, 7, 0, 3, 6, 1, 4):
        for mode in ('Web', 'Manual'):
            rig = Rig(monkeypatch, f'PB{port}', default=mode == 'Manual')
            rounds = [[], [rig.ip]]
            monkeypatch.setattr(restore, 'scan', lambda probe: rounds.pop(0))
            assert perform(rig, mode, []) == f'PB{port}'
            assert len(rig.posts) == (1 if mode == 'Web' else 0)
