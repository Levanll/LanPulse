"""Explicit local RSC configured vs operational status counts, no adapter identity."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw

# Each matrix is row-major: configured yes/no/unknown × operational yes/no/unknown.
_MAX_ROWS = 256
_OTHER = ("none", "capped", "unavailable", "incompatible", "malformed")


_PROJECT_PS = r"""
function Get-RscFlag($row,[string]$field) {
    # Yes=0, no=1, unknown=2; never coerce a provider value to Boolean.
    try {
        $p=$row.PSBase.CimInstanceProperties[$field]
        if ($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
            $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean) { return 2 }
        $value=$p.PSBase.Value
        if ($value -isnot [bool]) { return 2 }
        if ($value) { return 0 }
        return 1
    } catch { return 2 }
}
function Project-Rsc([object[]]$rows) {
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -gt 256) { return @{state='capped'} }
    $v4=@(0,0,0,0,0,0,0,0,0)
    $v6=@(0,0,0,0,0,0,0,0,0)
    foreach ($row in $rows) {
        if ($null -eq $row) { return @{state='malformed'} }
        # Sealed actual CIM instance; original PSBase members resist ETS shadows.
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance]) {
            return @{state='incompatible'}
        }
        $system=$row.PSBase.CimSystemProperties
        $className=$system.PSBase.ClassName
        $namespace=$system.PSBase.Namespace
        if ($className -isnot [string] -or $namespace -isnot [string] -or
            -not [string]::Equals($className,'MSFT_NetAdapterRscSettingData',[StringComparison]::OrdinalIgnoreCase) -or
            -not [string]::Equals($namespace.PSBase.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
            return @{state='incompatible'}
        }
        $c4=Get-RscFlag $row 'IPv4Enabled'
        $o4=Get-RscFlag $row 'IPv4OperationalState'
        $c6=Get-RscFlag $row 'IPv6Enabled'
        $o6=Get-RscFlag $row 'IPv6OperationalState'
        $v4[3*$c4+$o4]++
        $v6[3*$c6+$o6]++
    }
    # Counts of returned rows, not distinct adapters or traffic. No other fields.
    return @{state='observed';total=$rows.Count;ipv4=@($v4);ipv6=@($v6)}
}
function Observe-Rsc([scriptblock]$read) {
    try {
        $rows=@(& $read 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-Rsc $rows
    } catch { return @{state='unavailable'} }
}
"""

# Fixed documented literal wildcard; default local visible RSC-capable scope.
# The 257th returned row detects a cap breach, not provider-internal work.
_PROVIDER_PS = r"""
$readRsc={
    NetAdapter\Get-NetAdapterRsc -Name '*' -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 257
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
        $result=@(Observe-Rsc $readRsc 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class RscSnapshot:
    state: str = "unavailable"
    total: int | None = None
    ipv4: tuple[int, ...] | None = None
    ipv6: tuple[int, ...] | None = None


@dataclass(frozen=True)
class RscReadResult:
    owner: object
    snapshot: RscSnapshot


def _valid_matrix(values: object, total: int) -> bool:
    return (type(values) is tuple and len(values) == 9
            and all(type(value) is int and 0 <= value <= total for value in values)
            and sum(values) == total)


def valid_result(value: object) -> bool:
    if type(value) is not RscSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.total is value.ipv4 is value.ipv6 is None
    return (value.state == "observed" and type(value.total) is int
            and 1 <= value.total <= _MAX_ROWS
            and _valid_matrix(value.ipv4, value.total)
            and _valid_matrix(value.ipv6, value.total))


def validate_result(raw: object) -> RscSnapshot:
    bad = RscSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _OTHER and set(raw) == {"state"}:
        return RscSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "total", "ipv4", "ipv6"}:
        return bad
    if type(raw["ipv4"]) is not list or type(raw["ipv6"]) is not list:
        return bad
    value = RscSnapshot("observed", raw["total"], tuple(raw["ipv4"]), tuple(raw["ipv6"]))
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate RSC key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid RSC constant")


def read_owned_rsc(*, owner: object) -> RscReadResult:
    """Only fixed owned RSC counts; never raw identity or process output."""
    try:
        if not pw.IS_WINDOWS:
            return RscReadResult(owner, RscSnapshot())
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return RscReadResult(owner, RscSnapshot())
        # Post-capture parser admission, not a process output memory cap.
        if type(output) is not str or not output.strip() or len(output) > 512:
            return RscReadResult(owner, RscSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object,
                                               parse_constant=_reject_constant))
        except (ValueError, TypeError, RecursionError):
            value = RscSnapshot("malformed")
        return RscReadResult(owner, value)
    except Exception:
        return RscReadResult(owner, RscSnapshot())
