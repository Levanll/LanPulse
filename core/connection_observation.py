"""Explicit, bounded observation of local Windows-reported connection state.

No reachability probe, identifier, report, persistence, repair, or scoring.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from threading import Event
from typing import Callable

from . import platform_win as pw
from .i18n import t

_GROUPS = ("ethernet", "wifi", "tunnel", "other")
_STATES = ("up", "not_up", "unknown")
_PROFILES = ("internet", "not_reported", "unknown")
_WIFI_STATES = ("unknown", "no_profile", "not_wlan", "no_bars", "bars")
_MAX_INTERFACES = 256
_MAX_SAMPLES = 6
_INTERVAL = 10.0
_READ_TIMEOUT = 5.0

_WIFI_PS = r"""
function Get-PreferredWifiSignal($preferred) {
    if ($null -eq $preferred) {
        return [pscustomobject]@{state='no_profile';bars=$null}
    }
    $wlan=$preferred.IsWlanConnectionProfile
    if ($wlan -isnot [bool]) { throw 'Unknown preferred profile type' }
    if (-not $wlan) { return [pscustomobject]@{state='not_wlan';bars=$null} }
    $bars=$preferred.GetSignalBars()
    if ($null -eq $bars) { return [pscustomobject]@{state='no_bars';bars=$null} }
    if ($bars -isnot [byte] -or $bars -gt 5) { throw 'Unconfirmed signal bars' }
    [pscustomobject]@{state='bars';bars=$bars}
}
"""

_BASIC_PS = r"""
& {
    $ErrorActionPreference='Stop'
    $interfaces=$null
    $profile='unknown'
    try {
        $groups=@{}
        foreach ($name in @('ethernet','wifi','tunnel','other')) {
            $groups[$name]=@{up=0;not_up=0;unknown=0}
        }
        $count=0
        foreach ($adapter in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
            $type=[string]$adapter.NetworkInterfaceType
            if ($type -eq 'Loopback') { continue }
            $count++
            if ($count -gt 256) { throw 'Too many interfaces' }
            $group='other'
            if ($type -in @('Ethernet','Ethernet3Megabit','FastEthernetT','FastEthernetFx','GigabitEthernet')) {
                $group='ethernet'
            } elseif ($type -eq 'Wireless80211') {
                $group='wifi'
            } elseif ($type -eq 'Tunnel') {
                $group='tunnel'
            }
            $status=[string]$adapter.OperationalStatus
            $state='unknown'
            if ($status -eq 'Up') { $state='up' }
            elseif ($status -in @('Down','Testing','Dormant','NotPresent','LowerLayerDown')) { $state='not_up' }
            $groups[$group][$state]++
        }
        $interfaces=$groups
    } catch { $interfaces=$null }
    try {
        $profiles=@(Get-NetConnectionProfile -ErrorAction Stop)
        if ($profiles.Count -lt 1 -or $profiles.Count -gt 256) { throw 'No evaluable profiles' }
        $allowed=@('Disconnected','NoTraffic','Subnet','LocalNetwork','Internet')
        $reported=$false
        foreach ($entry in $profiles) {
            foreach ($status in @([string]$entry.IPv4Connectivity,[string]$entry.IPv6Connectivity)) {
                if ($status -cnotin $allowed) { throw 'Unknown profile status' }
                if ($status -ceq 'Internet') { $reported=$true }
            }
        }
        if ($reported) { $profile='internet' } else { $profile='not_reported' }
    } catch { $profile='unknown' }
"""
# Shared basic projection: the before/after workflow intentionally does not
# invoke WinRT signal bars or retain any Wi-Fi profile detail.
_BASIC_SAMPLE_PS = _BASIC_PS + r"""
    [pscustomobject]@{interfaces=$interfaces;profile=$profile}
}
"""
_SAMPLE_PS = _BASIC_PS + _WIFI_PS + r"""
    $wifiSignal=[pscustomobject]@{state='unknown';bars=$null}
    try {
        # Windows PowerShell 5.1 projects WinRT through .NET Framework.
        # Never fall back to WLAN/location APIs or enumerate other profiles.
        if ($PSVersionTable.PSEdition -eq 'Desktop' -and $PSVersionTable.PSVersion -ge [version]'5.1') {
            $null=[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
            $preferred=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
            $wifiSignal=Get-PreferredWifiSignal $preferred
        }
    } catch { $wifiSignal=[pscustomobject]@{state='unknown';bars=$null} }
    [pscustomobject]@{interfaces=$interfaces;profile=$profile;wifi_signal=$wifiSignal}
}
"""


@dataclass(frozen=True)
class Sample:
    # Groups in _GROUPS order, counts in _STATES order; None means unavailable.
    interfaces: tuple[tuple[int, int, int], ...] | None = None
    profile: str = "unknown"
    wifi_state: str = "unknown"
    wifi_bars: int | None = None


@dataclass(frozen=True)
class Observation:
    samples: tuple[tuple[int, Sample], ...] = ()
    stopped: bool = False


def _valid_wifi(state: object, bars: object) -> bool:
    return (type(state) is str and state in _WIFI_STATES and
            (type(bars) is int and 0 <= bars <= 5 if state == "bars" else bars is None))


def validate_sample(raw: object) -> Sample:
    if not isinstance(raw, dict) or set(raw) not in ({"interfaces", "profile"}, {"interfaces", "profile", "wifi_signal"}):
        return Sample()
    interfaces = raw["interfaces"]
    counts = None
    if isinstance(interfaces, dict) and set(interfaces) == set(_GROUPS):
        rows = []
        for group in _GROUPS:
            row = interfaces[group]
            if (not isinstance(row, dict) or set(row) != set(_STATES)
                    or any(type(row[k]) is not int or not 0 <= row[k] <= _MAX_INTERFACES
                           for k in _STATES)):
                break
            rows.append(tuple(row[k] for k in _STATES))
        if len(rows) == len(_GROUPS) and sum(sum(row) for row in rows) <= _MAX_INTERFACES:
            counts = tuple(rows)
    profile = raw["profile"]
    if not isinstance(profile, str) or profile not in _PROFILES:
        profile = "unknown"
    wifi = raw.get("wifi_signal")
    if (isinstance(wifi, dict) and set(wifi) == {"state", "bars"}
            and _valid_wifi(wifi["state"], wifi["bars"])):
        return Sample(counts, profile, wifi["state"], wifi["bars"])
    return Sample(counts, profile)


def read_sample() -> Sample:
    return _read_sample(_SAMPLE_PS)


def read_basic_sample() -> Sample:
    return _read_sample(_BASIC_SAMPLE_PS)


def _read_sample(script: str) -> Sample:
    try:
        raw = pw.run_ps_json(script, timeout=_READ_TIMEOUT, require_output=True)
        return validate_sample(raw)
    except Exception:
        # No exception details may reach TaskRunner's generic error logger.
        return Sample()


def _valid_sample(sample: object) -> bool:
    if type(sample) is not Sample or type(sample.profile) is not str or sample.profile not in _PROFILES:
        return False
    if not _valid_wifi(sample.wifi_state, sample.wifi_bars):
        return False
    counts = sample.interfaces
    if counts is None:
        return True
    return (type(counts) is tuple and len(counts) == len(_GROUPS)
            and all(type(row) is tuple and len(row) == len(_STATES)
                    and all(type(n) is int and 0 <= n <= _MAX_INTERFACES for n in row)
                    for row in counts)
            and sum(sum(row) for row in counts) <= _MAX_INTERFACES)


def valid_observation(value: object) -> bool:
    if (type(value) is not Observation or type(value.stopped) is not bool
            or type(value.samples) is not tuple or len(value.samples) > _MAX_SAMPLES):
        return False
    previous = -1
    for row in value.samples:
        if type(row) is not tuple or len(row) != 2:
            return False
        elapsed, sample = row
        if (type(elapsed) is not int or not previous < elapsed <= 51
                or not _valid_sample(sample)):
            return False
        previous = elapsed
    return True


def observe(*, stop: Event, reader: Callable[[], Sample] | None = None,
            clock: Callable[[], float] = time.monotonic) -> Observation | None:
    """At most six local snapshots, ~10 s apart, no catch-up or background polling."""
    try:
        return _observe(stop, reader or read_sample, clock)
    except Exception:
        # Discard an unexpected task failure rather than logging any OS details.
        return None


def _observe(stop: Event, reader: Callable[[], Sample], clock: Callable[[], float]) -> Observation:

    start = clock()
    rows = []
    for slot in range(_MAX_SAMPLES):
        target = start + slot * _INTERVAL
        now = clock()
        if stop.is_set():
            break
        # Do not catch up after a slow call or suspend; allow ordinary timing jitter.
        if slot and now > target:
            continue
        if stop.wait(max(0.0, target - now)):
            break
        now = clock()
        if now > target + 1.0:
            continue
        if stop.is_set():
            break
        # Record actual sample start rounded down; collector operations aren't atomic.
        try:
            sample = reader()
        except Exception:
            sample = Sample()
        rows.append((math.floor(max(0.0, now - start)),
                     sample if _valid_sample(sample) else Sample()))
    return Observation(tuple(rows), stop.is_set())


def display_lines(result: Observation) -> list[str]:
    if not valid_observation(result):
        return [t("observation.failed")]
    rows = result.samples
    interface_count = sum(sample.interfaces is not None for _, sample in rows)
    profile_count = sum(sample.profile != "unknown" for _, sample in rows)
    out = [t("observation.stopped" if result.stopped else "observation.finished"),
           t("observation.coverage", n=len(rows), total=_MAX_SAMPLES,
             interfaces=interface_count, profiles=profile_count)]
    known_interfaces = [sample.interfaces for _, sample in rows if sample.interfaces is not None]
    if len(known_interfaces) < 2:
        out.append(t("observation.interfaces_insufficient"))
    else:
        changed_groups = [t("observation." + group) for index, group in enumerate(_GROUPS)
                          if len({counts[index] for counts in known_interfaces}) > 1]
        out.append(t("observation.interfaces_changed", groups=" · ".join(changed_groups))
                   if changed_groups else t("observation.interfaces_unchanged"))
    known_profiles = [sample.profile for _, sample in rows if sample.profile != "unknown"]
    if len(known_profiles) < 2:
        out.append(t("observation.profiles_insufficient"))
    else:
        key = "observation.profiles_changed" if len(set(known_profiles)) > 1 else "observation.profiles_unchanged"
        out.append(t(key))
    for elapsed, sample in rows:
        out.append(t("observation.sample", seconds=elapsed,
                     profile=t("observation.profile." + sample.profile)))
        out.append(t("observation.wifi." + sample.wifi_state, bars=sample.wifi_bars))
        if sample.interfaces is None:
            out.append(t("observation.interfaces_unavailable"))
        else:
            for group, values in zip(_GROUPS, sample.interfaces):
                out.append(t("observation.group", group=t("observation." + group),
                             up=values[0], not_up=values[1], unknown=values[2]))
    out.append(t("observation.wifi.caution"))
    out.append(t("observation.caution"))
    return out
