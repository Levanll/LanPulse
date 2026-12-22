"""Read-only exact host-token lookup in caller-supplied saved HOSTS text."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import ipaddress
import re

_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
_NUMERIC = re.compile(r'(?:[0-9]+|0x[0-9a-f]+)')
DISPLAY_LIMIT = 20


class AddressKind(str, Enum):
    UNSPECIFIED = 'unspecified'
    LOOPBACK = 'loopback'
    BROADCAST = 'broadcast'
    LINK_LOCAL = 'link_local'
    MAPPED = 'mapped'
    IPV4 = 'ipv4'
    IPV6 = 'ipv6'


@dataclass(frozen=True)
class HostMatch:
    line: int
    kind: AddressKind


@dataclass(frozen=True)
class HostLookup:
    total: int
    rows: tuple[HostMatch, ...]


def normalize_hosts_name(value: str) -> str | None:
    # No network use: local/single-label names are allowed, unlike destination lookup.
    if not isinstance(value, str) or not value.isascii():
        return None
    host = value.lower().removesuffix('.')
    if not 1 <= len(host) <= 253:
        return None
    labels = host.split('.')
    if (not all(_LABEL.fullmatch(label) for label in labels)
            or all(_NUMERIC.fullmatch(label) for label in labels)):
        return None
    return host


def _address_kind(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> AddressKind:
    if getattr(ip, 'ipv4_mapped', None) is not None:
        return AddressKind.MAPPED
    if ip.is_unspecified:
        return AddressKind.UNSPECIFIED
    if ip.is_loopback:
        return AddressKind.LOOPBACK
    if ip.version == 4 and int(ip) == 0xffffffff:
        return AddressKind.BROADCAST
    if ip.is_link_local:
        return AddressKind.LINK_LOCAL
    return AddressKind.IPV4 if ip.version == 4 else AddressKind.IPV6


def lookup_saved_hosts(text: str, value: str) -> HostLookup | None:
    """Search a strict subset of parsed rows, not Windows resolver behavior.

    Only standard CR/LF lines and ASCII host tokens are interpreted. Skip rows
    with malformed addresses or any malformed alias. Count each line once.
    Returned rows contain no address/name, including the requested name.
    """
    wanted = normalize_hosts_name(value)
    if wanted is None:
        return None
    total = 0
    rows: list[HostMatch] = []
    for line, raw in enumerate(re.split(r'\r\n|\r|\n', text.removeprefix('\ufeff')), 1):
        body = raw.split('#', 1)[0].strip(' \t')
        parts = re.split(r'[ \t]+', body)
        if len(parts) < 2 or '%' in parts[0]:
            continue
        try:
            ip = ipaddress.ip_address(parts[0])
        except ValueError:
            continue
        names = [normalize_hosts_name(alias) for alias in parts[1:]]
        if None in names or wanted not in names:
            continue
        total += 1
        if len(rows) < DISPLAY_LIMIT:
            rows.append(HostMatch(line, _address_kind(ip)))
    return HostLookup(total, tuple(rows))
