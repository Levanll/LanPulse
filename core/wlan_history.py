"""One-shot, local, aggregate WLAN history; never read raw event messages."""
from __future__ import annotations

from . import platform_win as pw
from .i18n import t


_WLAN_HISTORY_PS = r"""
& {
    $ErrorActionPreference='Stop'
    function Get-WlanBucket([double]$age) {
        if ([double]::IsNaN($age) -or [double]::IsInfinity($age) -or $age -lt 0 -or $age -gt 24) { throw 'Unexpected event time' }
        if ($age -lt 0.25) { 0 } elseif ($age -lt 1) { 1 } elseif ($age -lt 6) { 2 } else { 3 }
    }
    $cfg=$null
    $reader=$null
    try {
        $log='Microsoft-Windows-WLAN-AutoConfig/Operational'
        $cfg=[System.Diagnostics.Eventing.Reader.EventLogConfiguration]::new($log)
        if (-not $cfg.IsEnabled) { return [pscustomobject]@{state='disabled'} }
        $now=[DateTime]::UtcNow
        $start=$now.AddHours(-24).ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $end=$now.ToString('o',[Globalization.CultureInfo]::InvariantCulture)
        $xpath='*[System[Provider[@Name=''Microsoft-Windows-WLAN-AutoConfig''] and (EventID=8001 or EventID=8002 or EventID=8003) and TimeCreated[@SystemTime>=''{0}'' and @SystemTime<=''{1}'']]]' -f $start,$end
        $q=[System.Diagnostics.Eventing.Reader.EventLogQuery]::new($log,[System.Diagnostics.Eventing.Reader.PathType]::LogName,$xpath)
        $q.ReverseDirection=$true
        $q.TolerateQueryErrors=$false
        $reader=[System.Diagnostics.Eventing.Reader.EventLogReader]::new($q)
        $buckets=@(
            @{connected=0;failed=0;disconnected=0},
            @{connected=0;failed=0;disconnected=0},
            @{connected=0;failed=0;disconnected=0},
            @{connected=0;failed=0;disconnected=0}
        )
        $limited=$false
        for ($n=0; $n -le 200; $n++) {
            $evt=$reader.ReadEvent()
            if ($null -eq $evt) { break }
            try {
                if ($n -eq 200) { $limited=$true; break }
                if ($null -eq $evt.TimeCreated) { throw 'Unavailable event time' }
                $age=($now-([datetime]$evt.TimeCreated).ToUniversalTime()).TotalHours
                $i=Get-WlanBucket $age
                switch ([int]$evt.Id) {
                    8001 { $buckets[$i].connected++ }
                    8002 { $buckets[$i].failed++ }
                    8003 { $buckets[$i].disconnected++ }
                    default { throw 'Unexpected event type' }
                }
            } finally { $evt.Dispose() }
        }
        [pscustomobject]@{state='ok';buckets=$buckets;limited=$limited}
    } catch [System.Diagnostics.Eventing.Reader.EventLogNotFoundException] {
        [pscustomobject]@{state='missing'}
    } catch {
        [pscustomobject]@{state='unavailable'}
    } finally {
        if ($null -ne $reader) { $reader.Dispose() }
        if ($null -ne $cfg) { $cfg.Dispose() }
    }
}
"""


def validate_result(raw: object) -> dict:
    """Return only well-shaped aggregate data; reject all extra fields."""
    unknown = {"state": "unavailable"}
    if not isinstance(raw, dict):
        return unknown
    state = raw.get("state")
    if set(raw) == {"state"} and state in ("disabled", "missing", "unavailable"):
        return {"state": state}
    buckets = raw.get("buckets")
    limited = raw.get("limited")
    if (state != "ok" or set(raw) != {"state", "buckets", "limited"}
            or type(limited) is not bool or not isinstance(buckets, list)
            or len(buckets) != 4):
        return unknown
    if any(not isinstance(row, dict) or set(row) != {"connected", "failed", "disconnected"}
           or any(type(n) is not int or not 0 <= n <= 200 for n in row.values())
           for row in buckets):
        return unknown
    total = sum(sum(row.values()) for row in buckets)
    if total > 200 or (limited and total != 200):
        return unknown
    return {"state": "ok", "buckets": [dict(row) for row in buckets], "limited": limited}


def read_wlan_history() -> dict:
    """Read local history on explicit demand; no network, writes or log export."""
    try:
        raw = pw.run_ps_json(_WLAN_HISTORY_PS, timeout=5.0, require_output=True)
    except pw.PowerShellJSONError:
        return {"state": "unavailable"}
    return validate_result(raw)


def display_lines(raw: object) -> list[str]:
    """Render validated data using translated coarse bands and counts."""
    result = validate_result(raw)
    state = result["state"]
    if state != "ok":
        return [t("wlan_history." + state)]
    buckets = result["buckets"]
    lines = [
        t("wlan_history.band_row", band=t(key), **row)
        for key, row in zip(("wlan_history.band_15min", "wlan_history.band_1h",
                             "wlan_history.band_6h", "wlan_history.band_24h"), buckets)
    ]
    if result["limited"]:
        lines.append(t("wlan_history.limited"))
    if not any(sum(row.values()) for row in buckets):
        lines.append(t("wlan_history.empty"))
    lines.append(t("wlan_history.caution"))
    return lines
