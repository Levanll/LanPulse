"""Explicit local visible IPv4/IPv6 adapter-binding counts; no probes or changes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_LIMIT = 256
_COUNT_KEYS = ("total", "invalid", "v4_on", "v4_off", "v6_on", "v6_off")

# Project fixed typed CIM fields only; never read identity or return raw rows.
_PROJECT_PS = r"""
function Project-ProtocolBindings($rows) {
    if ($rows.Count -gt 257) { throw 'Unexpected result size' }
    $n=[Math]::Min(256,$rows.Count)
    $counts=@{total=$n;invalid=0;v4_on=0;v4_off=0;v6_on=0;v6_off=0;capped=($rows.Count -gt 256)}
    for ($i=0; $i -lt $n; $i++) {
        $r=$rows[$i]
        try {
            if ($r -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
                $r.CimSystemProperties.ClassName -ine 'MSFT_NetAdapterBindingSettingData' -or
                ([string]$r.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
                $counts.invalid++; continue
            }
            $id=$r.CimInstanceProperties['ComponentID']
            $enabled=$r.CimInstanceProperties['Enabled']
            if ($null -eq $id -or $null -eq $enabled -or
                $id.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
                $id.Value -isnot [string] -or $id.Value -cnotin @('ms_tcpip','ms_tcpip6') -or
                $enabled.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
                $enabled.Value -isnot [bool]) {
                $counts.invalid++; continue
            }
            if ($id.Value -ceq 'ms_tcpip') {
                if ($enabled.Value) { $counts.v4_on++ } else { $counts.v4_off++ }
            } else {
                if ($enabled.Value) { $counts.v6_on++ } else { $counts.v6_off++ }
            }
        } catch { $counts.invalid++ }
    }
    [pscustomobject]$counts
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $rows=@(Get-NetAdapterBinding -Name '*' -ComponentID ms_tcpip,ms_tcpip6 -ErrorAction Stop | Select-Object -First 257)
        Project-ProtocolBindings $rows | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class BindingSnapshot:
    state: str = "unavailable"
    total: int = 0
    invalid: int = 0
    v4_on: int = 0
    v4_off: int = 0
    v6_on: int = 0
    v6_off: int = 0
    capped: bool = False


@dataclass(frozen=True)
class BindingReadResult:
    owner: object
    snapshot: BindingSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not BindingSnapshot or type(value.state) is not str or type(value.capped) is not bool:
        return False
    if not all(type(getattr(value, key)) is int and 0 <= getattr(value, key) <= _LIMIT for key in _COUNT_KEYS):
        return False
    if value.state in ("unavailable", "malformed"):
        return not value.capped and not any(getattr(value, key) for key in _COUNT_KEYS)
    return (value.state == "result" and
            value.total == sum(getattr(value, key) for key in _COUNT_KEYS[1:]) and
            (not value.capped or value.total == _LIMIT))


def validate_result(raw: object) -> BindingSnapshot:
    if type(raw) is not dict or set(raw) != set(_COUNT_KEYS) | {"capped"}:
        return BindingSnapshot("malformed")
    value = BindingSnapshot("result", *(raw[key] for key in _COUNT_KEYS), raw["capped"])
    return value if valid_result(value) else BindingSnapshot("malformed")


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate binding count key")
        result[key] = value
    return result


def read_bindings() -> BindingSnapshot:
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return BindingSnapshot()
    if type(rc) is not int or rc != 0:
        return BindingSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 1024:
        return BindingSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return BindingSnapshot("malformed")


def read_owned_bindings(*, owner: object) -> BindingReadResult:
    return BindingReadResult(owner, read_bindings())


def status_key(value: BindingSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "result":
        return value.state
    if value.capped:
        return "capped"
    if value.total == 0:
        return "empty"
    if value.invalid == value.total:
        return "invalid"
    if value.invalid:
        return "partial"
    return "result"


def display_lines(value: BindingSnapshot) -> list[str]:
    if not valid_result(value):
        value = BindingSnapshot("malformed")
    key = status_key(value)
    lines = [t("protocol_bindings." + key)]
    if value.state == "result":
        lines.extend((
            t("protocol_bindings.counts", total=value.total, invalid=value.invalid),
            t("protocol_bindings.v4", enabled=value.v4_on, disabled=value.v4_off),
            t("protocol_bindings.v6", enabled=value.v6_on, disabled=value.v6_off),
        ))
    lines.append(t("protocol_bindings.caution"))
    return lines
