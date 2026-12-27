"""One manually entered IPv4 remote TCP endpoint's local reported state counts.

A local connection-table observation, not a connection attempt or route test.
Counts describe returned records, not unique connections or a process.
"""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import re

from . import platform_win as pw
from .local_tcp_listener import normalize_port

_LIMIT = 128
# MSFT_NetTCPConnection.State documented UInt8 values 1..12, then unknown.
_STATES = ("closed", "listen", "syn_sent", "syn_received", "established",
           "fin_wait_1", "fin_wait_2", "close_wait", "closing", "last_ack",
           "time_wait", "delete_tcb", "unknown")
_PROVIDER_STATES = ("none", "capped", "unavailable", "incompatible", "malformed")
_OTHER = _PROVIDER_STATES + ("invalid_input",)


def normalize_remote_ipv4(value: object) -> str | None:
    """Canonical dotted decimal in the 1..223 first-octet scope only."""
    if (type(value) is not str or not 7 <= len(value) <= 15
            or re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}", value, re.ASCII) is None):
        return None
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return None
    # Loopback may be the manually chosen local proxy endpoint. Do not
    # infer route, subnet/broadcast semantics or actual remote reachability.
    return value if str(address) == value and 1 <= address.packed[0] <= 223 else None


_PROJECT_PS = r"""
function Get-RemoteTcpAddress([object]$text) {
    if ($text -isnot [string] -or $text.Length -lt 7 -or $text.Length -gt 15 -or
        $text -cnotmatch '\A(?:[0-9]{1,3}\.){3}[0-9]{1,3}\z') { throw 'Invalid IPv4 target' }
    [System.Net.IPAddress]$ip=$null
    if (-not [System.Net.IPAddress]::TryParse($text,[ref]$ip) -or
        $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
        $ip.ToString() -cne $text) { throw 'Invalid IPv4 target' }
    $b=$ip.GetAddressBytes()
    if ($b[0] -eq 0 -or $b[0] -ge 224) { throw 'Target outside IPv4 scope' }
    return $text
}
function Get-RemoteTcpPort([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,4}\z') { throw 'Invalid port' }
    [uint16]$port=0
    if (-not [uint16]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$port) -or
        $port -eq 0) { throw 'Invalid port' }
    return $port
}
function Get-RemoteTcpFilter([object]$target,[object]$port) {
    $target=Get-RemoteTcpAddress $target
    if ($port -isnot [uint16] -or $port -eq 0) { throw 'Invalid typed port' }
    return "RemoteAddress = '"+$target+"' AND RemotePort = "+$port.ToString([Globalization.CultureInfo]::InvariantCulture)
}
function Read-RemoteTcpField($row,[string]$field,[Microsoft.Management.Infrastructure.CimType]$kind,[Type]$boxed) {
    try {
        $p=$row.PSBase.CimInstanceProperties[$field]
        if ($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
            $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or
            $p.PSBase.CimType -ne $kind) { return $null }
        $value=$p.PSBase.Value
        if ($null -ne $value -and $value -is $boxed) { return $value }
    } catch {}
    return $null
}
function Project-RemoteTcp([object[]]$rows,[object]$text,[object]$portText) {
    $target=Get-RemoteTcpAddress $text
    $port=Get-RemoteTcpPort $portText
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -gt 128) { return @{state='capped'} }
    $counts=@(0,0,0,0,0,0,0,0,0,0,0,0,0)
    foreach ($row in $rows) {
        if ($null -eq $row) { return @{state='malformed'} }
        # Exact sealed real CimInstance. PSBase uses original CLR members,
        # not adapted/extended lookalikes; never PSBase.GetType().
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance]) {
            return @{state='incompatible'}
        }
        $system=$row.PSBase.CimSystemProperties
        $className=$system.PSBase.ClassName
        $namespace=$system.PSBase.Namespace
        if ($className -isnot [string] -or $namespace -isnot [string] -or
            -not [string]::Equals($className,'MSFT_NetTCPConnection',[StringComparison]::OrdinalIgnoreCase) -or
            -not [string]::Equals($namespace.PSBase.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
            return @{state='incompatible'}
        }
        $actualAddress=Read-RemoteTcpField $row 'RemoteAddress' ([Microsoft.Management.Infrastructure.CimType]::String) ([string])
        $actualPort=Read-RemoteTcpField $row 'RemotePort' ([Microsoft.Management.Infrastructure.CimType]::UInt16) ([uint16])
        if ($actualAddress -isnot [string] -or
            -not [string]::Equals($actualAddress,$target,[StringComparison]::Ordinal) -or
            $actualPort -isnot [uint16] -or $actualPort -ne $port) {
            return @{state='malformed'}
        }
        # Only the documented 1..12 UInt8 state values are recognized.
        # Missing, null, differently typed and undocumented values (including
        # 0/100) contribute to the independent unknown count.
        $raw=Read-RemoteTcpField $row 'State' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
        $cell=12
        if ($raw -is [byte] -and $raw -ge 1 -and $raw -le 12) { $cell=[int]$raw - 1 }
        $counts[$cell]++
    }
    return @{state='observed';total=$rows.Count;counts=@($counts)}
}
function Observe-RemoteTcp([scriptblock]$read,[object]$text,[object]$portText) {
    # Invalid input fails before even calling an injected reader.
    $target=Get-RemoteTcpAddress $text
    $port=Get-RemoteTcpPort $portText
    try {
        $rows=@(& $read $target $port 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-RemoteTcp $rows $text $portText
    } catch { return @{state='unavailable'} }
}
"""

