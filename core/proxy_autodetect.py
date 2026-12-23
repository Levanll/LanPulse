"""Explicit current-process-user proxy auto-detect configuration observation.

This is a configuration getter, not WPAD discovery or an effective proxy query.
Only the closed state leaves the bounded local child process.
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

        // Return 0=unavailable, 1=disabled, 2=enabled. All allocated pointer
        // values remain local to this function and are never read as strings.
        internal static int Capture(Getter get, Freer free) {
            if (!LayoutOk()) return 0;
            Config c = new Config(); // Explicit zero initialization.
            int state = 0;
            try {
                int success = get(ref c);
                if (success == 1 && (c.AutoDetect == 0 || c.AutoDetect == 1))
                    state = c.AutoDetect == 1 ? 2 : 1;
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

_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
    try {
        $src=@'
''' + _NATIVE_CS + r'''
'@
        Add-Type -TypeDefinition $src -ErrorAction Stop | Out-Null
        $code=[LanPulse.WpadConfig.NativeConfig]::Read()
        $state='unavailable'
        if ($code -is [int32]) {
            if ($code -eq 1) { $state='disabled' }
            elseif ($code -eq 2) { $state='enabled' }
        }
        [pscustomobject]@{state=$state}
    } catch {
        [pscustomobject]@{state='unavailable'}
    }
} | ConvertTo-Json -Depth 2 -Compress
'''


@dataclass(frozen=True)
class WpadSnapshot:
    state: str = "unavailable"


@dataclass(frozen=True)
class WpadReadResult:
    owner: object
    snapshot: WpadSnapshot


_RAW_STATES = ("enabled", "disabled", "unavailable")


def valid_result(value: object) -> bool:
    return (type(value) is WpadSnapshot and type(value.state) is str
            and value.state in (*_RAW_STATES, "malformed"))


def validate_result(raw: object) -> WpadSnapshot:
    if (type(raw) is dict and set(raw) == {"state"} and type(raw["state"]) is str
            and raw["state"] in _RAW_STATES):
        return WpadSnapshot(raw["state"])
    return WpadSnapshot("malformed")


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate auto-detect state key")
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
    return [t("wpad_config." + status_key(value)), t("wpad_config.caution")]
