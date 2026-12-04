"""Append-only attempt records, with legacy workbook compatibility."""
import json
import os
from datetime import datetime, timedelta, timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from lan import GOLDEN, DEFAULT
from restore_timing import stamp, view

LEGACY = ['Time','Operator','Port','MAC','GPON SN','Stage','Target IP','Result','Detail','Actual']
KEYS = list(GOLDEN)
EXTRA = ['DUT MAC (Actual)', 'GPON SN (Actual)', 'Identity Result', 'Elapsed (s)', 'Expected IP', 'Snapshot Phase'] + [f'Actual {k}' for k in KEYS]
HEADERS = LEGACY + EXTRA
RESTORE_EXTRA = ['Restore Mode', 'Detected IP', 'Reboot + Verification (s)', 'Reset Start UTC', 'Reset Accepted UTC', 'Ready Time UTC', 'Check Time UTC']


def display_value(key,value):
    labels = {'lla': {'0':'Auto','1':'Manual'}, 'snoop': {'0':'Disabled','1':'Enabled'}, 'dhcp': {'0':'NONE','1':'DHCP Relay','2':'DHCP Server'}}
    return labels.get(key,{}).get(value,value)


def batch_result(state, quantity):
    rows=[state.get(f'PB{i}',{}) for i in range(quantity)]
    if any(d.get(k)=='FAIL' for d in rows for k in ('Setting','Reset')):
        return 'FAIL'
    if rows and all(d.get(k)=='PASS' for d in rows for k in ('Setting','Reset')):
        return 'PASS'
    if any(d.get(k) not in (None,'Pending') for d in rows for k in ('Setting','Reset')):
        return 'IN PROGRESS'
    return 'READY'


def local_stamp(value):
    """Convert epoch seconds without relying on naive Windows localtime.

    If the OS cannot represent the local date, retain the exact UTC instant
    with an explicit +00:00 offset instead of dropping the record.
    """
    if value is None:
        return ''
    instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=value)
    try:
        local = instant.astimezone()
    except (OSError, OverflowError, ValueError):
        local = instant
    return local.isoformat(timespec='seconds')


def append_attempt(path, record, identity, snapshot, elapsed, phase, state, quantity=8, mode="", source_ip="", reboot_seconds=None, confirmation_seconds=None, command_seconds=None):
    wb = load_workbook(path) if path.exists() else Workbook()
    ws = wb['Test Record'] if 'Test Record' in wb.sheetnames else wb.active
    if not path.exists():
        ws.title = 'Test Record'
        ws.append(HEADERS)
    elif [ws.cell(1,i).value for i in range(1,11)] != LEGACY:
        raise ValueError('Unrecognized Test Record headers; no overwrite')
    elif ws.max_column == 10:
        for i, h in enumerate(EXTRA, 11):
            ws.cell(1,i,h)
    elif [ws.cell(1,i).value for i in range(1,len(HEADERS)+1)] != HEADERS:
        raise ValueError('Unrecognized expanded Test Record headers; no overwrite')
    for i,h in enumerate(RESTORE_EXTRA,len(HEADERS)+1):
        if ws.cell(1,i).value not in (None,h):
            raise ValueError('Unexpected restore record headers')
        ws.cell(1,i,h)
    added=['Reset Method','Verification Method','Confirmation Wait (s)','Reset POST (s)','Reset Start Local','Reset Accepted Local','Ready Time Local','Check Time Local']
    for i,h in enumerate(added,len(HEADERS)+len(RESTORE_EXTRA)+1):
        if ws.cell(1,i).value not in (None,h):
            raise ValueError('Unexpected V1.0.4 record headers')
        ws.cell(1,i,h)
    expected = DEFAULT if record[5] in ('Reset','Web Reset') else record[6]
    d = state.get(record[2],{})
    milestones = [stamp(d.get(k)) for k in ('reset_started','reset_accepted','reset_ready','check_time')]
    ident_result = ('PASS' if tuple(identity) == tuple(record[3:5]) else 'FAIL') if identity else 'Not read'
    # Preserve legacy header; correct newly appended restore method where known.
    if record[5]=='Reset' and d.get('reset_started') is not None:
        mode='Web'
    ws.append(record + [*(identity or ('','')), ident_result, round(elapsed,2), expected, phase] + [display_value(k,snapshot.get(k,'')) for k in KEYS] + [mode,source_ip,reboot_seconds] + milestones + [
        ("Web" if d.get("reset_started") is not None else "Unknown / external") if record[5] in ("Reset","Web Reset") else "",
        "Read-Only" if record[5]=="Reset" else "",
        round(confirmation_seconds,2) if confirmation_seconds is not None else None,
        round(command_seconds,2) if command_seconds is not None else None,
        *[local_stamp(d.get(k)) for k in ("reset_started","reset_accepted","reset_ready","check_time")]])
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    if 'Batch Summary' in wb.sheetnames:
        del wb['Batch Summary']
    summary = wb.create_sheet('Batch Summary',0)
    summary.append(['Port','Assigned IP','MAC','GPON SN','LAN Setting','Reset Check','Restore Status','Reset Start UTC','Ready Time UTC','Check Time UTC','Batch Overall','Reset Method','Reset Start Local','Ready Time Local','Check Time Local'])
    for i in range(quantity):
        port = f'PB{i}'
        d = state.get(port,{})
        summary.append([port,f'192.168.1.{11+i}',d.get('mac',''),d.get('gpon',''),d.get('Setting','Pending'),d.get('Reset','Pending'),view(d)[1],stamp(d.get('reset_started')),stamp(d.get('reset_ready')),stamp(d.get('check_time')),batch_result(state,quantity),'Web' if d.get('reset_started') is not None else '',local_stamp(d.get('reset_started')),local_stamp(d.get('reset_ready')),local_stamp(d.get('check_time'))])
    summary.freeze_panes = 'A2'
    for sheet in (ws,summary):
        for cell in sheet[1]:
            cell.fill = PatternFill('solid',fgColor='203B59')
            cell.font = Font(color='FFFFFF',bold=True)
        for col in sheet.columns:
            width = min(48,max(13,max(len(str(c.value or '')) for c in col)+2))
            sheet.column_dimensions[get_column_letter(col[0].column)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if cell.value in ('PASS','FAIL'):
                    cell.fill = PatternFill('solid',fgColor='D7F0DF' if cell.value=='PASS' else 'FCE0E0')
                cell.alignment = Alignment(vertical='top')
    tmp = path.with_suffix('.tmp.xlsx')
    wb.save(tmp)
    os.replace(tmp,path)


def save_state(path,state):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state,indent=2),encoding='utf-8')
    os.replace(tmp,path)


def next_port(state,stage,current,quantity):
    ports=[f'PB{i}' for i in range(quantity)]
    start=ports.index(current)
    for p in ports[start+1:]+ports[:start]:
        d=state.get(p,{})
        if d.get(stage)!='PASS' and (stage=='Setting' or d.get('Setting')=='PASS'):
            return p
    return current
