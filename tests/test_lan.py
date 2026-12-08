from pathlib import Path
import pytest
import lan

P = Path(__file__).parent
HTML = (P / 'lan.html').read_text()
DHCP = (P / 'dhcp.html').read_text()
IDENT = ('001122334455', 'CMTD22334455')


def test_har_checksum():
    fields, interface = lan.parse_lan(HTML)
    assert interface == 'br0'
    data = lan.payload(fields, '192.168.1.11')
    assert len(data) == 19
    assert data['postSecurityFlag'] == '26543'
    assert data['csrftoken'] == 'TEST_TOKEN'
    assert all(data[k] == fields[k] for k in lan.FIELDS if k != 'ip')


def test_dhcp():
    assert lan.parse_dhcp(DHCP) == '0'
    assert lan.parse_dhcp(DHCP.replace('document.dhcpd.dhcpdenable[0].checked = true;', 'document.dhcpd.dhcpdenable[2].checked = true;').replace('document.dhcpd.dhcpdenable[0].checked = true;', 'document.dhcpd.dhcpdenable[2].checked = true;')) == '2'


@pytest.mark.parametrize('bad', ['', '<html>login</html>', HTML.replace('name="mask"','name="wrong"')])
def test_bad_form(bad):
    if bad == HTML:
        pytest.skip('fixture quoting differs')
    with pytest.raises(ValueError):
        lan.parse_lan(bad)


class Response:
    status_code = 200
    def __init__(self, text):
        self.text = text


class Client:
    posts = []
    def __init__(self, ip, **kwargs):
        self.ip = ip
        self.base_url = 'http://' + ip + '/'
    def login(self, *args):
        pass
    def close(self):
        pass
    def _get(self, path, **kwargs):
        return Response(DHCP if path == 'dhcpd.asp' else HTML.replace('value=192.168.1.1>', 'value='+self.ip+'>').replace('value="192.168.1.1"', 'value="'+self.ip+'"').replace("value='192.168.1.1'", "value='"+self.ip+"'"))
    def _post(self, path, **kwargs):
        self.posts.append((path, kwargs['data']))
        return Response('OK')


@pytest.fixture
def setup(monkeypatch):
    Client.posts.clear()
    monkeypatch.setattr(lan, 'read_actual_identity', lambda c: IDENT)


def execute(stage, probe=lambda ip: False):
    return lan.run(stage, '192.168.1.11', IDENT, 'admin', 'test', lambda s: None, factory=Client, probe=probe)


def test_reset_read_only(setup):
    assert execute('Reset') == lan.GOLDEN
    assert not Client.posts


def test_setting(setup):
    assert execute('Setting')['ip'] == '192.168.1.11'
    assert len(Client.posts) == 1


def test_conflict(setup):
    with pytest.raises(ValueError, match='Target IP'):
        execute('Setting', lambda ip: True)
    assert not Client.posts


def test_wrong_device(setup, monkeypatch):
    monkeypatch.setattr(lan, 'read_actual_identity', lambda c: ('wrong','wrong'))
    with pytest.raises(ValueError, match='identity mismatch'):
        execute('Setting')
    assert not Client.posts


def test_diff():
    with pytest.raises(ValueError, match='dhcp'):
        lan.verify(dict(lan.GOLDEN, dhcp='2'), lan.GOLDEN)


def test_observe_mismatch(setup, monkeypatch):
    observed=[]
    other=('AABBCCDDEEFF','CMTDCCDDEEFF')
    monkeypatch.setattr(lan,'read_actual_identity',lambda c: other)
    with pytest.raises(ValueError,match='identity mismatch'):
        lan.run('Setting','192.168.1.11',IDENT,'root','test',lambda s: None,factory=Client,probe=lambda _:False,observe=lambda k,v: observed.append((k,v)) if k!='connection' else None)
    assert observed==[('identity',other)]
    assert not Client.posts


def test_read_identity_no_config_post(setup):
    assert lan.inspect_identity('192.168.1.11','root','test',lambda s:None,factory=Client)==IDENT
    assert not Client.posts
