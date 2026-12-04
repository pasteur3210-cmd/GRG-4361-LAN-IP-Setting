"""Identity-based, order-independent restoration. Never replay a reset POST."""
import time
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
from lan import DEFAULT, GOLDEN, occupied, page, snapshot, verify
from router_oqc.client import RouterClient, RouterError
from router_oqc.post_security import post_security_flag
from device_identity import read_actual_identity
from restore_timing import check_allowed, HOLD

IPS = [DEFAULT] + [f'192.168.1.{i}' for i in range(11, 19)]
RESET_PATH = 'boaform/admin/formSaveConfig'


def reset_payload(html):
    soup = BeautifulSoup(html, 'html.parser')
    forms = soup.find_all('form', attrs={'name': 'resetConfig'})
    if len(forms) != 1:
        raise ValueError('Reset form missing or ambiguous')
    form = forms[0]
    if form.get('action') != '/' + RESET_PATH or form.get('method', '').upper() != 'POST':
        raise ValueError('Unexpected reset form action')
    inputs = form.find_all('input')
    names = [x.get('name') for x in inputs]
    if names != ['reset', 'submit-url', 'postSecurityFlag', 'csrftoken']:
        raise ValueError('Unexpected reset fields')
    data = {x['name']: x.get('value', '') for x in inputs}
    if data['reset'] != 'Reset' or data['submit-url'] != '/saveconf.asp' or not data['csrftoken']:
        raise ValueError('Invalid reset form values')
    data['postSecurityFlag'] = str(post_security_flag(list(data.items())[:2]))
    return data


def match_port(state, identity, quantity):
    hits = [p for p, d in state.items() if d.get('mac') == identity[0] or d.get('gpon') == identity[1]]
    if len(hits) != 1:
        raise ValueError('Unknown or duplicate DUT identity; BLOCKED')
    p = hits[0]
    d = state[p]
    if p not in [f'PB{i}' for i in range(quantity)] or (d.get('mac'), d.get('gpon')) != identity or d.get('Setting') != 'PASS':
        raise ValueError('DUT identity or Setting mismatch; BLOCKED')
    return p


def detect(probe=occupied):
    with ThreadPoolExecutor(max_workers=9) as pool:
        found = [ip for ip, yes in zip(IPS, pool.map(probe, IPS)) if yes]
    if len(found) != 1:
        raise ValueError(f'Expected one isolated DUT; detected {found}; BLOCKED')
    return found[0]


def connect(ip, user, pwd, log, factory=RouterClient, attempts=3, sleep=time.sleep):
    for n in range(attempts):
        c = factory(ip, protocol='http', timeout=5, debug=log)
        try:
            c.login(user, pwd)
            return c, read_actual_identity(c)
        except Exception as exc:
            c.close()
            log(f'Login/read attempt {n+1}: {exc}')
            if n+1 == attempts:
                raise
            sleep(5)


def execute(mode, state, quantity, user, pwd, log, observe, confirm, mark_sent,
            factory=RouterClient, probe=occupied, sleep=time.sleep, clock=time.monotonic,
            deferred=False, mark_accepted=None, wall_clock=time.time):
    ip = detect(probe)
    log('Detected IP: ' + ip)
    observe('source_ip', ip)
    c, ident = connect(ip, user, pwd, log, factory, sleep=sleep)
    try:
        observe('identity', ident)
        p = match_port(state, ident, quantity)
        observe('port', p)
        target = f'192.168.1.{11+int(p[2:])}'
        if mode == 'Manual' or ip == DEFAULT:
            if deferred:
                check_allowed(state[p], wall_clock())
            actual, _ = snapshot(c)
            observe('snapshot', actual)
            if ip != DEFAULT:
                raise ValueError('ip: DUT not restored; detected '+ip)
            verify(actual, GOLDEN)
            return p
        if mode != 'Web' or ip != target:
            raise ValueError('Assigned IP mismatch; BLOCKED')
        if state[p].get('Reset') == 'PASS' or state[p].get('reset_sent'):
            raise ValueError('Already reset or previous reset uncertain; use read-only check; BLOCKED')
        if probe(DEFAULT):
            raise ValueError('Default IP occupied; BLOCKED')
        if not confirm(p, ip, ident):
            raise ValueError('Cancelled; no reset sent')
        if read_actual_identity(c) != ident or probe(DEFAULT):
            raise ValueError('Identity changed or default IP occupied; BLOCKED')
        data = reset_payload(page(c, 'saveconf.asp'))
        mark_sent(p)
        started = clock()
        try:
            r = c._post(RESET_PATH, data=data, allow_redirects=False, headers={'Referer': c.base_url+'saveconf.asp'})
            log(f'Reset HTTP {r.status_code}; reboot response: {"rebooting" in r.text.lower()}')
            if deferred:
                if r.status_code != 200 or 'rebooting' not in r.text.lower():
                    raise ValueError('Reset response uncertain; do not resend')
                mark_accepted(p)
                observe('accepted', True)
        except RouterError as exc:
            log(f'Reset response uncertain: {exc}; never resend')
            if deferred:
                raise ValueError('Reset response uncertain; do not resend') from exc
    finally:
        c.close()
    if deferred:
        hold_start = clock()
        while clock()-hold_start < HOLD:
            sleep(min(1, HOLD-(clock()-hold_start)))
        return p
    while clock()-started < 60:
        observe('waiting', int(clock()-started))
        sleep(min(1, max(0, 60-(clock()-started))))
    last = 'not ready'
    while clock()-started < 120:
        observe('waiting', int(clock()-started))
        try:
            c, actual_id = connect(DEFAULT, user, pwd, log, factory, attempts=1, sleep=sleep)
        except Exception as exc:
            last = str(exc)
            sleep(5)
            continue
        try:
            observe('identity', actual_id)
            if actual_id != ident:
                raise ValueError('Post-reset identity mismatch; BLOCKED')
            actual, _ = snapshot(c)
            observe('snapshot', actual)
            verify(actual, GOLDEN)
            observe('reboot_seconds', round(clock()-started, 2))
            return p
        finally:
            c.close()
    raise ValueError('Reset verification timeout; do not resend: '+last)
