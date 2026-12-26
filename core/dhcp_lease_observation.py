"""Local reported DHCP lease timing; no addresses, dates, probes or writes."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import platform_win as pw

_MAX_INDEX = 4294967294
_FLAGS = ("enabled", "disabled", "unknown")
_TIMINGS = ("expired", "within_hour", "later", "unknown", "not_evaluated")
_OTHER = ("none", "multiple", "unavailable", "malformed")


def normalize_index(text: object) -> int | None:
    if type(text) is not str or not 1 <= len(text) <= 10 or re.fullmatch(r"[1-9][0-9]{0,9}", text) is None:
        return None
    index = int(text)
    return index if index <= _MAX_INDEX else None


# Keep raw DMTF timezone offset rather than relying on a CIM-to-DateTime
# marshaller. The legacy WMI read is local-only and has no fallback provider.
_PROJECT_PS = r"""
function Get-LeaseIndex([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,9}\z') { throw 'Invalid index' }
    [uint32]$index=0
    if (-not [uint32]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$index) -or
        $index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    return $index
}
function Convert-LeaseDmtf([object]$raw) {
    # Absolute timestamp, explicit signed offset in minutes; no wildcard,
    # interval, unspecified timezone, locale or implicit DST conversion.
    if ($raw -isnot [string] -or $raw -cnotmatch '\A[0-9]{14}\.[0-9]{6}[+-][0-9]{3}\z') { return $null }
    [datetime]$civil=[datetime]::MinValue
    if (-not [datetime]::TryParseExact($raw.Substring(0,21),'yyyyMMddHHmmss.ffffff',
        [Globalization.CultureInfo]::InvariantCulture,[Globalization.DateTimeStyles]::None,[ref]$civil)) { return $null }
    $minutes=[int]::Parse($raw.Substring(22,3),[Globalization.CultureInfo]::InvariantCulture)
    if ($minutes -gt 840 -or $civil.Year -lt 1970 -or $civil.Year -gt 9998) { return $null }
    if ($raw[21] -eq '-') { $minutes=-$minutes }
    try {
        return ([DateTimeOffset]::new($civil,[TimeSpan]::FromMinutes($minutes))).UtcDateTime
    } catch { return $null }
}
function Get-LeaseTiming([object]$obtained,[object]$expires,[object]$start,[object]$end,[object]$elapsed) {
    if ($start -isnot [datetime] -or $end -isnot [datetime] -or
        $start.Kind -ne [DateTimeKind]::Utc -or $end.Kind -ne [DateTimeKind]::Utc -or
        $elapsed -isnot [timespan] -or $elapsed.Ticks -lt 0 -or $elapsed.TotalSeconds -gt 5) { return 'unknown' }
    $wall=$end-$start
    if ($wall.Ticks -lt 0 -or [Math]::Abs(($wall-$elapsed).TotalSeconds) -gt 1) { return 'unknown' }
    $a=Convert-LeaseDmtf $obtained
    $b=Convert-LeaseDmtf $expires
    if ($null -eq $a -or $null -eq $b -or $b -le $a -or $a -gt $start) { return 'unknown' }
    if ($b -lt $start) { return 'expired' }
    # Equality/transition within the observation interval is unconfirmed.
    if ($b -le $end) { return 'unknown' }
    if (($b-$start).TotalSeconds -le 3600) { return 'within_hour' }
    if (($b-$end).TotalSeconds -gt 3600) { return 'later' }
    return 'unknown'
}
function Read-LeaseWmiProperty($row,[string]$name,[System.Management.CimType]$kind,[Type]$boxed) {
    # PSBase bypasses the WMI adapted member namespace; read only this property.
    $p=$row.PSBase.Properties[$name]
    if ($null -eq $p -or $p.IsArray -or $p.Type -ne $kind -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxed) { return $null }
    return $p.Value
}
function Project-LeaseRow([object[]]$rows,[object]$text,[object]$start,[object]$end,[object]$elapsed) {
    $index=Get-LeaseIndex $text
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -ne 1) { return @{state='multiple'} }
    $row=$rows[0]
    if ($row -isnot [System.Management.ManagementObject] -or
        $row.PSBase.GetType() -ne [System.Management.ManagementObject]) { return @{state='unavailable'} }
    # Read a single class path and require actual metadata types. In particular,
    # ManagementClass is a ManagementObject subclass, not an admitted instance.
    $path=$row.PSBase.ClassPath
    if ($null -eq $path -or $path.GetType() -ne [System.Management.ManagementPath]) { return @{state='unavailable'} }
    $className=$path.ClassName
    $namespace=$path.NamespacePath
    if ($className -isnot [string] -or $namespace -isnot [string] -or
        $className -ine 'Win32_NetworkAdapterConfiguration' -or
        $namespace.Replace('\','/') -ine 'root/cimv2') { return @{state='unavailable'} }
    $actual=Read-LeaseWmiProperty $row 'InterfaceIndex' ([System.Management.CimType]::UInt32) ([uint32])
    if ($null -eq $actual -or $actual -ne $index) { return @{state='unavailable'} }
    $enabled=Read-LeaseWmiProperty $row 'DHCPEnabled' ([System.Management.CimType]::Boolean) ([bool])
    if ($null -eq $enabled) { return @{state='observed';dhcp='unknown';timing='not_evaluated'} }
    if (-not $enabled) { return @{state='observed';dhcp='disabled';timing='not_evaluated'} }
    $obtained=Read-LeaseWmiProperty $row 'DHCPLeaseObtained' ([System.Management.CimType]::DateTime) ([string])
    $expires=Read-LeaseWmiProperty $row 'DHCPLeaseExpires' ([System.Management.CimType]::DateTime) ([string])
    $timing=Get-LeaseTiming $obtained $expires $start $end $elapsed
    return @{state='observed';dhcp='enabled';timing=$timing}
}
function Observe-Lease([scriptblock]$read,[object]$text) {
    $index=Get-LeaseIndex $text
    try {
        $start=[DateTime]::UtcNow
        $watch=[Diagnostics.Stopwatch]::StartNew()
        $rows=@(& $read $index 2>$null 3>$null 4>$null 5>$null 6>$null)
        $end=[DateTime]::UtcNow
        $watch.Stop()
        return Project-LeaseRow $rows $text $start $end $watch.Elapsed
    } catch { return @{state='unavailable'} }
    finally {
        foreach ($row in $rows) {
            if ($row -is [System.Management.ManagementObject] -and
                $row.PSBase.GetType() -eq [System.Management.ManagementObject]) { $row.PSBase.Dispose() }
        }
    }
}
"""

_PROVIDER_PS = r"""
$readLease={
    param([uint32]$index)
    if ($index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    $canonical=$index.ToString([Globalization.CultureInfo]::InvariantCulture)
    Microsoft.PowerShell.Management\Get-WmiObject -Namespace 'root\cimv2' -Class 'Win32_NetworkAdapterConfiguration' -Filter ('InterfaceIndex='+$canonical) -Property InterfaceIndex,DHCPEnabled,DHCPLeaseObtained,DHCPLeaseExpires -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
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
        $result=@(Observe-Lease $readLease '__INDEX__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 2 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class DhcpLeaseSnapshot:
    state: str = "unavailable"
    dhcp: str = "unknown"
    timing: str = "not_evaluated"


@dataclass(frozen=True)
class DhcpLeaseReadResult:
    owner: object
    snapshot: DhcpLeaseSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not DhcpLeaseSnapshot or type(value.state) is not str:
        return False
    if type(value.dhcp) is not str or value.dhcp not in _FLAGS or type(value.timing) is not str or value.timing not in _TIMINGS:
        return False
    if value.state in _OTHER:
        return value.dhcp == "unknown" and value.timing == "not_evaluated"
    return value.state == "observed" and ((value.dhcp == "enabled" and value.timing != "not_evaluated")
                                          or (value.dhcp != "enabled" and value.timing == "not_evaluated"))


def validate_result(raw: object) -> DhcpLeaseSnapshot:
    bad = DhcpLeaseSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    state = raw["state"]
    if state in ("none", "multiple", "unavailable") and set(raw) == {"state"}:
        return DhcpLeaseSnapshot(state)
    if state != "observed" or set(raw) != {"state", "dhcp", "timing"}:
        return bad
    result = DhcpLeaseSnapshot(state, raw["dhcp"], raw["timing"])
    return result if valid_result(result) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate lease observation key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid lease observation constant")


def read_owned_dhcp_lease(*, owner: object, index: str) -> DhcpLeaseReadResult:
    try:
        number = normalize_index(index)
        if number is None or not pw.IS_WINDOWS:
            return DhcpLeaseReadResult(owner, DhcpLeaseSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__INDEX__", str(number)), timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return DhcpLeaseReadResult(owner, DhcpLeaseSnapshot())
        # Post-capture parser acceptance limit only; run_ps captures subprocess output.
        if type(output) is not str or not output.strip() or len(output) > 256:
            return DhcpLeaseReadResult(owner, DhcpLeaseSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant))
            return DhcpLeaseReadResult(owner, value)
        except (ValueError, TypeError, RecursionError):
            return DhcpLeaseReadResult(owner, DhcpLeaseSnapshot("malformed"))
    except Exception:
        return DhcpLeaseReadResult(owner, DhcpLeaseSnapshot())
