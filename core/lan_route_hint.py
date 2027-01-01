"""Local route-selection observation for one private IPv4 literal; no probes."""
from __future__ import annotations
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, AddressValueError

from . import platform_win as pw
from .i18n import t

_PRIVATE = tuple(IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
_NEXT_HOP = ('on_link', 'via_next_hop')


def normalize_private_ipv4(value: str) -> str | None:
    if type(value) is not str or not value.isascii() or not 7 <= len(value) <= 15:
        return None
    try:
        address = IPv4Address(value)
    except AddressValueError:
        return None
    if str(address) != value or not any(address in network for network in _PRIVATE):
        return None
    return value


# Pure projector: Windows tests execute this with client-side synthetic CIM only.
# No route lookup, provider query, socket/DNS operation or system change here.
_ROUTE_PROJECTOR = r'''
function Get-StrictIPv4Bytes([object]$value) {
    if ($value -isnot [string] -or $value -cnotmatch '^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$') {
        throw 'Invalid IPv4 value'
    }
    [System.Net.IPAddress]$parsed=$null
    if (-not [System.Net.IPAddress]::TryParse($value,[ref]$parsed) -or
        $parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
        $parsed.ToString() -cne $value) { throw 'Invalid IPv4 value' }
    $parsed.GetAddressBytes()
}
function Test-CanonicalRoutePrefix([byte[]]$dest,[byte[]]$target,[int]$length) {
    if ($dest.Length -ne 4 -or $target.Length -ne 4 -or $length -lt 0 -or $length -gt 32) { return $false }
    for ($bit=0; $bit -lt 32; $bit++) {
        $i=[int]([Math]::Floor($bit / 8.0))
        $mask=128 -shr ($bit % 8)
        if ($bit -lt $length) {
            if (([int]$dest[$i] -band $mask) -ne ([int]$target[$i] -band $mask)) { return $false }
        } elseif (([int]$dest[$i] -band $mask) -ne 0) { return $false }
    }
    return $true
}
function Get-PrivateTargetBytes([object]$target) {
    $bytes=@(Get-StrictIPv4Bytes $target)
    if (-not ($bytes[0] -eq 10 -or ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) -or ($bytes[0] -eq 192 -and $bytes[1] -eq 168))) {
        throw 'Target outside private IPv4 ranges'
    }
    $bytes
}
function ConvertTo-LanPulseRouteHint([object[]]$rows,[string]$target) {
    $targetBytes=@(Get-PrivateTargetBytes $target)
    if ($rows.Count -ne 2) { throw 'Unexpected route records' }
    $source=$null; $route=$null
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
            throw 'Unexpected route record type'
        }
        $class=$row.CimSystemProperties.ClassName
        if ($class -ceq 'MSFT_NetIPAddress' -and $null -eq $source) { $source=$row }
        elseif ($class -ceq 'MSFT_NetRoute' -and $null -eq $route) { $route=$row }
        else { throw 'Unexpected route record type' }
    }
    if ($null -eq $source -or $null -eq $route) { throw 'Missing route records' }
    $sf=$source.CimInstanceProperties['AddressFamily']; $rf=$route.CimInstanceProperties['AddressFamily']
    $si=$source.CimInstanceProperties['InterfaceIndex']; $ri=$route.CimInstanceProperties['InterfaceIndex']
    if ($null -eq $sf -or $null -eq $rf -or $null -eq $si -or $null -eq $ri -or
        $sf.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or
        $rf.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or
        $si.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
        $ri.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
        $sf.Value -isnot [uint16] -or $rf.Value -isnot [uint16] -or $sf.Value -ne 2 -or $rf.Value -ne 2 -or
        $si.Value -isnot [uint32] -or $ri.Value -isnot [uint32] -or $ri.Value -eq 0 -or $si.Value -ne $ri.Value) {
        throw 'Inconsistent IPv4 route records'
    }
    $address=$source.CimInstanceProperties['IPAddress']; $prefix=$route.CimInstanceProperties['DestinationPrefix']; $next=$route.CimInstanceProperties['NextHop']
    if ($null -eq $address -or $null -eq $prefix -or $null -eq $next -or
        $address.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
        $prefix.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
        $next.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String) { throw 'Missing IPv4 route fields' }
    # Validate the selected source without projecting it.
    $sourceBytes=@(Get-StrictIPv4Bytes ($address.Value))
    if ($sourceBytes[0] -eq 0 -or $sourceBytes[0] -eq 127 -or $sourceBytes[0] -ge 224) { throw 'Unexpected IPv4 source' }
    $value=$prefix.Value
    if ($value -isnot [string] -or $value -cnotmatch '^(?:[0-9]{1,3}\.){3}[0-9]{1,3}/(?:[0-9]|[12][0-9]|3[0-2])$') {
        throw 'Invalid route prefix'
    }
    $parts=$value.Split('/')
    $destBytes=@(Get-StrictIPv4Bytes ($parts[0])); $length=[int]$parts[1]
    if (-not (Test-CanonicalRoutePrefix $destBytes $targetBytes $length)) { throw 'Nonmatching route prefix' }
    $nextBytes=@(Get-StrictIPv4Bytes ($next.Value))
    if ($next.Value -ceq '0.0.0.0') { $kind='on_link' }
    elseif ($nextBytes[0] -eq 0 -or $nextBytes[0] -eq 127 -or $nextBytes[0] -ge 224) { throw 'Unexpected next hop' }
    else { $kind='via_next_hop' }
    [pscustomobject]@{state='ok';interface_index=$ri.Value;prefix_length=$length;next_hop=$kind}
}
'''

# Sentinel substitution is only possible after Python's canonical private-IPv4 validation.
# The wrapper performs a second private-literal check before the single lookup.
_ROUTE_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _ROUTE_PROJECTOR + r'''
    try {
        $target='__TARGET__'
        $null=@(Get-PrivateTargetBytes $target)
        $rows=@(Find-NetRoute -RemoteIPAddress $target -ErrorAction Stop)
        ConvertTo-LanPulseRouteHint $rows $target
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''


@dataclass(frozen=True)
class RouteHint:
    interface_index: int | None = None
    prefix_length: int | None = None
    next_hop: str | None = None


def valid_hint(value: object) -> bool:
    if type(value) is not RouteHint:
        return False
    if value.interface_index is None and value.prefix_length is None and value.next_hop is None:
        return True
    return (type(value.interface_index) is int and 1 <= value.interface_index <= 4294967295
            and type(value.prefix_length) is int and 0 <= value.prefix_length <= 32
            and type(value.next_hop) is str and value.next_hop in _NEXT_HOP)


def validate_result(raw: object) -> RouteHint:
    if (type(raw) is not dict or set(raw) != {'state','interface_index','prefix_length','next_hop'}
            or type(raw['state']) is not str or raw['state'] != 'ok'):
        return RouteHint()
    value=RouteHint(raw['interface_index'],raw['prefix_length'],raw['next_hop'])
    return value if value.interface_index is not None and valid_hint(value) else RouteHint()


def read_lan_route(target: str) -> RouteHint:
    ip=normalize_private_ipv4(target)
    if ip is None or not pw.IS_WINDOWS:
        return RouteHint()
    try:
        return validate_result(pw.run_ps_json(_ROUTE_PS.replace('__TARGET__',ip),
                                              timeout=5.0,require_output=True))
    except Exception:
        return RouteHint()  # no raw command output or exception in TaskRunner log


def comparable_hint(value: object) -> bool:
    """Strict available snapshot; an unavailable placeholder is not comparable."""
    return valid_hint(value) and value.interface_index is not None


def comparison_lines(before: object, after: object) -> tuple[str, ...]:
    """Compare exactly three existing finite fields, not actual routes or reachability."""
    if not comparable_hint(before) or not comparable_hint(after):
        return ()
    def delta(a, b):
        return t("lan_route.compare.same" if a == b else "lan_route.compare.changed")
    def hop(value):
        return t("lan_route.compare.on_link" if value == "on_link" else "lan_route.compare.via_next_hop")
    return (
        t("lan_route.compare.interface", before=before.interface_index, after=after.interface_index,
          state=delta(before.interface_index, after.interface_index)),
        t("lan_route.compare.prefix", before=before.prefix_length, after=after.prefix_length,
          state=delta(before.prefix_length, after.prefix_length)),
        t("lan_route.compare.next_hop", before=hop(before.next_hop), after=hop(after.next_hop),
          state=delta(before.next_hop, after.next_hop)),
        t("lan_route.compare.caution"),
    )


def display_lines(value: RouteHint) -> list[str]:
    if not valid_hint(value) or value.interface_index is None:
        return [t('lan_route.unavailable'),t('lan_route.caution')]
    return [t('lan_route.interface', index=value.interface_index),
            t('lan_route.prefix', n=value.prefix_length,
              scope=t('lan_route.default' if value.prefix_length==0 else 'lan_route.specific')),
            t('lan_route.'+value.next_hop),t('lan_route.caution')]
