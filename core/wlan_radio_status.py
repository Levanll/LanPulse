"""One manually selected WLAN interface's reported PHY radio-state counts.

No enumeration, scan, connection query, location request, traffic or setter.
Only closed counts leave the isolated child. Provider runtime is unverified.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import json
import os
import re
import struct
import subprocess
import sysconfig
import threading

from . import platform_win as pw

_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.ASCII)
_ZERO = "00000000-0000-0000-0000-000000000000"
_PROVIDER_STATES = ("none", "access_denied", "incompatible", "malformed", "unavailable")
_OTHER = _PROVIDER_STATES + ("invalid_input", "timeout", "busy", "session_blocked")
_MAX_OUTPUT = 512
_TIMEOUT = 5.0
_KILL_WAIT = 1.0

_NATIVE_CS = r'''
using System;
using System.Globalization;
using System.Runtime.InteropServices;

namespace LanPulse.WlanRadio {
    // Only the fixed x64 ABI verified by isolated SDK compile-only QA V2.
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
            return NativeQuery(handle, ref id, 4u, IntPtr.Zero, out size, out data, IntPtr.Zero);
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
        internal const int BufferSize = 772;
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

        private static uint U32(byte[] bytes, int offset) {
            return (uint)bytes[offset] | ((uint)bytes[offset+1] << 8) |
                ((uint)bytes[offset+2] << 16) | ((uint)bytes[offset+3] << 24);
        }

        // Hardware × software, each on/off/unknown. Only the first count entries
        // are defined by this native structure; unused slots are ignored.
        private static int Cell(uint state) { return state == 1u ? 0 : state == 2u ? 1 : 2; }
        internal static string Project(byte[] bytes) {
            if (bytes == null || bytes.Length != BufferSize || !BitConverter.IsLittleEndian)
                return Malformed;
            uint count = U32(bytes, 0);
            if (count > MaxPhys) return Malformed;
            if (count == 0u) return None;
            bool[] seen = new bool[MaxPhys];
            int[] cells = new int[9];
            for (int row = 0; row < (int)count; row++) {
                int offset = 4 + row * 12;
                uint index = U32(bytes, offset);
                uint software = U32(bytes, offset + 4);
                uint hardware = U32(bytes, offset + 8);
                // Conservative index domain; no index is retained or emitted.
                if (index >= MaxPhys || seen[(int)index] || software > 2u || hardware > 2u)
                    return Malformed;
                seen[(int)index] = true;
                cells[3 * Cell(hardware) + Cell(software)]++;
            }
            string[] values = new string[9];
            for (int i = 0; i < values.Length; i++)
                values[i] = cells[i].ToString(CultureInfo.InvariantCulture);
            return "{\"state\":\"observed\",\"total\":" + count.ToString(CultureInfo.InvariantCulture)
                + ",\"matrix\":[" + String.Join(",", values) + "]}";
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
        [LanPulse.WlanRadio.Reader]::Read($id)
    } catch { '{"state":"unavailable"}' }
}
'''


@dataclass(frozen=True)
class WlanRadioSnapshot:
    state: str = "unavailable"
    total: int | None = None
    matrix: tuple[int, ...] | None = None


@dataclass(frozen=True)
class WlanRadioReadResult:
    owner: object
    snapshot: WlanRadioSnapshot


def valid_guid(value: object) -> bool:
    """Canonical lowercase D form only, not zero; no trimming or coercion."""
    return type(value) is str and _GUID.fullmatch(value) is not None and value != _ZERO


def valid_result(value: object) -> bool:
    if type(value) is not WlanRadioSnapshot or type(value.state) is not str:
        return False
    if value.state in _OTHER:
        return value.total is value.matrix is None
    return (value.state == "observed" and type(value.total) is int and 1 <= value.total <= 64
            and type(value.matrix) is tuple and len(value.matrix) == 9
            and all(type(cell) is int and 0 <= cell <= value.total for cell in value.matrix)
            and sum(value.matrix) == value.total)


def validate_result(raw: object) -> WlanRadioSnapshot:
    bad = WlanRadioSnapshot("malformed")
    if type(raw) is not dict or type(raw.get("state")) is not str:
        return bad
    if raw["state"] in _PROVIDER_STATES and set(raw) == {"state"}:
        return WlanRadioSnapshot(raw["state"])
    if raw["state"] != "observed" or set(raw) != {"state", "total", "matrix"}:
        return bad
    if type(raw["matrix"]) is not list:
        return bad
    result = WlanRadioSnapshot("observed", raw["total"], tuple(raw["matrix"]))
    return result if valid_result(result) else bad


def _strict_object(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("Duplicate radio key")
        output[key] = value
    return output


def _reject_constant(_):
    raise ValueError("Invalid radio constant")


def _parse(output: object) -> WlanRadioSnapshot:
    # Post-capture parser bound, not a child output-memory limit.
    if type(output) is not bytes or not output.strip() or len(output) > _MAX_OUTPUT:
        return WlanRadioSnapshot("malformed")
    try:
        return validate_result(json.loads(output.decode("ascii"), object_pairs_hook=_strict_object,
                                          parse_constant=_reject_constant))
    except (UnicodeError, ValueError, TypeError, RecursionError):
        return WlanRadioSnapshot("malformed")


def _supported_process() -> bool:
    return pw.IS_WINDOWS and struct.calcsize("P") == 8 and sysconfig.get_platform() == "win-amd64"


def _system_powershell() -> str | None:
    """Fixed OS Windows directory, never PATH or user environment root."""
    try:
        # Non-network local path lookup only. Search System32 for kernel32 itself.
        kernel = ctypes.WinDLL("kernel32.dll", winmode=0x00000800)
        get_dir = kernel.GetSystemWindowsDirectoryW
        get_dir.argtypes = (ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint32)
        get_dir.restype = ctypes.c_uint32
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_dir(buffer, len(buffer))
        if type(length) is not int or not 1 <= length < len(buffer):
            return None
        root = buffer.value
        drive, _ = os.path.splitdrive(root)
        if (len(root) != length or not re.fullmatch(r"[A-Za-z]:", drive, re.ASCII)
                or not os.path.isabs(root) or os.path.normpath(root) != root
                or os.path.normcase(os.path.realpath(root)) != os.path.normcase(root)):
            return None
        exe = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        if (not os.path.isfile(exe) or os.path.islink(exe)
                or os.path.normcase(os.path.realpath(exe)) != os.path.normcase(exe)):
            return None
        return exe
    except Exception:
        return None


# No overlapping native attempts, including while timeout cleanup is in flight.
# An unknown drain permanently seals this feature in the current app process.
# Keep at most one abandoned Popen so its reader pipes cannot be closed/joined
# on the caller's path; there is no broad process-tree kill or automatic retry.
_LOCK = threading.Lock()
_SEALED = False
_ABANDONED = None


def session_blocked() -> bool:
    """Read the permanent app-session latch without launching or waiting."""
    return _SEALED


def _abandon(process) -> None:
    global _SEALED, _ABANDONED
    _SEALED = True
    _ABANDONED = process
    if process is not None:
        try:
            process.kill()  # This exact Popen's process handle only.
        except Exception:
            pass
        try:
            process.wait(timeout=_KILL_WAIT)
        except Exception:
            pass
    # No communicate/close/join/context-manager wait here. A compiler child
    # may keep a pipe open; its cleanup and native finally are not proven.
    # The caller's bounded communicate and bounded wait are not guarantees
    # about arbitrary OS process-creation latency or provider cancellation.


def read_owned_wlan_radio(*, owner: object, interface_guid: object) -> WlanRadioReadResult:
    global _SEALED
    def result(state: str) -> WlanRadioReadResult:
        return WlanRadioReadResult(owner, WlanRadioSnapshot(state))

    if not valid_guid(interface_guid):
        return result("invalid_input")
    try:
        if not _supported_process():
            return result("incompatible")
    except Exception:
        return result("incompatible")
    if not _LOCK.acquire(blocking=False):
        return result("busy")
    process = None
    uncertain = False
    try:
        if _SEALED:
            return result("session_blocked")
        exe = _system_powershell()
        if not exe:
            return result("incompatible")
        # Once construction is attempted, even an exception class alone does
        # not prove the child was never created. Seal on any uncertain exit.
        uncertain = True
        process = subprocess.Popen(
            [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _READ_PS],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=pw.CREATE_NO_WINDOW,
        )
        try:
            # Exactly 37 ASCII bytes, well below the redirected pipe capacity.
            output, _ = process.communicate((interface_guid + "\n").encode("ascii"), timeout=_TIMEOUT)
        except subprocess.TimeoutExpired:
            _abandon(process)
            return result("timeout")
        code = process.returncode
        if type(code) is not int or code != 0:
            _abandon(process)
            return result("unavailable")
        uncertain = False  # A successful drain and exact zero exit are known.
        return WlanRadioReadResult(owner, _parse(output))
    except BaseException as exc:
        # Preserve interrupts/SystemExit, but never reopen the launch gate
        # while construction, drain, or exit evidence is still uncertain.
        if uncertain and not _SEALED:
            try:
                _abandon(process)
            except BaseException:
                # A cleanup interrupt cannot unseal. If already handling
                # an interrupt, keep the original rather than replacing it.
                if isinstance(exc, Exception):
                    raise
        if isinstance(exc, Exception):
            return result("unavailable")
        raise
    finally:
        _LOCK.release()
