"""Explicit local global DNS suffix setting summary; never emit suffix values."""
from __future__ import annotations
from dataclasses import dataclass
from . import platform_win as pw
from .i18n import t

_MAX_COUNT = 256
_FLAGS = ("on", "off", "unknown")
_COUNT_PS = r'''
function Project-ReportedBoolean($property) {
    if ($null -eq $property -or
        $property.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
        $property.Value -isnot [bool]) { return 'unknown' }
    if ($property.Value) { return 'on' }
    return 'off'
}
function Project-GlobalSuffix([object[]]$rows) {
    if ($null -eq $rows -or $rows.Count -ne 1) { return [pscustomobject]@{state='unavailable'} }
    $row=$rows[0]
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        $row.CimSystemProperties.ClassName -ine 'MSFT_DNSClientGlobalSetting' -or
        ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
        return [pscustomobject]@{state='unavailable'}
    }
    $use=Project-ReportedBoolean ($row.CimInstanceProperties['UseSuffixSearchList'])
    $append=Project-ReportedBoolean ($row.CimInstanceProperties['AppendPrimarySuffixes'])
    $p=$row.CimInstanceProperties['SuffixSearchList']
    $listState='unknown'; $count=$null
    if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::StringArray -and
        $p.Value -is [string[]]) {
        $values=$p.Value
        if ($values.Length -gt 256) {
            $listState='capped'
        } else {
            $valid=$true
            foreach($item in $values) {
                if ($item -isnot [string] -or [string]::IsNullOrWhiteSpace($item)) { $valid=$false; break }
            }
            if ($valid) { $listState='counted'; $count=$values.Length }
        }
    }
    return [pscustomobject]@{state='reported';use_list=$use;append_primary=$append;list_state=$listState;count=$count}
}
'''
_QUERY_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _COUNT_PS + r'''
    try {
        $rows=@(Get-DnsClientGlobalSetting -ErrorAction Stop | Select-Object -First 2)
        Project-GlobalSuffix -rows $rows
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''


@dataclass(frozen=True)
class DnsSuffixHint:
    state: str = "unavailable"
    use_list: str = "unknown"
    append_primary: str = "unknown"
    list_state: str = "unknown"
    count: int | None = None


def valid_result(value: object) -> bool:
    if type(value) is not DnsSuffixHint or type(value.state) is not str:
        return False
    if value.state == "unavailable":
        return (type(value.use_list) is str and value.use_list == "unknown"
                and type(value.append_primary) is str and value.append_primary == "unknown"
                and type(value.list_state) is str and value.list_state == "unknown"
                and value.count is None)
    if (value.state != "reported" or type(value.use_list) is not str or value.use_list not in _FLAGS
            or type(value.append_primary) is not str or value.append_primary not in _FLAGS
            or type(value.list_state) is not str):
        return False
    if value.list_state == "counted":
        return type(value.count) is int and 0 <= value.count <= _MAX_COUNT
    return value.list_state in ("unknown", "capped") and value.count is None


def validate_result(raw: object) -> DnsSuffixHint:
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return DnsSuffixHint()
    if set(raw) != {"state", "use_list", "append_primary", "list_state", "count"} or raw["state"] != "reported":
        return DnsSuffixHint()
    value = DnsSuffixHint(raw["state"], raw["use_list"], raw["append_primary"], raw["list_state"], raw["count"])
    return value if valid_result(value) else DnsSuffixHint()


def read_dns_suffix_hint() -> DnsSuffixHint:
    if not pw.IS_WINDOWS:
        return DnsSuffixHint()
    try:
        return validate_result(pw.run_ps_json(_QUERY_PS, timeout=5.0, require_output=True))
    except Exception:
        return DnsSuffixHint()


def display_lines(result: DnsSuffixHint) -> list[str]:
    value = result if valid_result(result) else DnsSuffixHint()
    if value.state == "unavailable":
        lines = [t("dns_suffix.unavailable")]
    else:
        use = t("dns_suffix.on") if value.use_list == "on" else t("dns_suffix.off") if value.use_list == "off" else t("dns_suffix.unknown")
        append = t("dns_suffix.on") if value.append_primary == "on" else t("dns_suffix.off") if value.append_primary == "off" else t("dns_suffix.unknown")
        lines = [t("dns_suffix.flags", use=use, append=append)]
        if value.list_state == "counted":
            lines.append(t("dns_suffix.count", count=value.count))
        elif value.list_state == "capped":
            lines.append(t("dns_suffix.capped"))
        else:
            lines.append(t("dns_suffix.list_unknown"))
    return [*lines, t("dns_suffix.caution"), t("dns_suffix.next")]
