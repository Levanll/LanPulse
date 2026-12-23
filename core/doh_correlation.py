"""Explicit local DNS catalog/interface configuration correlation, no DNS query."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_CATALOG_LIMIT = 256
_ROW_LIMIT = 128
_ADDRESS_LIMIT = 16
_CATALOG_KEYS = ("catalog_rows", "catalog_invalid_address", "catalog_unique", "catalog_duplicate_occurrences")
_ROW_KEYS = ("interface_rows", "invalid_interface_rows", "oversized_interface_rows")
_ADDRESS_KEYS = ("invalid_address_items", "valid_address_occurrences", "configured_unique", "configured_duplicate_occurrences")
_MATCH_KEYS = ("matched_auto_true_fallback_true", "matched_auto_true_fallback_false",
               "matched_auto_true_fallback_unknown", "matched_auto_false", "matched_auto_unknown",
               "ambiguous_catalog_key", "no_observed_catalog_match", "catalog_unconfirmed")
_KEYS = _CATALOG_KEYS + _ROW_KEYS + _ADDRESS_KEYS + _MATCH_KEYS
_FAILURES = ("unavailable", "malformed", "catalog_unavailable", "catalog_malformed", "catalog_capped", "config_unavailable")

# Correlation keys only inside this bounded script, never serialized. Strict
# text grammar before the OS-independent literal parser (no DNS resolution).
_PROJECT_PS = r"""
function Get-LiteralKey($s) {
    if ($s -isnot [string] -or $s.Length -lt 2 -or $s.Length -gt 39) { return $null }
    $family=$null
    if ([regex]::IsMatch($s,'\A(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){3}\z')) {
        foreach ($part in $s.Split('.')) { if ([int]$part -gt 255) { return $null } }
        $family=[System.Net.Sockets.AddressFamily]::InterNetwork
    } elseif ($s.Contains(':') -and [regex]::IsMatch($s,'\A[0-9A-Fa-f:]+\z')) {
        $family=[System.Net.Sockets.AddressFamily]::InterNetworkV6
    } else { return $null }
    [System.Net.IPAddress]$ip=$null
    if (-not [System.Net.IPAddress]::TryParse($s,[ref]$ip) -or $ip.AddressFamily -ne $family) { return $null }
    $b=$ip.GetAddressBytes()
    if ($family -eq [System.Net.Sockets.AddressFamily]::InterNetwork) {
        if ($b[0] -eq 0 -or ($b[0] -eq 169 -and $b[1] -eq 254) -or $b[0] -ge 224) { return $null }
    } else {
        if ($ip.IsIPv6LinkLocal -or $ip.IsIPv4MappedToIPv6 -or $ip.IsIPv6Multicast -or $ip.Equals([System.Net.IPAddress]::IPv6Any)) { return $null }
        # Exclude deprecated IPv4-compatible aliases too, while allowing ::1.
        $compatible=$true
        for ($i=0; $i -lt 12; $i++) { if ($b[$i] -ne 0) { $compatible=$false; break } }
        if ($compatible -and -not $ip.Equals([System.Net.IPAddress]::IPv6Loopback)) { return $null }
    }
    # All-uppercase hex, safe under PowerShell's default case-insensitive map.
    return [BitConverter]::ToString($b)
}
function Is-DnsRow($r,$class) {
    return ($r -is [Microsoft.Management.Infrastructure.CimInstance] -and
            $r.CimSystemProperties.ClassName -ieq $class -and
            ([string]$r.CimSystemProperties.Namespace).Replace('\','/') -ieq 'root/StandardCimv2')
}
function Read-DohFlag($r,$name) {
    try {
        $p=$r.CimInstanceProperties[$name]
        if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::Boolean -and
            $p.Value -is [bool]) { return $p.Value }
    } catch {}
    return $null
}
function Read-DohCatalog($rows) {
    if ($rows.Count -gt 257) { throw 'Unexpected catalog result size' }
    $n=[Math]::Min(256,$rows.Count)
    $map=@{}; $invalid=0; $duplicates=0
    for ($i=0; $i -lt $n; $i++) {
        $r=$rows[$i]; $key=$null
        try {
            if (Is-DnsRow $r 'MSFT_DNSClientDohServerAddress') {
                $a=$r.CimInstanceProperties['ServerAddress']
                if ($null -ne $a -and $a.CimType -eq [Microsoft.Management.Infrastructure.CimType]::String -and $a.Value -is [string]) {
                    $key=Get-LiteralKey $a.Value
                }
            }
        } catch {}
        if ($null -eq $key) { $invalid++; continue }
        if ($map.ContainsKey($key)) {
            $duplicates++; $map[$key]='ambiguous_catalog_key'; continue
        }
        $auto=Read-DohFlag $r 'AutoUpgrade'
        if ($null -eq $auto) { $map[$key]='matched_auto_unknown'; continue }
        if (-not $auto) { $map[$key]='matched_auto_false'; continue }
        $fallback=Read-DohFlag $r 'AllowFallbackToUdp'
        if ($null -eq $fallback) { $map[$key]='matched_auto_true_fallback_unknown' }
        elseif ($fallback) { $map[$key]='matched_auto_true_fallback_true' }
        else { $map[$key]='matched_auto_true_fallback_false' }
    }
    return @{map=$map;catalog_rows=$n;catalog_invalid_address=$invalid;catalog_unique=$map.Count;
             catalog_duplicate_occurrences=$duplicates;catalog_cap=($rows.Count -gt 256)}
}
function Project-DohCorrelation($catalog,$rows) {
    if ($catalog.catalog_cap) { return @{state='catalog_capped'} }
    if ($catalog.catalog_invalid_address -gt 0) { return @{state='catalog_malformed'} }
    if ($rows.Count -gt 129) { throw 'Unexpected configuration result size' }
    $n=[Math]::Min(128,$rows.Count)
    $counts=@{state='observed';catalog_rows=$catalog.catalog_rows;catalog_invalid_address=$catalog.catalog_invalid_address;
              catalog_unique=$catalog.catalog_unique;catalog_duplicate_occurrences=$catalog.catalog_duplicate_occurrences;
              catalog_cap=$catalog.catalog_cap;interface_rows=$n;interface_cap=($rows.Count -gt 128);
              invalid_interface_rows=0;oversized_interface_rows=0;invalid_address_items=0;valid_address_occurrences=0;
              configured_unique=0;configured_duplicate_occurrences=0;matched_auto_true_fallback_true=0;
              matched_auto_true_fallback_false=0;matched_auto_true_fallback_unknown=0;matched_auto_false=0;
              matched_auto_unknown=0;ambiguous_catalog_key=0;no_observed_catalog_match=0;catalog_unconfirmed=0}
    $seen=@{}
    for ($i=0; $i -lt $n; $i++) {
        $r=$rows[$i]; $addresses=$null
        try {
            if (-not (Is-DnsRow $r 'MSFT_DNSClientServerAddress')) { $counts.invalid_interface_rows++; continue }
            $p=$r.CimInstanceProperties['ServerAddresses']
            if ($null -eq $p -or $p.CimType -ne [Microsoft.Management.Infrastructure.CimType]::StringArray -or $p.Value -isnot [string[]]) {
                $counts.invalid_interface_rows++; continue
            }
            $addresses=$p.Value
        } catch { $counts.invalid_interface_rows++; continue }
        if ($addresses.Count -gt 16) { $counts.oversized_interface_rows++; continue }
        foreach ($address in $addresses) {
            $key=$null
            try { $key=Get-LiteralKey $address } catch {}
            if ($null -eq $key) { $counts.invalid_address_items++; continue }
            $counts.valid_address_occurrences++
            if ($seen.ContainsKey($key)) { $counts.configured_duplicate_occurrences++; continue }
            $seen[$key]=$true
            $counts.configured_unique++
            if (-not $catalog.map.ContainsKey($key)) { $counts.no_observed_catalog_match++; continue }
            $bucket=$catalog.map[$key]
            $counts[$bucket]++
        }
    }
    return $counts
}

"""
_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $catalogRows=@(Get-DnsClientDohServerAddress -ErrorAction Stop | Select-Object -First 257)
        $catalog=Read-DohCatalog $catalogRows
    } catch {
        @{state='catalog_unavailable'} | ConvertTo-Json -Compress
        return
    }
    if ($catalog.catalog_cap) {
        @{state='catalog_capped'} | ConvertTo-Json -Compress
        return
    }
    if ($catalog.catalog_invalid_address -gt 0) {
        @{state='catalog_malformed'} | ConvertTo-Json -Compress
        return
    }
    try {
        $rows=@(Get-DnsClientServerAddress -ErrorAction Stop | Select-Object -First 129)
        Project-DohCorrelation $catalog $rows | ConvertTo-Json -Compress
    } catch {
        @{state='config_unavailable'} | ConvertTo-Json -Compress
    }
}
"""


@dataclass(frozen=True)
class DohSnapshot:
    state: str = "unavailable"
    catalog_rows: int = 0
    catalog_invalid_address: int = 0
    catalog_unique: int = 0
    catalog_duplicate_occurrences: int = 0
    interface_rows: int = 0
    invalid_interface_rows: int = 0
    oversized_interface_rows: int = 0
    invalid_address_items: int = 0
    valid_address_occurrences: int = 0
    configured_unique: int = 0
    configured_duplicate_occurrences: int = 0
    matched_auto_true_fallback_true: int = 0
    matched_auto_true_fallback_false: int = 0
    matched_auto_true_fallback_unknown: int = 0
    matched_auto_false: int = 0
    matched_auto_unknown: int = 0
    ambiguous_catalog_key: int = 0
    no_observed_catalog_match: int = 0
    catalog_unconfirmed: int = 0
    catalog_cap: bool = False
    interface_cap: bool = False



@dataclass(frozen=True)
class DohReadResult:
    owner: object
    snapshot: DohSnapshot


def valid_result(value: object) -> bool:
    if (type(value) is not DohSnapshot or type(value.state) is not str or
            type(value.catalog_cap) is not bool or type(value.interface_cap) is not bool):
        return False
    for keys, limit in ((_CATALOG_KEYS, _CATALOG_LIMIT), (_ROW_KEYS, _ROW_LIMIT),
                        (_ADDRESS_KEYS + _MATCH_KEYS, _ROW_LIMIT * _ADDRESS_LIMIT)):
        if not all(type(getattr(value, key)) is int and 0 <= getattr(value, key) <= limit for key in keys):
            return False
    if value.state in _FAILURES:
        return not value.catalog_cap and not value.interface_cap and not any(getattr(value, key) for key in _KEYS)
    if value.state != "observed":
        return False
    eligible_rows = value.interface_rows - value.invalid_interface_rows - value.oversized_interface_rows
    matched = sum(getattr(value, key) for key in _MATCH_KEYS[:5])
    return (value.catalog_rows == value.catalog_invalid_address + value.catalog_unique + value.catalog_duplicate_occurrences
            and (not value.catalog_duplicate_occurrences or value.catalog_unique > 0)
            and not value.catalog_cap and value.catalog_invalid_address == 0
            and eligible_rows >= 0
            and (not value.interface_cap or value.interface_rows == _ROW_LIMIT)
            and value.valid_address_occurrences + value.invalid_address_items <= _ADDRESS_LIMIT * eligible_rows
            and value.valid_address_occurrences == value.configured_unique + value.configured_duplicate_occurrences
            and (not value.configured_duplicate_occurrences or value.configured_unique > 0)
            and value.configured_unique == sum(getattr(value, key) for key in _MATCH_KEYS)
            and value.catalog_unconfirmed == 0
            and matched + value.ambiguous_catalog_key <= value.catalog_unique
            and matched <= value.catalog_unique - int(value.catalog_duplicate_occurrences > 0)
            and value.ambiguous_catalog_key <= value.catalog_duplicate_occurrences)


def validate_result(raw: object) -> DohSnapshot:
    malformed = DohSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if set(raw) == {"state"} and raw["state"] in _FAILURES[2:]:
        return DohSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "catalog_cap", "interface_cap", *_KEYS}:
        return malformed
    value = DohSnapshot("observed", *(raw[key] for key in _KEYS), raw["catalog_cap"], raw["interface_cap"])
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate DoH correlation key")
        result[key] = value
    return result


