"""Eligibility for recommending (not executing) an IPv4 DHCP renew."""
from collections.abc import Mapping


def can_suggest_ipv4_renew(primary: object) -> bool:
    """Accept a live adapter or saved evidence, but not unavailable/ambiguous state."""
    def get(key: str) -> object:
        if isinstance(primary, Mapping):
            return primary.get(key)
        return getattr(primary, key, None)

    name, status = get("name"), get("status")
    return (isinstance(name, str) and bool(name.strip())
            and isinstance(status, str) and status.casefold() == "up"
            and get("is_virtual") is False and get("dhcp") is True
            # Disabled can veto existing evidence; enabled alone is never enough.
            and get("ipv4_dhcp_enabled") is not False)
