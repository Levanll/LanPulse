"""Explicit local address-state snapshot; sanitized aggregate counts only."""
from __future__ import annotations
from dataclasses import dataclass
import json
from . import platform_win as pw
from .i18n import t

_KEYS=("total","invalid","tentative","duplicate","deprecated","preferred","unknown")
_SKIP_KEYS=("enabled","disabled","unknown")
_MAX_ROWS=256
_MAX_INDICES=16
_COUNT_PS=r'''
function Project-AddressStates([object[]]$rows) {
    if ($null -eq $rows) { throw 'Missing address rows' }
    if ($rows.Count -gt 256) { return [pscustomobject]@{state='capped'} }
    $groups=@{}
    foreach($family in @('ipv4','ipv6')) {
        $groups[$family]=@{counts=@{total=0;invalid=0;tentative=0;duplicate=0;deprecated=0;preferred=0;unknown=0};indices=@{};skip=@{enabled=0;disabled=0;unknown=0}}
    }
    foreach($row in $rows) {
        if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
            $row.CimSystemProperties.ClassName -cne 'MSFT_NetIPAddress' -or
            ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') { throw 'Unexpected address record' }
        $fam=$row.CimInstanceProperties['AddressFamily']
        $idx=$row.CimInstanceProperties['InterfaceIndex']
        $store=$row.CimInstanceProperties['Store']
        $type=$row.CimInstanceProperties['Type']
        if ($null -eq $fam -or $null -eq $idx -or $null -eq $store -or $null -eq $type -or
            $fam.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or $fam.Value -isnot [uint16] -or $fam.Value -notin @(2,23) -or
            $idx.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or $idx.Value -isnot [uint32] -or $idx.Value -eq 0 -or
            $store.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt8 -or $store.Value -isnot [byte] -or $store.Value -ne 1 -or
            $type.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt8 -or $type.Value -isnot [byte] -or $type.Value -ne 1) { throw 'Unexpected address scope' }
        $group=$groups[$(if($fam.Value -eq 2){'ipv4'}else{'ipv6'})]
        $group.counts.total++
        # The flag is independent of the address's lifetime/DAD state.
        $flag=$row.CimInstanceProperties['SkipAsSource']
        if ($null -eq $flag -or $flag.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
            $null -eq $flag.Value -or $flag.Value.GetType() -ne [bool]) {
            $group.skip.unknown++
        } elseif ($flag.Value -ceq $true) {
            $group.skip.enabled++
        } else {
            $group.skip.disabled++
        }
        $state=$row.CimInstanceProperties['AddressState']
        if ($null -eq $state -or $state.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or $state.Value -isnot [uint16] -or $state.Value -gt 4) {
            $group.counts.unknown++
        } else {
            $key=@('invalid','tentative','duplicate','deprecated','preferred')[[int]$state.Value]
            $group.counts[$key]++
            if ($state.Value -eq 2) { $group.indices[[uint32]$idx.Value]=$true }
        }
    }
    $result=@{state='ok'}
    foreach($family in @('ipv4','ipv6')) {
        $g=$groups[$family]
        $indices=@($g.indices.Keys | Sort-Object)
        $result[$family]=@{counts=$g.counts;duplicate_interface_count=$indices.Count;duplicate_indices=@($indices | Select-Object -First 16);skip_as_source=$g.skip}
    }
    return [pscustomobject]$result
}
'''
_QUERY_PS=r'''
& {
    $ErrorActionPreference='Stop'
'''+_COUNT_PS+r'''
    try {
        $rows=@(Get-NetIPAddress -PolicyStore ActiveStore -Type Unicast -ErrorAction Stop | Select-Object -First 257)
        Project-AddressStates -rows $rows
    } catch { [pscustomobject]@{state='unavailable'} }
}
'''

# Same single provider query; this feature alone uses a closed JSON boundary.
_READ_PS=r'''
& {
    $ErrorActionPreference='Stop'
    $ProgressPreference='SilentlyContinue'
    $WarningPreference='SilentlyContinue'
    $VerbosePreference='SilentlyContinue'
    $DebugPreference='SilentlyContinue'
    $InformationPreference='SilentlyContinue'
    try {
        $result=@(
'''+_QUERY_PS.rstrip()+r''' 2>$null 3>$null 4>$null 5>$null 6>$null
        )
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 6 -Compress
    } catch { exit 1 }
}
'''


@dataclass(frozen=True)
class FamilyStates:
    counts: tuple[int,...]
    duplicate_interface_count: int
    duplicate_indices: tuple[int,...]
    skip_counts: tuple[int,...]


@dataclass(frozen=True)
class AddressStates:
    state: str="unavailable"
    ipv4: FamilyStates|None=None
    ipv6: FamilyStates|None=None


