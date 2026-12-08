"""GRG4361 LAN Setting V1.0.7 — engineering validation build."""
import json
import re
import sys
import threading
import queue
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from lan import run, inspect_identity, DEFAULT
from restore import execute as restore_execute
from records_io import append_attempt, save_state, next_port, batch_result
from restore_timing import begin, accept, view
from network_ready import check_network, NetworkConfigurationError

VERSION = '1.0.7'
ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
RECORDS = ROOT / 'records'


def main():
    RECORDS.mkdir(exist_ok=True)
    root=tk.Tk()
    root.title('GRG4361 LAN Setting V'+VERSION)
    root.geometry(f'{min(1700,root.winfo_screenwidth()-46)}x{min(760,root.winfo_screenheight()-90)}')
    root.minsize(1000,540)
    root.configure(bg='#edf2f7')
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('.',font=('Segoe UI',10))
    style.configure('TFrame',background='#edf2f7')
    style.configure('TLabel',background='#edf2f7',foreground='#203b59')
    style.configure('TLabelframe',background='#edf2f7',padding=8)
    style.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'),background='#edf2f7',foreground='#203b59')
    style.configure('Treeview',rowheight=max(24,int(17*float(root.tk.call('tk','scaling')))),fieldbackground='white')
    style.configure('Treeview.Heading',background='#203b59',foreground='white',font=('Segoe UI',10,'bold'))
    style.configure('Action.TButton',font=('Segoe UI',11,'bold'),padding=5,background='#2463a3',foreground='white')
    style.map('Action.TButton',background=[('disabled','#a5b0bc'),('active','#174a80')])
    for name,color in [('Web','#a66b24'),('Check','#287b65')]:
        style.configure(name+'.TButton',font=('Segoe UI',11,'bold'),padding=5,background=color,foreground='white')
        style.map(name+'.TButton',background=[('disabled','#a5b0bc'),('active',color)])
    style.configure('Green.Horizontal.TProgressbar',background='#269568',troughcolor='#dce5ed',lightcolor='#269568',darkcolor='#269568')
    style.configure('TNotebook.Tab',font=('Segoe UI',11,'bold'),padding=(18,8))
    events=queue.Queue()
    vals={'PO':'','Batch':'','Operator':'','Username':'root','Password':'Ftth4361','MAC':'','GPON SN':'','Port':'PB0','Quantity':'8','Read IP':DEFAULT}
    v={k:tk.StringVar(value=x) for k,x in vals.items()}
    state={}
    loaded=None
    busy=False
    submitting=None
    quantity=8
    widgets=[]
    header=tk.Frame(root,bg='#203b59')
    header.pack(fill='x')
    tk.Label(header,text='GRG4361  |  LAN Setting Tool',bg='#203b59',fg='white',font=('Segoe UI',15,'bold'),padx=10,pady=3).pack(side='left')
    tk.Label(header,text='V'+VERSION+'  •  Engineering',bg='#203b59',fg='#d5e5f5',font=('Segoe UI',10),padx=14).pack(side='right')
    top=ttk.LabelFrame(root,text='Production Information',padding=3)
    top.pack(fill='x',padx=12,pady=(3,2))
    for i,k in enumerate(('PO','Batch','Operator','Quantity')):
        ttk.Label(top,text=k).grid(row=0,column=i,sticky='w',padx=3)
        entry=ttk.Combobox(top,textvariable=v[k],values=list(range(1,9)),state='readonly',width=5) if k=='Quantity' else ttk.Entry(top,textvariable=v[k],show='*' if k=='Password' else '',width=15)
        entry.grid(row=1,column=i,sticky='ew',padx=3)
        widgets.append((entry,'readonly' if k=='Quantity' else 'normal'))
        top.columnconfigure(i,weight=1 if k!='Quantity' else 0)
    progress=ttk.Frame(root,padding=(12,4))
    progress.pack(fill='x')
    bars={}
    labels={}
    for i,(stage,title) in enumerate((('Setting','A  |  LAN IP Setting'),('Reset','B  |  Restore Default Check'))):
        f=ttk.Frame(progress,padding=(6,0))
        f.grid(row=0,column=i,sticky='ew')
        progress.columnconfigure(i,weight=1)
        labels[stage]=ttk.Label(f,text=title+'  0 / 8',font=('Segoe UI',11,'bold'))
        labels[stage].pack(anchor='w')
        bars[stage]=ttk.Progressbar(f,maximum=8,style='Green.Horizontal.TProgressbar')
        bars[stage].pack(fill='x',pady=3)
    overall=tk.Label(progress,text='READY',bg='#e2e8f0',fg='#203b59',font=('Segoe UI',12,'bold'),width=18)
    overall.grid(row=0,column=2,padx=6,sticky='ns')
    ttk.Label(progress,text='Batch Overall').grid(row=1,column=2)
    dut=ttk.LabelFrame(root,text='Current DUT / identity',padding=3)
    dut.pack(fill='x',padx=12,pady=4)
    target_label=ttk.Label(dut,text='Target: 192.168.1.11',font=('Segoe UI',11,'bold'))
    target_label.grid(row=0,column=3,sticky='w',padx=5)
    for i,k in enumerate(('Port','MAC','GPON SN')):
        ttk.Label(dut,text={'Port':'DUT / Relay index','MAC':'Expected MAC','GPON SN':'Expected GPON SN'}[k]).grid(row=0,column=i,sticky='w',padx=3)
        entry=ttk.Combobox(dut,textvariable=v[k],values=[f'PB{i}' for i in range(8)],state='readonly',width=12) if k=='Port' else ttk.Entry(dut,textvariable=v[k],width=23)
        entry.grid(row=1,column=i,sticky='ew',padx=3)
        widgets.append((entry,'readonly' if k=='Port' else 'normal'))
        if k=='Port':
            port_box=entry
        dut.columnconfigure(i,weight=1)
    read_ip=ttk.Combobox(dut,textvariable=v['Read IP'],values=[DEFAULT]+[f'192.168.1.{i}' for i in range(11,19)],state='readonly',width=17)
    read_ip.grid(row=1,column=3,sticky='ew',padx=3)
    widgets.append((read_ip,'readonly'))
    actual_label=ttk.Label(dut,text='Actual MAC: —     |     Actual GPON SN: —')
    actual_label.grid(row=2,column=0,columnspan=4,sticky='w',pady=1)
    controls=ttk.Frame(root,padding=(12,3))
    controls.pack(fill='x')
    result_label=tk.Label(controls,text='READY',bg='#e2e8f0',fg='#203b59',font=('Segoe UI',12,'bold'),padx=12,pady=5)
    result_label.pack(side='right')
    tree=ttk.Treeview(root,columns=('ip','mac','gpon','setting','timer','restore','reset','action'),show='tree headings',height=8,selectmode='browse')
    tree.heading('#0',text='DUT')
    tree.column('#0',width=60,stretch=False)
    for k,title,width in [('ip','Assigned IP',115),('mac','MAC',122),('gpon','GPON SN',122),('setting','LAN Setting',90),('timer','Countdown',90),('restore','Restore Status',120),('reset','Default Check',100),('action','Next Action',155)]:
        tree.heading(k,text=title)
        tree.column(k,width=width,minwidth=width,anchor='center')
    for tag,color in [('pass','#d7f0df'),('fail','#fce0e0'),('pending','#f0f1f3'),('partial','#fff0d1'),('hold','#ffd5ce'),('reboot','#fff0bd'),('ready','#cde5fa')]:
        tree.tag_configure(tag,background=color)
    tree.pack(fill='x',padx=8,pady=2)
    legend=ttk.Label(root,text='Pink: keep cable  |  Yellow: unplug RJ-45 only; KEEP POWER  |  Blue: ready for check  |  Green: verified')
    legend.pack(anchor='w',padx=10)
    logwindow=tk.Toplevel(root)
    logwindow.title('Diagnostics / Operation log')
    logwindow.withdraw()
    logwindow.protocol('WM_DELETE_WINDOW',logwindow.withdraw)
    logframe=ttk.LabelFrame(logwindow,text='Operation log  |  detailed HTTP in records',padding=5)
    logframe.pack(fill='both',expand=True,padx=8,pady=8)
    logbox=tk.Text(logframe,height=4,state='disabled',font=('Consolas',10),bg='white',fg='#203b59',wrap='word')
    scroll=ttk.Scrollbar(logframe,command=logbox.yview)
    logbox.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    logbox.pack(fill='both',expand=True)

    def show(msg):
        logbox.configure(state='normal')
        logbox.insert('end',msg+'\n')
        logbox.see('end')
        logbox.configure(state='disabled')

    def status(text,color='#e2e8f0'):
        result_label.configure(text=text,bg=color)

    def lock(flag):
        nonlocal busy
        busy=flag
        for w,normal in widgets:
            w.configure(state='disabled' if flag else normal)

    def refresh():
        matching=loaded is not None and loaded.stem==v['PO'].get().strip()+'__'+v['Batch'].get().strip() and v['Quantity'].get()==str(quantity)
        overall_value=batch_result(state,quantity) if matching else 'READY'
        overall.configure(text=overall_value,bg={'PASS':'#d7f0df','FAIL':'#fce0e0','IN PROGRESS':'#fff0bd','READY':'#e2e8f0'}[overall_value])
        for w in action_widgets:
            w.configure(state='normal' if matching and not busy else 'disabled')
        for p in tree.get_children():
            if int(p[2:])>=quantity:
                tree.delete(p)
        for j in range(quantity):
            p=f'PB{j}'
            d=state.get(p,{})
            a,b=d.get('Setting','Pending'),d.get('Reset','Pending')
            timer,phase,tag,action=view(d)
            if p==submitting and d.get('reset_accepted') is None:
                timer,phase,tag,action='--:--','Sending Reset','hold','Keep RJ-45 + power'
            if a=='FAIL':
                tag='fail'
            values=(f'192.168.1.{11+j}',d.get('mac',''),d.get('gpon',''),a,timer,phase,b,action)
            if tree.exists(p):
                tree.item(p,values=values,tags=(tag,))
            else:
                tree.insert('','end',iid=p,text=p,values=values,tags=(tag,))
        for stage,title in [('Setting','A  |  LAN IP Setting'),('Reset','B  |  Restore Default Check')]:
            count=sum(state.get(f'PB{i}',{}).get(stage)=='PASS' for i in range(quantity))
            bars[stage].configure(maximum=quantity,value=count)
            labels[stage].configure(text=f'{title}   {count} / {quantity}')

    def select(*_):
        p=v['Port'].get()
        d=state.get(p,{})
        v['MAC'].set(d.get('mac',''))
        v['GPON SN'].set(d.get('gpon',''))
        target_label.configure(text=f'Assigned: 192.168.1.{11+int(p[2:])}')
        actual_label.configure(text='Actual MAC: —     |     Actual GPON SN: —')

    def pick(_=None):
        if not busy and tree.selection() and tree.selection()[0]!=v['Port'].get():
            v['Port'].set(tree.selection()[0])

    def network_preflight():
        try:
            check_network(show)
        except NetworkConfigurationError as exc:
            messagebox.showerror('Network Configuration Error', str(exc))
            return False
        return True

    def load():
        nonlocal loaded,state,quantity
        if busy:
            return
        po,batch=(v[k].get().strip() for k in ('PO','Batch'))
        if not v['Operator'].get().strip():
            messagebox.showerror('Error','Operator required')
            return
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{1,50}',x) for x in (po,batch)):
            messagebox.showerror('Error','PO and Batch: letters, numbers, hyphen, underscore only')
            return
        if not network_preflight():
            return
        path=RECORDS/(po+'__'+batch+'.json')
        try:
            new=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            q=int(v['Quantity'].get())
            if not 1 <= q <= 8:
                raise ValueError('Quantity must be 1–8')
            if any(int(p[2:])>=q for p in new):
                raise ValueError('Quantity cannot exclude an existing DUT record')
            meta=path.with_suffix('.quantity')
            if meta.exists() and int(meta.read_text())!=q:
                raise ValueError('Existing batch quantity differs; select original quantity')
            meta.write_text(str(q))
        except Exception as exc:
            messagebox.showerror('Load error',str(exc))
            return
        loaded,state,quantity=path,new,q
        port_box.configure(values=[f'PB{i}' for i in range(q)])
        v['Port'].set('PB0')
        select()
        refresh()
        status('BATCH READY')
        batch_label.configure(text='Loaded: '+loaded.stem)
        show('Batch loaded: '+loaded.stem)

    def expected():
        return re.sub(r'[:-]','',v['MAC'].get().strip()).upper(),v['GPON SN'].get().strip().upper()

    def identity_display(actual,exp):
        m,g=actual
        actual_label.configure(text=f'Actual MAC: {m} ({"PASS" if m==exp[0] else "FAIL"})  |  GPON SN: {g} ({"PASS" if g==exp[1] else "FAIL"})')

    def read():
        if busy or not v['Password'].get():
            return
        ip,user,pwd=(v[k].get() for k in ('Read IP','Username','Password'))
        exp=expected()
        lock(True)
        status('READING')
        def worker():
            try:
                identity=inspect_identity(ip,user,pwd,lambda _:None)
                events.put(('identity_done',(identity,exp,'')))
            except Exception as exc:
                events.put(('identity_done',(None,exp,str(exc).replace(pwd,'[REDACTED]'))))
        threading.Thread(target=worker,daemon=True).start()

    def start(stage):
        if busy:
            return
        if loaded is None or loaded.stem!=v['PO'].get().strip()+'__'+v['Batch'].get().strip() or int(v['Quantity'].get())!=quantity:
            messagebox.showerror('Error','Load Batch first (matching PO / Batch / Quantity)')
            return
        p=v['Port'].get()
        mac,gpon=expected()
        d=state.get(p,{})
        if any(x.get('reset_sent') for x in state.values()):
            messagebox.showerror('Error','Finish pending restore work before LAN Setting')
            return
        if not re.fullmatch('[0-9A-F]{12}',mac) or gpon!='CMTD'+mac[-8:] or not v['Operator'].get().strip() or not v['Password'].get():
            messagebox.showerror('Error','Valid MAC / GPON SN, operator and password required')
            return
        if (d.get('Setting')=='PASS' and (d['mac'],d['gpon'])!=(mac,gpon)) or any(k!=p and x.get('mac')==mac for k,x in state.items()):
            messagebox.showerror('Error','Batch identity conflict')
            return
        if d.get(stage)=='PASS' or (stage=='Reset' and d.get('Setting')!='PASS'):
            messagebox.showerror('Error','Already PASS or Setting not completed')
            return
        if not messagebox.askyesno('Isolation required','Connect ONE DUT only. Keep other DUT network cables disconnected. Continue?'):
            return
        if not network_preflight():
            return
        target=f'192.168.1.{11+int(p[2:])}'
        user,pwd,operator=(v[k].get() for k in ('Username','Password','Operator'))
        old=dict(d)
        d.update(mac=mac,gpon=gpon)
        d[stage]='In progress'
        state[p]=d
        try:
            save_state(loaded,state)
        except OSError as exc:
            state[p]=old
            messagebox.showerror('Save error',str(exc))
            return
        refresh()
        lock(True)
        status(p+' RUNNING','#fff0d1')
        batch_path=loaded
        def worker():
            started=time.monotonic()
            stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            prefix=batch_path.stem+'_'+p+'_'+stage+'_'+stamp
            def log(msg):
                line=datetime.now().isoformat(timespec='seconds')+' '+str(msg).replace(pwd,'[REDACTED]')
                with (RECORDS/(prefix+'_Debug.log')).open('a',encoding='utf-8') as f:
                    f.write(line+'\n')
                if not msg.startswith(('GET ','POST ')):
                    events.put(('log',line))
            observed={}
            def observe(key,value):
                if key=='connection':
                    events.put(('connection',value))
                    return
                if key=='snapshot':
                    observed['phase']='After' if 'snapshot' in observed else ('Readback' if stage=='Reset' else 'Before')
                observed[key]=value
                if key=='identity':
                    events.put(('identity',(value,(mac,gpon))))
            result,detail='FAIL',''
            try:
                log('Started '+stage+' '+p)
                run(stage,target,(mac,gpon),user,pwd,log,observe=observe,guard=check_network)
                result='PASS'
            except Exception as exc:
                detail=str(exc).replace(pwd,'[REDACTED]')
                try:
                    log(detail)
                except OSError:
                    pass
            elapsed=time.monotonic()-started
            snapshot=observed.get('snapshot',{})
            ident=observed.get('identity')
            expected_ip=DEFAULT if stage=='Reset' else target
            record=[stamp,operator,p,mac,gpon,stage,expected_ip,result,detail,json.dumps(snapshot)]
            try:
                (RECORDS/(prefix+'_Test.log')).write_text(json.dumps({'record':record,'actual_identity':ident,'snapshot_phase':observed.get('phase',''),'elapsed':elapsed},ensure_ascii=False),encoding='utf-8')
                (RECORDS/(prefix+'_Execution.log')).write_text(f'{stage} {result} {elapsed:.2f}s {detail}',encoding='utf-8')
                updated={k:dict(x) for k,x in state.items()}
                updated[p][stage]=result
                append_attempt(batch_path.with_suffix('.xlsx'),record,ident,snapshot,elapsed,observed.get('phase',''),updated,quantity)
            except Exception as exc:
                result,detail='FAIL','Record error: '+str(exc)
            events.put(('done',(p,stage,result,detail,elapsed)))
        threading.Thread(target=worker,daemon=True).start()

    def start_restore(mode):
        if busy:
            return
        if loaded is None or loaded.stem != v['PO'].get().strip()+'__'+v['Batch'].get().strip() or int(v['Quantity'].get()) != quantity:
            messagebox.showerror('Error','Load matching Batch first')
            return
        if not v['Operator'].get().strip() or not v['Password'].get():
            messagebox.showerror('Error','Operator and password required')
            return
        if mode=='Web' and any(state.get(f'PB{i}',{}).get('Setting')!='PASS' for i in range(quantity)):
            messagebox.showerror('Error','Complete LAN Setting for all selected DUTs before Web Reset')
            return
        if not messagebox.askyesno('Isolation required','Connect ONE DUT only. Keep other DUT network cables disconnected. Continue?'):
            return
        user,pwd,operator=(v[k].get() for k in ('Username','Password','Operator'))
        if not network_preflight():
            return
        batch_path=loaded
        copy_state={k:dict(x) for k,x in state.items()}
        lock(True)
        status('DETECTING DUT','#fff0d1')
        def worker():
            started=time.monotonic()
            stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            prefix=batch_path.stem+'_'+mode+'_'+stamp
            obs={}
            def log(msg):
                line=datetime.now().isoformat(timespec='seconds')+' '+str(msg).replace(pwd,'[REDACTED]')
                with (RECORDS/(prefix+'_Debug.log')).open('a',encoding='utf-8') as f:
                    f.write(line+'\n')
                events.put(('log',line))
            def observe(key,value):
                obs[key]=value
                if key=='connection':
                    events.put(('connection',value))
                elif key=='waiting':
                    events.put(('waiting',value))
                elif key=='port':
                    events.put(('detected',(value,obs.get('identity'),obs.get('source_ip'))))
            def confirm(p,ip,ident):
                reply=queue.Queue()
                events.put(('confirm_reset',(p,ip,ident,reply)))
                wait_start=time.monotonic()
                answer=reply.get()
                obs['confirmation_seconds']=time.monotonic()-wait_start
                return answer
            def mark_sent(p):
                obs['sent']=True
                obs['command_started']=time.monotonic()
                begin(copy_state[p],time.time())
                save_state(batch_path,copy_state)
                events.put(('milestone',(p,dict(copy_state[p]))))
            def mark_accepted(p):
                accept(copy_state[p],time.time())
                obs['command_seconds']=time.monotonic()-obs['command_started']
                save_state(batch_path,copy_state)
                events.put(('milestone',(p,dict(copy_state[p]))))
            result,detail='FAIL',''
            try:
                log('Started '+mode+' Restore Default')
                restore_execute(mode,copy_state,quantity,user,pwd,log,observe,confirm,mark_sent,
                                deferred=True,mark_accepted=mark_accepted,guard=check_network)
                result='Reset accepted' if obs.get('accepted') else 'PASS'
            except Exception as exc:
                detail=str(exc).replace(pwd,'[REDACTED]')
                try:
                    log(detail)
                except OSError:
                    pass
            p=obs.get('port','UNMATCHED')
            elapsed=time.monotonic()-started
            d=copy_state.get(p,{})
            ident=obs.get('identity')
            snap=obs.get('snapshot',{})
            # Blocked/cancelled attempts must not overwrite prior results.
            if p in copy_state and (obs.get('sent') or ('BLOCKED' not in detail and 'Cancelled' not in detail)):
                d['Reset']='Pending' if result=='Reset accepted' else result
                if not obs.get('sent'):
                    d['check_time']=time.time()
                if result=='PASS':
                    d.pop('reset_sent',None)
            record=[stamp,operator,p,d.get('mac',''),d.get('gpon',''),'Web Reset' if obs.get('sent') else 'Reset',DEFAULT,result,mode+': '+detail,json.dumps(snap)]
            try:
                (RECORDS/(prefix+'_Test.log')).write_text(json.dumps({'record':record,'observed':obs,'elapsed':elapsed}),encoding='utf-8')
                (RECORDS/(prefix+'_Execution.log')).write_text(f'{mode} {p} {result} {elapsed:.2f}s {detail}',encoding='utf-8')
                append_attempt(batch_path.with_suffix('.xlsx'),record,ident,snap,elapsed,'Reset command' if obs.get('sent') else 'Readback',copy_state,quantity,mode=mode,source_ip=obs.get('source_ip',''),reboot_seconds=obs.get('reboot_seconds'),confirmation_seconds=obs.get('confirmation_seconds'),command_seconds=obs.get('command_seconds'))
                save_state(batch_path,copy_state)
            except Exception as exc:
                result,detail='FAIL','Record error: '+str(exc)
                if p in copy_state:
                    copy_state[p]['Reset']='FAIL'
                try:
                    save_state(batch_path,copy_state)
                except OSError:
                    pass
            events.put(('restore_done',(copy_state,p,result,detail,elapsed,ident)))
        threading.Thread(target=worker,daemon=True).start()

    def poll():
        nonlocal submitting
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=='log':
                    show(value)
                elif kind=='detected':
                    p,ident,ip=value
                    v['Port'].set(p)
                    v['Read IP'].set(ip)
                    identity_display(ident,(state[p]['mac'],state[p]['gpon']))
                    status(f'{p} MATCH','#d7f0df')
                elif kind=='milestone':
                    p,d=value
                    state[p]=d
                    submitting=p
                    refresh()
                elif kind=='connection':
                    status(value,'#fff0d1')
                elif kind=='waiting':
                    status(f'Reboot {value}/120s','#fff0d1')
                elif kind=='confirm_reset':
                    p,ip,ident,reply=value
                    reply.put(messagebox.askyesno('Factory Reset',f'Reset {p} at {ip}?\nMAC: {ident[0]}\nGPON SN: {ident[1]}\nAll settings will be reset.'))
                elif kind=='restore_done':
                    updated,p,result,detail,elapsed,ident=value
                    submitting=None
                    state.clear()
                    state.update(updated)
                    refresh()
                    if p in state:
                        v['Port'].set(p)
                        if result=='PASS':
                            v['Read IP'].set(DEFAULT)
                        if ident:
                            identity_display(ident,(state[p]['mac'],state[p]['gpon']))
                    lock(False)
                    status(f'{p} '+('UNPLUG RJ-45 ONLY' if result=='Reset accepted' else f'{result} {elapsed:.1f}s'),'#d7f0df' if result=='PASS' else '#fff0bd' if result=='Reset accepted' else '#fce0e0')
                    show(f'{p} Restore: {result} {detail}')
                    if 'BLOCKED' in detail or 'DUT connection timeout' in detail:
                        messagebox.showerror('Restore blocked / connection error', detail)
                elif kind=='identity':
                    identity_display(*value)
                elif kind=='identity_done':
                    ident,exp,error=value
                    if ident:
                        identity_display(ident,exp)
                        status('IDENTITY MATCH' if ident==exp else 'IDENTITY READ / CHECK', '#d7f0df' if ident==exp else '#fff0d1')
                        show(f'Identity read: expected {exp}; actual {ident}')
                    else:
                        show(error)
                        status('READ FAIL','#fce0e0')
                    lock(False)
                else:
                    p,stage,result,detail,elapsed=value
                    state[p][stage]=result
                    try:
                        save_state(loaded,state)
                    except OSError as exc:
                        state[p][stage]=result='FAIL'
                        detail='Batch save error: '+str(exc)
                    refresh()
                    lock(False)
                    status(f'{p} {result}  {elapsed:.1f}s','#d7f0df' if result=='PASS' else '#fce0e0')
                    show(f'{p} {stage}: {result} ({elapsed:.1f}s) {detail}')
                    if 'PC IP conflict' in detail or 'PC adapter inventory' in detail:
                        messagebox.showerror('Network Configuration Error', detail)
                    if result=='PASS':
                        nxt=next_port(state,stage,p,quantity)
                        if nxt!=p:
                            v['Port'].set(nxt)
                            show('Ready for '+nxt)
        except queue.Empty:
            pass
        refresh()
        root._poll_after=root.after(250,poll)

    action_widgets=[]
    load_button=ttk.Button(top,text='Load / Resume Batch',command=load)
    load_button.grid(row=1,column=4,padx=6)
    widgets.append((load_button,'normal'))
    batch_label=ttk.Label(top,text='Not loaded')
    batch_label.grid(row=2,column=0,columnspan=5,sticky='w',padx=3)
    for text,cmd,sty in [('LAN IP Setting',lambda:start('Setting'),'Action.TButton'),('Auto Web Restore Default',lambda:start_restore('Web'),'Web.TButton'),('Default Check (Read-Only)',lambda:start_restore('Manual'),'Check.TButton')]:
        b=ttk.Button(controls,text=text,command=cmd,style=sty)
        b.pack(side='left',padx=3)
        widgets.append((b,'normal'))
        action_widgets.append(b)
    menu=tk.Menu(root)
    diag=tk.Menu(menu,tearoff=False)
    diag.add_command(label='Read DUT Identity',command=read)
    diag.add_command(label='Operation Log',command=logwindow.deiconify)
    menu.add_cascade(label='Diagnostics',menu=diag)
    root.configure(menu=menu)
    tree.bind('<<TreeviewSelect>>',pick)
    v['Port'].trace_add('write',select)
    def close():
        if busy:
            messagebox.showwarning('Busy','Wait for current DUT verification to finish')
        else:
            if getattr(root,'_poll_after',None):
                root.after_cancel(root._poll_after)
            root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    refresh()
    root.update_idletasks()
    # Fit requested content to available screen, retaining space for taskbar/title.
    width=min(root.winfo_screenwidth()-46,max(min(1700,root.winfo_screenwidth()-46),root.winfo_reqwidth()+12))
    height=min(root.winfo_screenheight()-90,max(540,root.winfo_reqheight()+12))
    root.geometry(f'{width}x{height}')
    poll()
    root.mainloop()


if __name__=='__main__':
    main()