def read_doh_correlation() -> DohSnapshot:
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return DohSnapshot()
    if type(rc) is not int or rc != 0:
        return DohSnapshot()
    if type(output) is not str or not output.strip() or len(output) > 2048:
        return DohSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return DohSnapshot("malformed")


def read_owned_doh_correlation(*, owner: object) -> DohReadResult:
    return DohReadResult(owner, read_doh_correlation())


def status_key(value: DohSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.interface_cap or value.oversized_interface_rows:
        return "partial_capped"
    if (value.invalid_interface_rows or value.invalid_address_items or value.ambiguous_catalog_key or
            value.matched_auto_unknown or value.matched_auto_true_fallback_unknown):
        return "partial"
    if not value.configured_unique:
        return "empty"
    if value.no_observed_catalog_match == value.configured_unique:
        return "unmatched"
    return "result"


def display_lines(value: DohSnapshot) -> list[str]:
    if not valid_result(value):
        value = DohSnapshot("malformed")
    lines = [t("doh_correlation." + status_key(value))]
    if value.state == "observed":
        for key, fields in (("catalog_counts", _CATALOG_KEYS), ("row_counts", _ROW_KEYS),
                            ("entry_counts", _ADDRESS_KEYS), ("flag_counts", _MATCH_KEYS)):
            lines.append(t("doh_correlation." + key, **{f: getattr(value, f) for f in fields}))
            if key == "catalog_counts":
                lines.append(t("doh_correlation.catalog_cap_yes" if value.catalog_cap else "doh_correlation.catalog_cap_no"))
            if key == "row_counts":
                lines.append(t("doh_correlation.row_cap_yes" if value.interface_cap else "doh_correlation.row_cap_no"))
    lines.append(t("doh_correlation.caution"))
    return lines
