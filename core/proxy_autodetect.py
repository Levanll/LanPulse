"""Explicit current-process-user proxy configuration field observation.

This is a configuration getter, not WPAD discovery or an effective proxy query.
Only closed configuration facts leave the bounded local child process.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import platform_win as pw
from .i18n import t

_MAX_OUTPUT = 256

_NATIVE_CS = r'''
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace LanPulse.WpadConfig {
    public static class NativeConfig {
        // Raw Win32 BOOL (four bytes); IntPtr fields are never dereferenced.
        [StructLayout(LayoutKind.Sequential)]
        internal struct Config {
            internal int AutoDetect;
            internal IntPtr AutoConfigUrl;
            internal IntPtr Proxy;
            internal IntPtr ProxyBypass;
        }
        internal delegate int Getter(ref Config c);
        internal delegate IntPtr Freer(IntPtr p);

        [DllImport("winhttp.dll", EntryPoint="WinHttpGetIEProxyConfigForCurrentUser",
                   CallingConvention=CallingConvention.Winapi, ExactSpelling=true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern int NativeGet(ref Config c);

        [DllImport("kernel32.dll", EntryPoint="GlobalFree",
                   CallingConvention=CallingConvention.Winapi, ExactSpelling=true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern IntPtr NativeFree(IntPtr p);

        internal static bool LayoutOk() {
            int width = IntPtr.Size;
            if (width != 4 && width != 8) return false;
            Type type = typeof(Config);
            return Marshal.SizeOf(type) == width * 4
                && Marshal.OffsetOf(type, "AutoDetect").ToInt32() == 0
                && Marshal.OffsetOf(type, "AutoConfigUrl").ToInt32() == width
                && Marshal.OffsetOf(type, "Proxy").ToInt32() == width * 2
                && Marshal.OffsetOf(type, "ProxyBypass").ToInt32() == width * 3;
        }

        // Return 0=unavailable or 1 + three closed bits (auto-detect,
        // PAC field returned, proxy field returned). Compare only with Zero;
        // never dereference or expose a pointer; bypass is freed but not projected.
        internal static int Capture(Getter get, Freer free) {
            if (!LayoutOk()) return 0;
            Config c = new Config(); // Explicit zero initialization.
            int state = 0;
            try {
                int success = get(ref c);
                if (success == 1 && (c.AutoDetect == 0 || c.AutoDetect == 1))
                    state = 1 + c.AutoDetect
                        + (c.AutoConfigUrl != IntPtr.Zero ? 2 : 0)
                        + (c.Proxy != IntPtr.Zero ? 4 : 0);
            } catch {
                state = 0;
            } finally {
                HashSet<IntPtr> seen = new HashSet<IntPtr>();
                foreach (IntPtr p in new IntPtr[] { c.AutoConfigUrl, c.Proxy, c.ProxyBypass }) {
                    if (p == IntPtr.Zero) continue;
                    if (!seen.Add(p)) { state = 0; continue; }
                    try {
                        // GlobalFree returns NULL on success. Do not retry
                        // failed frees; still attempt remaining distinct pointers.
                        if (free(p) != IntPtr.Zero) state = 0;
                    } catch {
                        state = 0;
                    }
                }
            }
            return state;
        }

        public static int Read() {
            return Capture(NativeGet, NativeFree);
        }
    }
}
'''

# A separately testable pure projection, used by the same bounded wrapper.
_PROJECT_PS = r'''
function ConvertTo-LanPulseProxyFields($code) {
    $state='unavailable'
    $pac='unavailable'
    $proxy='unavailable'
    if ($code -is [int32] -and $code -ge 1 -and $code -le 8) {
        $bits = $code - 1
        $state='disabled'
        $pac='not_returned'
        $proxy='not_returned'
        if (($bits -band 1) -ne 0) { $state='enabled' }
        if (($bits -band 2) -ne 0) { $pac='returned' }
        if (($bits -band 4) -ne 0) { $proxy='returned' }
    }
    [pscustomobject]@{state=$state;pac=$pac;proxy=$proxy}
}
'''

_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
''' + _PROJECT_PS + r'''
    try {
        $src=@'
''' + _NATIVE_CS + r'''
'@
        Add-Type -TypeDefinition $src -ErrorAction Stop | Out-Null
        $code=[LanPulse.WpadConfig.NativeConfig]::Read()
        ConvertTo-LanPulseProxyFields $code
    } catch {
        ConvertTo-LanPulseProxyFields 0
    }
} | ConvertTo-Json -Depth 2 -Compress
'''


@dataclass(frozen=True)
class WpadSnapshot:
    state: str = "unavailable"
    pac: str = "unavailable"
    proxy: str = "unavailable"


@dataclass(frozen=True)
class WpadReadResult:
    owner: object
    snapshot: WpadSnapshot


_OBSERVED_STATES = ("enabled", "disabled")
_FIELD_STATES = ("returned", "not_returned")


def valid_result(value: object) -> bool:
    if (type(value) is not WpadSnapshot
            or any(type(field) is not str for field in (value.state, value.pac, value.proxy))):
        return False
    if value.state in _OBSERVED_STATES:
        return value.pac in _FIELD_STATES and value.proxy in _FIELD_STATES
    return (value.state in ("unavailable", "malformed")
            and value.pac == value.proxy == "unavailable")


def validate_result(raw: object) -> WpadSnapshot:
    if (type(raw) is dict and set(raw) == {"state", "pac", "proxy"}
            and all(type(key) is str for key in raw)):
        value = WpadSnapshot(raw["state"], raw["pac"], raw["proxy"])
        if valid_result(value) and value.state != "malformed":
            return value
    return WpadSnapshot("malformed")


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate proxy configuration field")
        result[key] = value
    return result


def read_wpad_config() -> WpadSnapshot:
    if not pw.IS_WINDOWS:
        return WpadSnapshot()
    try:
        rc, output = pw.run_ps(_READ_PS, timeout=5.0, merge_stderr=False)
    except Exception:
        return WpadSnapshot()
    if type(rc) is not int or rc != 0:
        return WpadSnapshot()
    if type(output) is not str or not output.strip() or len(output) > _MAX_OUTPUT:
        return WpadSnapshot("malformed")
    try:
        return validate_result(json.loads(output, object_pairs_hook=_strict_object))
    except (ValueError, TypeError, RecursionError):
        return WpadSnapshot("malformed")


def read_owned_wpad_config(*, owner: object) -> WpadReadResult:
    return WpadReadResult(owner, read_wpad_config())


def status_key(value: WpadSnapshot) -> str:
    return value.state if valid_result(value) else "malformed"


def display_lines(value: WpadSnapshot) -> list[str]:
    lines = [t("wpad_config." + status_key(value))]
    if valid_result(value) and value.state in _OBSERVED_STATES:
        lines.extend((t("wpad_config.pac." + value.pac),
                      t("wpad_config.proxy." + value.proxy)))
    lines.append(t("wpad_config.caution"))
    return lines
