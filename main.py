"""GRG4361 LAN Setting V1.0.0 — engineering validation build."""
import json
import os
import re
import sys
import threading
import queue
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from openpyxl import Workbook, load_workbook
from lan import run

VERSION = '1.0.0'
ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
RECORDS = ROOT / 'records'


def main():
    RECORDS.mkdir(exist_ok=True)
    root = tk.Tk()
    root.title('GRG4361 LAN Setting V' + VERSION)
    root.geometry('1000x680')
    root.minsize(820, 600)
    events = queue.Queue()
    vars_ = {k: tk.StringVar(value=v) for k, v in [('PO',''), ('Batch',''), ('Operator',''), ('Username','admin'), ('Password',''), ('MAC',''), ('GPON SN',''), ('Port','PB0')]}
    top = ttk.Frame(root, padding=12)
    top.pack(fill='x')
    for i, (k, v) in enumerate(vars_.items()):
        ttk.Label(top, text=k).grid(row=i//4*2, column=i%4, sticky='w')
        if k == 'Port':
            entry = ttk.Combobox(top, textvariable=v, values=[f'PB{j}' for j in range(8)], state='readonly')
        else:
            entry = ttk.Entry(top, textvariable=v, show='*' if k == 'Password' else '')
        entry.grid(row=i//4*2+1, column=i%4, sticky='ew', padx=3, pady=3)
        top.columnconfigure(i%4, weight=1)
    tree = ttk.Treeview(root, columns=('ip','mac','gpon','setting','reset'), show='tree headings', height=8)
    tree.heading('#0', text='Port')
    tree.column('#0', width=65, stretch=False)
    for k, title, width in [('ip','Target IP',135),('mac','MAC',135),('gpon','GPON SN',145),('setting','LAN Setting',120),('reset','Reset Check',120)]:
        tree.heading(k,text=title)
        tree.column(k,width=width)
    tree.pack(fill='x', padx=12)
    logbox = tk.Text(root, height=10, state='disabled')
    controls = ttk.Frame(root, padding=10)
    controls.pack(fill='x')
    logbox.pack(fill='both', expand=True, padx=12, pady=6)
    state = {}
    loaded = None
    busy = False

    def show(msg):
        logbox.configure(state='normal')
        logbox.insert('end', msg+'\n')
        logbox.see('end')
        logbox.configure(state='disabled')

    def refresh():
        for j in range(8):
            p = f'PB{j}'
            d = state.get(p,{})
            vals = (f'192.168.1.{11+j}',d.get('mac',''),d.get('gpon',''),d.get('Setting','Pending'),d.get('Reset','Pending'))
            if tree.exists(p):
                tree.item(p,values=vals)
            else:
                tree.insert('', 'end', iid=p, text=p, values=vals)

    def select(_=None):
        p = vars_['Port'].get()
        d = state.get(p,{})
        vars_['MAC'].set(d.get('mac',''))
        vars_['GPON SN'].set(d.get('gpon',''))

    def load():
        nonlocal loaded, state
        if busy:
            return
        po,batch = (vars_[k].get().strip() for k in ('PO','Batch'))
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{1,50}', x) for x in (po,batch)):
            messagebox.showerror('Error','PO and Batch: letters, numbers, hyphen, underscore only')
            return
        loaded = RECORDS / (po+'__'+batch+'.json')
        state = json.loads(loaded.read_text()) if loaded.exists() else {}
        refresh()
        select()
        show('Batch loaded: '+loaded.stem)

    def save():
        temp = loaded.with_suffix('.tmp')
        temp.write_text(json.dumps(state,indent=2),encoding='utf-8')
        os.replace(temp,loaded)

    def start(stage):
        nonlocal busy
        if busy:
            return
        if loaded is None or loaded.stem != vars_['PO'].get().strip()+'__'+vars_['Batch'].get().strip():
            messagebox.showerror('Error','Load Batch first')
            return
        p = vars_['Port'].get()
        mac = re.sub(r'[:-]','',vars_['MAC'].get().strip()).upper()
        gpon = vars_['GPON SN'].get().strip().upper()
        d = state.get(p,{})
        if not re.fullmatch('[0-9A-F]{12}',mac) or gpon != 'CMTD'+mac[-8:] or not vars_['Operator'].get().strip() or not vars_['Password'].get():
            messagebox.showerror('Error','Valid MAC / GPON SN, operator and password required')
            return
        if d and (d['mac'],d['gpon']) != (mac,gpon) or any(k!=p and v.get('mac')==mac for k,v in state.items()):
            messagebox.showerror('Error','Batch identity conflict')
            return
        if d.get(stage) == 'PASS' or stage=='Reset' and d.get('Setting')!='PASS':
            messagebox.showerror('Error','Already PASS or Setting not completed')
            return
        if not messagebox.askyesno('Isolation required','Connect ONLY the selected DUT to the isolated PC network. Continue?'):
            return
        target = f'192.168.1.{11+int(p[2:])}'
        user,pwd,operator = (vars_[k].get() for k in ('Username','Password','Operator'))
        d.update(mac=mac,gpon=gpon)
        d[stage]='In progress'
        state[p]=d
        save()
        refresh()
        busy=True
        def worker():
            stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            prefix=loaded.stem+'_'+p+'_'+stage+'_'+stamp
            def log(msg):
                line=datetime.now().isoformat(timespec='seconds')+' '+msg
                with (RECORDS/(prefix+'_Debug.log')).open('a',encoding='utf-8') as f:
                    f.write(line+'\n')
                events.put(('log',line))
            actual={}
            result='FAIL'
            detail=''
            try:
                log('Started '+stage+' '+p)
                actual=run(stage,target,(mac,gpon),user,pwd,log)
                result='PASS'
            except Exception as exc:
                detail=str(exc)
                log(detail)
            try:
                record=[stamp,operator,p,mac,gpon,stage,target,result,detail,json.dumps(actual)]
                (RECORDS/(prefix+'_Test.log')).write_text(json.dumps(record,ensure_ascii=False),encoding='utf-8')
                (RECORDS/(prefix+'_Execution.log')).write_text(stage+' '+result+' '+detail,encoding='utf-8')
                path=loaded.with_suffix('.xlsx')
                wb=load_workbook(path) if path.exists() else Workbook()
                ws=wb.active
                if not path.exists():
                    ws.title='Test Record'
                    ws.append(['Time','Operator','Port','MAC','GPON SN','Stage','Target IP','Result','Detail','Actual'])
                    ws.freeze_panes='A2'
                ws.append(record)
                ws.auto_filter.ref=ws.dimensions
                tmp=path.with_suffix('.tmp.xlsx')
                wb.save(tmp)
                os.replace(tmp,path)
            except Exception as exc:
                result='FAIL'
                detail='Record error: '+str(exc)
            events.put(('done',(p,stage,result,detail)))
        threading.Thread(target=worker,daemon=True).start()

    def poll():
        nonlocal busy
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=='log':
                    show(value)
                else:
                    p,stage,result,detail=value
                    state[p][stage]=result
                    try:
                        save()
                    except OSError as exc:
                        state[p][stage]='FAIL'
                        show('Batch save error: '+str(exc))
                    busy=False
                    refresh()
                    show(p+' '+stage+': '+result+' '+detail)
        except queue.Empty:
            pass
        root.after(100,poll)
    ttk.Button(controls,text='Load / Resume Batch',command=load).pack(side='left',padx=5)
    ttk.Button(controls,text='LAN IP Setting',command=lambda:start('Setting')).pack(side='left',padx=5)
    ttk.Button(controls,text='Restore Default Check',command=lambda:start('Reset')).pack(side='left',padx=5)
    vars_['Port'].trace_add('write',lambda *_:select())
    def close():
        if busy:
            messagebox.showwarning('Busy','Wait for current DUT verification to finish')
        else:
            root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    refresh()
    poll()
    root.mainloop()


if __name__ == '__main__':
    main()
