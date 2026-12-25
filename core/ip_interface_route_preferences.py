"""Explicit configuration of one IP interface record; no route or network probe."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import platform_win as pw
from .i18n import t

_FAMILIES = ("ipv4", "ipv6")
_FLAGS = ("enabled", "disabled", "unknown")
_MAX_INDEX = 4294967294
_MAX_METRIC = 4294967295
_WIRE_STATES = ("none", "multiple", "unavailable")


def normalize_index(text: object) -> int | None:
    if type(text) is not str or not 1 <= len(text) <= 10 or re.fullmatch(r"[1-9][0-9]{0,9}", text) is None:
        return None
    index = int(text)
    return index if index <= _MAX_INDEX else None


def normalize_family(family: object) -> str | None:
    return family if type(family) is str and family in _FAMILIES else None


_PROJECT_PS = r"""
function Get-RoutePrefIndex([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,9}\z') { throw 'Invalid index' }
    [uint32]$index=0
    if (-not [uint32]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$index) -or
        $index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    return $index
}
function Get-RoutePrefFamily([object]$family) {
    if ($family -is [string] -and $family -ceq 'ipv4') { return [uint16]2 }
    if ($family -is [string] -and $family -ceq 'ipv6') { return [uint16]23 }
    throw 'Invalid family'
}
function Read-RoutePrefProperty($row,[string]$name,[string]$kind,[Type]$boxed) {
    $p=$row.CimInstanceProperties[$name]
    if ($null -eq $p -or $p.CimType.ToString() -cne $kind -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxed) { return $null }
    return $p.Value
}
function Get-RoutePrefFlag($row,[string]$name) {
    $v=Read-RoutePrefProperty $row $name 'UInt8' ([byte])
    if ($null -eq $v) { return 'unknown' }
    if ($v -eq 0) { return 'disabled' }
    if ($v -eq 1) { return 'enabled' }
    return 'unknown'
}
function Project-RoutePreferences([object[]]$rows,[object]$text,[object]$family) {
    $index=Get-RoutePrefIndex $text
    $af=Get-RoutePrefFamily $family
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -ne 1) { return @{state='multiple'} }
    $row=$rows[0]
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        $row.CimSystemProperties.ClassName -ine 'MSFT_NetIPInterface' -or
        ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
        return @{state='unavailable'}
    }
    $idx=Read-RoutePrefProperty $row 'InterfaceIndex' 'UInt32' ([uint32])
    $actual=Read-RoutePrefProperty $row 'AddressFamily' 'UInt16' ([uint16])
    $store=Read-RoutePrefProperty $row 'Store' 'UInt8' ([byte])
    $compartment=Read-RoutePrefProperty $row 'CompartmentId' 'UInt32' ([uint32])
    # Default compartment is a request scope, not proven by nonzero CompartmentId.
    if ($null -eq $idx -or $idx -ne $index -or $null -eq $actual -or $actual -ne $af -or
        $null -eq $store -or $store -ne 1 -or $null -eq $compartment -or $compartment -eq 0) {
        return @{state='unavailable'}
    }
    $ignore=Get-RoutePrefFlag $row 'IgnoreDefaultRoutes'
    $auto=Get-RoutePrefFlag $row 'AutomaticMetric'
    $metric=Read-RoutePrefProperty $row 'InterfaceMetric' 'UInt32' ([uint32])
    return @{state='observed';ignore=$ignore;automatic=$auto;metric=$metric}
}
function Observe-RoutePreferences([scriptblock]$read,[object]$text,[object]$family) {
    $index=Get-RoutePrefIndex $text
    $af=Get-RoutePrefFamily $family
    try {
        $rows=@(& $read $index $af 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-RoutePreferences $rows $text $family
    } catch { return @{state='unavailable'} }
}
"""

# Production-only delegate. Synthetic tests invoke the projector with an injected reader.
_PROVIDER_PS = r"""
$readPreferences={
    param([uint32]$index,[uint16]$af)
    if ($index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    if ($af -eq 2) { $name='IPv4' }
    elseif ($af -eq 23) { $name='IPv6' }
    else { throw 'Invalid family' }
    NetTCPIP\Get-NetIPInterface -InterfaceIndex $index -AddressFamily $name -PolicyStore ActiveStore -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 2
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
    $ProgressPreference='SilentlyContinue'
    $WarningPreference='SilentlyContinue'
    $VerbosePreference='SilentlyContinue'
    $DebugPreference='SilentlyContinue'
    $InformationPreference='SilentlyContinue'
""" + _PROJECT_PS + _PROVIDER_PS + r"""
    try {
        $result=@(Observe-RoutePreferences $readPreferences '__INDEX__' '__FAMILY__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 3 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class RoutePreferenceSnapshot:
    state: str = "unavailable"
    ignore: str = "unknown"
    automatic: str = "unknown"
    metric: int | None = None


@dataclass(frozen=True)
class RoutePreferenceReadResult:
    owner: object
    snapshot: RoutePreferenceSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not RoutePreferenceSnapshot or type(value.state) is not str:
        return False
    if any(type(f) is not str or f not in _FLAGS for f in (value.ignore, value.automatic)):
        return False
    if value.state in (*_WIRE_STATES, "malformed"):
        return value.ignore == value.automatic == "unknown" and value.metric is None
    return value.state == "observed" and (
        value.metric is None or type(value.metric) is int and 0 <= value.metric <= _MAX_METRIC)


def validate_result(raw: object) -> RoutePreferenceSnapshot:
    bad = RoutePreferenceSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _WIRE_STATES:
        return RoutePreferenceSnapshot(raw["state"]) if set(raw) == {"state"} else bad
    if raw["state"] != "observed" or set(raw) != {"state", "ignore", "automatic", "metric"}:
        return bad
    value = RoutePreferenceSnapshot(raw["state"], raw["ignore"], raw["automatic"], raw["metric"])
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate route preference key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite route preference value")


def read_owned_route_preferences(*, owner: object, index: str, family: str) -> RoutePreferenceReadResult:
    # run_cmd failure text can include the raw script/index. Never propagate it.
    try:
        number = normalize_index(index)
        af = normalize_family(family)
        if number is None or af is None or not pw.IS_WINDOWS:
            return RoutePreferenceReadResult(owner, RoutePreferenceSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__INDEX__", str(number)).replace("__FAMILY__", af),
                               timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return RoutePreferenceReadResult(owner, RoutePreferenceSnapshot())
        if type(output) is not str or not output.strip() or len(output) > 4096:
            return RoutePreferenceReadResult(owner, RoutePreferenceSnapshot("malformed"))
        try:
            raw = json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant)
            return RoutePreferenceReadResult(owner, validate_result(raw))
        except (ValueError, TypeError, RecursionError):
            return RoutePreferenceReadResult(owner, RoutePreferenceSnapshot("malformed"))
    except Exception:
        return RoutePreferenceReadResult(owner, RoutePreferenceSnapshot())


def status_key(value: RoutePreferenceSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    unknown = (value.ignore == "unknown", value.automatic == "unknown", value.metric is None)
    return "unknown_all" if all(unknown) else "partial" if any(unknown) else "result"


_CAUTION_KEYS = ("scope", "index_caution", "metric_caution", "selection_caution", "path_caution", "policy_caution",
                 "persistent_caution", "protect", "consult", "no_io", "stop_caution")


def display_lines(value: RoutePreferenceSnapshot) -> list[str]:
    if not valid_result(value):
        value = RoutePreferenceSnapshot("malformed")
    lines = [t("route_pref." + status_key(value))]
    if value.state == "observed":
        lines.extend((t("route_pref.ignore", value=t("route_pref." + value.ignore)),
                      t("route_pref.automatic", value=t("route_pref." + value.automatic)),
                      t("route_pref.metric", value=t("route_pref.unknown") if value.metric is None else str(value.metric))))
    lines.extend(t("route_pref." + key) for key in _CAUTION_KEYS)
    return lines
