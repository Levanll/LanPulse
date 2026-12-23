"""Explicit bounded local adapter counter comparison; no probes or identifiers."""
from __future__ import annotations

from dataclasses import dataclass

from . import platform_win as pw
from .i18n import t

_LIMIT = 256
_KEYS = ("rx_discard", "rx_error", "tx_discard", "tx_error")
_COUNT_PS = r'''
function Compare-AdapterCounterRows($before, $after) {
    if ($before.Count -gt 256 -or $after.Count -gt 256) {
        return [pscustomobject]@{state='capped'}
    }
    $fields=@('ReceivedDiscardedPackets','ReceivedPacketErrors','OutboundDiscardedPackets','OutboundPacketErrors')
    $keys=@('rx_discard','rx_error','tx_discard','tx_error')
    $maps=[System.Collections.Generic.List[object]]::new()
    foreach ($rows in @(@{items=$before},@{items=$after})) {
        $map=[System.Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($row in $rows.items) {
            if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
                $row.CimSystemProperties.ClassName -cne 'MSFT_NetAdapterStatisticsSettingData' -or
                ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
                return [pscustomobject]@{state='unavailable'}
            }
            $idProp=$row.CimInstanceProperties['InstanceID']
            if ($null -eq $idProp -or $idProp.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
                $idProp.Value -isnot [string] -or [string]::IsNullOrWhiteSpace($idProp.Value) -or
                $idProp.Value.Length -gt 1024 -or $map.ContainsKey($idProp.Value)) {
                return [pscustomobject]@{state='ambiguous'}
            }
            $values=[object[]]::new(4)
            for ($i=0;$i -lt 4;$i++) {
                $p=$row.CimInstanceProperties[$fields[$i]]
                if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::UInt64 -and $p.Value -is [uint64]) {
                    $values[$i]=$p.Value
                }
            }
            $map.Add($idProp.Value,@{id=$idProp.Value;values=$values})
        }
        $maps.Add($map)
    }
    $first=$maps[0]; $last=$maps[1]
    $counts=@{}
    foreach ($key in $keys) { $counts[$key]=@{increased=0;unchanged=0;unknown=0} }
    $matched=0; $decreased=0
    foreach ($id in $first.Keys) {
        if (-not $last.ContainsKey($id)) { continue }
        if ($first[$id].id -cne $last[$id].id) {
            return [pscustomobject]@{state='ambiguous'}
        }
        $matched++
        $a=$first[$id].values; $b=$last[$id].values
        $decrease=$false
        for ($i=0;$i -lt 4;$i++) {
            if ($null -ne $a[$i] -and $null -ne $b[$i] -and $b[$i] -lt $a[$i]) { $decrease=$true }
        }
        if ($decrease) { $decreased++ }
        for ($i=0;$i -lt 4;$i++) {
            $row=$counts[$keys[$i]]
            if ($decrease -or $null -eq $a[$i] -or $null -eq $b[$i]) { $row.unknown++ }
            elseif ($b[$i] -gt $a[$i]) { $row.increased++ }
            else { $row.unchanged++ }
        }
    }
    [pscustomobject]@{state='observed';before=$first.Count;after=$last.Count;matched=$matched;decreased=$decreased;counts=$counts}
}
'''
_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    try {
        $before=@(Get-NetAdapterStatistics -ErrorAction Stop | Select-Object -First 257)
        if ($before.Count -gt 256) { return [pscustomobject]@{state='capped'} }
        $clock=[Diagnostics.Stopwatch]::StartNew()
        Start-Sleep -Seconds 5
        $gap=$clock.Elapsed.TotalSeconds
        if ($gap -lt 4.5 -or $gap -gt 6.5) { return [pscustomobject]@{state='unavailable'} }
        $after=@(Get-NetAdapterStatistics -ErrorAction Stop | Select-Object -First 257)
        Compare-AdapterCounterRows $before $after
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''


@dataclass(frozen=True)
class AdapterCounterHint:
    state: str = "unavailable"
    before: int = 0
    after: int = 0
    matched: int = 0
    decreased: int = 0
    counts: tuple[tuple[int, int, int], ...] = ()


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= _LIMIT


def valid_result(value: object) -> bool:
    if type(value) is not AdapterCounterHint or type(value.state) is not str:
        return False
    if not all(_count(n) for n in (value.before, value.after, value.matched, value.decreased)):
        return False
    if type(value.counts) is not tuple:
        return False
    if value.state in ("unavailable", "capped", "ambiguous"):
        return value == AdapterCounterHint(value.state)
    if value.state != "observed" or not 0 <= value.decreased <= value.matched <= min(value.before, value.after):
        return False
    return len(value.counts) == 4 and all(
        type(row) is tuple and len(row) == 3 and all(_count(n) for n in row)
        and sum(row) == value.matched and row[2] >= value.decreased
        for row in value.counts
    )


def validate_result(raw: object) -> AdapterCounterHint:
    unknown = AdapterCounterHint()
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return unknown
    state = raw["state"]
    if set(raw) == {"state"} and state in ("unavailable", "capped", "ambiguous"):
        return AdapterCounterHint(state)
    if state != "observed" or set(raw) != {"state", "before", "after", "matched", "decreased", "counts"}:
        return unknown
    rows = raw["counts"]
    if type(rows) is not dict or set(rows) != set(_KEYS):
        return unknown
    if any(type(row) is not dict or set(row) != {"increased", "unchanged", "unknown"} for row in rows.values()):
        return unknown
    result = AdapterCounterHint(state, raw["before"], raw["after"], raw["matched"], raw["decreased"],
                                tuple(tuple(rows[key][field] for field in ("increased", "unchanged", "unknown")) for key in _KEYS))
    return result if valid_result(result) else unknown


def read_adapter_counter_hint() -> AdapterCounterHint:
    if not pw.IS_WINDOWS:
        return AdapterCounterHint()
    try:
        return validate_result(pw.run_ps_json(_READ_PS, timeout=15.0, require_output=True))
    except Exception:
        return AdapterCounterHint()


def display_lines(value: AdapterCounterHint) -> list[str]:
    if not valid_result(value):
        value = AdapterCounterHint()
    if value.state != "observed":
        return [t("adapter_counter." + value.state)]
    lines = [t("adapter_counter.coverage", before=value.before, after=value.after, matched=value.matched,
               added=value.after-value.matched, removed=value.before-value.matched, decreased=value.decreased)]
    if value.matched:
        for key, (inc, same, unknown) in zip(_KEYS, value.counts):
            lines.append(t("adapter_counter.row", metric=t("adapter_counter." + key), increased=inc,
                           unchanged=same, unknown=unknown))
    else:
        lines.append(t("adapter_counter.no_pairs"))
    lines.append(t("adapter_counter.caution"))
    return lines
