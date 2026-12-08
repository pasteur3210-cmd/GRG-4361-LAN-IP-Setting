"""LAN-only configuration. Reject unfamiliar form layouts rather than guessing."""
import os
import re
import time
import socket
import subprocess
from bs4 import BeautifulSoup
from router_oqc.client import RouterClient, RouterError
from router_oqc.post_security import post_security_flag
from device_identity import read_actual_identity

DEFAULT = '192.168.1.1'
GOLDEN = {'interface': 'br0', 'ip': DEFAULT, 'mask': '255.255.255.0', 'lla': '0', 'snoop': '0', 'dhcp': '0'}
INITIAL_WAIT = 30.0
INITIAL_RETRY_INTERVAL = 2.0
TRANSIENT_CONNECTION_CODES = frozenset({'CONNECT_TIMEOUT', 'CONNECTION_FAILED', 'LEGACY_CONNECTION_FAILED', 'EMPTY_RESPONSE'})
FIELDS = 'wlanDisabled ip mask lan_vlan_id1 ipv6LLAIPmode Ipv6LLAIP ipv6_addr ipv6landnsmode Ipv6Dns1 Ipv6Dns2 ipv6lanprefixmode lanIpv6prefix snoop save submit-url lan_port_mask1 lan_port_mask2'.split()


def parse_lan(html):
    soup = BeautifulSoup(html, 'html.parser')
    form = soup.find('form', attrs={'name': 'tcpip', 'action': '/boaform/formTcpipLanSetup'})
    if form is None:
        raise ValueError('LAN form missing')
    fields = {}
    for name in FIELDS + ['csrftoken']:
        if name == 'snoop':
            match = re.findall(r'document\.tcpip\.snoop\[(\d+)\]\.checked\s*=\s*true\s*;', html)
            if len(match) != 1 or match[0] not in ('0', '1'):
                raise ValueError('Unknown snoop state')
            fields[name] = match[0]
            continue
        node = form.find(attrs={'name': name})
        if node is None:
            raise ValueError('Missing field: ' + name)
        if node.name == 'select':
            values = re.findall(r'(?<![\w])(?:document\.tcpip\.)?' + name + r'\.value\s*=\s*[\"\']?(\d+)[\"\']?\s*(?:;|\n)', html)
            if len(set(values)) != 1 or not node.find('option', value=values[0]):
                raise ValueError('Unknown select state: ' + name)
            fields[name] = values[0]
        elif node.has_attr('value'):
            fields[name] = node['value']
        else:
            raise ValueError('Missing value: ' + name)
    for name in ('if_dns_wan', 'if_delegated_wan'):
        node = form.find('select', attrs={'name': name})
        if node is None or node.find('option'):
            raise ValueError('Unsupported WAN selector: ' + name)
    if not fields['csrftoken'] or fields['save'] != 'Apply Changes' or fields['submit-url'] != '/tcpiplan.asp':
        raise ValueError('Invalid form')
    th = next((x for x in form.find_all('th') if x.get_text(strip=True) == 'InterfaceName:'), None)
    if th is None or th.find_next_sibling('td') is None:
        raise ValueError('Missing interface')
    return fields, th.find_next_sibling('td').get_text(strip=True)


def parse_dhcp(html):
    soup = BeautifulSoup(html, 'html.parser')
    form = soup.find('form', attrs={'name': 'dhcpd', 'action': '/boaform/formDhcpServer'})
    if form is None:
        raise ValueError('DHCP form missing')
    # Firmware initializes its actual radio state inside the form; earlier script contains generic branches.
    states = re.findall(r'document\.dhcpd\.dhcpdenable\[(\d+)\]\.checked\s*=\s*true\s*;', str(form))
    if len(states) != 1 or states[0] not in ('0', '1', '2'):
        raise ValueError('Unknown DHCP state')
    return states[0]


def payload(fields, target):
    data = [(k, target if k == 'ip' else fields[k]) for k in FIELDS]
    return dict(data + [('postSecurityFlag', str(post_security_flag(data))), ('csrftoken', fields['csrftoken'])])


def page(client, path):
    r = client._get(path, headers={'Referer': client.base_url})
    if r.status_code != 200 or 'Device Login' in r.text:
        raise ValueError('Read failed: ' + path)
    return r.text


def snapshot(client):
    dhcp = parse_dhcp(page(client, 'dhcpd.asp'))
    fields, interface = parse_lan(page(client, 'tcpiplan.asp'))
    return {'interface': interface, 'ip': fields['ip'], 'mask': fields['mask'], 'lla': fields['ipv6LLAIPmode'], 'snoop': fields['snoop'], 'dhcp': dhcp}, fields


def verify(actual, expected):
    differences = [f'{k}: expected {v}, actual {actual.get(k)}' for k, v in expected.items() if actual.get(k) != v]
    if differences:
        raise ValueError('; '.join(differences))


