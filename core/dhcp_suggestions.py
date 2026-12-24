"""Eligibility and exact identity for the existing IPv4 DHCP renewal lane."""
from collections.abc import Mapping
import re
import unicodedata
from uuid import UUID

_GUID = re.compile(r"(?:\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})")
DhcpTarget = tuple[str, int, str]  # canonical GUID, index, literal alias


def _get(primary: object, key: str) -> object:
    return primary.get(key) if isinstance(primary, Mapping) else getattr(primary, key, None)


def canonical_dhcp_guid(value: object) -> str | None:
    if type(value) is not str or not _GUID.fullmatch(value):
        return None
    guid = UUID(value)
    return str(guid) if guid.int else None


def safe_dhcp_alias(value: object) -> bool:
    # ipconfig takes an alias pattern, not a GUID; never permit a wildcard,
    # option-like value, quote, control, ambiguous whitespace or empty alias.
    return (type(value) is str and 0 < len(value) <= 256 and value == value.strip()
            and not value.startswith(("/", "-"))
            and not any(c in '*?"\\' or unicodedata.category(c)[0] == "C"
                        or unicodedata.category(c) in ("Zl", "Zp") for c in value))


def dhcp_target_identity(primary: object) -> DhcpTarget | None:
    guid = canonical_dhcp_guid(_get(primary, "interface_guid"))
    index = _get(primary, "if_index")
    alias = _get(primary, "name")
    if (guid is None or type(index) is not int or not 1 <= index <= 0xFFFFFFFF
            or not safe_dhcp_alias(alias)):
        return None
    return (guid, index, alias)


def can_suggest_ipv4_renew(primary: object) -> bool:
    """Require explicit enabled mode plus existing address-origin evidence.

    Configured DHCP alone does not expand suggestions to otherwise eligible
    interfaces. Saved evidence is never execution authorization.
    """
    status = _get(primary, "status")
    return (dhcp_target_identity(primary) is not None
            and (_get(primary, "dhcp_renew_qualified") is True
                 if isinstance(primary, Mapping)
                 else _get(primary, "dhcp_renew_identity_valid") is True)
            and type(status) is str and status.casefold() == "up"
            and _get(primary, "is_virtual") is False
            and _get(primary, "dhcp") is True
            and _get(primary, "ipv4_dhcp_enabled") is True)


def resolve_dhcp_target(rows: object, target: DhcpTarget, *, require_origin: bool) -> object | None:
    """Require one owner of each of GUID, index and case-insensitive alias.

    After release, DHCP-origin address evidence may legitimately disappear.
    The fresh explicit configured state remains mandatory for renew.
    """
    if type(rows) is not list:
        return None
    guid, index, alias = target
    by_guid = [a for a in rows if canonical_dhcp_guid(_get(a, "interface_guid")) == guid]
    by_index = [a for a in rows if type(_get(a, "if_index")) is int and _get(a, "if_index") == index]
    by_alias = [a for a in rows if type(_get(a, "name")) is str
                and _get(a, "name").casefold() == alias.casefold()]
    if not (len(by_guid) == len(by_index) == len(by_alias) == 1
            and by_guid[0] is by_index[0] is by_alias[0]):
        return None
    row = by_guid[0]
    status = _get(row, "status")
    if (dhcp_target_identity(row) != target
            or _get(row, "dhcp_renew_identity_valid") is not True
            or type(status) is not str or status.casefold() != "up"
            or _get(row, "is_virtual") is not False
            or _get(row, "ipv4_dhcp_enabled") is not True
            or (require_origin and _get(row, "dhcp") is not True)):
        return None
    return row


def qualify_dhcp_renew(primary: object, rows: object) -> bool:
    """Local scope qualification; save only this boolean, not raw identities."""
    target = dhcp_target_identity(primary)
    return (target is not None and can_suggest_ipv4_renew(primary)
            and resolve_dhcp_target(rows, target, require_origin=True) is primary)
