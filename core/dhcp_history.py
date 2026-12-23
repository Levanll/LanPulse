"""Explicit local DHCP client administrative log counts; no event payload access."""
from __future__ import annotations

from dataclasses import dataclass

from . import platform_win as pw
from .i18n import t

_LIMIT = 200
_KEYS = ("id1001", "id1002", "other")
_COUNT_PS = r'''
function Test-DhcpHistoryCivilTime($civil,$zone) {
    return (-not $zone.IsAmbiguousTime($civil) -and -not $zone.IsInvalidTime($civil))
}
function Get-DhcpHistoryBand($now, $created, $provider, $channel, $level, $id) {
    if ($now -isnot [datetime] -or $now.Kind -ne [DateTimeKind]::Utc -or
        $created -isnot [datetime] -or $created.Kind -eq [DateTimeKind]::Unspecified -or
        $provider -isnot [string] -or $provider -ine 'Microsoft-Windows-Dhcp-Client' -or
        $channel -isnot [string] -or $channel -ine 'Microsoft-Windows-Dhcp-Client/Admin' -or
        $level -isnot [byte] -or $level -notin @(1,2,3) -or
        $id -isnot [int32] -or $id -lt 0 -or $id -gt 65535) { throw 'Unexpected event metadata' }
    # Reject ambiguous or invalid local civil times instead of guessing a UTC offset.
    if ($created.Kind -eq [DateTimeKind]::Local) {
        $civil=[DateTime]::SpecifyKind($created,[DateTimeKind]::Unspecified)
        if (-not (Test-DhcpHistoryCivilTime $civil ([TimeZoneInfo]::Local))) {
            throw 'Unconfirmed event time'
        }
    }
    $age=($now-$created.ToUniversalTime()).TotalHours
    if ($age -lt 0 -or $age -gt 24) { throw 'Unexpected event time' }
    $band=if ($age -lt 1) { 0 } elseif ($age -lt 6) { 1 } else { 2 }
    $key=if ($id -eq 1001) { 'id1001' } elseif ($id -eq 1002) { 'id1002' } else { 'other' }
    [pscustomobject]@{band=$band;key=$key}
}
function New-DhcpHistoryBuckets {
    # A wrapper preserves the three buckets as one object on the pipeline.
    [pscustomobject]@{buckets=@(
        @{id1001=0;id1002=0;other=0},
        @{id1001=0;id1002=0;other=0},
        @{id1001=0;id1002=0;other=0}
    )}
}
function Add-DhcpHistoryRecord($buckets,$now,$created,$provider,$channel,$level,$id) {
    $part=Get-DhcpHistoryBand $now $created $provider $channel $level $id
    $buckets[$part.band][$part.key]++
}
function Read-DhcpHistoryRecords($reader,$now) {
    $buckets=(New-DhcpHistoryBuckets).buckets
    $limited=$false
    for ($n=0;$n -le 200;$n++) {
        $evt=$reader.ReadEvent()
        if ($null -eq $evt) { break }
        try {
            if ($n -eq 200) {
                $null=Get-DhcpHistoryBand $now $evt.TimeCreated $evt.ProviderName $evt.LogName $evt.Level $evt.Id
                $limited=$true
                break
            }
            Add-DhcpHistoryRecord $buckets $now $evt.TimeCreated $evt.ProviderName $evt.LogName $evt.Level $evt.Id
        } finally { $evt.Dispose() }
    }
    [pscustomobject]@{state='observed';buckets=$buckets;limited=$limited}
}
'''
_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    $cfg=$null
    $reader=$null
    try {
        $log='Microsoft-Windows-Dhcp-Client/Admin'
        $cfg=[System.Diagnostics.Eventing.Reader.EventLogConfiguration]::new($log)
        if (-not $cfg.IsEnabled) { return [pscustomobject]@{state='disabled'} }
        $now=[DateTime]::UtcNow
        $start=$now.AddHours(-24).ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $end=$now.ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $xpath='*[System[Provider[@Name=''Microsoft-Windows-Dhcp-Client''] and (Level=1 or Level=2 or Level=3) and TimeCreated[@SystemTime>=''{0}'' and @SystemTime<=''{1}'']]]' -f $start,$end
        $q=[System.Diagnostics.Eventing.Reader.EventLogQuery]::new($log,[System.Diagnostics.Eventing.Reader.PathType]::LogName,$xpath)
        $q.ReverseDirection=$true
        $q.TolerateQueryErrors=$false
        $reader=[System.Diagnostics.Eventing.Reader.EventLogReader]::new($q)
        # Do not prefetch a batch past the 201-record application inspection cap.
        $reader.BatchSize=1
        Read-DhcpHistoryRecords $reader $now
    } catch [System.Diagnostics.Eventing.Reader.EventLogNotFoundException] {
        [pscustomobject]@{state='missing'}
    } catch {
        [pscustomobject]@{state='unavailable'}
    } finally {
        if ($null -ne $reader) { $reader.Dispose() }
        if ($null -ne $cfg) { $cfg.Dispose() }
    }
}
'''


@dataclass(frozen=True)
class DhcpHistory:
    state: str = "unavailable"
    buckets: tuple[tuple[int, int, int], ...] = ()
    limited: bool = False


def valid_result(value: object) -> bool:
    if type(value) is not DhcpHistory or type(value.state) is not str or type(value.limited) is not bool:
        return False
    if type(value.buckets) is not tuple:
        return False
    if value.state in ("missing", "disabled", "unavailable"):
        return value == DhcpHistory(value.state)
    if value.state != "observed" or len(value.buckets) != 3:
        return False
    if any(type(row) is not tuple or len(row) != 3 or
           any(type(n) is not int or not 0 <= n <= _LIMIT for n in row)
           for row in value.buckets):
        return False
    total = sum(sum(row) for row in value.buckets)
    return total <= _LIMIT and (not value.limited or total == _LIMIT)


def validate_result(raw: object) -> DhcpHistory:
    unknown = DhcpHistory()
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return unknown
    state = raw["state"]
    if set(raw) == {"state"} and state in ("missing", "disabled", "unavailable"):
        return DhcpHistory(state)
    if state != "observed" or set(raw) != {"state", "buckets", "limited"}:
        return unknown
    rows = raw["buckets"]
    if type(rows) is not list or len(rows) != 3 or any(
            type(row) is not dict or set(row) != set(_KEYS) for row in rows):
        return unknown
    value = DhcpHistory(state, tuple(tuple(row[key] for key in _KEYS) for row in rows), raw["limited"])
    return value if valid_result(value) else unknown


def read_dhcp_history() -> DhcpHistory:
    if not pw.IS_WINDOWS:
        return DhcpHistory()
    try:
        return validate_result(pw.run_ps_json(_READ_PS, timeout=5.0, require_output=True))
    except Exception:
        return DhcpHistory()


def display_lines(value: DhcpHistory) -> list[str]:
    if not valid_result(value):
        value = DhcpHistory()
    if value.state != "observed":
        return [t("dhcp_history." + value.state)]
    total = sum(sum(row) for row in value.buckets)
    lines = [t("dhcp_history.total", n=total)]
    for key, (a, b, other) in zip(("dhcp_history.band_1h", "dhcp_history.band_6h", "dhcp_history.band_24h"), value.buckets):
        lines.append(t("dhcp_history.row", band=t(key), id1001=a, id1002=b, other=other))
    if value.limited:
        lines.append(t("dhcp_history.limited"))
    if not total:
        lines.append(t("dhcp_history.empty"))
    lines.append(t("dhcp_history.caution"))
    return lines
