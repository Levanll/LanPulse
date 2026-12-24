"""Explicit bounded local power-management configuration, not a sleep detector."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_LIMIT = 256
_PARENT = ("unsupported", "disabled", "enabled", "unknown")
_SELECTIVE = ("unsupported", "disabled", "enabled", "unknown", "undefined")
_DISCONNECT = ("unsupported", "disabled", "enabled", "inactive", "unknown", "undefined")

_PROJECT_PS = r"""
function Read-PowerToken($row,$field,$inactiveAllowed) {
    try {
        $p=$row.CimInstanceProperties[$field]
        if ($null -eq $p -or $p.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
            $p.Value -isnot [uint32]) { return 'unknown' }
        switch ($p.Value) {
            0 { return 'unsupported' }
            1 { return 'disabled' }
            2 { return 'enabled' }
            3 { if ($inactiveAllowed) { return 'inactive' } }
        }
    } catch {}
    return 'unknown'
}
function Project-PowerConfig($rows) {
    if ($rows.Count -gt 256) { return [pscustomobject]@{state='capped'} }
    $invalid=0
    $parent=@{unsupported=0;disabled=0;enabled=0;unknown=0}
    $selective=@{unsupported=0;disabled=0;enabled=0;unknown=0;undefined=0}
    $disconnect=@{unsupported=0;disabled=0;enabled=0;inactive=0;unknown=0;undefined=0}
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -ine 'MSFT_NetAdapterPowerManagementSettingData' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
            $invalid++; continue
        }
        $value=Read-PowerToken $row 'AllowComputerToTurnOffDevice' $false
        $parent[$value]++
        # Microsoft documents every remaining field as undefined unless the
        # parent setting is Enabled. Never even read child values otherwise.
        if ($value -cne 'enabled') {
            $selective.undefined++; $disconnect.undefined++; continue
        }
        $value=Read-PowerToken $row 'SelectiveSuspend' $false
        $selective[$value]++
        $value=Read-PowerToken $row 'DeviceSleepOnDisconnect' $true
        $disconnect[$value]++
    }
    [pscustomobject]@{state='observed';total=$rows.Count;invalid=$invalid;parent=$parent;selective=$selective;disconnect=$disconnect}
}
"""
_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $rows=@(Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetAdapterPowerManagementSettingData' -Property AllowComputerToTurnOffDevice,SelectiveSuspend,DeviceSleepOnDisconnect -ErrorAction Stop | Select-Object -First 257)
        Project-PowerConfig $rows | ConvertTo-Json -Depth 4 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class PowerSnapshot:
    state: str = "unavailable"
    total: int = 0
    invalid: int = 0
    parent: tuple[int, ...] = ()
    selective: tuple[int, ...] = ()
    disconnect: tuple[int, ...] = ()


@dataclass(frozen=True)
class PowerReadResult:
    owner: object
    snapshot: PowerSnapshot


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= _LIMIT


def valid_result(value: object) -> bool:
    if type(value) is not PowerSnapshot or type(value.state) is not str:
        return False
    if (not _count(value.total) or not _count(value.invalid)
            or any(type(row) is not tuple for row in (value.parent, value.selective, value.disconnect))):
        return False
    if value.state in ("unavailable", "malformed", "capped"):
        return value == PowerSnapshot(value.state)
    if value.state != "observed":
        return False
    for row, keys in ((value.parent, _PARENT), (value.selective, _SELECTIVE), (value.disconnect, _DISCONNECT)):
        if len(row) != len(keys) or not all(_count(n) for n in row) or sum(row) != value.total-value.invalid:
            return False
    enabled = value.parent[_PARENT.index("enabled")]
    undefined = value.total-value.invalid-enabled
    return (value.selective[-1] == value.disconnect[-1] == undefined
            and sum(value.selective[:-1]) == sum(value.disconnect[:-1]) == enabled)


def validate_result(raw: object) -> PowerSnapshot:
    malformed = PowerSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if raw == {"state": "capped"}:
        return PowerSnapshot("capped")
    if raw["state"] != "observed" or set(raw) != {"state", "total", "invalid", "parent", "selective", "disconnect"}:
        return malformed
    rows = []
    for field, keys in (("parent", _PARENT), ("selective", _SELECTIVE), ("disconnect", _DISCONNECT)):
        row = raw[field]
        if type(row) is not dict or set(row) != set(keys):
            return malformed
        rows.append(tuple(row[key] for key in keys))
    value = PowerSnapshot("observed", raw["total"], raw["invalid"], *rows)
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate power configuration key")
        result[key] = value
    return result


def read_power_config() -> PowerSnapshot:
    if not pw.IS_WINDOWS:
        return PowerSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return PowerSnapshot()
    if type(rc) is not int or rc != 0:
        return PowerSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 4096:
        return PowerSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return PowerSnapshot("malformed")


def read_owned_power_config(*, owner: object) -> PowerReadResult:
    return PowerReadResult(owner, read_power_config())


def status_key(value: PowerSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if not value.total:
        return "empty"
    if sum(value.parent[:-1]) == 0:
        return "unknown"
    if (value.invalid or value.parent[-1] or value.selective[-2] or value.disconnect[-2]):
        return "partial"
    return "result"


def display_lines(value: PowerSnapshot) -> list[str]:
    if not valid_result(value):
        value = PowerSnapshot("malformed")
    lines = [t("power_config." + status_key(value))]
    if value.state == "observed":
        lines.append(t("power_config.counts", total=value.total, invalid=value.invalid))
        lines.append(t("power_config.parent_row", **dict(zip(_PARENT, value.parent))))
        lines.append(t("power_config.selective_row", **dict(zip(_SELECTIVE, value.selective))))
        lines.append(t("power_config.disconnect_row", **dict(zip(_DISCONNECT, value.disconnect))))
    lines.append(t("power_config.caution"))
    return lines
