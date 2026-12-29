"""One manually selected WLAN interface's reported automatic configuration flag.

No enumeration, scan, connection query, location request, traffic or setter.
Only a closed Boolean leaves the isolated child. Provider runtime is unverified.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from .wlan_native_session import _read_fixed_child, session_blocked, valid_guid

_PROVIDER_STATES = ("access_denied", "incompatible", "malformed", "unavailable")
_OTHER = _PROVIDER_STATES + ("invalid_input", "timeout", "busy", "session_blocked")
_MAX_OUTPUT = 256

_NATIVE_CS = r'''
using System;
using System.Runtime.InteropServices;

namespace LanPulse.WlanAutoConfig {
    // Fixed x64 ABI and documented four-byte BOOL; native provider runtime unverified.
    internal interface ITransport {
        uint Open(out uint version, out IntPtr handle);
        uint Query(IntPtr handle, Guid id, out uint size, out IntPtr data);
        byte[] Copy(IntPtr data);
        void Free(IntPtr data);
        uint Close(IntPtr handle);
    }

    internal sealed class NativeTransport : ITransport {
        [DllImport("wlanapi.dll", EntryPoint="WlanOpenHandle", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeOpen(uint version, IntPtr reserved, out uint negotiated, out IntPtr handle);

        [DllImport("wlanapi.dll", EntryPoint="WlanQueryInterface", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeQuery(IntPtr handle, ref Guid id, uint opcode, IntPtr reserved,
                                               out uint size, out IntPtr data, IntPtr valueType);

        [DllImport("wlanapi.dll", EntryPoint="WlanFreeMemory", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern void NativeFree(IntPtr data);

        [DllImport("wlanapi.dll", EntryPoint="WlanCloseHandle", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeClose(IntPtr handle, IntPtr reserved);

        public uint Open(out uint version, out IntPtr handle) {
            return NativeOpen(2u, IntPtr.Zero, out version, out handle);
        }
        public uint Query(IntPtr handle, Guid id, out uint size, out IntPtr data) {
            return NativeQuery(handle, ref id, 1u, IntPtr.Zero, out size, out data, IntPtr.Zero);
        }
        public byte[] Copy(IntPtr data) {
            // Called only for an owned successful fixed-size result.
            byte[] bytes = new byte[Reader.BufferSize];
            Marshal.Copy(data, bytes, 0, bytes.Length);
            return bytes;
        }
        public void Free(IntPtr data) { NativeFree(data); }
        public uint Close(IntPtr handle) { return NativeClose(handle, IntPtr.Zero); }
    }

    public static class Reader {
        internal const int BufferSize = 4;
        internal const string Malformed = "{\"state\":\"malformed\"}";
        internal const string Incompatible = "{\"state\":\"incompatible\"}";
        internal const string Unavailable = "{\"state\":\"unavailable\"}";
        internal const string Denied = "{\"state\":\"access_denied\"}";

        private static string Error(uint code) {
            if (code == 5u) return Denied;
            if (code == 50u || code == 120u || code == 127u) return Incompatible;
            return Unavailable;
        }

        private static uint U32(byte[] bytes, int offset) {
            return (uint)bytes[offset] | ((uint)bytes[offset+1] << 8) |
                ((uint)bytes[offset+2] << 16) | ((uint)bytes[offset+3] << 24);
        }

        // The documented BOOL may be any nonzero integer for true.
        // Only the boolean leaves this isolated child, not the raw DWORD.
        internal static string Project(byte[] bytes) {
            if (bytes == null || bytes.Length != BufferSize || !BitConverter.IsLittleEndian)
                return Malformed;
            bool enabled = U32(bytes, 0) != 0u;
            return enabled ? "{\"state\":\"observed\",\"enabled\":true}"
                : "{\"state\":\"observed\",\"enabled\":false}";
        }

        internal static bool Canonical(string value, out Guid id) {
            id = Guid.Empty;
            return value != null && value.Length == 36 && Guid.TryParseExact(value, "D", out id)
                && id != Guid.Empty && String.Equals(value, id.ToString("D"), StringComparison.Ordinal);
        }

        internal static string Capture(string value, ITransport transport) {
            Guid id;
            if (!Canonical(value, out id)) return Malformed;
            if (IntPtr.Size != 8 || !BitConverter.IsLittleEndian || Marshal.SizeOf(typeof(Guid)) != 16)
                return Incompatible;
            IntPtr handle = IntPtr.Zero, data = IntPtr.Zero;
            bool ownsHandle = false, ownsData = false;
            uint version = 0u, size = 0u;
            string receipt = Unavailable;
            try {
                uint code = transport.Open(out version, out handle);
                if (code != 0u) {
                    // A non-null failed-call output is not an ownership receipt.
                    receipt = handle == IntPtr.Zero && version == 0u ? Error(code) : Malformed;
                } else if (handle == IntPtr.Zero || handle == new IntPtr(-1)) {
                    receipt = Malformed;
                } else {
                    ownsHandle = true;
                    if (version != 2u) {
                        receipt = Incompatible;
                    } else {
                        code = transport.Query(handle, id, out size, out data);
                        if (code != 0u) {
                            // Do not dereference or free an unconfirmed allocation.
                            receipt = data == IntPtr.Zero && size == 0u ? Error(code) : Malformed;
                        } else if (data == IntPtr.Zero || data == new IntPtr(-1) || data == handle) {
                            receipt = Malformed;
                        } else {
                            ownsData = true;
                            receipt = size == BufferSize ? Project(transport.Copy(data)) : Malformed;
                        }
                    }
                }
            } catch (DllNotFoundException) { receipt = Incompatible; }
              catch (EntryPointNotFoundException) { receipt = Incompatible; }
              catch (BadImageFormatException) { receipt = Incompatible; }
              catch { receipt = Unavailable; }
            finally {
                // Success establishes ownership even if size/ABI/content fails.
                // On any cleanup failure, suppress the previous receipt. No retry.
                if (ownsData) {
                    try { transport.Free(data); }
                    catch { receipt = Unavailable; }
                }
                if (ownsHandle) {
                    try { if (transport.Close(handle) != 0u) receipt = Unavailable; }
                    catch { receipt = Unavailable; }
                }
            }
            return receipt;
        }

        public static string Read(string value) {
            return Capture(value, new NativeTransport());
        }
    }
}
'''

# Static command; exact canonical GUID is written only to the redirected stdin.
# Add-Type may use a compiler child and temporary fixed source. No selected
# identity or provider data enters the compiler source or command-line argument.
_READ_PS = r'''
& {
    $ErrorActionPreference='Stop'
    $ProgressPreference='SilentlyContinue'
    $WarningPreference='SilentlyContinue'
    $VerbosePreference='SilentlyContinue'
    $DebugPreference='SilentlyContinue'
    $InformationPreference='SilentlyContinue'
    [Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
    try {
        if ([IntPtr]::Size -ne 8 -or -not [Environment]::Is64BitProcess -or
            $env:PROCESSOR_ARCHITECTURE -cne 'AMD64') {
            '{"state":"incompatible"}'
            return
        }
        $chars=[char[]]::new(37)
        $length=[Console]::In.ReadBlock($chars,0,37)
        if ($length -ne 37 -or $chars[36] -ne [char]10 -or [Console]::In.Read() -ne -1) {
            '{"state":"malformed"}'
            return
        }
        $id=[string]::new($chars,0,36)
        $source=@'
''' + _NATIVE_CS + r'''
'@
        Add-Type -TypeDefinition $source -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Out-Null
        [LanPulse.WlanAutoConfig.Reader]::Read($id)
    } catch { '{"state":"unavailable"}' }
}
'''


@dataclass(frozen=True)
class WlanAutoConfigSnapshot:
    state: str = "unavailable"
    enabled: bool | None = None


@dataclass(frozen=True)
class WlanAutoConfigReadResult:
    owner: object
    snapshot: WlanAutoConfigSnapshot


def valid_result(value: object) -> bool:
    if type(value) is not WlanAutoConfigSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.enabled is None
    return value.state == "observed" and type(value.enabled) is bool


def validate_result(raw: object) -> WlanAutoConfigSnapshot:
    bad = WlanAutoConfigSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _PROVIDER_STATES and set(raw) == {"state"}:
        return WlanAutoConfigSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "enabled"}:
        return bad
    result = WlanAutoConfigSnapshot("observed", raw["enabled"])
    return result if valid_result(result) else bad


def _strict_object(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("Duplicate AutoConfig key")
        output[key] = value
    return output


def _reject_number(_):
    raise ValueError("Invalid AutoConfig number")


def _parse(output: object) -> WlanAutoConfigSnapshot:
    # Post-capture parser bound, not a child output-memory limit.
    if type(output) is not bytes or not output.strip() or len(output) > _MAX_OUTPUT:
        return WlanAutoConfigSnapshot("malformed")
    try:
        return validate_result(json.loads(output.decode("ascii"), object_pairs_hook=_strict_object,
                                          parse_int=_reject_number, parse_float=_reject_number,
                                          parse_constant=_reject_number))
    except (UnicodeError, ValueError, TypeError, RecursionError):
        return WlanAutoConfigSnapshot("malformed")


def read_owned_wlan_autoconfig(*, owner: object, interface_guid: object) -> WlanAutoConfigReadResult:
    return _read_fixed_child(
        feature="autoconfig", interface_guid=interface_guid,
        on_state=lambda state: WlanAutoConfigReadResult(owner, WlanAutoConfigSnapshot(state)),
        on_output=lambda output: WlanAutoConfigReadResult(owner, _parse(output)),
    )
