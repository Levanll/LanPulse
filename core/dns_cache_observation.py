"""Explicit exact FQDN cache-entry observation; no DNS query or cache change."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import platform_win as pw
from .i18n import t

_MAX_ROWS = 64
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_NUMERIC = re.compile(r"(?:[0-9]+|0x[0-9a-f]+)")
_KEYS = ("success", "not_exist", "no_records", "unknown")
_OTHER = ("none", "capped", "unavailable", "malformed")


def normalize_cache_entry(value: object) -> str | None:
    # An exact ASCII dotted DNS name, including pre-encoded Punycode.
    # No automatic IDNA conversion, root-dot stripping, suffix expansion,
    # single-label name, wildcard, IP literal, whitespace or URL parsing.
    if type(value) is not str or not value.isascii() or not 3 <= len(value) <= 253:
        return None
    name = value.lower()
    labels = name.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        return None
    if all(_NUMERIC.fullmatch(label) for label in labels) or _NUMERIC.fullmatch(labels[-1]):
        return None
    return name


_PROJECT_PS = r"""
function Get-DnsCacheEntry([object]$text) {
    if ($text -isnot [string] -or $text.Length -lt 3 -or $text.Length -gt 253) { throw 'Invalid entry' }
    $labels=$text.Split('.')
    if ($labels.Count -lt 2) { throw 'Invalid entry' }
    $nonNumeric=$false
    foreach ($label in $labels) {
        if ($label -cnotmatch '\A[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\z') { throw 'Invalid entry' }
        if ($label -cnotmatch '\A(?:[0-9]+|0x[0-9a-f]+)\z') { $nonNumeric=$true }
    }
    if (-not $nonNumeric -or $labels[-1] -cmatch '\A(?:[0-9]+|0x[0-9a-f]+)\z') { throw 'Invalid entry' }
    return $text
}
function Read-DnsCacheField($row,[string]$name,[string]$kind,[Type]$boxed) {
    $p=$row.CimInstanceProperties[$name]
    if ($null -eq $p -or $p.CimType.ToString() -cne $kind -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxed) { return $null }
    return $p.Value
}
function Project-DnsCacheEntries([object[]]$rows,[object]$text) {
    $entry=Get-DnsCacheEntry $text
    # Bound the received rows before inspecting even one record. No claim
    # this bounds internal provider enumeration or establishes a match count.
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -gt 64) { return @{state='capped'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    $counts=@{success=0;not_exist=0;no_records=0;unknown=0}
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance]) { return @{state='malformed'} }
        $className=$row.CimSystemProperties.ClassName
        $namespace=$row.CimSystemProperties.Namespace
        if ($className -isnot [string] -or $namespace -isnot [string] -or
            -not [string]::Equals($className,'MSFT_DNSClientCache',[StringComparison]::OrdinalIgnoreCase) -or
            -not [string]::Equals($namespace.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
            return @{state='malformed'}
        }
        $actual=Read-DnsCacheField $row 'Entry' 'String' ([string])
        if ($actual -isnot [string] -or $actual -cnotmatch '\A[A-Za-z0-9.-]{3,253}\z' -or
            -not [string]::Equals($actual,$entry,[StringComparison]::OrdinalIgnoreCase)) {
            return @{state='malformed'}
        }
        # Name, Data, Type, Section, TTL and other provider fields are not
        # accessed. Status is independent of entry identity; unknown values
        # are counted as unconfirmed, never interpreted as success/negative.
        $status=Read-DnsCacheField $row 'Status' 'UInt32' ([uint32])
        if ($null -eq $status) { $counts.unknown++ }
        elseif ($status -eq [uint32]0) { $counts.success++ }
        elseif ($status -eq [uint32]9003) { $counts.not_exist++ }
        elseif ($status -eq [uint32]9701) { $counts.no_records++ }
        else { $counts.unknown++ }
    }
    return @{state='observed';total=$rows.Count;counts=$counts}
}
function Observe-DnsCacheEntries([scriptblock]$read,[object]$text) {
    $entry=Get-DnsCacheEntry $text
    try {
        $rows=@(& $read $entry 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-DnsCacheEntries $rows $entry
    } catch { return @{state='unavailable'} }
}
"""

_PROVIDER_PS = r"""
$readCacheEntries={
    param([string]$entry)
    $entry=Get-DnsCacheEntry $entry
    DnsClient\Get-DnsClientCache -Entry $entry -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 65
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
        $result=@(Observe-DnsCacheEntries $readCacheEntries '__ENTRY__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 3 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class DnsCacheSnapshot:
    state: str = "unavailable"
    total: int = 0
    counts: tuple[int, ...] = ()


@dataclass(frozen=True)
class DnsCacheReadResult:
    owner: object
    snapshot: DnsCacheSnapshot


def valid_result(value: object) -> bool:
    if (type(value) is not DnsCacheSnapshot or type(value.state) is not str or
            type(value.total) is not int or type(value.counts) is not tuple):
        return False
    if value.state in _OTHER:
        return value.total == 0 and value.counts == ()
    return (value.state == "observed" and 1 <= value.total <= _MAX_ROWS and
            len(value.counts) == len(_KEYS) and
            all(type(n) is int and 0 <= n <= _MAX_ROWS for n in value.counts) and
            sum(value.counts) == value.total)


def validate_result(raw: object) -> DnsCacheSnapshot:
    bad = DnsCacheSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    state = raw["state"]
    if state in _OTHER and set(raw) == {"state"}:
        return DnsCacheSnapshot(state)
    if state != "observed" or set(raw) != {"state", "total", "counts"}:
        return bad
    counts = raw["counts"]
    if type(counts) is not dict or set(counts) != set(_KEYS):
        return bad
    value = DnsCacheSnapshot(state, raw["total"], tuple(counts[k] for k in _KEYS))
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate cache observation key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid cache observation constant")


def read_owned_dns_cache(*, owner: object, entry: str) -> DnsCacheReadResult:
    # The admitted input is deliberately restricted to a canonical ASCII DNS
    # name before embedding in a single-quoted argument. Windows auditing may
    # record the command; the app does not retain the input or raw error.
    try:
        name = normalize_cache_entry(entry)
        if name is None or not pw.IS_WINDOWS:
            return DnsCacheReadResult(owner, DnsCacheSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__ENTRY__", name),
                               timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return DnsCacheReadResult(owner, DnsCacheSnapshot())
        # Post-capture parser admission, not subprocess memory cap.
        if type(output) is not str or not output.strip() or len(output) > 512:
            return DnsCacheReadResult(owner, DnsCacheSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant))
        except (ValueError, TypeError, RecursionError):
            value = DnsCacheSnapshot("malformed")
        return DnsCacheReadResult(owner, value)
    except Exception:
        return DnsCacheReadResult(owner, DnsCacheSnapshot())


def status_key(value: DnsCacheSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def display_lines(value: DnsCacheSnapshot) -> list[str]:
    key = status_key(value)
    lines = [t("dns_cache." + key)]
    if key == "result":
        lines.append(t("dns_cache.total", value=value.total))
        lines.extend((
            t("dns_cache.count_success", value=value.counts[0]),
            t("dns_cache.count_not_exist", value=value.counts[1]),
            t("dns_cache.count_no_records", value=value.counts[2]),
            t("dns_cache.count_unknown", value=value.counts[3]),
        ))
    lines.extend(t("dns_cache." + key) for key in (
        "scope", "status_caution", "none_caution", "resolver_caution",
        "protect", "no_io", "audit", "stop_caution",
    ))
    return lines
