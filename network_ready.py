"""Read-only adapter inventory and reserved DUT address safety checks."""
import ipaddress
import socket

import psutil

RESERVED = frozenset(['192.168.1.1'] + [f'192.168.1.{i}' for i in range(11, 19)])
TEST_NET = ipaddress.IPv4Network('192.168.1.0/24')


class NetworkConfigurationError(ValueError):
    """A network safety prerequisite could not be established."""


def check_network(log):
    """Never modify adapters; fail closed when inventory or a reserved IP is unsafe."""
    try:
        addresses = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        active = []
        for name, entries in addresses.items():
            ipv4 = [entry.address for entry in entries if entry.family == socket.AF_INET]
            if not ipv4:
                continue
            if name not in stats:
                raise ValueError(f'Adapter state unavailable: {name}')
            if stats[name].isup:
                active.extend((name, ipaddress.IPv4Address(ip)) for ip in ipv4)
    except Exception as exc:
        raise NetworkConfigurationError(f'PC adapter inventory unavailable; BLOCKED: {exc}') from exc
    for name, ip in active:
        log(f'PC IPv4 adapter: {name}: {ip}')
    conflicts = [(name, str(ip)) for name, ip in active if str(ip) in RESERVED]
    if conflicts:
        details = '; '.join(f'{name}: {ip}' for name, ip in conflicts)
        raise NetworkConfigurationError('PC IP conflict; BLOCKED: ' + details
                                        + '. Disable the conflicting adapter or change its IP. Recommended test PC IP: 192.168.1.100.')
    same_net = {name for name, ip in active if ip in TEST_NET}
    if len(same_net) > 1:
        log('WARNING: Multiple active adapters on DUT subnet: ' + ', '.join(sorted(same_net))
            + '. Confirm isolated test network and routing.')
