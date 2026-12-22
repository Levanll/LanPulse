"""Explicit Windows aggregate connectivity hint; no independent probe."""
from __future__ import annotations

import ctypes as ct
from enum import Enum
from queue import Empty, Queue
import sys
from threading import Event, Lock, Thread
from time import monotonic


class PortalHint(Enum):
    UNKNOWN = "unknown"
    NONE = "none"
    LOCAL = "local"
    INTERNET = "internet"
    CONSTRAINED = "constrained"
    HIDDEN = "hidden"
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    BUSY = "busy"
    CANCELLED = "cancelled"


class ConnectivityHint(ct.Structure):
    # NL_NETWORK_CONNECTIVITY_HINT: two 32-bit enums and three BOOLEANs.
    _fields_ = [
        ("ConnectivityLevel", ct.c_int32),
        ("ConnectivityCost", ct.c_int32),
        ("ApproachingDataLimit", ct.c_uint8),
        ("OverDataLimit", ct.c_uint8),
        ("Roaming", ct.c_uint8),
    ]


_LEVELS = (PortalHint.UNKNOWN, PortalHint.NONE, PortalHint.LOCAL, PortalHint.INTERNET,
           PortalHint.CONSTRAINED, PortalHint.HIDDEN)
_SLOT = Lock()
_WAIT_SECONDS = 2.0


def native_hint() -> PortalHint:
    """Read the OS hint, not a specific interface or a portal test."""
    try:
        if sys.platform != "win32" or sys.getwindowsversion().build < 19041:
            return PortalHint.UNSUPPORTED
        if (ct.sizeof(ConnectivityHint) != 12 or
                tuple(getattr(ConnectivityHint, name).offset
                      for name, _ in ConnectivityHint._fields_) != (0, 4, 8, 9, 10)):
            return PortalHint.UNAVAILABLE
        try:
            dll = ct.WinDLL("iphlpapi.dll", winmode=0x00000800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
            read = dll.GetNetworkConnectivityHint
        except AttributeError:
            return PortalHint.UNSUPPORTED
        read.argtypes = [ct.POINTER(ConnectivityHint)]
        read.restype = ct.c_uint32
        hint = ConnectivityHint()
        hint.ConnectivityLevel = -1
        if read(ct.byref(hint)) != 0:
            return PortalHint.UNAVAILABLE
        level = hint.ConnectivityLevel
        return _LEVELS[level] if 0 <= level < len(_LEVELS) else PortalHint.UNAVAILABLE
    except Exception:
        # Never expose a native error path, cost or other raw result to the UI.
        return PortalHint.UNAVAILABLE


def read_hint(cancel: Event, *, provider=None) -> PortalHint:
    """Bound waiting, not native-call lifetime; only one unfinished native call."""
    try:
        if cancel.is_set():
            return PortalHint.CANCELLED
        if not _SLOT.acquire(blocking=False):
            return PortalHint.BUSY
        try:
            output = Queue(maxsize=1)
            query = provider if provider is not None else native_hint
            deadline = monotonic() + _WAIT_SECONDS

            def worker() -> None:
                try:
                    result = PortalHint.CANCELLED if cancel.is_set() else query()
                except Exception:
                    result = PortalHint.UNAVAILABLE
                finally:
                    _SLOT.release()
                output.put_nowait(result if isinstance(result, PortalHint) else PortalHint.UNAVAILABLE)

            Thread(target=worker, daemon=True, name="lanpulse-portal-hint").start()
        except Exception:
            _SLOT.release()
            return PortalHint.UNAVAILABLE
        while not cancel.is_set():
            left = deadline - monotonic()
            if left <= 0:
                return PortalHint.TIMEOUT
            try:
                result = output.get(timeout=min(left, 0.05))
            except Empty:
                continue
            return PortalHint.CANCELLED if cancel.is_set() else result
        return PortalHint.CANCELLED
    except Exception:
        return PortalHint.UNAVAILABLE
