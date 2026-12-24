"""Explicit local IPv6 default next-hop cache state; no probes or changes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t


_STATES = frozenset((
    "route_empty", "route_multiple", "on_link", "outside_scope",
    "neighbor_empty", "neighbor_multiple", "unreachable", "incomplete",
    "probe", "delay", "stale", "reachable", "permanent",
    "unavailable", "malformed",
))

# The only internal identity values are a typed interface index and parsed
# unscoped link-local IPv6 address. Never project them across the process.
_PROJECT_PS = r"""
function Assert-NeighborCim($row,[string]$class) {
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        -not [string]::Equals($row.CimSystemProperties.ClassName,$class,[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($row.CimSystemProperties.Namespace.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Invalid record'
    }
}
function Read-NeighborField($row,[string]$name,$cimType,$boxedType) {
    $p=$row.CimInstanceProperties[$name]
    if ($null -eq $p -or $p.CimType -ne $cimType -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxedType) { throw 'Invalid field' }
    return $p.Value
}
function Read-NeighborIndex($row) {
    $family=Read-NeighborField $row 'AddressFamily' ([Microsoft.Management.Infrastructure.CimType]::UInt16) ([uint16])
    $store=Read-NeighborField $row 'Store' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
    $idx=Read-NeighborField $row 'InterfaceIndex' ([Microsoft.Management.Infrastructure.CimType]::UInt32) ([uint32])
    if ($family -ne 23 -or $store -ne 1 -or $idx -eq 0) { throw 'Invalid identity' }
    return $idx
}
function Parse-NeighborIPv6($value) {
    if ($value -isnot [string] -or $value -cnotmatch '\A[0-9A-Fa-f:]{2,39}\z') {
        throw 'Invalid address'
    }
    [System.Net.IPAddress]$address=$null
    if (-not [System.Net.IPAddress]::TryParse($value,[ref]$address) -or
        $address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetworkV6 -or
        $address.ScopeId -ne 0 -or $address.IsIPv4MappedToIPv6) { throw 'Invalid address' }
    return $address
}
function Select-DefaultNeighbor($rows) {
    if ($rows.Count -eq 0) { return [pscustomobject]@{state='route_empty'} }
    if ($rows.Count -gt 1) { return [pscustomobject]@{state='route_multiple'} }
    $row=$rows[0]
    Assert-NeighborCim $row 'MSFT_NetRoute'
    $idx=Read-NeighborIndex $row
    $prefix=Read-NeighborField $row 'DestinationPrefix' ([Microsoft.Management.Infrastructure.CimType]::String) ([string])
    if ($prefix -cne '::/0') { throw 'Invalid default prefix' }
    $hop=Parse-NeighborIPv6 (Read-NeighborField $row 'NextHop' ([Microsoft.Management.Infrastructure.CimType]::String) ([string]))
    if ($hop.Equals([System.Net.IPAddress]::IPv6Any)) { return [pscustomobject]@{state='on_link'} }
    if (-not $hop.IsIPv6LinkLocal) { return [pscustomobject]@{state='outside_scope'} }
    return [pscustomobject]@{state='candidate';index=$idx;address=$hop}
}
function Project-DefaultNeighbor($rows,$candidate) {
    if ($rows.Count -eq 0) { return 'neighbor_empty' }
    if ($rows.Count -gt 1) { return 'neighbor_multiple' }
    $row=$rows[0]
    Assert-NeighborCim $row 'MSFT_NetNeighbor'
    $idx=Read-NeighborIndex $row
    $address=Parse-NeighborIPv6 (Read-NeighborField $row 'IPAddress' ([Microsoft.Management.Infrastructure.CimType]::String) ([string]))
    if ($idx -ne $candidate.index -or -not $address.Equals($candidate.address)) { throw 'Mismatched neighbor' }
    $state=Read-NeighborField $row 'State' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
    switch ($state) {
        0 { return 'unreachable' }
        1 { return 'incomplete' }
        2 { return 'probe' }
        3 { return 'delay' }
        4 { return 'stale' }
        5 { return 'reachable' }
        6 { return 'permanent' }
        default { throw 'Unknown state' }
    }
}
"""

# The cmdlets document local default-compartment scope unless explicitly
# expanded. A cap of two returned rows detects ambiguity; it does not bound
# provider-internal enumeration. Command errors and successful empty results
# are deliberately different. All identifiers stay in PowerShell variables.
_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
    $ProgressPreference='SilentlyContinue'
    $WarningPreference='SilentlyContinue'
    $VerbosePreference='SilentlyContinue'
    $DebugPreference='SilentlyContinue'
    $InformationPreference='SilentlyContinue'
""" + _PROJECT_PS + r"""
    try {
        $routes=@(Get-NetRoute -AddressFamily IPv6 -DestinationPrefix '::/0' -PolicyStore ActiveStore -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2)
        try { $candidate=Select-DefaultNeighbor $routes }
        catch { $candidate=[pscustomobject]@{state='malformed'} }
        $state=$candidate.state
        if ($state -ceq 'candidate') {
            $rows=@(Get-NetNeighbor -AddressFamily IPv6 -PolicyStore ActiveStore -InterfaceIndex $candidate.index -IPAddress ($candidate.address.ToString()) -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2)
            try { $state=Project-DefaultNeighbor $rows $candidate }
            catch { $state='malformed' }
        }
        [pscustomobject]@{state=$state} | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class NeighborSnapshot:
    state: str = "unavailable"


@dataclass(frozen=True)
class NeighborReadResult:
    owner: object
    snapshot: NeighborSnapshot


def valid_result(value: object) -> bool:
    return type(value) is NeighborSnapshot and type(value.state) is str and value.state in _STATES


def validate_result(raw: object) -> NeighborSnapshot:
    malformed = NeighborSnapshot("malformed")
    if type(raw) is not dict or set(raw) != {"state"} or type(raw["state"]) is not str:
        return malformed
    value = NeighborSnapshot(raw["state"])
    # Unavailable is only a process-level state, not a successful payload.
    return value if valid_result(value) and value.state != "unavailable" else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate neighbor key")
        result[key] = value
    return result


def read_default_neighbor() -> NeighborSnapshot:
    if not pw.IS_WINDOWS:
        return NeighborSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return NeighborSnapshot()
    if type(rc) is not int or rc != 0:
        return NeighborSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 128:
        return NeighborSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return NeighborSnapshot("malformed")


def read_owned_default_neighbor(*, owner: object) -> NeighborReadResult:
    return NeighborReadResult(owner, read_default_neighbor())


def status_key(value: NeighborSnapshot) -> str:
    return value.state if valid_result(value) else "malformed"


def display_lines(value: NeighborSnapshot) -> list[str]:
    return [t("default_neighbor." + status_key(value)), t("default_neighbor.caution")]
