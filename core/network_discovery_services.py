"""Explicit local Function Discovery service-state facts; no discovery or share access."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t


_PROJECT_PS = r"""
function Convert-DiscoveryStatus($name,$status,$expected) {
    if ($name -isnot [string] -or $expected -isnot [string] -or
        -not [string]::Equals($name,$expected,[StringComparison]::OrdinalIgnoreCase) -or
        $null -eq $status -or $status.GetType() -ne [System.ServiceProcess.ServiceControllerStatus] -or
        [Enum]::GetUnderlyingType($status.GetType()) -ne [int]) { return $null }
    switch ([int]$status) {
        1 { return 'stopped' }
        2 { return 'start_pending' }
        3 { return 'stop_pending' }
        4 { return 'running' }
        5 { return 'continue_pending' }
        6 { return 'pause_pending' }
        7 { return 'paused' }
        default { return $null }
    }
}
function Project-DiscoveryRows($rows,$expected) {
    try {
        if ($rows.Count -ne 1 -or $null -eq $rows[0]) { return $null }
        $row=$rows[0]
        if ($row.GetType() -ne [System.ServiceProcess.ServiceController]) { return $null }
        $name=$row.ServiceName
        if ($name -isnot [string] -or
            -not [string]::Equals($name,$expected,[StringComparison]::OrdinalIgnoreCase)) {
            return $null
        }
        $status=$row.Status
        return (Convert-DiscoveryStatus $name $status $expected)
    } catch { return $null }
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    $hostState=$null
    $publicationState=$null
    try {
        $rows=@(Microsoft.PowerShell.Management\Get-Service -Name 'fdPHost' -ErrorAction Stop | Select-Object -First 2)
        $hostState=Project-DiscoveryRows $rows 'fdPHost'
    } catch {}
    try {
        $rows=@(Microsoft.PowerShell.Management\Get-Service -Name 'FDResPub' -ErrorAction Stop | Select-Object -First 2)
        $publicationState=Project-DiscoveryRows $rows 'FDResPub'
    } catch {}
    [pscustomobject]@{host=$hostState;publication=$publicationState} | ConvertTo-Json -Depth 2 -Compress
}
"""

_STATES = frozenset(("stopped", "start_pending", "stop_pending", "running",
                     "continue_pending", "pause_pending", "paused"))


@dataclass(frozen=True)
class DiscoveryServiceSnapshot:
    host: str | None = None
    publication: str | None = None


@dataclass(frozen=True)
class DiscoveryReadResult:
    owner: object
    snapshot: DiscoveryServiceSnapshot


def _valid_state(value: object) -> bool:
    return value is None or (type(value) is str and value in _STATES)


def valid_result(value: object) -> bool:
    return (type(value) is DiscoveryServiceSnapshot and
            all(_valid_state(v) for v in (value.host, value.publication)))


def validate_result(raw: object) -> DiscoveryServiceSnapshot:
    if type(raw) is not dict or set(raw) != {"host", "publication"}:
        return DiscoveryServiceSnapshot()
    return DiscoveryServiceSnapshot(*(raw[k] if _valid_state(raw[k]) else None
                                      for k in ("host", "publication")))


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate result key")
        result[key] = value
    return result


def _reject_constant(_value: str):
    raise ValueError("Non-standard JSON constant")


def read_services() -> DiscoveryServiceSnapshot:
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0 or type(output) is not str or not 0 < len(output) <= 512:
            return DiscoveryServiceSnapshot()
        return validate_result(json.loads(output, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant))
    except Exception:
        return DiscoveryServiceSnapshot()


def read_owned_discovery_services(*, owner: object) -> DiscoveryReadResult:
    return DiscoveryReadResult(owner, read_services())


def display_lines(value: DiscoveryServiceSnapshot) -> list[str]:
    if not valid_result(value):
        value = DiscoveryServiceSnapshot()
    return [t("discovery_services.host_row", state=t("discovery_services.state." + (value.host or "unknown"))),
            t("discovery_services.publication_row", state=t("discovery_services.state." + (value.publication or "unknown"))),
            t("discovery_services.caution")]
