"""Explicit local ActiveStore profile policy facts, no rule enumeration or writes."""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_FIELDS = ("inbound", "local", "outbound")
_PROFILES = ("domain", "private", "public")
_ALLOWED = (frozenset(("true", "false", "not_configured")),
            frozenset(("true", "false", "not_configured")),
            frozenset(("allow", "block", "not_configured")))

# Only actual typed class qualifiers can supply numeric meanings. The pure
# mapper accepts the extracted metadata for synthetic tests, never guesses
# numbers or consults an unrelated setter enum.
_PROJECT_PS = r"""
function Build-PolicyMap($propertyType,$valuesType,$values,$codesType,$codes,$labels,$tokens) {
    if ($propertyType -isnot [Microsoft.Management.Infrastructure.CimType] -or
        $propertyType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or
        $valuesType -isnot [Microsoft.Management.Infrastructure.CimType] -or
        $valuesType -ne [Microsoft.Management.Infrastructure.CimType]::StringArray -or
        $codesType -isnot [Microsoft.Management.Infrastructure.CimType] -or
        $codesType -ne [Microsoft.Management.Infrastructure.CimType]::StringArray -or
        $values -isnot [string[]] -or $codes -isnot [string[]] -or
        $values.Count -ne 3 -or $codes.Count -ne 3) { return $null }
    $map=@{}; $seen=[bool[]]::new(3)
    for ($i=0; $i -lt 3; $i++) {
        $label=$values[$i]; $code=$codes[$i]; $which=-1
        for ($j=0; $j -lt 3; $j++) {
            if ($label -ceq $labels[$j]) { $which=$j; break }
        }
        if ($which -lt 0 -or $seen[$which] -or $null -eq $code -or
            -not [regex]::IsMatch($code,'\A(?:0|[1-9][0-9]{0,4})\z')) { return $null }
        $number=[int]$code
        if ($number -gt 65535) { return $null }
        $key=[uint16]$number
        if ($map.ContainsKey($key)) { return $null }
        $seen[$which]=$true
        $map[$key]=$tokens[$which]
    }
    return $map
}
function Read-PolicyMap($class,$name,$labels,$tokens) {
    try {
        $p=$class.CimClassProperties[$name]
        if ($p -isnot [Microsoft.Management.Infrastructure.CimPropertyDeclaration] -or
            $p.Name -ine $name) { return $null }
        $v=$p.Qualifiers['Values']; $m=$p.Qualifiers['ValueMap']
        if ($v -isnot [Microsoft.Management.Infrastructure.CimQualifier] -or
            $m -isnot [Microsoft.Management.Infrastructure.CimQualifier] -or
            $v.Name -ine 'Values' -or $m.Name -ine 'ValueMap') { return $null }
        return (Build-PolicyMap $p.CimType $v.CimType $v.Value $m.CimType $m.Value $labels $tokens)
    } catch { return $null }
}
function Read-FirewallMaps($classes) {
    $maps=@{inbound=$null;local=$null;outbound=$null}
    if ($classes.Count -ne 1) { return $maps }
    $c=$classes[0]
    if ($c -isnot [Microsoft.Management.Infrastructure.CimClass] -or
        $c.CimSystemProperties.ClassName -ine 'MSFT_NetFirewallProfile' -or
        ([string]$c.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
        return $maps
    }
    $labels=@('True','False','NotConfigured'); $tokens=@('true','false','not_configured')
    $maps.inbound=Read-PolicyMap $c 'AllowInboundRules' $labels $tokens
    $maps.local=Read-PolicyMap $c 'AllowLocalFirewallRules' $labels $tokens
    $maps.outbound=Read-PolicyMap $c 'DefaultOutboundAction' @('Allow','Block','NotConfigured') @('allow','block','not_configured')
    return $maps
}
function Read-PolicyValue($row,$field,$map) {
    if ($null -eq $map) { return $null }
    try {
        $p=$row.CimInstanceProperties[$field]
        if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::UInt16 -and
            $p.Value -is [uint16] -and $map.ContainsKey($p.Value)) { return $map[$p.Value] }
    } catch {}
    return $null
}
function Project-FirewallProfiles($rows,$maps) {
    if ($rows.Count -gt 3) { return [pscustomobject]@{state='capped'} }
    $available=@{inbound=($null -ne $maps.inbound);local=($null -ne $maps.local);outbound=($null -ne $maps.outbound)}
    if (-not ($available.inbound -or $available.local -or $available.outbound)) {
        return [pscustomobject]@{state='metadata'}
    }
    $profiles=@{}
    foreach ($key in @('domain','private','public')) {
        $profiles[$key]=@{rows=0;inbound=$null;local=$null;outbound=$null}
    }
    $invalid=0
    foreach ($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -ine 'MSFT_NetFirewallProfile' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
            $invalid++; continue
        }
        $name=$null
        try { $name=$row.CimInstanceProperties['Name'] } catch {}
        if ($null -eq $name -or $name.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
            $name.Value -isnot [string] -or $name.Value -cnotin @('Domain','Private','Public')) {
            $invalid++; continue
        }
        $key=$name.Value.ToLowerInvariant()
        $p=$profiles[$key]; $p.rows++
        if ($p.rows -ne 1) {
            $p.inbound=$null; $p.local=$null; $p.outbound=$null
            continue
        }
        $p.inbound=Read-PolicyValue $row 'AllowInboundRules' $maps.inbound
        $p.local=Read-PolicyValue $row 'AllowLocalFirewallRules' $maps.local
        $p.outbound=Read-PolicyValue $row 'DefaultOutboundAction' $maps.outbound
    }
    [pscustomobject]@{state='observed';total=$rows.Count;invalid=$invalid;maps=$available;profiles=$profiles}
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $classes=@(Get-CimClass -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetFirewallProfile' -ErrorAction Stop | Select-Object -First 2)
        $maps=Read-FirewallMaps $classes
    } catch {
        [pscustomobject]@{state='metadata'} | ConvertTo-Json -Compress
        return
    }
    if ($null -eq $maps.inbound -and $null -eq $maps.local -and $null -eq $maps.outbound) {
        [pscustomobject]@{state='metadata'} | ConvertTo-Json -Compress
        return
    }
    try {
        $rows=@(Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop | Select-Object -First 4)
        Project-FirewallProfiles $rows $maps | ConvertTo-Json -Depth 5 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class ProfilePolicy:
    rows: int = 0
    inbound: str | None = None
    local: str | None = None
    outbound: str | None = None


@dataclass(frozen=True)
class FirewallPolicySnapshot:
    state: str = "unavailable"
    total: int = 0
    invalid: int = 0
    maps: tuple[bool, ...] = ()
    profiles: tuple[ProfilePolicy, ...] = ()


@dataclass(frozen=True)
class FirewallPolicyReadResult:
    owner: object
    snapshot: FirewallPolicySnapshot


def _small_count(value) -> bool:
    return type(value) is int and 0 <= value <= 3


def valid_result(value: object) -> bool:
    if type(value) is not FirewallPolicySnapshot or type(value.state) is not str:
        return False
    if not (_small_count(value.total) and _small_count(value.invalid)
            and type(value.maps) is tuple and type(value.profiles) is tuple):
        return False
    if value.state in ("unavailable", "malformed", "metadata", "capped"):
        return value.total == value.invalid == 0 and value.maps == () and value.profiles == ()
    if (value.state != "observed" or len(value.maps) != 3 or len(value.profiles) != 3
            or any(type(v) is not bool for v in value.maps) or not any(value.maps)):
        return False
    for profile in value.profiles:
        if type(profile) is not ProfilePolicy or not _small_count(profile.rows):
            return False
        for index, field in enumerate(_FIELDS):
            field_value = getattr(profile, field)
            if field_value is not None and (type(field_value) is not str or
                                             field_value not in _ALLOWED[index] or
                                             profile.rows != 1 or not value.maps[index]):
                return False
    return value.total == value.invalid + sum(p.rows for p in value.profiles)


def validate_result(raw: object) -> FirewallPolicySnapshot:
    malformed = FirewallPolicySnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return malformed
    if set(raw) == {"state"} and raw["state"] in ("metadata", "capped"):
        return FirewallPolicySnapshot(raw["state"])
    if set(raw) != {"state", "total", "invalid", "maps", "profiles"} or raw["state"] != "observed":
        return malformed
    maps, profiles = raw["maps"], raw["profiles"]
    if (type(maps) is not dict or set(maps) != set(_FIELDS) or
        type(profiles) is not dict or set(profiles) != set(_PROFILES)):
        return malformed
    rows = []
    for name in _PROFILES:
        p = profiles[name]
        if type(p) is not dict or set(p) != {"rows", *_FIELDS}:
            return malformed
        rows.append(ProfilePolicy(p["rows"], *(p[field] for field in _FIELDS)))
    value = FirewallPolicySnapshot("observed", raw["total"], raw["invalid"],
                                   tuple(maps[field] for field in _FIELDS), tuple(rows))
    return value if valid_result(value) else malformed


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate profile policy key")
        result[key] = value
    return result


def read_firewall_policy() -> FirewallPolicySnapshot:
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return FirewallPolicySnapshot()
    if type(rc) is not int or rc != 0:
        return FirewallPolicySnapshot()
    if type(output) is not str or not output.strip() or len(output) > 2048:
        return FirewallPolicySnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return FirewallPolicySnapshot("malformed")


def read_owned_firewall_policy(*, owner: object) -> FirewallPolicyReadResult:
    return FirewallPolicyReadResult(owner, read_firewall_policy())


def status_key(value: FirewallPolicySnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    if value.total == 0:
        return "empty"
    known = sum(getattr(profile, field) is not None for profile in value.profiles for field in _FIELDS)
    return "unknown" if known == 0 else "result" if known == 9 else "partial"


def _value_label(value: str | None) -> str:
    key = "firewall_profile.value_" + (value or "unknown")
    return t(key)


def display_lines(value: FirewallPolicySnapshot) -> list[str]:
    if not valid_result(value):
        value = FirewallPolicySnapshot("malformed")
    lines = [t("firewall_profile." + status_key(value))]
    if value.state == "observed":
        lines.append(t("firewall_profile.counts", total=value.total, invalid=value.invalid))
        for name, profile in zip(_PROFILES, value.profiles):
            lines.append(t("firewall_profile.row", profile=t("firewall_profile." + name), count=profile.rows,
                           inbound=_value_label(profile.inbound),
                           local=_value_label(profile.local),
                           outbound=_value_label(profile.outbound)))
        lines.append(t("firewall_profile.explain"))
    lines.append(t("firewall_profile.caution"))
    return lines
