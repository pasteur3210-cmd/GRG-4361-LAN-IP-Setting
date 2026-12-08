import pytest
import lan
from router_oqc.client import RouterError
from test_lan import Client, IDENT


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, delay):
        self.now += delay


@pytest.fixture
def simulation(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(lan.time, 'monotonic', clock.monotonic)
    monkeypatch.setattr(lan.time, 'sleep', clock.sleep)
    monkeypatch.setattr(lan, 'log_arp', lambda *args: None)
    monkeypatch.setattr(lan, 'read_actual_identity', lambda c: IDENT)
    Client.posts.clear()
    return clock


@pytest.mark.parametrize('code', sorted(lan.TRANSIENT_CONNECTION_CODES))
def test_first_connection_retry(simulation, code):
    attempts, closed, logs = [], [], []

    class Flaky(Client):
        def login(self, *args):
            attempts.append(self.ip)
            if len(attempts) == 1:
                simulation.sleep(5)
                raise RouterError(code, 'simulated transport error')

        def close(self):
            closed.append(self.ip)

    result = lan.run('Setting', '192.168.1.11', IDENT, 'root', 'test', logs.append,
                     factory=Flaky, probe=lambda _: False)
    assert result['ip'] == '192.168.1.11'
    assert attempts == [lan.DEFAULT, lan.DEFAULT, '192.168.1.11']
    assert closed == attempts
    assert len(Client.posts) == 1
    assert any('Initial connection retry 1' in x for x in logs)
    assert any('ready: attempt 2' in x for x in logs)


def test_disconnected_deadline(simulation):
    attempts = []

    class Offline(Client):
        def __init__(self, ip, **kwargs):
            super().__init__(ip, **kwargs)
            self.timeout = kwargs['timeout']

        def login(self, *args):
            attempts.append(self.timeout)
            simulation.sleep(self.timeout)
            raise RouterError('CONNECT_TIMEOUT', 'offline')

    with pytest.raises(RouterError, match='no configuration written'):
        lan.run('Setting', '192.168.1.11', IDENT, 'root', 'test', lambda _: None,
                factory=Offline, probe=lambda _: False)
    assert simulation.now == 30
    assert attempts == [5, 5, 5, 5, 2]
    assert not Client.posts


@pytest.mark.parametrize('code', ['AUTHENTICATION_FAILED', 'LOGIN_CSRF_NOT_FOUND', 'SESSION_INVALID'])
def test_non_transport_error_not_retried(simulation, code):
    attempts = []

    class BadLogin(Client):
        def login(self, *args):
            attempts.append(self.ip)
            raise RouterError(code, 'bad login')

    with pytest.raises(RouterError) as err:
        lan.run('Setting', '192.168.1.11', IDENT, 'root', 'test', lambda _: None,
                factory=BadLogin, probe=lambda _: False)
    assert err.value.code == code
    assert attempts == [lan.DEFAULT]
    assert not Client.posts


def test_wrong_identity_after_retry(simulation, monkeypatch):
    calls = []

    class Flaky(Client):
        def login(self, *args):
            calls.append(self.ip)
            if len(calls) == 1:
                raise RouterError('CONNECT_TIMEOUT', 'first')

    monkeypatch.setattr(lan, 'read_actual_identity', lambda c: ('wrong', 'wrong'))
    with pytest.raises(ValueError, match='identity mismatch'):
        lan.run('Setting', '192.168.1.11', IDENT, 'root', 'test', lambda _: None,
                factory=Flaky, probe=lambda _: False)
    assert len(calls) == 2
    assert not Client.posts


def test_no_retry_on_configuration_post(simulation):
    class Interrupted(Client):
        def _post(self, path, **kwargs):
            super()._post(path, **kwargs)
            raise RouterError('CONNECT_TIMEOUT', 'write response lost')

    result = lan.run('Setting', '192.168.1.11', IDENT, 'root', 'test', lambda _: None,
                     factory=Interrupted, probe=lambda _: False)
    assert result['ip'] == '192.168.1.11'
    assert len(Client.posts) == 1


def test_eight_dut_sequential_retries(simulation, monkeypatch):
    identities = [(f'0011223344{i:02X}', f'CMTD223344{i:02X}') for i in range(8)]
    current = []
    attempts = []

    class Flaky(Client):
        def login(self, *args):
            attempts.append(self.ip)
            if len(attempts) % 3 == 1:
                raise RouterError('CONNECT_TIMEOUT', 'first')

    monkeypatch.setattr(lan, 'read_actual_identity', lambda c: current[0])
    for i, identity in enumerate(identities):
        current[:] = [identity]
        target = f'192.168.1.{11+i}'
        assert lan.run('Setting', target, identity, 'root', 'test', lambda _: None,
                       factory=Flaky, probe=lambda _: False)['ip'] == target
    assert len(Client.posts) == 8
    assert [data['ip'] for _, data in Client.posts] == [f'192.168.1.{11+i}' for i in range(8)]


def test_arp_diagnostic_read_only(monkeypatch):
    from types import SimpleNamespace
    calls, logs = [], []
    monkeypatch.setattr(lan, 'os', SimpleNamespace(name='nt'))

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout=b'  192.168.1.1  aa-bb-cc-dd-ee-ff dynamic\n  192.168.1.2  00-11-22-33-44-55 dynamic\n', returncode=0)

    monkeypatch.setattr(lan.subprocess, 'run', fake_run)
    lan.log_arp(lan.DEFAULT, logs.append)
    assert calls[0][0] == ['arp', '-a', lan.DEFAULT]
    assert 'aa-bb-cc-dd-ee-ff' in logs[0]
    assert '00-11-22-33-44-55' not in logs[0]


def test_arp_diagnostic_failure_nonfatal(monkeypatch):
    from types import SimpleNamespace
    logs = []
    monkeypatch.setattr(lan, 'os', SimpleNamespace(name='nt'))

    def fail(*args, **kwargs):
        raise OSError('unavailable')

    monkeypatch.setattr(lan.subprocess, 'run', fail)
    lan.log_arp(lan.DEFAULT, logs.append)
    assert 'unavailable' in logs[0]