def _valid_family(value: object) -> bool:
    if type(value) is not FamilyStates:
        return False
    c,n,indices,skip=value.counts,value.duplicate_interface_count,value.duplicate_indices,value.skip_counts
    return (type(c) is tuple and len(c)==len(_KEYS) and
            all(type(x) is int and 0<=x<=_MAX_ROWS for x in c) and sum(c[1:])==c[0] and
            type(n) is int and 0<=n<=c[3] and (n>0)==(c[3]>0) and
            type(indices) is tuple and len(indices)==min(n,_MAX_INDICES) and
            all(type(x) is int and 1<=x<=0xFFFFFFFF for x in indices) and
            tuple(sorted(set(indices)))==indices and
            type(skip) is tuple and len(skip)==len(_SKIP_KEYS) and
            all(type(x) is int and 0<=x<=_MAX_ROWS for x in skip) and sum(skip)==c[0])


def valid_result(value: object) -> bool:
    if type(value) is not AddressStates or type(value.state) is not str:
        return False
    if value.state in ("unavailable","capped"):
        return value.ipv4 is None and value.ipv6 is None
    return (value.state=="ok" and _valid_family(value.ipv4) and _valid_family(value.ipv6) and
            value.ipv4.counts[0]+value.ipv6.counts[0]<=_MAX_ROWS)


def _parse_family(raw: object) -> FamilyStates|None:
    if type(raw) is not dict or set(raw)!={"counts","duplicate_interface_count","duplicate_indices","skip_as_source"}:
        return None
    c,ids,skip=raw["counts"],raw["duplicate_indices"],raw["skip_as_source"]
    if (type(c) is not dict or set(c)!=set(_KEYS) or type(ids) is not list or
        type(skip) is not dict or set(skip)!=set(_SKIP_KEYS)):
        return None
    value=FamilyStates(tuple(c[k] for k in _KEYS),raw["duplicate_interface_count"],tuple(ids),tuple(skip[k] for k in _SKIP_KEYS))
    return value if _valid_family(value) else None


def validate_result(raw: object) -> AddressStates:
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return AddressStates()
    if set(raw)=={"state"} and raw["state"]=="capped":
        return AddressStates("capped")
    if set(raw)!={"state","ipv4","ipv6"} or raw["state"]!="ok":
        return AddressStates()
    result=AddressStates("ok",_parse_family(raw["ipv4"]),_parse_family(raw["ipv6"]))
    return result if valid_result(result) else AddressStates()


def _strict_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("Duplicate address-state key")
        result[key]=value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite address-state value")


def read_address_states() -> AddressStates:
    if not pw.IS_WINDOWS:
        return AddressStates()
    try:
        rc,output=pw.run_ps(_READ_PS,timeout=5.0,merge_stderr=False)
        if type(rc) is not int or rc!=0 or type(output) is not str or not output.strip() or len(output)>4096:
            return AddressStates()
        return validate_result(json.loads(output,object_pairs_hook=_strict_object,parse_constant=_reject_constant))
    except Exception:
        # Helper failures may include raw command/output. Never propagate them.
        return AddressStates()


def display_lines(result: AddressStates) -> list[str]:
    value=result if valid_result(result) else AddressStates()
    if value.state!="ok":
        return [t("ip_states."+value.state),t("ip_states.caution")]
    rows=[]
    for label,f in (("IPv4",value.ipv4),("IPv6",value.ipv6)):
        total,invalid,tentative,duplicate,deprecated,preferred,unknown=f.counts
        rows.append(t("ip_states.family",family=label,total=total,invalid=invalid,tentative=tentative,duplicate=duplicate,deprecated=deprecated,preferred=preferred,unknown=unknown))
        if f.duplicate_interface_count:
            rows.append(t("ip_states.indices",family=label,indices=", ".join(str(x) for x in f.duplicate_indices),n=f.duplicate_interface_count))
            if f.duplicate_interface_count>len(f.duplicate_indices):
                rows.append(t("ip_states.omitted",n=f.duplicate_interface_count-len(f.duplicate_indices)))
        enabled,disabled,unconfirmed=f.skip_counts
        rows.append(t("ip_states.skip_counts",family=label,enabled=enabled,disabled=disabled,unknown=unconfirmed))
    if value.ipv4.counts[3] or value.ipv6.counts[3]:
        rows.append(t("ip_states.duplicate_help"))
    if value.ipv4.counts[0]+value.ipv6.counts[0]==0:
        rows.append(t("ip_states.empty"))
    rows.extend((t("ip_states.meanings"),t("ip_states.caution"),
                 t("ip_states.skip_scope"),t("ip_states.skip_meaning"),t("ip_states.skip_limit"),
                 t("ip_states.skip_dns"),t("ip_states.skip_consult")))
    return rows
