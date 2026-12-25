"""Read only two reported DNS registration settings for one current interface."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import platform_win as pw
from .i18n import t

_FLAGS = ("enabled", "disabled", "unknown")
_WIRE_STATES = ("none", "multiple", "unavailable")
_MAX_INDEX = 4294967294


def normalize_index(text: object) -> int | None:
    if type(text) is not str or not 1 <= len(text) <= 10 or re.fullmatch(r"[1-9][0-9]{0,9}", text) is None:
        return None
    value = int(text)
    return value if value <= _MAX_INDEX else None


_PROJECT_PS = r"""
function Get-DnsRegIndex([object]$text) {
    if ($text -isnot [string] -or $text -cnotmatch '\A[1-9][0-9]{0,9}\z') { throw 'Invalid index' }
    [uint32]$index=0
    if (-not [uint32]::TryParse($text,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$index) -or
        $index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    return $index
}
function Read-DnsRegProperty($row,[string]$name,[string]$kind,[Type]$boxed) {
    $p=$row.CimInstanceProperties[$name]
    if ($null -eq $p -or $p.CimType.ToString() -cne $kind -or
        $null -eq $p.Value -or $p.Value.GetType() -ne $boxed) { return $null }
    return $p.Value
}
function Get-DnsRegFlag($row,[string]$name) {
    $v=Read-DnsRegProperty $row $name 'Boolean' ([bool])
    if ($null -eq $v) { return 'unknown' }
    if ($v -ceq $true) { return 'enabled' }
    return 'disabled'
}
function Project-DnsRegistration([object[]]$rows,[object]$text) {
    $index=Get-DnsRegIndex $text
    if ($rows.Count -eq 0) { return @{state='none'} }
    if ($rows.Count -ne 1) { return @{state='multiple'} }
    $row=$rows[0]
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        $row.CimSystemProperties.ClassName -ine 'MSFT_DNSClient' -or
        ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
        return @{state='unavailable'}
    }
    $actual=Read-DnsRegProperty $row 'InterfaceIndex' 'UInt32' ([uint32])
    if ($null -eq $actual -or $actual -ne $index) { return @{state='unavailable'} }
    return @{state='observed';register=(Get-DnsRegFlag $row 'RegisterThisConnectionsAddress');suffix=(Get-DnsRegFlag $row 'UseSuffixWhenRegistering')}
}
function Observe-DnsRegistration([scriptblock]$read,[object]$text) {
    $index=Get-DnsRegIndex $text
    try {
        $rows=@(& $read $index 2>$null 3>$null 4>$null 5>$null 6>$null)
        return Project-DnsRegistration $rows $text
    } catch { return @{state='unavailable'} }
}
"""

# The provider may return additional fields internally. Only the fixed fields
# above are accessed/projected. Synthetic tests never invoke this delegate.
_PROVIDER_PS = r"""
$readRegistration={
    param([uint32]$index)
    if ($index -eq 0 -or $index -eq [uint32]::MaxValue) { throw 'Invalid index' }
    DnsClient\Get-DnsClient -InterfaceIndex $index -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |
        Select-Object -First 2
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
        $result=@(Observe-DnsRegistration $readRegistration '__INDEX__' 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -ne 1) { exit 1 }
        $result[0] | ConvertTo-Json -Depth 3 -Compress
    } catch { exit 1 }
}
"""


@dataclass(frozen=True)
class DnsRegistrationSnapshot:
    state: str = "unavailable"
    register: str = "unknown"
    suffix: str = "unknown"


@dataclass(frozen=True)
class DnsRegistrationReadResult:
    owner: object
    snapshot: DnsRegistrationSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not DnsRegistrationSnapshot or type(value.state) is not str:
        return False
    if any(type(flag) is not str or flag not in _FLAGS for flag in (value.register, value.suffix)):
        return False
    if value.state in (*_WIRE_STATES, "malformed"):
        return value.register == value.suffix == "unknown"
    return value.state == "observed"


def validate_result(raw: object) -> DnsRegistrationSnapshot:
    bad = DnsRegistrationSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _WIRE_STATES:
        return DnsRegistrationSnapshot(raw["state"]) if set(raw) == {"state"} else bad
    if raw["state"] != "observed" or set(raw) != {"state", "register", "suffix"}:
        return bad
    value = DnsRegistrationSnapshot(raw["state"], raw["register"], raw["suffix"])
    return value if valid_result(value) else bad


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate registration key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite registration value")


def read_owned_dns_registration(*, owner: object, index: str) -> DnsRegistrationReadResult:
    # Helper failures may contain the script/index. Never propagate raw text.
    try:
        number = normalize_index(index)
        if number is None or not pw.IS_WINDOWS:
            return DnsRegistrationReadResult(owner, DnsRegistrationSnapshot())
        rc, output = pw.run_ps(_READ_PS.replace("__INDEX__", str(number)), timeout=5.0, merge_stderr=False)
        if type(rc) is not int or rc != 0:
            return DnsRegistrationReadResult(owner, DnsRegistrationSnapshot())
        if type(output) is not str or not output.strip() or len(output) > 4096:
            return DnsRegistrationReadResult(owner, DnsRegistrationSnapshot("malformed"))
        try:
            raw = json.loads(output, object_pairs_hook=_strict_object, parse_constant=_reject_constant)
            return DnsRegistrationReadResult(owner, validate_result(raw))
        except (ValueError, TypeError, RecursionError):
            return DnsRegistrationReadResult(owner, DnsRegistrationSnapshot("malformed"))
    except Exception:
        return DnsRegistrationReadResult(owner, DnsRegistrationSnapshot())


def status_key(value: DnsRegistrationSnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    if value.state != "observed":
        return value.state
    missing = (value.register == "unknown", value.suffix == "unknown")
    return "unknown_all" if all(missing) else "partial" if any(missing) else "result"


_CAUTION_KEYS = ("scope", "index_caution", "settings_caution", "records_caution", "policy_caution",
                 "resolver_caution", "protect", "consult", "no_io", "audit", "stop_caution")


def display_lines(value: DnsRegistrationSnapshot) -> list[str]:
    if not valid_result(value):
        value = DnsRegistrationSnapshot("malformed")
    lines = [t("dns_reg." + status_key(value))]
    if value.state == "observed":
        lines.extend((t("dns_reg.register", value=t("dns_reg." + value.register)),
                      t("dns_reg.suffix", value=t("dns_reg." + value.suffix))))
    lines.extend(t("dns_reg." + key) for key in _CAUTION_KEYS)
    return lines
