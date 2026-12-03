"""Read actual DUT identity, using the same Web pages and parsing rules as FQC V1.0.12.
Fail closed on HTTP errors, missing fields, or malformed values.
"""
import re
from bs4 import BeautifulSoup


def _rows(html):
    soup = BeautifulSoup(html, 'html.parser')
    rows = {}
    for th in soup.find_all('th'):
        td = th.find_next('td')
        if td:
            key = ' '.join(th.get_text(' ', strip=True).replace('\xa0', ' ').split()).rstrip(':')
            rows[key] = ' '.join(td.get_text(' ', strip=True).replace('\xa0', ' ').split())
    return rows


def parse_actual_identity(status_html, gpon_html):
    mac_raw = _rows(status_html).get('MAC Address', '')
    mac = re.sub(r'[^0-9A-Fa-f]', '', mac_raw).upper()
    gpon = _rows(gpon_html).get('Serial Number', '').strip().upper()
    if not re.fullmatch(r'[0-9A-F]{12}', mac):
        raise ValueError('DEVICE IDENTITY READ ERROR: status.asp MAC missing/malformed')
    if not re.fullmatch(r'CMTD[0-9A-F]{8}', gpon):
        raise ValueError('DEVICE IDENTITY READ ERROR: gpon.asp serial missing/malformed')
    if gpon != 'CMTD' + mac[-8:]:
        raise ValueError('DEVICE IDENTITY MISMATCH: DUT GPON SN does not match DUT MAC rule')
    return mac, gpon


def read_actual_identity(client):
    pages = []
    for path in ('status.asp', 'gpon.asp'):
        response = client._get(path)
        if response.status_code != 200 or 'Device Login' in response.text:
            raise ValueError('DEVICE IDENTITY READ ERROR: unavailable/authentication failure: ' + path)
        pages.append(response.text)
    return parse_actual_identity(*pages)


def ensure_device_matches(client, scanned_mac, scanned_gpon):
    actual_mac, actual_gpon = read_actual_identity(client)
    if (actual_mac, actual_gpon) != (scanned_mac, scanned_gpon):
        raise ValueError('DEVICE IDENTITY MISMATCH: scanned MAC=' + scanned_mac
                         + ', DUT MAC=' + actual_mac + '; scanned GPON=' + scanned_gpon
                         + ', DUT GPON=' + actual_gpon + '. WAN write BLOCKED.')
    return actual_mac, actual_gpon
