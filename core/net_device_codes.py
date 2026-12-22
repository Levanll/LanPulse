"""Explicit local observation of present Net setup-class problem-code counts."""
from __future__ import annotations
from dataclasses import dataclass

from . import platform_win as pw
from .i18n import t

_KEYS = ("total", "code0", "code10", "code22", "code28", "code43", "other", "unknown")

# Pure projector tested with client-side synthetic CIM instances, no provider query.
_COUNT_PS = r'''
function Count-PresentNetDevices([object[]]$rows) {
    if ($null -eq $rows -or $rows.Count -gt 256) { throw 'Unexpected device count' }
    $counts=@{total=$rows.Count;code0=0;code10=0;code22=0;code28=0;code43=0;other=0;unknown=0}
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -cne 'Win32_PnPEntity' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/cimv2') {
            throw 'Unexpected device record type'
        }
        $class=$row.CimInstanceProperties['ClassGuid']
        $present=$row.CimInstanceProperties['Present']
        if ($null -eq $class -or $null -eq $present -or
            $class.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
            $present.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
            $class.Value -isnot [string] -or $class.Value -ine '{4d36e972-e325-11ce-bfc1-08002be10318}' -or
            $present.Value -isnot [bool] -or -not $present.Value) { throw 'Unexpected device scope' }
        $code=$row.CimInstanceProperties['ConfigManagerErrorCode']
        if ($null -eq $code -or
            $code.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
            $code.Value -isnot [uint32]) { $counts.unknown++ }
        elseif ($code.Value -eq 0) { $counts.code0++ }
        elseif ($code.Value -eq 10) { $counts.code10++ }
        elseif ($code.Value -eq 22) { $counts.code22++ }
        elseif ($code.Value -eq 28) { $counts.code28++ }
        elseif ($code.Value -eq 43) { $counts.code43++ }
        else { $counts.other++ }
    }
    return $counts
}
'''

_NET_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    try {
        $rows=@(Get-CimInstance -Namespace 'root/cimv2' -ClassName Win32_PnPEntity -Filter "ClassGuid = '{4d36e972-e325-11ce-bfc1-08002be10318}' AND Present = TRUE" -Property ClassGuid,Present,ConfigManagerErrorCode -ErrorAction Stop)
        $counts=Count-PresentNetDevices -rows $rows
        [pscustomobject]@{state='ok';counts=$counts}
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''


@dataclass(frozen=True)
class NetDeviceCodes:
    counts: tuple[int, ...] | None = None


def valid_result(value: object) -> bool:
    if type(value) is not NetDeviceCodes:
        return False
    counts=value.counts
    return (counts is None or (type(counts) is tuple and len(counts)==len(_KEYS)
                                and all(type(n) is int and 0<=n<=256 for n in counts)
                                and sum(counts[1:])==counts[0]))


def validate_result(raw: object) -> NetDeviceCodes:
    if (type(raw) is not dict or set(raw)!={'state','counts'}
            or type(raw['state']) is not str or raw['state']!='ok'):
        return NetDeviceCodes()
    counts=raw['counts']
    if type(counts) is not dict or set(counts)!=set(_KEYS):
        return NetDeviceCodes()
    result=NetDeviceCodes(tuple(counts[k] for k in _KEYS))
    return result if valid_result(result) else NetDeviceCodes()


def read_net_device_codes() -> NetDeviceCodes:
    if not pw.IS_WINDOWS:
        return NetDeviceCodes()
    try:
        return validate_result(pw.run_ps_json(_NET_PS,timeout=5.0,require_output=True))
    except Exception:
        return NetDeviceCodes()


def display_lines(value: NetDeviceCodes) -> list[str]:
    if not valid_result(value) or value.counts is None:
        return [t('net_device_codes.unavailable'),t('net_device_codes.caution')]
    total,c0,c10,c22,c28,c43,other,unknown=value.counts
    out=[t('net_device_codes.total',n=total),
         t('net_device_codes.codes',c0=c0,c10=c10,c22=c22,c28=c28,c43=c43,other=other,unknown=unknown)]
    if c10 or c43:
        out.append(t('net_device_codes.start_failure_help'))
    if c22:
        out.append(t('net_device_codes.disabled_help'))
    if c28:
        out.append(t('net_device_codes.driver_help'))
    if other or unknown:
        out.append(t('net_device_codes.other_help'))
    if not total:
        out.append(t('net_device_codes.empty_help'))
    out.append(t('net_device_codes.caution'))
    return out