# Local CIM scope only, explicit exact filter and three requested properties.
# Get-CimInstance may also return key properties even with -Property. Do not
# inspect or emit any other field. The 129th row detects a cap breach, not
# provider-internal work. No active traffic, enumeration fallback or remote.
_PROVIDER_PS = r"""
$readRemoteTcp={
    param([string]$target,[uint16]$port)
    $filter=Get-RemoteTcpFilter $target $port
    CimCmdlets\Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetTCPConnection' -Filter $filter -Property RemoteAddress,RemotePort,State -Shallow -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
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
        $result=@(Observe-RemoteTcp $readRemoteTcp '__TARGET__' '__PORT__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class RemoteTcpSnapshot:
    state: str = "unavailable"
    total: int | None = None
    counts: tuple[int, ...] | None = None


@dataclass(frozen=True)
class RemoteTcpReadResult:
    owner: object
    snapshot: RemoteTcpSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not RemoteTcpSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.total is value.counts is None
    return (value.state == "observed" and type(value.total) is int and 1 <= value.total <= _LIMIT
            and type(value.counts) is tuple and len(value.counts) == len(_STATES)
            and all(type(n) is int and 0 <= n <= value.total for n in value.counts)
            and sum(value.counts) == value.total)


def validate_result(raw: object) -> RemoteTcpSnapshot:
    bad = RemoteTcpSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _PROVIDER_STATES and set(raw) == {"state"}:
        return RemoteTcpSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "total", "counts"}:
        return bad
    if type(raw["counts"]) is not list:
        return bad
    value = RemoteTcpSnapshot("observed", raw["total"], tuple(raw["counts"]))
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate remote TCP key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid remote TCP constant")


def read_owned_remote_tcp(*, owner: object, target: object, port: object) -> RemoteTcpReadResult:
    """Explicit local read only; never return raw endpoint identity/output."""
    try:
        address = normalize_remote_ipv4(target)
        number = normalize_port(port)
        if address is None or number is None:
            return RemoteTcpReadResult(owner, RemoteTcpSnapshot("invalid_input"))
        if not pw.IS_WINDOWS:
            return RemoteTcpReadResult(owner, RemoteTcpSnapshot())
        # Validated exact ASCII literals only; Windows command auditing may
        # record them. The app does not return, log or persist raw output.
        script = _READ_PS.replace("__TARGET__", address).replace("__PORT__", str(number))
        rc, output = pw.run_ps(script, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return RemoteTcpReadResult(owner, RemoteTcpSnapshot())
        # Post-capture parser admission, not process output memory cap.
        if type(output) is not str or not output.strip() or len(output) > 512:
            return RemoteTcpReadResult(owner, RemoteTcpSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object,
                                               parse_constant=_reject_constant))
        except (ValueError, TypeError, RecursionError):
            value = RemoteTcpSnapshot("malformed")
        return RemoteTcpReadResult(owner, value)
    except Exception:
        return RemoteTcpReadResult(owner, RemoteTcpSnapshot())
