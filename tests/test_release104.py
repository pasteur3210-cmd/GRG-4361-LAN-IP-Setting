import tkinter as tk
from tkinter import ttk
import pytest
import main
from records_io import batch_result, append_attempt
from openpyxl import load_workbook


@pytest.mark.parametrize('a,b,expected', [('Pending','Pending','READY'),('PASS','Pending','IN PROGRESS'),('FAIL','Pending','FAIL'),('PASS','FAIL','FAIL'),('PASS','PASS','PASS')])
def test_overall(a,b,expected):
    assert batch_result({f'PB{i}':{'Setting':a,'Reset':b} for i in range(8)},8)==expected


def test_missing_unit():
    assert batch_result({f'PB{i}':{'Setting':'PASS','Reset':'PASS'} for i in range(7)},8)=='IN PROGRESS'


def test_record_method(tmp_path):
    path=tmp_path/'a.xlsx'
    state={'PB0':{'Setting':'PASS','Reset':'PASS','reset_started':100,'check_time':170}}
    row=['time','op','PB0','MAC','SN','Reset','192.168.1.1','PASS','','{}']
    append_attempt(path,row,None,{},2,'Readback',state,1,mode='Manual')
    wb=load_workbook(path)
    ws=wb['Test Record']
    vals=dict(zip([c.value for c in ws[1]],[c.value for c in ws[2]]))
    assert vals['Reset Method']=='Web'
    assert vals['Verification Method']=='Read-Only'
    assert wb['Batch Summary']['K2'].value=='PASS'


def test_eight_visible(tmp_path,monkeypatch):
    try:
        root=tk.Tk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    monkeypatch.setattr(main,'RECORDS',tmp_path)
    monkeypatch.setattr(main.tk,'Tk',lambda:root)
    captured={}
    def check():
        root.update_idletasks()
        tree=next(w for w in root.winfo_children() if isinstance(w,ttk.Treeview))
        captured['size']=(root.winfo_width(),root.winfo_height())
        captured['rows']=[tree.bbox(f'PB{i}') for i in range(8)]
        captured['tree_size']=(tree.winfo_width(),tree.winfo_height())
        captured['tree_bottom']=tree.winfo_y()+tree.winfo_height()
        captured['columns']=sum(tree.column(c,'width') for c in ('#0',*tree['columns']))
        if getattr(root,'_poll_after',None):
            root.after_cancel(root._poll_after)
        root.destroy()
    root.after(100,check)
    main.main()
    print(captured)
    assert all(captured['rows'])
    assert captured['rows'][-1][1]+captured['rows'][-1][3]<=captured['tree_size'][1]
    assert captured['tree_bottom']<=captured['size'][1]
    assert captured['columns']<=captured['tree_size'][0]


@pytest.mark.parametrize('scaling',[1.333,1.667,2.0])
def test_layout_scaled(tmp_path,monkeypatch,scaling):
    try:
        root=tk.Tk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    if root.winfo_screenheight()<900 and scaling>1.34:
        if getattr(root,'_poll_after',None):
            root.after_cancel(root._poll_after)
        root.destroy()
        pytest.skip('High DPI test requires 1080p virtual screen')
    root.tk.call('tk','scaling',scaling)
    monkeypatch.setattr(main,'RECORDS',tmp_path)
    monkeypatch.setattr(main.tk,'Tk',lambda:root)
    result=[]
    def check():
        root.update_idletasks()
        tree=next(w for w in root.winfo_children() if isinstance(w,ttk.Treeview))
        rows=[tree.bbox(f'PB{i}') for i in range(8)]
        bottom=tree.winfo_y()+tree.winfo_height()
        result.extend([all(rows),rows[-1][1]+rows[-1][3]<=tree.winfo_height() if rows[-1] else False,bottom<=root.winfo_height(),sum(tree.column(c,'width') for c in ('#0',*tree['columns']))<=tree.winfo_width()])
        print('scaling',scaling,'window',root.winfo_width(),root.winfo_height(),'table',tree.winfo_width(),tree.winfo_height(),'bottom',bottom,'checks',result)
        if getattr(root,'_poll_after',None):
            root.after_cancel(root._poll_after)
        root.destroy()
    root.after(100,check)
    main.main()
    assert all(result)
