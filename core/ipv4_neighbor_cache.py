"""Explicit local IPv4 neighbor-cache observation for one private address and interface."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .dns_registration_config import normalize_index
from .lan_route_hint import normalize_private_ipv4

_STATES = frozenset(("unreachable", "incomplete", "probe", "delay", "stale",
                     "reachable", "permanent", "unknown"))
_OTHER = ("none", "multiple", "unavailable", "malformed")

_PROJECT_PS = r"""
function Get-NeighborIndex([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,9}\z') { throw 'Invalid index' }
    [uint32]$index=0
    if (-not [uint32]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$index) -or
        $index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    return $index
}
function Get-NeighborTarget([object]$text) {
    if ($text -isnot [string] -or $text.Length -lt 7 -or $text.Length -gt 15 -or
        $text -cnotmatch '\A(?:[0-9]{1,3}\.){3}[0-9]{1,3}\z') { throw 'Invalid IPv4 target' }
    [System.Net.IPAddress]$ip=$null
    if (-not [System.Net.IPAddress]::TryParse($text,[ref]$ip) -or
        $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
        $ip.ToString() -cne $text) { throw 'Invalid IPv4 target' }
    $b=$ip.GetAddressBytes()
    if (-not ($b[0] -eq 10 -or ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) -or
              ($b[0] -eq 192 -and $b[1] -eq 168))) { throw 'Target outside private IPv4 ranges' }
    return $text
}
function Read-NeighborField($row,[string]$field,[Microsoft.Management.Infrastructure.CimType]$kind,[Type]$boxed) {
    try {
        $p=$row.PSBase.CimInstanceProperties[$field]
        if ($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
            $p.PSBase.CimType -ne $kind) { return $null }
        $value=$p.PSBase.Value
        if ($null -ne $value -and $value -is $boxed) { return $value }
    } catch {}
    return $null
}
function Project-IPv4Neighbor([object[]]$rows,[object]$text,[object]$indexText) {
    $target=Get-NeighborTarget $text
    $index=Get-NeighborIndex $indexText
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -ne 1) { return @{state='multiple'} }
    $row=$rows[0]
    # CimInstance/String are sealed CLR types; PSBase reads original members,
    # not adapted/extended lookalikes. Do not check PSBase.GetType().
    if ($null -eq $row -or $row -isnot [Microsoft.Management.Infrastructure.CimInstance]) {
        return @{state='malformed'}
    }
    $system=$row.PSBase.CimSystemProperties
    $className=$system.PSBase.ClassName
    $namespace=$system.PSBase.Namespace
    if ($className -isnot [string] -or $namespace -isnot [string] -or
        -not [string]::Equals($className,'MSFT_NetNeighbor',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($namespace.PSBase.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
        return @{state='malformed'}
    }
    $family=Read-NeighborField $row 'AddressFamily' ([Microsoft.Management.Infrastructure.CimType]::UInt16) ([uint16])
    $store=Read-NeighborField $row 'Store' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
    $actualIndex=Read-NeighborField $row 'InterfaceIndex' ([Microsoft.Management.Infrastructure.CimType]::UInt32) ([uint32])
    $actualIP=Read-NeighborField $row 'IPAddress' ([Microsoft.Management.Infrastructure.CimType]::String) ([string])
    if ($null -eq $family -or $family -ne [uint16]2 -or $null -eq $store -or $store -ne [byte]1 -or
        $null -eq $actualIndex -or $actualIndex -ne $index -or
        $actualIP -isnot [string] -or -not [string]::Equals($actualIP,$target,[StringComparison]::Ordinal)) {
        return @{state='malformed'}
    }
    # Only this reported state is projected. No link-layer or other fields.
    $raw=Read-NeighborField $row 'State' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
    $state='unknown'
    if ($null -ne $raw) {
        switch ($raw) {
            0 { $state='unreachable' }
            1 { $state='incomplete' }
            2 { $state='probe' }
            3 { $state='delay' }
            4 { $state='stale' }
            5 { $state='reachable' }
            6 { $state='permanent' }
        }
    }
    return @{state='observed';neighbor_state=$state}
}
function Observe-IPv4Neighbor([scriptblock]$read,[object]$text,[object]$indexText) {
    $target=Get-NeighborTarget $text
    $index=Get-NeighborIndex $indexText
    try {
        $rows=@(& $read $target $index 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-IPv4Neighbor $rows $text $indexText
    } catch { return @{state='unavailable'} }
}
"""

# Local default-compartment scope, no remote/all-compartments/fallback.
# The second returned row detects ambiguity, not provider-internal work.
_PROVIDER_PS = r"""
$readIPv4Neighbor={
    param([string]$target,[uint32]$index)
    $target=Get-NeighborTarget $target
    if ($index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    NetTCPIP\Get-NetNeighbor -AddressFamily IPv4 -PolicyStore ActiveStore -InterfaceIndex $index -IPAddress $target -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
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
        $result=@(Observe-IPv4Neighbor $readIPv4Neighbor '__TARGET__' '__INDEX__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class IPv4NeighborSnapshot:
    state: str = "unavailable"
    neighbor_state: str | None = None


@dataclass(frozen=True)
class IPv4NeighborReadResult:
    owner: object
    snapshot: IPv4NeighborSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not IPv4NeighborSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.neighbor_state is None
    return (value.state == "observed" and type(value.neighbor_state) is str
            and value.neighbor_state in _STATES)


def validate_result(raw: object) -> IPv4NeighborSnapshot:
    bad = IPv4NeighborSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _OTHER and set(raw) == {"state"}:
        return IPv4NeighborSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "neighbor_state"}:
        return bad
    value = IPv4NeighborSnapshot("observed", raw["neighbor_state"])
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate IPv4 neighbor key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid IPv4 neighbor constant")


def read_owned_ipv4_neighbor(*, owner: object, target: str, index: str) -> IPv4NeighborReadResult:
    """Only fixed owned cache status; never raw identity or process output."""
    try:
        address = normalize_private_ipv4(target)
        number = normalize_index(index)
        if address is None or number is None or not pw.IS_WINDOWS:
            return IPv4NeighborReadResult(owner, IPv4NeighborSnapshot())
        # Only exact ASCII inputs may reach quoted arguments. Windows command
        # auditing may record them; the app does not return or store them.
        script = _READ_PS.replace("__TARGET__", address).replace("__INDEX__", str(number))
        rc, output = pw.run_ps(script, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return IPv4NeighborReadResult(owner, IPv4NeighborSnapshot())
        # Post-capture parser admission, not process output memory cap.
        if type(output) is not str or not output.strip() or len(output) > 256:
            return IPv4NeighborReadResult(owner, IPv4NeighborSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object,
                                               parse_constant=_reject_constant))
        except (ValueError, TypeError, RecursionError):
            value = IPv4NeighborSnapshot("malformed")
        return IPv4NeighborReadResult(owner, value)
    except Exception:
        return IPv4NeighborReadResult(owner, IPv4NeighborSnapshot())
