"""Explicit local NCSI probe configuration, not effective policy or connectivity.

Only three fixed HKLM DWORD fields are observed. No endpoint or other value
is queried, no network probe or setting change, and no raw data is returned.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
from queue import Empty, Queue
import struct
import sys
import sysconfig
from threading import Event, Lock, Thread

_LOCAL = r"SYSTEM\CurrentControlSet\Services\NlaSvc\Parameters\Internet"
_POLICY = r"SOFTWARE\Policies\Microsoft\Windows\NetworkConnectivityStatusIndicator"
_FIELDS = ((_LOCAL, "EnableActiveProbing"),
           (_POLICY, "NoActiveProbe"),
           (_POLICY, "DisablePassivePolling"))
# Fixed native x64 ABI checked independently against the Windows SDK.
# RRF_RT_REG_DWORD (not RRF_RT_DWORD, which also accepts REG_BINARY),
# RRF_SUBKEY_WOW6464KEY | RRF_NOEXPAND | RRF_ZEROONFAILURE.
_FLAGS = 0x30010010
_HKLM = -2147483646  # sign-extended HKEY_LOCAL_MACHINE on native x64
_DWORD_KIND = 4
_WAIT_SECONDS = 2.0
_SLOT = Lock()
_SEALED = Event()

_CELLS = frozenset(("explicit_zero", "explicit_one", "absent", "other_dword",
                    "malformed", "access_denied", "unavailable"))
_STATES = frozenset(("observed", "unavailable", "busy", "timeout", "incompatible",
                     "session_blocked"))
_EMPTY = ("unavailable", "unavailable", "unavailable")


@dataclass(frozen=True)
class NcsiProbeSnapshot:
    state: str = "unavailable"
    cells: tuple[str, str, str] = _EMPTY


@dataclass(frozen=True)
class NcsiProbeReadResult:
    owner: object
    snapshot: NcsiProbeSnapshot


def valid_result(value: object) -> bool:
    return (type(value) is NcsiProbeSnapshot and type(value.state) is str
            and value.state in _STATES and type(value.cells) is tuple
            and len(value.cells) == 3
            and all(type(cell) is str and cell in _CELLS for cell in value.cells)
            and (value.state == "observed" or value.cells == _EMPTY))


def session_blocked() -> bool:
    """Read only the permanent app-session admission latch, never a provider."""
    return _SEALED.is_set()


def _supported_process() -> bool:
    return (sys.platform == "win32" and struct.calcsize("P") == 8
            and sysconfig.get_platform() == "win-amd64"
            and ctypes.sizeof(ctypes.c_wchar) == 2)


def _bind_getter():
    # Fixed local system DLL, no PATH lookup or caller-supplied native method.
    library = ctypes.WinDLL("advapi32.dll", winmode=0x00000800)
    get = library.RegGetValueW
    p32 = ctypes.POINTER(ctypes.c_uint32)
    get.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                    ctypes.c_uint32, p32, ctypes.c_void_p, p32)
    get.restype = ctypes.c_int32
    return library, get


def _query_fixed(get, field: int) -> str:
    # The only selectable fields are private fixed positions, not paths/names
    # from an input or caller. Exactly one four-byte read, no size probe/retry.
    if type(field) is not int or not 0 <= field < len(_FIELDS):
        return "unavailable"
    key, name = _FIELDS[field]
    kind = ctypes.c_uint32(0xffffffff)
    data = ctypes.c_uint32(0xffffffff)
    size = ctypes.c_uint32(4)
    try:
        status = get(ctypes.c_void_p(_HKLM), key, name, _FLAGS,
                     ctypes.byref(kind), ctypes.byref(data), ctypes.byref(size))
    except Exception:
        return "unavailable"
    # On any non-success, ignore output data, type and required buffer length.
    if type(status) is not int:
        return "unavailable"
    if status == 2:
        return "absent"
    if status == 5:
        return "access_denied"
    if status in (234, 1630):  # ERROR_MORE_DATA / ERROR_UNSUPPORTED_TYPE
        return "malformed"
    if status != 0:
        return "unavailable"
    if kind.value != _DWORD_KIND or size.value != 4:
        return "malformed"
    if data.value == 0:
        return "explicit_zero"
    if data.value == 1:
        return "explicit_one"
    return "other_dword"


def _capture_fixed(get, abandon: Event) -> NcsiProbeSnapshot:
    cells = []
    for field in range(len(_FIELDS)):
        # A caller that already timed out does not ask for more fixed reads.
        # This check cannot cancel a native call already in progress or
        # eliminate a race immediately before the call.
        if abandon.is_set():
            return NcsiProbeSnapshot("timeout")
        cells.append(_query_fixed(get, field))
    if abandon.is_set():
        return NcsiProbeSnapshot("timeout")
    # Observation completed sequentially; even three unavailable cells say
    # nothing about a currently applied or effective policy.
    return NcsiProbeSnapshot("observed", tuple(cells))


def _read_local(abandon: Event) -> NcsiProbeSnapshot:
    if abandon.is_set():
        return NcsiProbeSnapshot("timeout")
    try:
        library, get = _bind_getter()
    except Exception:
        return NcsiProbeSnapshot()
    # Keep the explicit DLL owner alive throughout all fixed calls.
    return _capture_fixed(get, abandon)


def read_ncsi_probe_config() -> NcsiProbeSnapshot:
    # Bound the caller's wait, not native call duration, OS internal memory,
    # or arbitrary thread creation latency. Keep the exact slot through the
    # actual worker's return; no overlapping timed-out reads or auto retry.
    try:
        if not _supported_process():
            return NcsiProbeSnapshot("incompatible")
    except Exception:
        return NcsiProbeSnapshot("incompatible")
    slot, sealed = _SLOT, _SEALED
    if sealed.is_set():
        return NcsiProbeSnapshot("session_blocked")
    if not slot.acquire(blocking=False):
        return NcsiProbeSnapshot("session_blocked" if sealed.is_set() else "busy")
    if sealed.is_set():
        slot.release()
        return NcsiProbeSnapshot("session_blocked")
    try:
        output = Queue(maxsize=1)
        abandon = Event()
        admission = Event()

        def worker() -> None:
            result = NcsiProbeSnapshot()
            try:
                # A possibly started thread must not touch native code
                # until Thread.start's caller has a known receipt.
                admission.wait()
                if not abandon.is_set():
                    observed = _read_local(abandon)
                    if valid_result(observed):
                        result = observed
            except BaseException:
                # No exception text or traceback containing native data.
                pass
            finally:
                try:
                    output.put_nowait(result)
                finally:
                    slot.release()

        thread = Thread(target=worker, daemon=True, name="lanpulse-ncsi-probe-config")
    except BaseException as exc:
        # Construction was never followed by an attempted start.
        slot.release()
        if isinstance(exc, Exception):
            return NcsiProbeSnapshot()
        raise
    try:
        thread.start()
    except BaseException as exc:
        # No exception class proves a start was never attempted. Prevent
        # this and future native reads; any actual worker owns slot release.
        sealed.set()
        abandon.set()
        if isinstance(exc, Exception):
            return NcsiProbeSnapshot("session_blocked")
        raise
    finally:
        admission.set()
    try:
        return output.get(timeout=_WAIT_SECONDS)
    except Empty:
        abandon.set()
        return NcsiProbeSnapshot("timeout")
    except BaseException:
        abandon.set()
        raise


def read_owned_ncsi_probe_config(*, owner: object) -> NcsiProbeReadResult:
    return NcsiProbeReadResult(owner, read_ncsi_probe_config())
