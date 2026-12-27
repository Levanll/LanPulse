"""Read two fixed reported destination prefix-policy precedence values.

This comparison is not a route test, a reachability test, a setting
recommendation, or a determination of system-wide IPv4/IPv6 preference.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw

_UINT32_MAX = 4294967295
_PROVIDER_STATES = ("none", "missing", "duplicate", "capped", "unavailable",
                    "incompatible", "malformed", "unknown")

_PROJECT_PS = r"""
function Read-PrefixPrecedenceField($row,[string]$field,[Microsoft.Management.Infrastructure.CimType]$kind,[Type]$boxed) {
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
function Project-PrefixPrecedence([object[]]$rows) {
    if ($null -eq $rows) { return @{state='malformed'} }
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -gt 2) { return @{state='capped'} }
    $seen4=$false
    $seen6=$false
    $value4=$null
    $value6=$null
    foreach ($row in $rows) {
        if ($null -eq $row) { return @{state='malformed'} }
        # CimInstance is sealed. Access original CLR members through PSBase,
        # not adapted or ETS properties. Never inspect unrelated fields.
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance]) {
            return @{state='incompatible'}
        }
        $system=$row.PSBase.CimSystemProperties
        $className=$system.PSBase.ClassName
        $namespace=$system.PSBase.Namespace
        if ($className -isnot [string] -or $namespace -isnot [string] -or
            -not [string]::Equals($className,'MSFT_NetPrefixPolicy',[StringComparison]::OrdinalIgnoreCase) -or
            -not [string]::Equals($namespace.PSBase.Replace('\','/'),'root/StandardCimv2',[StringComparison]::OrdinalIgnoreCase)) {
            return @{state='incompatible'}
        }
        $prefix=Read-PrefixPrecedenceField $row 'Prefix' ([Microsoft.Management.Infrastructure.CimType]::String) ([string])
        $store=Read-PrefixPrecedenceField $row 'Store' ([Microsoft.Management.Infrastructure.CimType]::UInt8) ([byte])
        if ($prefix -isnot [string] -or $store -isnot [byte] -or $store -ne 1) {
            return @{state='malformed'}
        }
        # Exact ordinal identity, not address parsing, coercion, prefix
        # normalization or inference. The WQL filter is not sufficient proof.
        if ([string]::Equals($prefix,'::ffff:0:0/96',[StringComparison]::Ordinal)) {
            if ($seen4) { return @{state='duplicate'} }
            $seen4=$true
            $value4=Read-PrefixPrecedenceField $row 'Precedence' ([Microsoft.Management.Infrastructure.CimType]::UInt32) ([uint32])
        } elseif ([string]::Equals($prefix,'::/0',[StringComparison]::Ordinal)) {
            if ($seen6) { return @{state='duplicate'} }
            $seen6=$true
            $value6=Read-PrefixPrecedenceField $row 'Precedence' ([Microsoft.Management.Infrastructure.CimType]::UInt32) ([uint32])
        } else { return @{state='malformed'} }
    }
    # A partial or untyped result never exposes even one numeric value.
    if (-not ($seen4 -and $seen6)) { return @{state='missing'} }
    if ($value4 -isnot [uint32] -or $value6 -isnot [uint32]) {
        return @{state='unknown'}
    }
    return @{state='observed';ipv4_mapped=$value4;ipv6_default=$value6}
}
function Observe-PrefixPrecedence([scriptblock]$read) {
    try {
        $rows=@(& $read 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-PrefixPrecedence $rows
    } catch { return @{state='unavailable'} }
}
"""

# The Active-store value is 1. The fixed WQL predicate filters exactly the two
# named prefixes. Shallow local query requests three properties; CIM may also
# return key properties, which the app does not inspect. A third returned row
# signals overflow, not a guarantee about provider-internal work.
_PROVIDER_PS = r"""
$readPrefixPrecedence={
    CimCmdlets\Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetPrefixPolicy' -Filter "Store = 1 AND (Prefix = '::/0' OR Prefix = '::ffff:0:0/96')" -Property Prefix,Precedence,Store -Shallow -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 3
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
        $result=@(Observe-PrefixPrecedence $readPrefixPrecedence 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class PrefixPrecedenceSnapshot:
    state: str = "unavailable"
    ipv4_mapped: int | None = None
    ipv6_default: int | None = None

    @property
    def relation(self) -> str | None:
        """Compare the two reported numbers only, not address selection."""
        if not valid_result(self) or self.state != "observed":
            return None
        assert self.ipv4_mapped is not None and self.ipv6_default is not None
        if self.ipv4_mapped > self.ipv6_default:
            return "ipv4_mapped_higher"
        if self.ipv4_mapped < self.ipv6_default:
            return "ipv6_default_higher"
        return "equal"


@dataclass(frozen=True)
class PrefixPrecedenceReadResult:
    owner: object
    snapshot: PrefixPrecedenceSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not PrefixPrecedenceSnapshot or type(value.state) is not str:
        return False
    if value.state in _PROVIDER_STATES:
        return value.ipv4_mapped is value.ipv6_default is None
    return (value.state == "observed"
            and all(type(n) is int and 0 <= n <= _UINT32_MAX
                    for n in (value.ipv4_mapped, value.ipv6_default)))


def validate_result(raw: object) -> PrefixPrecedenceSnapshot:
    bad = PrefixPrecedenceSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _PROVIDER_STATES and set(raw) == {"state"}:
        return PrefixPrecedenceSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "ipv4_mapped", "ipv6_default"}:
        return bad
    value = PrefixPrecedenceSnapshot("observed", raw["ipv4_mapped"], raw["ipv6_default"])
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate prefix precedence key")
        result[key] = value
    return result


def _parse_uint(text):
    # Output is a bounded unsigned integer, never -0, a float or exponent.
    if text.startswith("-") or len(text) > 10:
        raise ValueError("Invalid prefix precedence integer")
    return int(text)


def _reject_number(_):
    raise ValueError("Invalid prefix precedence number")


def read_owned_prefix_precedence(*, owner: object) -> PrefixPrecedenceReadResult:
    """Explicit fixed local read; never return raw provider rows or errors.

    The timeout limits waiting for the child process, not provider-internal
    work. Parsing length admission occurs after output capture.
    """
    try:
        if not pw.IS_WINDOWS:
            return PrefixPrecedenceReadResult(owner, PrefixPrecedenceSnapshot())
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return PrefixPrecedenceReadResult(owner, PrefixPrecedenceSnapshot())
        if type(output) is not str or not output.strip() or len(output) > 256:
            return PrefixPrecedenceReadResult(owner, PrefixPrecedenceSnapshot("malformed"))
        try:
            value = validate_result(json.loads(output, object_pairs_hook=_strict_object,
                                               parse_int=_parse_uint, parse_float=_reject_number,
                                               parse_constant=_reject_number))
        except (ValueError, TypeError, RecursionError):
            value = PrefixPrecedenceSnapshot("malformed")
        return PrefixPrecedenceReadResult(owner, value)
    except Exception:
        return PrefixPrecedenceReadResult(owner, PrefixPrecedenceSnapshot())
