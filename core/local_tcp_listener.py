"""One user-entered local Windows TCP Listen port; no connection or writes."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import platform_win as pw
from .i18n import t

_LIMIT = 128
_KEYS = ("v4_any", "v4_loopback", "v4_specific", "v6_any", "v6_loopback", "v6_specific", "unknown")


def normalize_port(value: object) -> int | None:
    if type(value) is not str or not 1 <= len(value) <= 5 or re.fullmatch(r"[1-9][0-9]{0,4}", value) is None:
        return None
    port = int(value)
    return port if port <= 65535 else None


_PROJECT_PS = r"""
function Get-ListenerPort([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,4}\z') { throw 'Invalid port' }
    [uint16]$port=0
    if (-not [uint16]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$port) -or $port -eq 0) {
        throw 'Invalid port'
    }
    return $port
}
function Get-ListenerAddressKind([object]$value) {
    if ($value -isnot [string] -or $value.Length -lt 2 -or $value.Length -gt 39) { return 'unknown' }
    [System.Net.IPAddress]$ip=$null
    if ($value -cmatch '\A(?:[0-9]{1,3}\.){3}[0-9]{1,3}\z') {
        if (-not [System.Net.IPAddress]::TryParse($value,[ref]$ip) -or
            $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or $ip.ToString() -cne $value) { return 'unknown' }
        if ($value -ceq '0.0.0.0') { return 'v4_any' }
        $b=$ip.GetAddressBytes()
        if ($b[0] -eq 127) { return 'v4_loopback' }
        if ($b[0] -eq 0 -or $b[0] -ge 224) { return 'unknown' }
        return 'v4_specific'
    }
    if ($value -cnotmatch '\A[0-9A-Fa-f:]+\z' -or -not $value.Contains(':') -or
        -not [System.Net.IPAddress]::TryParse($value,[ref]$ip) -or
        $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetworkV6 -or $ip.IsIPv4MappedToIPv6) { return 'unknown' }
    if ($ip.Equals([System.Net.IPAddress]::IPv6Any)) { return 'v6_any' }
    if ($ip.Equals([System.Net.IPAddress]::IPv6Loopback)) { return 'v6_loopback' }
    $b=$ip.GetAddressBytes()
    if ($b[0] -eq 255) { return 'unknown' }
    # Reject obsolete IPv4-compatible ::/96 forms (except the exact
    # wildcard and loopback handled above), regardless of spelling.
    $zeroPrefix=$true
    for ($i=0; $i -lt 12; $i++) { if ($b[$i] -ne 0) { $zeroPrefix=$false; break } }
    if ($zeroPrefix) { return 'unknown' }
    return 'v6_specific'
}
function Project-LocalListeners([object[]]$rows,[object]$text) {
    $port=Get-ListenerPort $text
    if ($rows.Count -gt 128) { return @{state='capped'} }
    $counts=@{state='observed';total=$rows.Count;v4_any=0;v4_loopback=0;v4_specific=0;v6_any=0;v6_loopback=0;v6_specific=0;unknown=0}
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -ine 'MSFT_NetTCPConnection' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
            return @{state='malformed'}
        }
        $p=$row.CimInstanceProperties['LocalPort']; $s=$row.CimInstanceProperties['State']
        if ($null -eq $p -or $null -eq $s -or
            $p.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or $p.Value -isnot [uint16] -or $p.Value -ne $port -or
            $s.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt8 -or $s.Value -isnot [byte] -or $s.Value -ne 2) {
            return @{state='malformed'}
        }
        $kind='unknown'
        $a=$row.CimInstanceProperties['LocalAddress']
        if ($null -ne $a -and $a.CimType -eq [Microsoft.Management.Infrastructure.CimType]::String -and $a.Value -is [string]) {
            $kind=Get-ListenerAddressKind $a.Value
        }
        $counts[$kind]++
    }
    return $counts
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $text='__PORT__'
        $port=Get-ListenerPort $text
        $filter='LocalPort = '+$port.ToString([Globalization.CultureInfo]::InvariantCulture)+' AND State = 2'
        $rows=@(Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetTCPConnection' -Filter $filter -Property LocalAddress,LocalPort,State -ErrorAction Stop | Select-Object -First 129)
        Project-LocalListeners $rows $text | ConvertTo-Json -Depth 3 -Compress
    } catch { @{state='unavailable'} | ConvertTo-Json -Depth 3 -Compress }
}
"""


@dataclass(frozen=True)
class ListenerSnapshot:
    state: str = "unavailable"
    total: int = 0
    v4_any: int = 0
    v4_loopback: int = 0
    v4_specific: int = 0
    v6_any: int = 0
    v6_loopback: int = 0
    v6_specific: int = 0
    unknown: int = 0


@dataclass(frozen=True)
class ListenerReadResult:
    owner: object
    snapshot: ListenerSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not ListenerSnapshot or type(value.state) is not str:
        return False
    if any(type(getattr(value, k)) is not int or not 0 <= getattr(value, k) <= _LIMIT for k in ("total", *_KEYS)):
        return False
    if value.state in ("unavailable", "malformed", "capped"):
        return not value.total and not any(getattr(value, k) for k in _KEYS)
    return value.state == "observed" and value.total == sum(getattr(value, k) for k in _KEYS)


def validate_result(raw: object) -> ListenerSnapshot:
    bad = ListenerSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in ("unavailable", "malformed", "capped"):
        return ListenerSnapshot(raw["state"]) if set(raw) == {"state"} else bad
    if raw["state"] != "observed" or set(raw) != {"state", "total", *_KEYS}:
        return bad
    value = ListenerSnapshot(raw["state"], raw["total"], *(raw[k] for k in _KEYS))
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate listener key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite listener value")


def read_owned_listener(*, owner: object, port: str) -> ListenerReadResult:
    # Contain every routine exception; TaskRunner otherwise logs exceptions.
    try:
        number = normalize_port(port)
        if number is None or not pw.IS_WINDOWS:
            return ListenerReadResult(owner, ListenerSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__PORT__", str(number)), timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return ListenerReadResult(owner, ListenerSnapshot())
        if type(output) is not str or not output.strip() or len(output) > 4096:
            return ListenerReadResult(owner, ListenerSnapshot("malformed"))
        try:
            raw = json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant)
            return ListenerReadResult(owner, validate_result(raw))
        except (ValueError, TypeError, RecursionError):
            return ListenerReadResult(owner, ListenerSnapshot("malformed"))
    except Exception:
        return ListenerReadResult(owner, ListenerSnapshot())


def status_key(value: ListenerSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    return "empty" if value.total == 0 else "partial" if value.unknown else "result"


def display_lines(value: ListenerSnapshot) -> list[str]:
    if not valid_result(value):
        value = ListenerSnapshot("malformed")
    lines = [t("local_listener." + status_key(value))]
    if value.state == "observed":
        lines.append(t("local_listener.count", total=value.total))
        lines.extend(t("local_listener." + k, n=getattr(value, k)) for k in _KEYS)
    lines.append(t("local_listener.caution"))
    return lines
