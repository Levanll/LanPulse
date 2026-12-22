"""Add a neutral address-state fact without changing network selection or repair."""
from ..i18n import t
from ..models import Metric

_KNOWN = ("invalid","tentative","duplicate","deprecated","preferred")


def reported_state(primary) -> str | None:
    value=getattr(primary,"ipv4_primary_address_state",None)
    return value if type(value) is str and value in _KNOWN else None


def nonpreferred(primary) -> bool:
    state=reported_state(primary)
    return state is not None and state!="preferred"


def state_metric(primary) -> Metric | None:
    if not primary.primary_ipv4:
        return None
    return Metric("metric.ipv4_address_state",t("check.ip.state."+ (reported_state(primary) or "unknown")),
                  t("check.ip.state_note"),ok=None)
