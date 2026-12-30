"""Explicit local physical Ethernet link-rate facts, no throughput test or writes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_LIMIT = 64
_UINT64_MAX = (1 << 64) - 1
_COUNT_KEYS = ("total", "invalid", "excluded", "medium_unknown", "connection_unknown", "disconnected", "connected")

# MSFT_NetAdapter documents NdisPhysicalMedium 14 (802.3) separately
# from NdisMedium 0 (which is not proof of a physical wired adapter).
_PROJECT_PS = r"""
function Read-WiredRate($r,$name) {
    $p=$r.CimInstanceProperties[$name]
    if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::UInt64 -and
        $p.Value -is [uint64] -and $p.Value -gt 0 -and $p.Value -lt [uint64]::MaxValue) {
        return $p.Value
    }
    return $null
}
# NDIS operational-down flag is not an authentication verdict. Only the
# provider's exact typed indication and coherent operational status count.
function Read-WiredAuthIndicator($r) {
    $op=$r.CimInstanceProperties['InterfaceOperationalStatus']
    $flag=$r.CimInstanceProperties['OperationalStatusDownDefaultPortNotAuthenticated']
    if ($null -eq $op -or $null -eq $flag -or
        $op.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
        $op.Value -isnot [uint32] -or $op.Value -notin @(1,2) -or
        $flag.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
        $flag.Value -isnot [bool]) { return $null }
    if ($flag.Value) {
        if ($op.Value -eq 2) { return 'reported' }
        return $null
    }
    return 'not_reported'
}
function Project-WiredLinks($rows) {
    if ($rows.Count -gt 65) { throw 'Unexpected result size' }
    $n=[Math]::Min(64,$rows.Count)
    $counts=@{total=$n;invalid=0;excluded=0;medium_unknown=0;connection_unknown=0;disconnected=0;connected=0;capped=($rows.Count -gt 64)}
    $pairs=[System.Collections.Generic.List[object]]::new()
    for ($i=0; $i -lt $n; $i++) {
        $r=$rows[$i]
        try {
            if ($r -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
                $r.CimSystemProperties.ClassName -ine 'MSFT_NetAdapter' -or
                ([string]$r.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
                $counts.invalid++; continue
            }
            $h=$r.CimInstanceProperties['HardwareInterface']; $v=$r.CimInstanceProperties['Virtual']
            if ($null -eq $h -or $null -eq $v -or
                $h.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or $h.Value -isnot [bool] -or
                $v.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or $v.Value -isnot [bool]) {
                $counts.invalid++; continue
            }
            if (-not $h.Value -or $v.Value) { $counts.excluded++; continue }
            $m=$r.CimInstanceProperties['NdisPhysicalMedium']
            if ($null -eq $m -or $m.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
                $m.Value -isnot [uint32] -or $m.Value -eq 0 -or $m.Value -ge 19) {
                $counts.medium_unknown++; continue
            }
            if ($m.Value -ne 14) { $counts.excluded++; continue }
            $c=$r.CimInstanceProperties['MediaConnectState']
            if ($null -eq $c -or $c.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
                $c.Value -isnot [uint32] -or $c.Value -notin @(1,2)) {
                $counts.connection_unknown++; continue
            }
            if ($c.Value -eq 2) { $counts.disconnected++; continue }
            $rx=$null; $tx=$null; $auth=$null
            try { $rx=Read-WiredRate $r 'ReceiveLinkSpeed' } catch {}
            try { $tx=Read-WiredRate $r 'TransmitLinkSpeed' } catch {}
            try { $auth=Read-WiredAuthIndicator $r } catch {}
            $pairs.Add(@{rx=$rx;tx=$tx;auth_indicator=$auth})
            $counts.connected++
        } catch { $counts.invalid++ }
    }
    $counts.pairs=$pairs.ToArray()
    return $counts
}
"""
_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $rows=@(Get-NetAdapter -Physical -ErrorAction Stop | Select-Object -First 65)
        Project-WiredLinks $rows | ConvertTo-Json -Depth 4 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class WiredRatePair:
    rx: int | None = None
    tx: int | None = None
    auth_indicator: str | None = None


@dataclass(frozen=True)
class WiredSnapshot:
    state: str = "unavailable"
    total: int = 0
    invalid: int = 0
    excluded: int = 0
    medium_unknown: int = 0
    connection_unknown: int = 0
    disconnected: int = 0
    connected: int = 0
    capped: bool = False
    pairs: tuple[WiredRatePair, ...] = ()


@dataclass(frozen=True)
class WiredReadResult:
    owner: object
    snapshot: WiredSnapshot


def _valid_rate(value: object) -> bool:
    return value is None or (type(value) is int and 0 < value < _UINT64_MAX)


def _valid_auth_indicator(value: object) -> bool:
    return value is None or (type(value) is str and value in ("reported", "not_reported"))


def valid_result(value: object) -> bool:
    if type(value) is not WiredSnapshot or type(value.state) is not str or type(value.capped) is not bool:
        return False
    if not all(type(getattr(value, key)) is int and 0 <= getattr(value, key) <= _LIMIT for key in _COUNT_KEYS):
        return False
    if type(value.pairs) is not tuple or len(value.pairs) != value.connected:
        return False
    if any(type(pair) is not WiredRatePair or not _valid_rate(pair.rx) or not _valid_rate(pair.tx)
           or not _valid_auth_indicator(pair.auth_indicator) for pair in value.pairs):
        return False
    if value.state in ("unavailable", "malformed"):
        return not value.capped and not any(getattr(value, key) for key in _COUNT_KEYS)
    return (value.state == "observed" and value.total == sum(getattr(value, key) for key in _COUNT_KEYS[1:])
            and (not value.capped or value.total == _LIMIT))


def validate_result(raw: object) -> WiredSnapshot:
    malformed = WiredSnapshot("malformed")
    if type(raw) is not dict or set(raw) != set(_COUNT_KEYS) | {"capped", "pairs"}:
        return malformed
    pairs = raw["pairs"]
    if type(pairs) is not list or len(pairs) > _LIMIT:
        return malformed
    if any(type(pair) is not dict or set(pair) != {"rx", "tx", "auth_indicator"} for pair in pairs):
        return malformed
    value = WiredSnapshot("observed", *(raw[key] for key in _COUNT_KEYS), raw["capped"],
                          tuple(WiredRatePair(pair["rx"], pair["tx"], pair["auth_indicator"]) for pair in pairs))
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate wired link key")
        result[key] = value
    return result


def read_wired_rates() -> WiredSnapshot:
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return WiredSnapshot()
    if type(rc) is not int or rc != 0:
        return WiredSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 8192:
        return WiredSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return WiredSnapshot("malformed")


def read_owned_wired_rates(*, owner: object) -> WiredReadResult:
    return WiredReadResult(owner, read_wired_rates())


def status_key(value: WiredSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.capped:
        return "capped"
    if not value.total:
        return "empty"
    uncertain = value.invalid or value.medium_unknown or value.connection_unknown
    if not value.connected:
        return "unknown" if uncertain else "no_connected"
    if not any(pair.rx is not None or pair.tx is not None for pair in value.pairs):
        return "unknown"
    if uncertain or any(pair.rx is None or pair.tx is None for pair in value.pairs):
        return "partial"
    return "result"


def _rate_label(value: int | None) -> str:
    if value is None:
        return t("wired_rates.value_unknown")
    # Exact decimal Mbit/s from integer bit/s, no float or inferred speed.
    whole, frac = divmod(value, 1_000_000)
    digits = str(whole) + (("." + f"{frac:06d}".rstrip("0")) if frac else "")
    return t("wired_rates.rate", value=digits)


def display_lines(value: WiredSnapshot) -> list[str]:
    if not valid_result(value):
        value = WiredSnapshot("malformed")
    lines = [t("wired_rates." + status_key(value))]
    if value.state == "observed":
        lines.append(t("wired_rates.counts", **{key: getattr(value, key) for key in _COUNT_KEYS}))
        for index, pair in enumerate(value.pairs, 1):
            lines.append(t("wired_rates.row", index=index, rx=_rate_label(pair.rx), tx=_rate_label(pair.tx)))
            auth_label = ("wired_rates.value_unknown" if pair.auth_indicator is None
                          else "wired_rates.auth_" + pair.auth_indicator)
            lines.append(t("wired_rates.auth_row", index=index, state=t(auth_label)))
    lines.append(t("wired_rates.caution"))
    return lines
