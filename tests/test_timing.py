import json
import pytest
from restore_timing import begin, accept, view, check_allowed
from test_restore import Rig
import restore
from records_io import save_state, append_attempt
from openpyxl import load_workbook


@pytest.mark.parametrize('elapsed,phase,tag',[(0,'Keep cable','hold'),(4.99,'Keep cable','hold'),(5,'Rebooting','reboot'),(61.99,'Rebooting','reboot'),(62,'Ready for Check','ready'),(120,'Ready for Check','ready')])
def test_boundaries(elapsed,phase,tag):
    d={'Setting':'PASS'}
    begin(d,99)
    accept(d,100)
    assert view(d,100+elapsed)[1:3]==(phase,tag)
    assert d['Reset']!='PASS'


def test_eight_independent_restart(tmp_path):
    order=[5,2,7,0,3,6,1,4]
    state={f'PB{i}':{'Setting':'PASS'} for i in range(8)}
    for j,i in enumerate(order):
        d=state[f'PB{i}']
        begin(d,100+j*8)
        accept(d,100+j*8)
    path=tmp_path/'batch.json'
    save_state(path,state)
    restored=json.loads(path.read_text())
    assert view(restored['PB5'],162)[1]=='Ready for Check'
    assert view(restored['PB4'],162)[1]=='Rebooting'
    assert all(view(d,218)[1]=='Ready for Check' for d in restored.values())
    assert not any(d['Reset']=='PASS' for d in restored.values())


def deferred(rig,mode='Web',confirm=True):
    def sent(p):
        rig.sent.append(p)
        begin(rig.state[p],100+rig.t)
    def accepted(p):
        accept(rig.state[p],100+rig.t)
    return restore.execute(mode,rig.state,8,'root','test',lambda _:None,rig.observed.__setitem__,lambda *a:confirm,sent,factory=rig.factory,probe=lambda ip:ip==rig.ip,sleep=rig.sleep,clock=lambda:rig.t,deferred=True,mark_accepted=accepted,wall_clock=lambda:100+rig.t)


def test_deferred_releases_after_five(monkeypatch):
    rig=Rig(monkeypatch,'PB1')
    assert deferred(rig)=='PB1'
    assert rig.t==5 and len(rig.posts)==1
    assert rig.observed['accepted'] is True
    assert 'snapshot' not in rig.observed
    assert view(rig.state['PB1'],105)[1]=='Rebooting'
    with pytest.raises(ValueError,match='countdown'):
        deferred(rig,'Manual')
    rig.t=62
    assert deferred(rig,'Manual')=='PB1'
    assert len(rig.posts)==1


def test_uncertain_no_release_or_resend(monkeypatch):
    rig=Rig(monkeypatch)
    rig.interrupt=True
    with pytest.raises(ValueError,match='uncertain'):
        deferred(rig)
    assert len(rig.posts)==1
    assert view(rig.state['PB1'],200)[1]=='Uncertain'
    rig.ip='192.168.1.12'
    with pytest.raises(ValueError,match='previous reset uncertain'):
        deferred(rig)
    assert len(rig.posts)==1


def test_cancel_deferred(monkeypatch):
    rig=Rig(monkeypatch)
    with pytest.raises(ValueError,match='Cancelled'):
        deferred(rig,confirm=False)
    assert not rig.posts and not rig.sent


def test_check_gate_and_final_color():
    d={'Setting':'PASS'}
    begin(d,100)
    accept(d,101)
    with pytest.raises(ValueError):
        check_allowed(d,162)
    check_allowed(d,163)
    d['Reset']='PASS'
    assert view(d,163)[2]=='pass'
    d['Reset']='FAIL'
    assert view(d,164)[2]=='fail'


def test_milestone_excel(tmp_path):
    d={'Setting':'PASS','mac':'001122334455','gpon':'CMTD22334455'}
    begin(d,100)
    accept(d,101)
    p=tmp_path/'a.xlsx'
    row=['time','op','PB0',d['mac'],d['gpon'],'Web Reset',restore.DEFAULT,'Reset accepted','','{}']
    append_attempt(p,row,(d['mac'],d['gpon']),{},5,'Reset command',{'PB0':d},1)
    d.update(Reset='PASS',check_time=164)
    d.pop('reset_sent')
    append_attempt(p,[*row[:5],'Reset',restore.DEFAULT,'PASS','','{}'],(d['mac'],d['gpon']),restore.GOLDEN,1,'Readback',{'PB0':d},1)
    wb=load_workbook(p)
    assert wb['Test Record'].max_row==3
    assert wb['Batch Summary']['F2'].value=='PASS'
    assert wb['Batch Summary']['J2'].value


def test_eight_shared_batch_interleaving(monkeypatch,tmp_path):
    from test_restore import state8
    state=state8()
    order=[5,2,7,0,3,6,1,4]
    path=tmp_path/'shared.json'
    for j,i in enumerate(order):
        p=f'PB{i}'
        rig=Rig(monkeypatch,p)
        rig.state=state
        rig.t=j*8
        assert deferred(rig)==p
        assert rig.t==j*8+5
        assert len(rig.posts)==1
        assert not any(x.get('Reset')=='PASS' for x in state.values())
        save_state(path,state)
        state=json.loads(path.read_text())
    for i in reversed(order):
        p=f'PB{i}'
        rig=Rig(monkeypatch,p,default=True)
        rig.state=state
        rig.t=120
        assert deferred(rig,'Manual')==p
        assert not rig.posts
        state[p]['Reset']='PASS'
        state[p].pop('reset_sent')
        assert view(state[p],220)[2]=='pass'
    assert all(d['Reset']=='PASS' for d in state.values())


def test_rejected_response_does_not_release(monkeypatch):
    rig=Rig(monkeypatch)
    def rejected(*args,**kwargs):
        rig.posts.append(('rejected',kwargs))
        return type('Response',(),{'status_code':200,'text':'Login page'})()
    monkeypatch.setattr(rig.factory,'_post',rejected)
    with pytest.raises(ValueError,match='uncertain'):
        deferred(rig)
    assert len(rig.posts)==1 and rig.t==0
    assert view(rig.state['PB1'],200)[1]=='Uncertain'