def occupied(ip):
    for port in (80, 443):
        try:
            with socket.create_connection((ip, port), timeout=0.6):
                return True
        except OSError:
            pass
    args = ['ping', '-n', '1', '-w', '800', ip] if os.name == 'nt' else ['ping', '-c', '1', '-W', '1', ip]
    result = subprocess.run(args, capture_output=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    # Windows ping can exit 0 on an ICMP unreachable response. Require an echo reply.
    return bool(re.search(rb"\bttl[= ]\s*\d+", result.stdout, re.I))


def log_arp(ip, log):
    """Read-only Windows neighbor diagnostic; never clear cache or require elevation."""
    if os.name != 'nt':
        return
    try:
        result = subprocess.run(['arp', '-a', ip], capture_output=True, timeout=1,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        # Keep only matching IP rows, independent of Windows display language.
        rows = [line.strip() for line in result.stdout.decode('ascii', errors='replace').splitlines()
                if line.split() and line.split()[0] == ip]
        log(f'ARP diagnostic {ip}: ' + ('; '.join(rows) if rows else 'no matching entry')
            + f' (exit={result.returncode})')
    except (OSError, subprocess.SubprocessError) as exc:
        log(f'ARP diagnostic unavailable: {type(exc).__name__}')


def initial_connection(connect, log, observe, clock=time.monotonic, sleep=time.sleep):
    """Retry only transient transport failures before any configuration write."""
    deadline = clock() + INITIAL_WAIT
    attempt = 0
    last = None
    while (remaining := deadline - clock()) > 0:
        attempt += 1
        log(f'Initial DUT connection {DEFAULT}: attempt {attempt}, remaining {remaining:.1f}s')
        observe('connection', f'Connecting ({attempt})')
        try:
            client = connect(DEFAULT, timeout=min(5.0, remaining))
        except RouterError as exc:
            if exc.code not in TRANSIENT_CONNECTION_CODES:
                raise
            last = exc
            log(f'Initial connection retry {attempt}: {exc.code}: {exc}')
            log_arp(DEFAULT, log)
            remaining = deadline - clock()
            if remaining > 0:
                observe('connection', f'Retrying connection ({attempt})')
                sleep(min(INITIAL_RETRY_INTERVAL, remaining))
            continue
        if clock() >= deadline:
            client.close()
            raise RouterError('CONNECT_TIMEOUT', 'Initial DUT connection timeout (30s); no configuration written')
        log(f'Initial DUT connection ready: attempt {attempt}')
        observe('connection', 'Connection ready')
        return client
    raise RouterError('CONNECT_TIMEOUT', f'Initial DUT connection timeout (30s); no configuration written; last: {last}')


def run(stage, target, identity, username, password, log, factory=RouterClient, probe=occupied, observe=lambda key, value: None, guard=lambda log: None):
    def connect(ip, timeout=5):
        c = factory(ip, protocol='http', timeout=timeout, debug=log)
        try:
            c.login(username, password)
            actual_identity = read_actual_identity(c)
            observe('identity', actual_identity)
            log(f'Identity at {ip}: expected {identity}; actual {actual_identity}')
            if actual_identity != identity:
                raise ValueError('DUT identity mismatch; BLOCKED')
            return c
        except Exception:
            c.close()
            raise
    if stage not in ('Setting', 'Reset') or target not in [f'192.168.1.{i}' for i in range(11, 19)]:
        raise ValueError('Invalid stage/target')
    guard(log)
    c = initial_connection(connect, log, observe, clock=time.monotonic, sleep=time.sleep) if stage == 'Setting' else connect(DEFAULT)
    try:
        actual, fields = snapshot(c)
        observe('snapshot', actual)
        log(('Readback: ' if stage == 'Reset' else 'Before: ') + str(actual))
        verify(actual, GOLDEN)
        if stage == 'Reset':
            return actual
        guard(log)
        if probe(target):
            raise ValueError('Target IP responds; BLOCKED')
        # Re-read form last so token comes from the active session and current page.
        fresh, _ = parse_lan(page(c, 'tcpiplan.asp'))
        verify(fresh, {k: fields[k] for k in FIELDS})
        try:
            r = c._post('boaform/formTcpipLanSetup', data=payload(fresh, target), allow_redirects=False, headers={'Referer': c.base_url + 'tcpiplan.asp'})
            log('Apply HTTP: ' + str(r.status_code))
            if r.status_code != 200:
                raise ValueError('Apply HTTP error')
        except RouterError:
            log('Apply connection interrupted; verify new IP without resending')
    finally:
        c.close()
    last = None
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            c = connect(target)
        except RouterError as exc:
            last = exc
            time.sleep(2)
            continue
        try:
            actual, after = snapshot(c)
            observe('snapshot', actual)
            log('After: ' + str(actual))
            verify(actual, dict(GOLDEN, ip=target))
            verify(after, dict({k: fields[k] for k in FIELDS}, ip=target))
            return actual
        finally:
            c.close()
    raise ValueError('New IP verification timeout: ' + str(last))


def inspect_identity(ip, username, password, log, factory=RouterClient):
    if ip not in [DEFAULT] + [f'192.168.1.{i}' for i in range(11, 19)]:
        raise ValueError('Invalid read address')
    c = factory(ip, protocol='http', timeout=5, debug=log)
    try:
        c.login(username, password)
        return read_actual_identity(c)
    finally:
        c.close()
