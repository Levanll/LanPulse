"""Explicit local SMB client configuration facts; no server/session queries."""
from __future__ import annotations
from dataclasses import dataclass

from . import platform_win as pw
from .i18n import t


_PROJECT_PS = r"""
function Read-PolicyBoolean($row,$property) {
    try {
        $p=$row.CimInstanceProperties[$property]
        if ($null -ne $p -and $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::Boolean -and
            $p.Value -is [bool]) { return $p.Value }
    } catch {}
    return $null
}
function Project-SmbClientPolicy($rows) {
    if ($rows.Count -ne 1) { throw 'Unconfirmed SMB client configuration' }
    $r=$rows[0]
    if ($r -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        $r.CimSystemProperties.ClassName -ine 'MSFT_SmbClientConfiguration' -or
        ([string]$r.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/Microsoft/Windows/Smb') {
        throw 'Unconfirmed SMB client configuration'
    }
    [pscustomobject]@{
        signing=(Read-PolicyBoolean $r 'RequireSecuritySignature')
        guest=(Read-PolicyBoolean $r 'EnableInsecureGuestLogons')
    }
}
"""

_READ_PS = r"""
& {
    $ErrorActionPreference='Stop'
""" + _PROJECT_PS + r"""
    try {
        $rows=@(Get-SmbClientConfiguration -ErrorAction Stop | Select-Object -First 2)
        Project-SmbClientPolicy $rows
    } catch { [pscustomobject]@{signing=$null;guest=$null} }
}
"""


@dataclass(frozen=True)
class SmbClientPolicy:
    signing: bool | None = None
    guest: bool | None = None


@dataclass(frozen=True)
class SmbReadResult:
    owner: object
    policy: SmbClientPolicy


def valid_result(value: object) -> bool:
    return (type(value) is SmbClientPolicy and
            all(v is None or type(v) is bool for v in (value.signing,value.guest)))


def validate_result(raw: object) -> SmbClientPolicy:
    if type(raw) is not dict or set(raw)!= {"signing","guest"}:
        return SmbClientPolicy()
    return SmbClientPolicy(*(raw[k] if type(raw[k]) is bool else None for k in ("signing","guest")))


def read_policy() -> SmbClientPolicy:
    try:
        return validate_result(pw.run_ps_json(_READ_PS,timeout=5.0,require_output=True))
    except Exception:
        return SmbClientPolicy()


def read_owned_policy(*,owner: object) -> SmbReadResult:
    return SmbReadResult(owner,read_policy())


def display_lines(value: SmbClientPolicy) -> list[str]:
    if not valid_result(value):
        value=SmbClientPolicy()
    signing="unknown" if value.signing is None else "required" if value.signing else "not_required"
    guest="unknown" if value.guest is None else "allowed" if value.guest else "not_allowed"
    lines=[t("smb_policy.signing_row",state=t("smb_policy."+signing)),
           t("smb_policy.guest_row",state=t("smb_policy."+guest))]
    if value.signing is True:
        lines.append(t("smb_policy.signing_help"))
    elif value.signing is False:
        lines.append(t("smb_policy.not_required_help"))
    if value.guest is False:
        lines.append(t("smb_policy.guest_blocked_help"))
    elif value.guest is True:
        lines.append(t("smb_policy.guest_allowed_help"))
    lines.append(t("smb_policy.caution"))
    return lines
