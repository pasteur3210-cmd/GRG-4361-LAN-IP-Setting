"""Persistent per-DUT reset milestones; countdown is not a verification result."""
import time
from datetime import datetime, timezone

WAIT = 62
HOLD = 5


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec='seconds') if value is not None else ''


def begin(d, now):
    d.update(reset_sent=True, reset_started=now, reset_accepted=None, Reset='In progress')


def accept(d, now):
    d.update(reset_accepted=now, reset_ready=now+WAIT, Reset='Pending')


def view(d, now=None):
    now = time.time() if now is None else now
    if d.get('Reset') == 'PASS' and d.get('Setting') == 'PASS':
        return '00:00', 'Completed', 'pass', 'Done'
    if d.get('reset_sent') and d.get('reset_accepted') is None:
        return '--:--', 'Uncertain', 'fail', 'Check manually; no resend'
    if d.get('Reset') == 'FAIL':
        return '--:--', 'FAIL', 'fail', 'Read-only retry'
    accepted = d.get('reset_accepted')
    if accepted is not None and d.get('reset_sent'):
        elapsed = max(0, now-accepted)
        remaining = max(0, WAIT-int(elapsed))
        timer = f'{remaining//60:02d}:{remaining%60:02d}'
        if elapsed < HOLD:
            return timer, 'Keep cable', 'hold', 'Keep RJ-45 + power'
        if elapsed < WAIT:
            return timer, 'Rebooting', 'reboot', 'Unplug RJ-45 only'
        return timer, 'Ready for Check', 'ready', 'Connect and check'
    if d.get('reset_sent'):
        return '--:--', 'Uncertain', 'fail', 'Check manually; no resend'
    return '--:--', 'Not started', 'pending', 'Web Reset' if d.get('Setting') == 'PASS' else 'LAN Setting'


def check_allowed(d, now):
    accepted = d.get('reset_accepted')
    if d.get('reset_sent') and accepted is not None and now < accepted+WAIT:
        raise ValueError('DUT reboot countdown active; BLOCKED')
