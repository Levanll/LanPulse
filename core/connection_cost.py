"""Explicit Windows preferred connection cost observation; no active probes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_MAX_OUTPUT = 512
_COSTS = ("unknown", "unrestricted", "fixed", "variable")
_FLAGS = ("background", "approaching", "over", "roaming")
_NON_OBSERVED = ("no_profile", "unavailable", "malformed")

# Pure projection helper. Synthetic Windows tests pass a fake enum type and
# fake cost object; they never obtain a real ConnectionProfile or cost object.
_FIELDS_PS = r'''
function Get-CostFields($value,$enumType) {
    if ($null -eq $value) {
        return [pscustomobject]@{state='unavailable'}
    }
    try {
        $kind=$value.NetworkCostType
        if ($null -eq $kind -or $null -eq $enumType -or
            $kind.GetType() -ne $enumType -or
            [Enum]::GetUnderlyingType($enumType) -ne [int32]) {
            throw 'Unconfirmed network cost enum'
        }
        switch ([int32]$kind) {
            0 { $cost='unknown' }
            1 { $cost='unrestricted' }
            2 { $cost='fixed' }
            3 { $cost='variable' }
            default { throw 'Unconfirmed network cost value' }
        }
        # Each flag is independent. Null/exception/other types mean unknown,
        # never false. Do not read data-plan amounts, usage, or profile details.
        $flags=@{background=$null;approaching=$null;over=$null;roaming=$null}
        $props=@{background='BackgroundDataUsageRestricted';approaching='ApproachingDataLimit';
                 over='OverDataLimit';roaming='Roaming'}
        foreach ($key in @('background','approaching','over','roaming')) {
            try {
                $name=$props[$key]
                $raw=$value.$name
                if ($raw -is [bool]) { $flags[$key]=$raw }
            } catch { $flags[$key]=$null }
        }
        [pscustomobject]@{state='observed';cost=$cost;flags=$flags}
    } catch {
        [pscustomobject]@{state='unavailable'}
    }
}
'''

_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _FIELDS_PS + r'''
    try {
        # The Windows PowerShell 5.1 WinRT projection, just like the
        # existing signal-bars observation. No profile enumeration/fallback.
        if ($PSVersionTable.PSEdition -ne 'Desktop' -or
            $PSVersionTable.PSVersion -lt [version]'5.1') {
            return [pscustomobject]@{state='unavailable'}
        }
        $null=[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
        $enumType=[Windows.Networking.Connectivity.NetworkCostType,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
        $preferred=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
        if ($null -eq $preferred) {
            return [pscustomobject]@{state='no_profile'}
        }
        $value=$preferred.GetConnectionCost()
        Get-CostFields $value $enumType
    } catch {
        [pscustomobject]@{state='unavailable'}
    }
} | ConvertTo-Json -Depth 3 -Compress
'''


@dataclass(frozen=True)
class CostSnapshot:
    state: str = "unavailable"
    cost: str | None = None
    flags: tuple[bool | None, ...] | None = None


@dataclass(frozen=True)
class CostReadResult:
    owner: object
    snapshot: CostSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not CostSnapshot or type(value.state) is not str:
        return False
    if value.state in _NON_OBSERVED:
        return value.cost is None and value.flags is None
    return (value.state == "observed" and type(value.cost) is str and value.cost in _COSTS
            and type(value.flags) is tuple and len(value.flags) == len(_FLAGS)
            and all(flag is None or type(flag) is bool for flag in value.flags))


def validate_result(raw: object) -> CostSnapshot:
    malformed = CostSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if set(raw) == {"state"} and raw["state"] in _NON_OBSERVED[:-1]:
        return CostSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "cost", "flags"}:
        return malformed
    flags = raw["flags"]
    if type(flags) is not dict or set(flags) != set(_FLAGS):
        return malformed
    value = CostSnapshot("observed", raw["cost"], tuple(flags[key] for key in _FLAGS))
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate connection cost key")
        result[key] = value
    return result


def read_connection_cost() -> CostSnapshot:
    if not pw.IS_WINDOWS:
        return CostSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return CostSnapshot()
    if type(rc) is not int or rc != 0:
        return CostSnapshot()
    if type(output) is not str or not output.strip() or len(output) > _MAX_OUTPUT:
        return CostSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return CostSnapshot("malformed")


def read_owned_connection_cost(*, owner: object) -> CostReadResult:
    return CostReadResult(owner, read_connection_cost())


def status_key(value: CostSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def display_lines(value: CostSnapshot) -> list[str]:
    if not valid_result(value):
        value = CostSnapshot("malformed")
    lines = [t("connection_cost." + status_key(value))]
    if value.state == "observed":
        lines.append(t("connection_cost.cost_row", kind=t("connection_cost.kind." + value.cost)))
        for name, flag in zip(_FLAGS, value.flags):
            state = "unknown" if flag is None else "yes" if flag else "no"
            lines.append(t("connection_cost.flag_row", name=t("connection_cost.flag." + name),
                           state=t("connection_cost.flag_state." + state)))
    lines.append(t("connection_cost.caution"))
    return lines
