"""Neutral observations of already collected secondary IPv4 state."""
from __future__ import annotations

from collections import Counter
from ipaddress import IPv4Address, IPv4Network

from ..models import Metric
from ..platform_win import AdapterInfo

_LINK_LOCAL = IPv4Network("169.254.0.0/16")
_MAX_ROWS = 8
SECONDARY_NOTE_KEYS = frozenset({
    "check.secondary_ipv4.dhcp_enabled",
    "check.secondary_ipv4.dhcp_disabled",
    "check.secondary_ipv4.dhcp_unknown",
    "check.secondary_ipv4.omitted",
})


def _only_observed_link_local(values: object) -> bool:
    # A silent provider failure/empty list is not evidence of an address.
    if not isinstance(values, list) or not values:
        return False
    try:
        return all(isinstance(value, str) and IPv4Address(value) in _LINK_LOCAL
                   for value in values)
    except ValueError:
        return False


def secondary_ipv4_metrics(
    adapters: list[AdapterInfo], primary: AdapterInfo | None,
) -> tuple[list[Metric], int]:
    """Use only this snapshot. Never infer DHCP origin or change an action plan.

    Require a selected primary from the same snapshot and unique positive
    interface indices to keep the secondary identity unambiguous.
    """
    if primary is None or not any(adapter is primary for adapter in adapters):
        return [], 0
    counts = Counter(a.if_index for a in adapters if type(a.if_index) is int and a.if_index > 0)
    found: list[Metric] = []
    total = 0
    for a in adapters:
        if (a is primary or not a.up or a.is_virtual or type(a.if_index) is not int
                or counts[a.if_index] != 1 or not isinstance(a.name, str)
                or not a.name.strip() or not _only_observed_link_local(a.ipv4)):
            continue
        total += 1
        if len(found) >= _MAX_ROWS:
            continue
        # repr escapes embedded controls/bidi formatting while retaining
        # printable CJK; the numeric index remains visible if name is long.
        label = repr(a.name if len(a.name) <= 120 else a.name[:120] + "…")
        note = ("check.secondary_ipv4.dhcp_enabled" if a.ipv4_dhcp_enabled is True else
                "check.secondary_ipv4.dhcp_disabled" if a.ipv4_dhcp_enabled is False else
                "check.secondary_ipv4.dhcp_unknown")
        found.append(Metric("metric.secondary_ipv4_link_local", f"{label} [ifIndex {a.if_index}]",
                            note, ok=None))
    if total > len(found):
        found.append(Metric("metric.secondary_ipv4_more", str(total - len(found)),
                            "check.secondary_ipv4.omitted", ok=None))
    return found, total
