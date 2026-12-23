"""Explicit local classic Tcpip/System 4199 indication counts; no event payload access."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_LIMIT = 200
_MAX_OUTPUT = 1024

_COUNT_PS = r'''
function Test-ConflictCivilTime($civil,$zone) {
    return (-not $zone.IsAmbiguousTime($civil) -and -not $zone.IsInvalidTime($civil))
}
function Get-ConflictBand($now,$created,$provider,$channel,$id) {
    if ($now -isnot [datetime] -or $now.Kind -ne [DateTimeKind]::Utc -or
        $created -isnot [datetime] -or $created.Kind -notin @([DateTimeKind]::Utc,[DateTimeKind]::Local) -or
        $provider -isnot [string] -or $provider -cne 'Tcpip' -or
        $channel -isnot [string] -or $channel -cne 'System' -or
        $id -isnot [int32] -or $id -ne 4199) { throw 'Unconfirmed event metadata' }
    if ($created.Kind -eq [DateTimeKind]::Local) {
        $civil=[DateTime]::SpecifyKind($created,[DateTimeKind]::Unspecified)
        if (-not (Test-ConflictCivilTime $civil ([TimeZoneInfo]::Local))) {
            throw 'Unconfirmed event time'
        }
    }
    $age=($now-$created.ToUniversalTime()).Ticks
    if ($age -lt 0 -or $age -gt (24*[TimeSpan]::TicksPerHour)) { throw 'Unconfirmed event time' }
    if ($age -lt [TimeSpan]::TicksPerHour) { return 0 }
    if ($age -lt (6*[TimeSpan]::TicksPerHour)) { return 1 }
    return 2
}
function Read-ConflictRecords($reader,$now) {
    $counts=@(0,0,0)
    $limited=$false
    for ($n=0;$n -le 200;$n++) {
        $evt=$reader.ReadEvent()
        if ($null -eq $evt) { break }
        try {
            $band=Get-ConflictBand $now $evt.TimeCreated $evt.ProviderName $evt.LogName $evt.Id
            if ($n -eq 200) { $limited=$true; break }
            $counts[$band]++
        } finally { $evt.Dispose() }
    }
    [pscustomobject]@{state='observed';counts=$counts;limited=$limited}
}
'''

_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    $cfg=$null
    $reader=$null
    try {
        $log='System'
        $cfg=[System.Diagnostics.Eventing.Reader.EventLogConfiguration]::new($log)
        if (-not $cfg.IsEnabled) { return [pscustomobject]@{state='disabled'} }
        $now=[DateTime]::UtcNow
        $start=$now.AddHours(-24).ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $end=$now.ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $xpath='*[System[Provider[@Name=''Tcpip''] and EventID=4199 and TimeCreated[@SystemTime>=''{0}'' and @SystemTime<=''{1}'']]]' -f $start,$end
        $q=[System.Diagnostics.Eventing.Reader.EventLogQuery]::new($log,[System.Diagnostics.Eventing.Reader.PathType]::LogName,$xpath)
        $q.ReverseDirection=$true
        $q.TolerateQueryErrors=$false
        $reader=[System.Diagnostics.Eventing.Reader.EventLogReader]::new($q)
        $reader.BatchSize=1
        Read-ConflictRecords $reader $now
    } catch [System.Diagnostics.Eventing.Reader.EventLogNotFoundException] {
        [pscustomobject]@{state='missing'}
    } catch {
        [pscustomobject]@{state='unavailable'}
    } finally {
        if ($null -ne $reader) { $reader.Dispose() }
        if ($null -ne $cfg) { $cfg.Dispose() }
    }
} | ConvertTo-Json -Depth 3 -Compress
'''


@dataclass(frozen=True)
class ConflictSnapshot:
    state: str = "unavailable"
    counts: tuple[int, ...] = ()
    limited: bool = False


@dataclass(frozen=True)
class ConflictReadResult:
    owner: object
    snapshot: ConflictSnapshot


_NON_OBSERVED = ("missing", "disabled", "unavailable", "malformed")


def valid_result(value: object) -> bool:
    if (type(value) is not ConflictSnapshot or type(value.state) is not str
            or type(value.counts) is not tuple or type(value.limited) is not bool):
        return False
    if value.state in _NON_OBSERVED:
        return not value.counts and not value.limited
    if value.state != "observed" or len(value.counts) != 3:
        return False
    if any(type(n) is not int or not 0 <= n <= _LIMIT for n in value.counts):
        return False
    total = sum(value.counts)
    return total <= _LIMIT and (not value.limited or total == _LIMIT)


def validate_result(raw: object) -> ConflictSnapshot:
    malformed = ConflictSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if set(raw) == {"state"} and raw["state"] in _NON_OBSERVED[:-1]:
        return ConflictSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "counts", "limited"}:
        return malformed
    if type(raw["counts"]) is not list or len(raw["counts"]) != 3:
        return malformed
    value = ConflictSnapshot("observed", tuple(raw["counts"]), raw["limited"])
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate conflict history key")
        result[key] = value
    return result


def read_conflict_history() -> ConflictSnapshot:
    if not pw.IS_WINDOWS:
        return ConflictSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return ConflictSnapshot()
    if type(rc) is not int or rc != 0:
        return ConflictSnapshot()
    if type(output) is not str or not output.strip() or len(output) > _MAX_OUTPUT:
        return ConflictSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return ConflictSnapshot("malformed")


def read_owned_conflict_history(*, owner: object) -> ConflictReadResult:
    return ConflictReadResult(owner, read_conflict_history())


def status_key(value: ConflictSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.limited:
        return "capped"
    return "result" if sum(value.counts) else "empty"


def display_lines(value: ConflictSnapshot) -> list[str]:
    if not valid_result(value):
        value = ConflictSnapshot("malformed")
    lines = [t("conflict_history." + status_key(value))]
    if value.state == "observed":
        lines.append(t("conflict_history.total", n=sum(value.counts)))
        for key, n in zip(("band_1h", "band_6h", "band_24h"), value.counts):
            lines.append(t("conflict_history.row", band=t("conflict_history." + key), n=n))
    lines.append(t("conflict_history.caution"))
    return lines
