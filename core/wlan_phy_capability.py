"""One manually selected WLAN interface's reported PHY-type counts.

No enumeration, scan, connection query, bands, location request or setter.
Only closed counts leave the isolated child. Provider runtime is unverified.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from .wlan_native_session import _read_fixed_child, session_blocked, valid_guid

_PROVIDER_STATES = ("none", "access_denied", "incompatible", "malformed", "unavailable")
_OTHER = _PROVIDER_STATES + ("invalid_input", "timeout", "busy", "session_blocked")
_STATES = ("fhss", "dsss", "irbaseband", "ofdm", "hrdsss", "erp", "ht", "vht",
           "dmg", "he", "eht", "unknown")
_MAX_OUTPUT = 512

_NATIVE_CS = r'''
using System;
using System.Globalization;
using System.Runtime.InteropServices;

namespace LanPulse.WlanPhyCapability {
    // Fixed x64 SDK layout independently checked by compile-only ABI V1.
    // WlanGetInterfaceCapability has no runtime allocation-length output.
    internal interface ITransport {
        uint Open(out uint version, out IntPtr handle);
        uint Capability(IntPtr handle, Guid id, out IntPtr data);
        uint ReadUInt32(IntPtr data, int offset);
        void Free(IntPtr data);
        uint Close(IntPtr handle);
    }

    internal sealed class NativeTransport : ITransport {
        [DllImport("wlanapi.dll", EntryPoint="WlanOpenHandle", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeOpen(uint version, IntPtr reserved, out uint negotiated, out IntPtr handle);

        [DllImport("wlanapi.dll", EntryPoint="WlanGetInterfaceCapability", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeCapability(IntPtr handle, ref Guid id, IntPtr reserved, out IntPtr data);

        [DllImport("wlanapi.dll", EntryPoint="WlanFreeMemory", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern void NativeFree(IntPtr data);

        [DllImport("wlanapi.dll", EntryPoint="WlanCloseHandle", ExactSpelling=true, CallingConvention=CallingConvention.Winapi)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint NativeClose(IntPtr handle, IntPtr reserved);

        public uint Open(out uint version, out IntPtr handle) {
            return NativeOpen(2u, IntPtr.Zero, out version, out handle);
        }
        public uint Capability(IntPtr handle, Guid id, out IntPtr data) {
            return NativeCapability(handle, ref id, IntPtr.Zero, out data);
        }
        public uint ReadUInt32(IntPtr data, int offset) {
            // Admit only the documented count and array slots; no other
            // header fields or unused slots are read by the projection.
            // The SDK size is not a provider allocation-length receipt.
            if (offset != Reader.CountOffset &&
                (offset < Reader.FirstTypeOffset || offset >= Reader.StructSize ||
                 (offset - Reader.FirstTypeOffset) % 4 != 0))
                throw new ArgumentOutOfRangeException("offset");
            return unchecked((uint)Marshal.ReadInt32(data, offset));
        }
        public void Free(IntPtr data) { NativeFree(data); }
        public uint Close(IntPtr handle) { return NativeClose(handle, IntPtr.Zero); }
    }

    public static class Reader {
        internal const int StructSize = 276;
        internal const int CountOffset = 16;
        internal const int FirstTypeOffset = 20;
        internal const uint MaxPhys = 64u;
        internal const string Malformed = "{\"state\":\"malformed\"}";
        internal const string Incompatible = "{\"state\":\"incompatible\"}";
        internal const string Unavailable = "{\"state\":\"unavailable\"}";
        internal const string None = "{\"state\":\"none\"}";
        internal const string Denied = "{\"state\":\"access_denied\"}";

        private static string Error(uint code) {
            if (code == 5u) return Denied;
            if (code == 50u || code == 120u || code == 127u) return Incompatible;
            return Unavailable;
        }

        // Known values 1..11, then unconfirmed (0/any, future, vendor).
        // Counts are returned entries, not unique hardware types or bands.
        internal static string Project(ITransport transport, IntPtr data) {
            uint count = transport.ReadUInt32(data, CountOffset);
            if (count > MaxPhys) return Malformed;
            if (count == 0u) return None;
            int[] cells = new int[12];
            for (int row = 0; row < (int)count; row++) {
                uint value = transport.ReadUInt32(data, FirstTypeOffset + row * 4);
                int cell = value >= 1u && value <= 11u ? (int)value - 1 : 11;
                cells[cell]++;
            }
            string[] values = new string[12];
            for (int i = 0; i < values.Length; i++)
                values[i] = cells[i].ToString(CultureInfo.InvariantCulture);
            return "{\"state\":\"observed\",\"total\":" + count.ToString(CultureInfo.InvariantCulture)
                + ",\"counts\":[" + String.Join(",", values) + "]}";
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
            uint version = 0u;
            string receipt = Unavailable;
            try {
                uint code = transport.Open(out version, out handle);
                if (code != 0u) {
                    // Failed non-null output is not ownership evidence.
                    receipt = handle == IntPtr.Zero && version == 0u ? Error(code) : Malformed;
                } else if (handle == IntPtr.Zero || handle == new IntPtr(-1)) {
                    receipt = Malformed;
                } else {
                    ownsHandle = true;
                    if (version != 2u) {
                        receipt = Incompatible;
                    } else {
                        code = transport.Capability(handle, id, out data);
                        if (code != 0u) {
                            // No dereference or free of an unconfirmed allocation.
                            receipt = data == IntPtr.Zero ? Error(code) : Malformed;
                        } else if (data == IntPtr.Zero || data == new IntPtr(-1) || data == handle) {
                            receipt = Malformed;
                        } else {
                            ownsData = true;
                            // No API length is returned. Only the count and its
                            // bounded used slots are read from a successful pointer.
                            receipt = Project(transport, data);
                        }
                    }
                }
            } catch (DllNotFoundException) { receipt = Incompatible; }
              catch (EntryPointNotFoundException) { receipt = Incompatible; }
              catch (BadImageFormatException) { receipt = Incompatible; }
              catch { receipt = Unavailable; }
            finally {
                // Confirmed successful allocation is freed once even if content
                // is malformed. Any cleanup failure suppresses the receipt.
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

# Fixed script; exact canonical GUID is sent only to redirected stdin.
# A static compiler helper may use temporary source; selection is not in it.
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
        [LanPulse.WlanPhyCapability.Reader]::Read($id)
    } catch { '{"state":"unavailable"}' }
}
'''


@dataclass(frozen=True)
class WlanPhySnapshot:
    state: str = "unavailable"
    total: int | None = None
    counts: tuple[int, ...] | None = None


@dataclass(frozen=True)
class WlanPhyReadResult:
    owner: object
    snapshot: WlanPhySnapshot


def valid_result(value: object) -> bool:
    if type(value) is not WlanPhySnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.total is value.counts is None
    return (value.state == "observed" and type(value.total) is int and 1 <= value.total <= 64
            and type(value.counts) is tuple and len(value.counts) == len(_STATES)
            and all(type(cell) is int and 0 <= cell <= value.total for cell in value.counts)
            and sum(value.counts) == value.total)


def validate_result(raw: object) -> WlanPhySnapshot:
    bad = WlanPhySnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _PROVIDER_STATES and set(raw) == {"state"}:
        return WlanPhySnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "total", "counts"}:
        return bad
    if type(raw["counts"]) is not list:
        return bad
    result = WlanPhySnapshot("observed", raw["total"], tuple(raw["counts"]))
    return result if valid_result(result) else bad


def _strict_object(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("Duplicate PHY key")
        output[key] = value
    return output


def _parse_uint(text):
    if text.startswith("-") or len(text) > 2:
        raise ValueError("Invalid PHY count")
    return int(text)


def _reject_number(_):
    raise ValueError("Invalid PHY number")


def _parse(output: object) -> WlanPhySnapshot:
    # Post-capture parser bound, not a child output-memory limit.
    if type(output) is not bytes or not output.strip() or len(output) > _MAX_OUTPUT:
        return WlanPhySnapshot("malformed")
    try:
        return validate_result(json.loads(output.decode("ascii"), object_pairs_hook=_strict_object,
                                          parse_int=_parse_uint, parse_float=_reject_number,
                                          parse_constant=_reject_number))
    except (UnicodeError, ValueError, TypeError, RecursionError):
        return WlanPhySnapshot("malformed")


def read_owned_wlan_phy(*, owner: object, interface_guid: object) -> WlanPhyReadResult:
    return _read_fixed_child(
        feature="phy_capability", interface_guid=interface_guid,
        on_state=lambda state: WlanPhyReadResult(owner, WlanPhySnapshot(state)),
        on_output=lambda output: WlanPhyReadResult(owner, _parse(output)),
    )
