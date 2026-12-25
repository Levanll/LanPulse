"""Explicit, bounded IPv4 ActiveStore/PersistentStore MTU observation; no probes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_MIN_MTU = 68
_MAX_MTU = 0xfffffffe
_WIRE_STATES = frozenset(("unavailable", "none", "multiple", "capped", "ambiguous"))
_STATES = _WIRE_STATES | {"malformed"}

_PROJECT_PS = r"""
function Read-MtuProperty($row,[string]$name,[string]$kind,[Type]$boxed) {
    $p=$row.CimInstanceProperties[$name]
    if ($null -eq $p -or $p.CimType.ToString() -cne $kind -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxed) { return $null }
    return $p.Value
}
function Test-MtuClass($row,[string]$class) {
    return ($row -is [Microsoft.Management.Infrastructure.CimInstance] -and
        [string]::Equals($row.CimSystemProperties.ClassName,$class,[StringComparison]::OrdinalIgnoreCase) -and
        [string]::Equals(([string]$row.CimSystemProperties.Namespace).Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase))
}
function Test-MtuAlias($name) {
    if ($name -isnot [string] -or $name.Length -lt 1 -or $name.Length -gt 255 -or
        [string]::IsNullOrWhiteSpace($name) -or $name.Trim() -cne $name -or
        $name -match '[\p{Cc}*?\[\]]') { return $false }
    try { [void]([Text.UTF8Encoding]::new($false,$true)).GetByteCount($name) }
    catch { return $false }
    return $true
}
function Select-MtuAdapter($rows) {
    if ($rows.Count -gt 256) { return @{state='capped'} }
    $ids=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $names=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $indexes=[Collections.Generic.HashSet[uint32]]::new()
    $candidate=$null
    $count=0
    foreach ($row in $rows) {
        if (-not (Test-MtuClass $row 'MSFT_NetAdapter')) { return @{state='ambiguous'} }
        $guid=Read-MtuProperty $row 'InterfaceGuid' 'String' ([string])
        $idx=Read-MtuProperty $row 'InterfaceIndex' 'UInt32' ([uint32])
        $name=Read-MtuProperty $row 'Name' 'String' ([string])
        $hidden=Read-MtuProperty $row 'Hidden' 'Boolean' ([bool])
        $hardware=Read-MtuProperty $row 'HardwareInterface' 'Boolean' ([bool])
        $virtual=Read-MtuProperty $row 'Virtual' 'Boolean' ([bool])
        $oper=Read-MtuProperty $row 'InterfaceOperationalStatus' 'UInt32' ([uint32])
        $media=Read-MtuProperty $row 'MediaConnectState' 'UInt32' ([uint32])
        if ($null -eq $guid -or $guid -notmatch '\A(?:[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}|\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\})\z' -or
            $null -eq $idx -or $idx -eq 0 -or $idx -eq [uint32]::MaxValue -or
            -not (Test-MtuAlias $name) -or $null -eq $hidden -or $null -eq $hardware -or $null -eq $virtual -or
            $null -eq $oper -or $oper -lt 1 -or $oper -gt 7 -or $null -eq $media -or $media -gt 2) {
            return @{state='ambiguous'}
        }
        $guid=([guid]$guid).ToString('D')
        if ($guid -ceq ([guid]::Empty).ToString('D') -or
            -not $ids.Add($guid) -or -not $indexes.Add($idx) -or -not $names.Add($name)) {
            return @{state='ambiguous'}
        }
        if ($hidden -or -not $hardware -or $virtual) { continue }
        if ($oper -eq 4 -or $media -eq 0) { return @{state='ambiguous'} }
        if ($oper -eq 1 -and $media -eq 1) {
            $count++
            $candidate=@{guid=$guid;index=$idx;name=$name}
        }
    }
    if ($count -eq 0) { return @{state='none'} }
    if ($count -ne 1) { return @{state='multiple'} }
    return @{state='candidate';adapter=$candidate}
}
function Read-MtuStoreRow($rows,$adapter,[byte]$store) {
    if ($rows.Count -ne 1) { return $null }
    $row=$rows[0]
    if (-not (Test-MtuClass $row 'MSFT_NetIPInterface')) { return $null }
    $idx=Read-MtuProperty $row 'InterfaceIndex' 'UInt32' ([uint32])
    $alias=Read-MtuProperty $row 'InterfaceAlias' 'String' ([string])
    $family=Read-MtuProperty $row 'AddressFamily' 'UInt16' ([uint16])
    $s=Read-MtuProperty $row 'Store' 'UInt8' ([byte])
    $compartment=Read-MtuProperty $row 'CompartmentId' 'UInt32' ([uint32])
    $mtu=Read-MtuProperty $row 'NlMtu' 'UInt32' ([uint32])
    if ($null -eq $idx -or $idx -ne $adapter.index -or -not (Test-MtuAlias $alias) -or
        -not [string]::Equals($alias,$adapter.name,[StringComparison]::Ordinal) -or
        $null -eq $family -or $family -ne 2 -or $null -eq $s -or $s -ne $store -or
        $null -eq $compartment -or $compartment -eq 0 -or $null -eq $mtu -or
        $mtu -lt 68 -or $mtu -eq [uint32]::MaxValue) { return $null }
    return @{compartment=$compartment;mtu=$mtu}
}
function Observe-MtuStores([scriptblock]$readAdapters,[scriptblock]$readStore) {
    try {
        $first=Select-MtuAdapter @(& $readAdapters 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($first.state -cne 'candidate') { return [pscustomobject]@{state=$first.state} }
        $adapter=$first.adapter
        $active=Read-MtuStoreRow @(& $readStore $adapter.index 'ActiveStore' 2>$null 3>$null 4>$null 5>$null 6>$null) $adapter ([byte]1)
        if ($null -eq $active) { return [pscustomobject]@{state='ambiguous'} }
        $saved=Read-MtuStoreRow @(& $readStore $adapter.index 'PersistentStore' 2>$null 3>$null 4>$null 5>$null 6>$null) $adapter ([byte]0)
        if ($null -eq $saved -or $active.compartment -ne $saved.compartment) {
            return [pscustomobject]@{state='ambiguous'}
        }
        $last=Select-MtuAdapter @(& $readAdapters 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($last.state -cne 'candidate') { return [pscustomobject]@{state='ambiguous'} }
        $after=$last.adapter
        if (-not [string]::Equals($adapter.guid,$after.guid,[StringComparison]::Ordinal) -or
            $adapter.index -ne $after.index -or
            -not [string]::Equals($adapter.name,$after.name,[StringComparison]::Ordinal)) {
            return [pscustomobject]@{state='ambiguous'}
        }
        return [pscustomobject]@{state='observed';active=$active.mtu;persistent=$saved.mtu}
    } catch { return [pscustomobject]@{state='unavailable'} }
}
"""

# The production delegates are not executed by synthetic tests.
_PROVIDER_PS = r"""
$readAdapters={
    NetAdapter\Get-NetAdapter -IncludeHidden -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 257
}
$readStore={
    param([uint32]$index,[string]$store)
    if ($index -eq 0 -or $index -eq [uint32]::MaxValue -or $store -cnotin @('ActiveStore','PersistentStore')) {
        throw 'Invalid MTU observation scope'
    }
    NetTCPIP\Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex $index -PolicyStore $store -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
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
        $result=@(Observe-MtuStores $readAdapters $readStore 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class MtuStoreSnapshot:
    state: str = "unavailable"
    active: int | None = None
    persistent: int | None = None


@dataclass(frozen=True)
class MtuStoreReadResult:
    owner: object
    snapshot: MtuStoreSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not MtuStoreSnapshot or type(value.state) is not str:
        return False
    if value.state in _STATES:
        return value.active is None and value.persistent is None
    return (value.state == "observed" and type(value.active) is int
            and type(value.persistent) is int
            and _MIN_MTU <= value.active <= _MAX_MTU
            and _MIN_MTU <= value.persistent <= _MAX_MTU)


def validate_result(raw: object) -> MtuStoreSnapshot:
    malformed = MtuStoreSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if raw["state"] in _WIRE_STATES and set(raw) == {"state"}:
        return MtuStoreSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "active", "persistent"}:
        return malformed
    value = MtuStoreSnapshot("observed", raw["active"], raw["persistent"])
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate MTU observation key")
        result[key] = value
    return result


def read_mtu_store() -> MtuStoreSnapshot:
    if not pw.IS_WINDOWS:
        return MtuStoreSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=10.0, merge_stderr=False)
    except Exception:
        return MtuStoreSnapshot()
    if type(rc) is not int or rc != 0:
        return MtuStoreSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 256:
        return MtuStoreSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return MtuStoreSnapshot("malformed")


def read_owned_mtu_store(*, owner: object) -> MtuStoreReadResult:
    return MtuStoreReadResult(owner, read_mtu_store())


def status_key(value: MtuStoreSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    return "same" if value.active == value.persistent else "different"


def display_lines(value: MtuStoreSnapshot) -> list[str]:
    if not valid_result(value):
        value = MtuStoreSnapshot("malformed")
    lines = [t("mtu_store." + status_key(value))]
    if value.state == "observed":
        lines.append(t("mtu_store.active", n=value.active))
        lines.append(t("mtu_store.persistent", n=value.persistent))
    lines.append(t("mtu_store.caution"))
    return lines
