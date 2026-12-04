from pathlib import Path
import pytest
import restore
from router_oqc.client import RouterError

HTML = (Path(__file__).parent / 'reset.html').read_text()


def state8():
    return {f'PB{i}': {'mac': f'0011223344{i:02X}', 'gpon': f'CMTD223344{i:02X}', 'Setting': 'PASS'} for i in range(8)}


def ident(state, p):
    return state[p]['mac'], state[p]['gpon']


def test_har_reset_checksum():
    assert restore.reset_payload(HTML) == {'reset':'Reset','submit-url':'/saveconf.asp','postSecurityFlag':'39415','csrftoken':'TEST_TOKEN'}
    with pytest.raises(ValueError):
        restore.reset_payload(HTML.replace('formSaveConfig','other'))


class Rig:
    def __init__(self, monkeypatch, port='PB1', default=False):
        self.state=state8()
        self.port=port
        self.ip=restore.DEFAULT if default else f'192.168.1.{11+int(port[2:])}'
        self.t=0
        self.posts=[]
        self.observed={}
        self.sent=[]
        self.fail_login=0
        self.interrupt=False
        self.never_boot=False
        self.bad_after=False
        self.changed=False
        rig=self
        class Client:
            def __init__(self, ip, **kwargs):
                self.ip=ip
                self.base_url='http://'+ip+'/'
            def login(self,*args):
                if self.ip!=rig.ip or (rig.posts and rig.never_boot):
                    raise ValueError('offline')
                if rig.posts and rig.fail_login:
                    rig.fail_login-=1
                    raise ValueError('session invalid')
            def close(self):
                pass
            def _post(self,path,**kw):
                rig.posts.append((path,kw))
                rig.ip=restore.DEFAULT
                if rig.interrupt:
                    raise RouterError('CONNECTION_FAILED','disconnect')
                return type('Response',(),{'status_code':200,'text':'rebooting'})()
        self.factory=Client
        monkeypatch.setattr(restore,'read_actual_identity',lambda c: ident(self.state,'PB0' if self.posts and self.bad_after else self.port))
        monkeypatch.setattr(restore,'snapshot',lambda c:(dict(restore.GOLDEN,ip=c.ip,dhcp='2' if self.changed else '0'),{}))
        monkeypatch.setattr(restore,'page',lambda c,path:HTML)
    def sleep(self,s):
        self.t+=s
    def run(self,mode='Web',confirm=True,probe=None):
        return restore.execute(mode,self.state,8,'root','test',lambda _:None,self.observed.__setitem__,lambda *a:confirm,self.sent.append,factory=self.factory,probe=probe or (lambda ip: ip==self.ip),sleep=self.sleep,clock=lambda:self.t)


@pytest.mark.parametrize('p',['PB5','PB2','PB7','PB0','PB3','PB6','PB1','PB4'])
def test_eight_ports_manual(monkeypatch,p):
    rig=Rig(monkeypatch,p,True)
    assert rig.run('Manual')==p
    assert not rig.posts
    assert rig.observed['port']==p


def test_web_reverse_order(monkeypatch):
    for p in ('PB1','PB0'):
        rig=Rig(monkeypatch,p)
        assert rig.run()==p
        assert len(rig.posts)==1
        assert rig.sent==[p]
        assert rig.observed['reboot_seconds']==60
        assert rig.posts[0][1]['data']['postSecurityFlag']=='39415'
        assert rig.posts[0][1]['allow_redirects'] is False


def test_multiple_devices(monkeypatch):
    rig=Rig(monkeypatch)
    with pytest.raises(ValueError,match='isolated'):
        rig.run(probe=lambda ip:ip in (restore.DEFAULT,rig.ip))
    assert not rig.posts


def test_unknown_and_duplicate():
    s=state8()
    with pytest.raises(ValueError,match='Unknown'):
        restore.match_port(s,('unknown','unknown'),8)
    s['PB2']=dict(s['PB1'])
    with pytest.raises(ValueError,match='duplicate'):
        restore.match_port(s,ident(s,'PB1'),8)


def test_partial_match():
    s=state8()
    with pytest.raises(ValueError,match='mismatch'):
        restore.match_port(s,(s['PB1']['mac'],'wrong'),8)


def test_cancel(monkeypatch):
    rig=Rig(monkeypatch)
    with pytest.raises(ValueError,match='Cancelled'):
        rig.run(confirm=False)
    assert not rig.posts and not rig.sent


def test_no_replay_and_login_retry(monkeypatch):
    rig=Rig(monkeypatch)
    rig.interrupt=True
    rig.fail_login=2
    assert rig.run()=='PB1'
    assert len(rig.posts)==1 and rig.t==70


def test_timeout(monkeypatch):
    rig=Rig(monkeypatch)
    rig.never_boot=True
    with pytest.raises(ValueError,match='timeout'):
        rig.run()
    assert len(rig.posts)==1 and rig.t==120


def test_wrong_after(monkeypatch):
    rig=Rig(monkeypatch)
    rig.bad_after=True
    with pytest.raises(ValueError,match='identity mismatch'):
        rig.run()
    assert len(rig.posts)==1


def test_manual_not_reset(monkeypatch):
    rig=Rig(monkeypatch)
    with pytest.raises(ValueError,match='ip:'):
        rig.run('Manual')
    assert not rig.posts


def test_already_default(monkeypatch):
    rig=Rig(monkeypatch,default=True)
    rig.state['PB1']['Reset']='PASS'
    assert rig.run()=='PB1'
    assert not rig.posts


def test_uncertain_previous_reset(monkeypatch):
    rig=Rig(monkeypatch)
    rig.state['PB1']['reset_sent']=True
    with pytest.raises(ValueError,match='previous reset uncertain'):
        rig.run()
    assert not rig.posts


def test_wrong_assigned_ip(monkeypatch):
    rig=Rig(monkeypatch)
    rig.ip='192.168.1.15'
    with pytest.raises(ValueError,match='Assigned IP'):
        rig.run()
    assert not rig.posts


def test_bad_golden(monkeypatch):
    rig=Rig(monkeypatch,default=True)
    rig.changed=True
    with pytest.raises(ValueError,match='dhcp'):
        rig.run('Manual')
    assert not rig.posts


def test_no_transport_replay(monkeypatch):
    import requests
    from router_oqc.client import RouterClient
    c=RouterClient('192.168.1.12',protocol='http')
    calls=[]
    def bad(*a,**kw):
        calls.append('request')
        raise requests.ConnectionError('BadStatusLine')
    monkeypatch.setattr(c.session,'request',bad)
    monkeypatch.setattr(c,'_legacy_raw_request',lambda *a,**kw: pytest.fail('Reset POST replay'))
    with pytest.raises(RouterError):
        c._post(restore.RESET_PATH,data={},allow_redirects=False)
    assert calls==['request']
    c.close()


def test_ping_unreachable_not_occupied(monkeypatch):
    import lan
    def fail(*a,**kw):
        raise OSError('no TCP')
    monkeypatch.setattr(lan.socket,'create_connection',fail)
    monkeypatch.setattr(lan.subprocess,'run',lambda *a,**kw:type('Result',(),{'returncode':0,'stdout':b'Destination host unreachable'})())
    assert not lan.occupied(restore.DEFAULT)
    monkeypatch.setattr(lan.subprocess,'run',lambda *a,**kw:type('Result',(),{'returncode':0,'stdout':b'Reply from 192.168.1.1: bytes=32 time<1ms TTL=64'})())
    assert lan.occupied(restore.DEFAULT)
