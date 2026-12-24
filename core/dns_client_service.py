"""Explicit local DNS Client service state and configured mode; no DNS queries."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_SERVICE_STATES = frozenset(("stopped", "start_pending", "stop_pending", "running",
                             "continue_pending", "pause_pending", "paused", "unknown"))
_START_MODES = frozenset(("auto", "manual", "disabled", "unknown"))

_PROJECT_PS = r"""
function Read-DnsClientString($row,[string]$field) {
    try {
        $p=$row.CimInstanceProperties[$field]
        if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::String -and
            $p.Value -is [string]) { return $p.Value }
    } catch {}
    return $null
}
function Project-DnsClientService($rows) {
    if ($rows.Count -ne 1) { return [pscustomobject]@{state='unavailable'} }
    $row=$rows[0]
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        -not [string]::Equals($row.CimSystemProperties.ClassName,'Win32_Service',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals(([string]$row.CimSystemProperties.Namespace).Replace('\','/'),'root/cimv2',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals((Read-DnsClientString $row 'Name'),'Dnscache',[StringComparison]::OrdinalIgnoreCase)) {
        return [pscustomobject]@{state='malformed'}
    }
    $status='unknown'
    switch -CaseSensitive (Read-DnsClientString $row 'State') {
        'Stopped' { $status='stopped' }
        'Start Pending' { $status='start_pending' }
        'Stop Pending' { $status='stop_pending' }
        'Running' { $status='running' }
        'Continue Pending' { $status='continue_pending' }
        'Pause Pending' { $status='pause_pending' }
        'Paused' { $status='paused' }
    }
    $mode='unknown'
    switch -CaseSensitive (Read-DnsClientString $row 'StartMode') {
        'Auto' { $mode='auto' }
        'Manual' { $mode='manual' }
        'Disabled' { $mode='disabled' }
    }
    # Microsoft documents Boot/System as driver-service modes, not applicable
    # here. Do not infer one field from the other or from a missing field.
    [pscustomobject]@{state='observed';service_state=$status;start_mode=$mode}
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
""" + _PROJECT_PS + r"""
    try {
        $rows=@(Get-CimInstance -Namespace 'root/cimv2' -ClassName 'Win32_Service' -Filter "Name='Dnscache'" -Property Name,State,StartMode -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2)
        Project-DnsClientService $rows | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class DnsClientServiceSnapshot:
    state: str = "unavailable"
    service_state: str | None = None
    start_mode: str | None = None


@dataclass(frozen=True)
class DnsClientServiceReadResult:
    owner: object
    snapshot: DnsClientServiceSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not DnsClientServiceSnapshot or type(value.state) is not str:
        return False
    if value.state in ("unavailable", "malformed"):
        return value.service_state is None and value.start_mode is None
    return (value.state == "observed" and type(value.service_state) is str
            and value.service_state in _SERVICE_STATES and type(value.start_mode) is str
            and value.start_mode in _START_MODES)


def validate_result(raw: object) -> DnsClientServiceSnapshot:
    malformed = DnsClientServiceSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if raw["state"] in ("unavailable", "malformed") and set(raw) == {"state"}:
        return DnsClientServiceSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "service_state", "start_mode"}:
        return malformed
    value = DnsClientServiceSnapshot("observed",raw["service_state"],raw["start_mode"])
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate DNS Client service key")
        result[key] = value
    return result


def read_dns_client_service() -> DnsClientServiceSnapshot:
    if not pw.IS_WINDOWS:
        return DnsClientServiceSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return DnsClientServiceSnapshot()
    if type(rc) is not int or rc != 0:
        return DnsClientServiceSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 256:
        return DnsClientServiceSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return DnsClientServiceSnapshot("malformed")


def read_owned_dns_client_service(*, owner: object) -> DnsClientServiceReadResult:
    return DnsClientServiceReadResult(owner, read_dns_client_service())


def status_key(value: DnsClientServiceSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.service_state == value.start_mode == "unknown":
        return "unknown"
    if "unknown" in (value.service_state, value.start_mode):
        return "partial"
    return "result"


def display_lines(value: DnsClientServiceSnapshot) -> list[str]:
    if not valid_result(value):
        value = DnsClientServiceSnapshot("malformed")
    lines = [t("dns_client_service." + status_key(value))]
    if value.state == "observed":
        lines.append(t("dns_client_service.status_row", state=t("dns_client_service.status." + value.service_state)))
        lines.append(t("dns_client_service.mode_row", mode=t("dns_client_service.mode." + value.start_mode)))
    lines.append(t("dns_client_service.caution"))
    return lines
