"""Explicit local, transient Windows connection-profile observation (not diagnosis)."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from . import platform_win as pw

LIMIT = 20
_MAX_COUNTER = (1 << 63) - 1

# Static streaming projection. This function itself reads no system state.
_PROJECTOR = r'''
function ConvertTo-LanPulseProfileSnapshot {
    [CmdletBinding()]
    param([Parameter(ValueFromPipeline=$true)][AllowNull()][object]$InputObject)
    begin {
        $rows = [System.Collections.Generic.List[object]]::new()
        [long]$total = 0; [long]$bad = 0; [long]$omitted = 0; [long]$unknown = 0
    }
    process {
        if ($PSBoundParameters.ContainsKey('InputObject')) {
            $total++
            $r = $InputObject; $idx = $null; $cat = $null; $i = $null; $c = $null
            if ($r -is [Microsoft.Management.Infrastructure.CimInstance] -and $r.CimSystemProperties.ClassName -ceq 'MSFT_NetConnectionProfile') {
                foreach ($p in $r.CimInstanceProperties) {
                    if ($p.Name -ceq 'InterfaceIndex') { $i = $p }
                    elseif ($p.Name -ceq 'NetworkCategory') { $c = $p }
                }
                if ($null -ne $i -and $i.CimType -eq [Microsoft.Management.Infrastructure.CimType]::UInt32 -and $i.Value -is [uint32] -and $i.Value -gt 0) {
                    $idx = $i.Value
                }
                if ($null -ne $c -and $null -ne $c.Value) {
                    $v = $c.Value
                    $u = $c.CimType -eq [Microsoft.Management.Infrastructure.CimType]::UInt32
                    $s = $c.CimType -eq [Microsoft.Management.Infrastructure.CimType]::SInt32
                    if (($u -and $v -is [uint32]) -or ($s -and $v -is [int32])) {
                        if ($v -in @(0, 1, 2)) { $cat = [int32]$v }
                    }
                }
            }
            if ($null -eq $idx) { $bad++ }
            else {
                if ($null -eq $cat) { $unknown++ }
                if ($rows.Count -lt 20) { [void]$rows.Add([pscustomobject]@{Index=$idx; Category=$cat}) }
                else { $omitted++ }
            }
        }
    }
    end {
        [pscustomobject]@{Total=$total; Invalid=$bad; Omitted=$omitted; Unknown=$unknown; Rows=@($rows.ToArray())}
    }
}
'''
_READ_SCRIPT = r'''
& {
$ErrorActionPreference = 'Stop'
''' + _PROJECTOR + r'''
try {
    Get-NetConnectionProfile -ErrorAction Stop | ConvertTo-LanPulseProfileSnapshot
} catch { exit 1 }
}
'''


class ProfileCategory(str, Enum):
    PUBLIC = 'public'
    PRIVATE = 'private'
    DOMAIN = 'domain'
    UNKNOWN = 'unknown'


class ProfileStatus(str, Enum):
    OK = 'ok'
    PARTIAL = 'partial'
    EMPTY = 'empty'
    UNAVAILABLE = 'unavailable'
    UNSUPPORTED = 'unsupported'


@dataclass(frozen=True)
class ProfileRow:
    index: int
    category: ProfileCategory


@dataclass(frozen=True)
class ProfileSnapshot:
    status: ProfileStatus
    rows: tuple[ProfileRow, ...] = ()
    invalid: int = 0
    omitted: int = 0
    unknown: int = 0


_UNAVAILABLE = ProfileSnapshot(ProfileStatus.UNAVAILABLE)
_CATEGORY = {0: ProfileCategory.PUBLIC, 1: ProfileCategory.PRIVATE, 2: ProfileCategory.DOMAIN}


def _counter(value: object) -> bool:
    return type(value) is int and 0 <= value <= _MAX_COUNTER


def parse_profile_payload(raw) -> ProfileSnapshot:
    """Validate the bounded envelope. Unknown category is only JSON null."""
    if type(raw) is not dict or set(raw) != {'Total', 'Invalid', 'Omitted', 'Unknown', 'Rows'}:
        return _UNAVAILABLE
    total, invalid, omitted, unknown = (raw[k] for k in ('Total','Invalid','Omitted','Unknown'))
    items = raw['Rows']
    if not all(_counter(v) for v in (total,invalid,omitted,unknown)) or type(items) is not list:
        return _UNAVAILABLE
    valid = total - invalid
    if (valid < 0 or unknown > valid or len(items) != min(valid,LIMIT)
            or valid != len(items)+omitted):
        return _UNAVAILABLE
    rows = []
    for row in items:
        if type(row) is not dict or set(row) != {'Index','Category'}:
            return _UNAVAILABLE
        idx, cat = row['Index'], row['Category']
        if type(idx) is not int or not 1 <= idx <= 0xffffffff:
            return _UNAVAILABLE
        if cat is None:
            category = ProfileCategory.UNKNOWN
        elif type(cat) is int and cat in _CATEGORY:
            category = _CATEGORY[cat]
        else:
            return _UNAVAILABLE
        rows.append(ProfileRow(idx, category))
    shown_unknown = sum(r.category is ProfileCategory.UNKNOWN for r in rows)
    if not shown_unknown <= unknown <= shown_unknown + omitted:
        return _UNAVAILABLE
    if total == 0:
        status = ProfileStatus.EMPTY
    elif valid == 0:
        status = ProfileStatus.UNAVAILABLE
    elif invalid or unknown:
        status = ProfileStatus.PARTIAL
    else:
        status = ProfileStatus.OK
    return ProfileSnapshot(status, tuple(rows), invalid, omitted, unknown)


def validate_profile_snapshot(value) -> ProfileSnapshot:
    if (type(value) is not ProfileSnapshot or type(value.status) is not ProfileStatus
            or type(value.rows) is not tuple or len(value.rows) > LIMIT
            or not all(_counter(v) for v in (value.invalid,value.omitted,value.unknown))):
        return _UNAVAILABLE
    if value.status is ProfileStatus.UNSUPPORTED:
        return value if not (value.rows or value.invalid or value.omitted or value.unknown) else _UNAVAILABLE
    if value == _UNAVAILABLE:
        return value
    reverse = {v:k for k,v in _CATEGORY.items()}
    rows = []
    for row in value.rows:
        if type(row) is not ProfileRow or type(row.category) is not ProfileCategory:
            return _UNAVAILABLE
        rows.append({'Index':row.index,'Category':None if row.category is ProfileCategory.UNKNOWN else reverse[row.category]})
    raw = {'Total':len(rows)+value.invalid+value.omitted,'Invalid':value.invalid,'Omitted':value.omitted,'Unknown':value.unknown,'Rows':rows}
    parsed = parse_profile_payload(raw)
    return parsed if parsed == value else _UNAVAILABLE


def read_profiles(*, reader=None) -> ProfileSnapshot:
    if not pw.IS_WINDOWS:
        return ProfileSnapshot(ProfileStatus.UNSUPPORTED)
    try:
        read = reader if reader is not None else pw.run_ps_json
        return parse_profile_payload(read(_READ_SCRIPT, timeout=5.0, require_output=True))
    except Exception:
        return _UNAVAILABLE
