import json
from openpyxl import Workbook, load_workbook
import lan
from records_io import LEGACY, append_attempt, next_port, save_state

IDENT=('001122334455','CMTD22334455')


def test_legacy_append(tmp_path):
    path=tmp_path/'batch.xlsx'
    wb=Workbook()
    ws=wb.active
    ws.title='Test Record'
    ws.append(LEGACY)
    old=['old','op','PB0',*IDENT,'Setting','192.168.1.11','FAIL','old failure','{}']
    ws.append(old)
    wb.save(path)
    state={'PB0':{'mac':IDENT[0],'gpon':IDENT[1],'Setting':'PASS','Reset':'PASS'}}
    record=['new','op','PB0',*IDENT,'Reset',lan.DEFAULT,'PASS','',json.dumps(lan.GOLDEN)]
    append_attempt(path,record,IDENT,lan.GOLDEN,1.2,'Readback',state)
    append_attempt(path,record,IDENT,lan.GOLDEN,1.3,'Readback',state)
    wb=load_workbook(path)
    ws=wb['Test Record']
    assert ws.max_row==4
    assert [ws.cell(2,i).value for i in range(1,11)]==old
    assert ws['G3'].value==lan.DEFAULT
    assert ws['O3'].value==lan.DEFAULT
    assert ws['R3'].value==lan.DEFAULT
    assert wb['Batch Summary']['F2'].value=='PASS'


def test_failed_identity_record(tmp_path):
    path=tmp_path/'batch.xlsx'
    record=['new','op','PB0',*IDENT,'Setting','192.168.1.11','FAIL','mismatch','{}']
    append_attempt(path,record,('AABBCCDDEEFF','CMTDCCDDEEFF'),{},0.5,'',{})
    assert load_workbook(path)['Test Record']['M2'].value=='FAIL'


def test_next_port_and_resume(tmp_path):
    state={'PB0':{'Setting':'PASS','Reset':'PASS'},'PB1':{'Setting':'PASS'},'PB2':{'Setting':'FAIL'}}
    assert next_port(state,'Setting','PB0',3)=='PB2'
    assert next_port(state,'Reset','PB0',3)=='PB1'
    assert next_port(state,'Reset','PB0',1)=='PB0'
    path=tmp_path/'batch.json'
    save_state(path,state)
    assert json.loads(path.read_text())==state
