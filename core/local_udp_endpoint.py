"""One explicit local UDP endpoint observation; no bind, probe or writes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t
from .local_tcp_listener import normalize_port

_LIMIT = 128
_KEYS = ("v4_any", "v4_loopback", "v4_specific", "v6_any", "v6_loopback", "v6_specific", "unknown")


_PROJECT_PS = r"""
function Get-UdpEndpointPort([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,4}\z') { throw 'Invalid port' }
    [uint16]$port=0
    if (-not [uint16]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$port) -or $port -eq 0) {
        throw 'Invalid port'
    }
    return $port
}
function Get-UdpEndpointAddressKind([object]$value) {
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
function Project-LocalUdpEndpoints([object[]]$rows,[object]$text) {
    $port=Get-UdpEndpointPort $text
    if ($rows.Count -gt 128) { return @{state='capped'} }
    $counts=@{state='observed';total=$rows.Count;v4_any=0;v4_loopback=0;v4_specific=0;v6_any=0;v6_loopback=0;v6_specific=0;unknown=0}
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -ine 'MSFT_NetUDPEndpoint' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
            return @{state='unavailable'}
        }
        $p=$row.CimInstanceProperties['LocalPort']; $a=$row.CimInstanceProperties['LocalAddress']
        if ($null -eq $p -or $null -eq $a -or
            $p.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or $p.Value -isnot [uint16] -or $p.Value -ne $port -or
            $a.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or $a.Value -isnot [string]) {
            return @{state='unavailable'}
        }
        $kind=Get-UdpEndpointAddressKind $a.Value
        $counts[$kind]++
    }
    return $counts
}
function Observe-LocalUdpEndpoints([scriptblock]$read,[object]$text) {
    $port=Get-UdpEndpointPort $text
    $rows=@(& $read $port 2>$null 3>$null 4>$null 5>$null 6>$null)
    return Project-LocalUdpEndpoints $rows $text
}
"""

_PROVIDER_PS = r"""
$readEndpoints={
    param([uint16]$port)
    if ($port -eq 0) { throw 'Invalid port' }
    $filter='LocalPort = '+$port.ToString([Globalization.CultureInfo]::InvariantCulture)
    CimCmdlets\Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetUDPEndpoint' -Filter $filter -Property LocalAddress,LocalPort -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 129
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
        $result=@(Observe-LocalUdpEndpoints $readEndpoints '__PORT__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 3 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class UdpEndpointSnapshot:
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
class UdpEndpointReadResult:
    owner: object
    snapshot: UdpEndpointSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not UdpEndpointSnapshot or type(value.state) is not str:
        return False
    if any(type(getattr(value, k)) is not int or not 0 <= getattr(value, k) <= _LIMIT for k in ("total", *_KEYS)):
        return False
    if value.state in ("unavailable", "malformed", "capped"):
        return not value.total and not any(getattr(value, k) for k in _KEYS)
    return value.state == "observed" and value.total == sum(getattr(value, k) for k in _KEYS)


def validate_result(raw: object) -> UdpEndpointSnapshot:
    bad = UdpEndpointSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in ("unavailable", "capped"):
        return UdpEndpointSnapshot(raw["state"]) if set(raw) == {"state"} else bad
    if raw["state"] != "observed" or set(raw) != {"state", "total", *_KEYS}:
        return bad
    value = UdpEndpointSnapshot(raw["state"], raw["total"], *(raw[k] for k in _KEYS))
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate udp_endpoint key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite udp_endpoint value")


def read_owned_udp_endpoint(*, owner: object, port: str) -> UdpEndpointReadResult:
    # Contain every routine exception; TaskRunner otherwise logs exceptions.
    try:
        number = normalize_port(port)
        if number is None or not pw.IS_WINDOWS:
            return UdpEndpointReadResult(owner, UdpEndpointSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__PORT__", str(number)), timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return UdpEndpointReadResult(owner, UdpEndpointSnapshot())
        if type(output) is not str or not output.strip() or len(output) > 4096:
            return UdpEndpointReadResult(owner, UdpEndpointSnapshot("malformed"))
        try:
            raw = json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant)
            return UdpEndpointReadResult(owner, validate_result(raw))
        except (ValueError, TypeError, RecursionError):
            return UdpEndpointReadResult(owner, UdpEndpointSnapshot("malformed"))
    except Exception:
        return UdpEndpointReadResult(owner, UdpEndpointSnapshot())


def status_key(value: UdpEndpointSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    return "empty" if value.total == 0 else "partial" if value.unknown else "result"


def display_lines(value: UdpEndpointSnapshot) -> list[str]:
    if not valid_result(value):
        value = UdpEndpointSnapshot("malformed")
    lines = [t("local_udp." + status_key(value))]
    if value.state == "observed":
        lines.append(t("local_udp.count", total=value.total))
        lines.extend(t("local_udp." + k, n=getattr(value, k)) for k in _KEYS)
    lines.append(t("local_udp.caution"))
    return lines
