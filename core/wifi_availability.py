"""Explicit local observation for a missing Wi-Fi option; no probes or changes."""
from __future__ import annotations
from dataclasses import dataclass

from . import platform_win as pw
from .i18n import t

_STATES = ('Running', 'Stopped', 'Paused', 'StartPending', 'StopPending',
           'PausePending', 'ContinuePending', 'unavailable')
_DEPS = ('running', 'stopped', 'paused', 'pending', 'unknown')
_ADAPTERS = ('total', 'medium_unknown', 'wifi_admin_up', 'wifi_admin_down',
             'wifi_admin_testing', 'wifi_admin_unknown')
_PENDING = frozenset(('StartPending', 'StopPending', 'PausePending', 'ContinuePending'))

# Pure PowerShell count helpers. Windows tests can exercise these with synthetic
# input objects without ever invoking a service or adapter query.
_COUNT_PS = r'''
function Count-DirectRequired($rows) {
    if ($rows.Count -gt 64) { throw 'Too many required rows' }
    $counts=@{running=0;stopped=0;paused=0;pending=0;unknown=0}
    foreach ($row in $rows) {
        $value=''
        try { $value=[string]$row.Status } catch { $value='' }
        if ($value -ceq 'Running') { $counts.running++ }
        elseif ($value -ceq 'Stopped') { $counts.stopped++ }
        elseif ($value -ceq 'Paused') { $counts.paused++ }
        elseif ($value -cin @('StartPending','StopPending','PausePending','ContinuePending')) { $counts.pending++ }
        else { $counts.unknown++ }
    }
    return $counts
}
function Count-VisibleAdapters($rows) {
    if ($rows.Count -gt 256) { throw 'Too many adapter rows' }
    $counts=@{total=$rows.Count;medium_unknown=0;wifi_admin_up=0;wifi_admin_down=0;wifi_admin_testing=0;wifi_admin_unknown=0}
    foreach ($row in $rows) {
        $medium=$null
        try { $medium=$row.CimInstanceProperties['NdisPhysicalMedium'].Value } catch { $medium=$null }
        # MSFT_NetAdapter declares UInt32. Never coerce null/string/boolean.
        # 0 (Unspecified), 19 (Other), newer or unavailable values are uncertain.
        if ($medium -isnot [uint32] -or $medium -eq 0 -or $medium -ge 19) {
            $counts.medium_unknown++
            continue
        }
        # NdisPhysicalMedium 1/9 = Wireless LAN / Native 802.11.
        if ($medium -notin @(1,9)) { continue }
        $admin=$null
        try { $admin=$row.CimInstanceProperties['InterfaceAdminStatus'].Value } catch { $admin=$null }
        if ($admin -isnot [uint32]) { $counts.wifi_admin_unknown++ }
        elseif ($admin -eq 1) { $counts.wifi_admin_up++ }
        elseif ($admin -eq 2) { $counts.wifi_admin_down++ }
        elseif ($admin -eq 3) { $counts.wifi_admin_testing++ }
        else { $counts.wifi_admin_unknown++ }
    }
    return $counts
}
'''

_WIFI_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    $service='unavailable'
    $required=$null
    $adapters=$null
    $states=@('Running','Stopped','Paused','StartPending','StopPending','PausePending','ContinuePending')
    try {
        $rows=@(Get-Service -Name 'WlanSvc' -ErrorAction Stop)
        if ($rows.Count -ne 1) { throw 'Unexpected service row count' }
        $value=[string]$rows[0].Status
        if ($value -cin $states) { $service=$value }
    } catch { $service='unavailable' }
    try {
        $rows=@(Get-Service -Name 'WlanSvc' -RequiredServices -ErrorAction Stop)
        $required=Count-DirectRequired $rows
    } catch { $required=$null }
    try {
        $rows=@(Get-NetAdapter -Physical -ErrorAction Stop)
        $adapters=Count-VisibleAdapters $rows
    } catch { $adapters=$null }
    [pscustomobject]@{service=$service;required=$required;adapters=$adapters}
}
'''


@dataclass(frozen=True)
class WifiAvailability:
    service: str = 'unavailable'
    required: tuple[int, ...] | None = None
    adapters: tuple[int, ...] | None = None


def _counts(raw: object, keys: tuple[str, ...], cap: int) -> tuple[int, ...] | None:
    if type(raw) is not dict or set(raw) != set(keys):
        return None
    result = tuple(raw[k] for k in keys)
    return result if all(type(n) is int and 0 <= n <= cap for n in result) else None


def validate_result(raw: object) -> WifiAvailability:
    if type(raw) is not dict or set(raw) != {'service', 'required', 'adapters'}:
        return WifiAvailability()
    service = raw['service']
    if type(service) is not str or service not in _STATES:
        service = 'unavailable'
    required = _counts(raw['required'], _DEPS, 64)
    if required is not None and sum(required) > 64:
        required = None
    adapters = _counts(raw['adapters'], _ADAPTERS, 256)
    if adapters is not None and sum(adapters[1:]) > adapters[0]:
        adapters = None
    return WifiAvailability(service, required, adapters)


def valid_result(value: object) -> bool:
    if type(value) is not WifiAvailability or type(value.service) is not str or value.service not in _STATES:
        return False
    deps, adapters = value.required, value.adapters
    if deps is not None and (type(deps) is not tuple or len(deps) != len(_DEPS)
                             or not all(type(n) is int and 0 <= n <= 64 for n in deps)
                             or sum(deps) > 64):
        return False
    if adapters is not None and (type(adapters) is not tuple or len(adapters) != len(_ADAPTERS)
                                 or not all(type(n) is int and 0 <= n <= 256 for n in adapters)
                                 or sum(adapters[1:]) > adapters[0]):
        return False
    return True


def read_wifi_availability() -> WifiAvailability:
    try:
        return validate_result(pw.run_ps_json(_WIFI_PS, timeout=5.0, require_output=True))
    except Exception:
        # TaskRunner logs unexpected exceptions; don't propagate raw output.
        return WifiAvailability()


def display_lines(value: WifiAvailability) -> list[str]:
    if not valid_result(value):
        value = WifiAvailability()
    out = [t('wifi_availability.service_row', status=t('wifi_availability.service.' + value.service))]
    if value.service in ('Stopped', 'Paused', 'unavailable'):
        out.append(t('wifi_availability.service_help'))
    elif value.service in _PENDING:
        out.append(t('wifi_availability.pending_help'))
    if value.required is None:
        out.append(t('wifi_availability.required_unavailable'))
    else:
        running, stopped, paused, pending, unknown = value.required
        out.append(t('wifi_availability.required_row', running=running, stopped=stopped, paused=paused,
                     pending=pending, unknown=unknown))
        if stopped or paused:
            out.append(t('wifi_availability.required_help'))
    if value.adapters is None:
        out.append(t('wifi_availability.adapters_unavailable'))
    else:
        total, unknown_medium, up, down, testing, unknown_admin = value.adapters
        out.append(t('wifi_availability.adapter_row', total=total, medium_unknown=unknown_medium,
                     up=up, down=down, testing=testing, unknown=unknown_admin))
        if not (up + down + testing + unknown_admin):
            out.append(t('wifi_availability.no_identified_help'))
        if down:
            out.append(t('wifi_availability.admin_down_help'))
    out.append(t('wifi_availability.caution'))
    return out
