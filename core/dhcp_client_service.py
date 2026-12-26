"""Explicit local DHCP Client service state and configured mode; no DHCP traffic."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_SERVICE_STATES = frozenset(("stopped", "start_pending", "stop_pending", "running",
                             "continue_pending", "pause_pending", "paused", "unknown"))
_START_MODES = frozenset(("auto", "manual", "disabled", "unknown"))
_OTHER = ("none", "multiple", "unavailable", "malformed")

_PROJECT_PS = r"""
function Read-DhcpClientString($row,[string]$field) {
    try {
        $p=$row.PSBase.CimInstanceProperties[$field]
        if ($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
            $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String) {
            return $null
        }
        $value=$p.PSBase.Value
        if ($null -ne $value -and $value -is [string]) {
            return $value
        }
    } catch {}
    return $null
}
function Project-DhcpClientService([object[]]$rows) {
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -ne 1) { return @{state='multiple'} }
    $row=$rows[0]
    # CimInstance and String are sealed CLR types: -is checks the real
    # type, not ETS type names. PSBase is for raw member access, not GetType.
    if ($null -eq $row -or $row -isnot [Microsoft.Management.Infrastructure.CimInstance]) {
        return @{state='malformed'}
    }
    $system=$row.PSBase.CimSystemProperties
    $className=$system.PSBase.ClassName
    $namespace=$system.PSBase.Namespace
    $name=Read-DhcpClientString $row 'Name'
    if ($null -eq $className -or $className -isnot [string] -or
        $null -eq $namespace -or $namespace -isnot [string] -or
        $null -eq $name -or $name -isnot [string] -or
        $name -cnotmatch '\A[A-Za-z]{4}\z' -or
        -not [string]::Equals($className,'Win32_Service',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($namespace.PSBase.Replace('\','/'),'root/cimv2',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($name,'Dhcp',[StringComparison]::OrdinalIgnoreCase)) {
        return @{state='malformed'}
    }
    # Only fixed State and StartMode fields are accessed, independently.
    $status='unknown'
    switch -CaseSensitive (Read-DhcpClientString $row 'State') {
        'Stopped' { $status='stopped' }
        'Start Pending' { $status='start_pending' }
        'Stop Pending' { $status='stop_pending' }
        'Running' { $status='running' }
        'Continue Pending' { $status='continue_pending' }
        'Pause Pending' { $status='pause_pending' }
        'Paused' { $status='paused' }
    }
    $mode='unknown'
    switch -CaseSensitive (Read-DhcpClientString $row 'StartMode') {
        'Auto' { $mode='auto' }
        'Manual' { $mode='manual' }
        'Disabled' { $mode='disabled' }
    }
    # Boot/System are driver-service modes, not interpreted for Dhcp.
    return @{state='observed';service_state=$status;start_mode=$mode}
}
function Observe-DhcpClientService([scriptblock]$read) {
    try {
        $rows=@(& $read 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-DhcpClientService $rows
    } catch { return @{state='unavailable'} }
}
"""

# The module-qualified provider is never executed in synthetic fixtures.
# Cap the returned rows before projection; this does not bound internal WMI
# enumeration, or imply that provider execution stops at the process limit.
_PROVIDER_PS = r"""
$readDhcpClient={
    CimCmdlets\Get-CimInstance -Namespace 'root/cimv2' -ClassName 'Win32_Service' -Filter "Name='Dhcp'" -Property Name,State,StartMode -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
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
        $result=@(Observe-DhcpClientService $readDhcpClient 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class DhcpClientServiceSnapshot:
    state: str = "unavailable"
    service_state: str | None = None
    start_mode: str | None = None


@dataclass(frozen=True)
class DhcpClientServiceReadResult:
    owner: object
    snapshot: DhcpClientServiceSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not DhcpClientServiceSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.service_state is None and value.start_mode is None
    return (value.state == "observed" and type(value.service_state) is str
            and value.service_state in _SERVICE_STATES and type(value.start_mode) is str
            and value.start_mode in _START_MODES)


def validate_result(raw: object) -> DhcpClientServiceSnapshot:
    bad = DhcpClientServiceSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _OTHER and set(raw) == {"state"}:
        return DhcpClientServiceSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "service_state", "start_mode"}:
        return bad
    value = DhcpClientServiceSnapshot("observed", raw["service_state"], raw["start_mode"])
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate DHCP Client service key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid DHCP Client service constant")


def read_owned_dhcp_client_service(*, owner: object) -> DhcpClientServiceReadResult:
    """Return only the owned fixed observation; never raw process output."""
    try:
        if not pw.IS_WINDOWS:
            return DhcpClientServiceReadResult(owner, DhcpClientServiceSnapshot())
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return DhcpClientServiceReadResult(owner, DhcpClientServiceSnapshot())
        # This is a post-capture parser admission limit, not a process output
        # memory cap. Raw output and helper errors remain inside this boundary.
        if type(output) is not str or not output.strip() or len(output) > 256:
            return DhcpClientServiceReadResult(owner, DhcpClientServiceSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object,
                                               parse_constant=_reject_constant))
        except (ValueError, TypeError, RecursionError):
            value = DhcpClientServiceSnapshot("malformed")
        return DhcpClientServiceReadResult(owner, value)
    except Exception:
        return DhcpClientServiceReadResult(owner, DhcpClientServiceSnapshot())


def status_key(value: DhcpClientServiceSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.service_state == value.start_mode == "unknown":
        return "unknown"
    if "unknown" in (value.service_state, value.start_mode):
        return "partial"
    return "result"


def display_lines(value: DhcpClientServiceSnapshot) -> list[str]:
    key = status_key(value)
    lines = [t("dhcp_client_service." + key)]
    if key in ("result", "partial", "unknown"):
        lines.append(t("dhcp_client_service.status_row",
                       state=t("dhcp_client_service.status." + value.service_state)))
        lines.append(t("dhcp_client_service.mode_row",
                       mode=t("dhcp_client_service.mode." + value.start_mode)))
    lines.extend(t("dhcp_client_service." + key) for key in (
        "scope", "state_caution", "mode_caution", "network_caution",
        "protect", "no_io", "stop_caution",
    ))
    return lines
