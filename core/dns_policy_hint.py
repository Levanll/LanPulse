"""Explicit local effective DNS policy snapshot; aggregate counts only."""
from __future__ import annotations
from dataclasses import dataclass
from . import platform_win as pw
from .i18n import t

_MAX_ROWS = 256
_KEYS = ("row_count", "dot_count", "other_count", "unknown_count")
_COUNT_PS = r'''
function Project-NrptRows([object[]]$rows) {
    if ($null -eq $rows) { throw 'Missing policy rows' }
    if ($rows.Count -gt 256) { return [pscustomobject]@{state='capped'} }
    if ($rows.Count -eq 0) { return [pscustomobject]@{state='empty'} }
    $dot=0; $other=0; $unknown=0
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -ine 'DnsClientPolicyConfiguration' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/Microsoft/Windows/Dns') {
            $unknown++; continue
        }
        $ns=$row.CimInstanceProperties['Namespace']
        if ($null -eq $ns -or $ns.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
            $ns.Value -isnot [string] -or [string]::IsNullOrWhiteSpace($ns.Value)) {
            $unknown++; continue
        }
        if ($ns.Value -ceq '.') { $dot++ } else { $other++ }
    }
    $state=if ($unknown -gt 0) {'partial'} else {'ok'}
    return [pscustomobject]@{state=$state;row_count=$rows.Count;dot_count=$dot;other_count=$other;unknown_count=$unknown}
}
'''
_QUERY_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    try {
        $rows=@(Get-DnsClientNrptPolicy -Effective -ErrorAction Stop | Select-Object -First 257)
        Project-NrptRows -rows $rows
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''


@dataclass(frozen=True)
class DnsPolicyHint:
    state: str = "unavailable"
    counts: tuple[int, int, int, int] | None = None


def valid_result(value: object) -> bool:
    if type(value) is not DnsPolicyHint or type(value.state) is not str:
        return False
    if value.state in ("unavailable", "capped", "empty"):
        return value.counts is None
    if value.state not in ("ok", "partial") or type(value.counts) is not tuple or len(value.counts) != 4:
        return False
    c = value.counts
    return (all(type(x) is int and 0 <= x <= _MAX_ROWS for x in c)
            and 1 <= c[0] <= _MAX_ROWS and sum(c[1:]) == c[0]
            and (c[3] > 0) == (value.state == "partial"))


def validate_result(raw: object) -> DnsPolicyHint:
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return DnsPolicyHint()
    if set(raw) == {"state"} and raw["state"] in ("empty", "capped", "unavailable"):
        return DnsPolicyHint(raw["state"])
    if set(raw) != {"state", *_KEYS}:
        return DnsPolicyHint()
    value = DnsPolicyHint(raw["state"], tuple(raw[k] for k in _KEYS))
    return value if valid_result(value) else DnsPolicyHint()


def read_dns_policy_hint() -> DnsPolicyHint:
    if not pw.IS_WINDOWS:
        return DnsPolicyHint()
    try:
        return validate_result(pw.run_ps_json(_QUERY_PS, timeout=5.0, require_output=True))
    except Exception:
        return DnsPolicyHint()


def display_lines(result: DnsPolicyHint) -> list[str]:
    value = result if valid_result(result) else DnsPolicyHint()
    if value.state in ("ok", "partial"):
        total, dot, other, unknown = value.counts
        lines = [t("dns_policy.counts", total=total, dot=dot, other=other, unknown=unknown)]
        if value.state == "partial":
            lines.append(t("dns_policy.partial"))
    else:
        lines = [t("dns_policy." + value.state)]
    return [*lines, t("dns_policy.caution"), t("dns_policy.next")]
