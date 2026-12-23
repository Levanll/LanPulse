"""Local WinINET proxy scope indicator; not effective app policy or routing."""
from __future__ import annotations

from enum import Enum
from queue import Queue
import sys
from threading import Lock, Thread

_KEY = r"SOFTWARE\Policies\Microsoft\Windows\CurrentVersion\Internet Settings"
_VALUE = "ProxySettingsPerUser"
_WAIT_SECONDS = 2.0
_SLOT = Lock()


class ProxyScope(Enum):
    PER_MACHINE = "per_machine"
    PER_USER = "per_user"
    ABSENT_KEY = "absent_key"
    ABSENT_VALUE = "absent_value"
    UNKNOWN = "unknown"


def permits_hkcu(scope: object) -> bool:
    return type(scope) is ProxyScope and scope in (
        ProxyScope.PER_USER, ProxyScope.ABSENT_KEY, ProxyScope.ABSENT_VALUE)


def _missing(exc: OSError) -> bool:
    code = getattr(exc, "winerror", None)
    return code == 2 if code is not None else isinstance(exc, FileNotFoundError)


def _classify(record: object, dword_kind: int) -> ProxyScope:
    if type(record) is not tuple or len(record) != 2:
        return ProxyScope.UNKNOWN
    value, kind = record
    if type(kind) is not int or kind != dword_kind or type(value) is not int:
        return ProxyScope.UNKNOWN
    if value == 0:
        return ProxyScope.PER_MACHINE
    if value == 1:
        return ProxyScope.PER_USER
    return ProxyScope.UNKNOWN


def _read_registry(reg) -> ProxyScope:
    # This single fixed WinINET scope policy is not a general managed-device
    # detector. A malformed native type may be allocated before classification.
    try:
        handle = reg.OpenKey(reg.HKEY_LOCAL_MACHINE, _KEY, 0, reg.KEY_QUERY_VALUE)
    except OSError as exc:
        return ProxyScope.ABSENT_KEY if _missing(exc) else ProxyScope.UNKNOWN
    except Exception:
        return ProxyScope.UNKNOWN
    try:
        with handle as key:
            try:
                record = reg.QueryValueEx(key, _VALUE)
            except OSError as exc:
                result = ProxyScope.ABSENT_VALUE if _missing(exc) else ProxyScope.UNKNOWN
            else:
                result = _classify(record, reg.REG_DWORD)
        return result
    except Exception:
        return ProxyScope.UNKNOWN


def _read_local() -> ProxyScope:
    if sys.platform != "win32":
        return ProxyScope.UNKNOWN
    try:
        import winreg
        return _read_registry(winreg)
    except Exception:
        return ProxyScope.UNKNOWN


def read_proxy_scope() -> ProxyScope:
    # Bound wait only; the single slot is retained until actual native read
    # and handle close complete. No policy write, retry or alternate location.
    if sys.platform != "win32" or not _SLOT.acquire(blocking=False):
        return ProxyScope.UNKNOWN
    try:
        output = Queue(maxsize=1)

        def worker() -> None:
            result = ProxyScope.UNKNOWN
            try:
                observed = _read_local()
                if type(observed) is ProxyScope:
                    result = observed
            except Exception:
                pass
            finally:
                # Native read and handle release have completed. Release
                # this slot before publishing to permit a fresh next check.
                _SLOT.release()
                output.put_nowait(result)

        Thread(target=worker, daemon=True, name="lanpulse-proxy-scope").start()
    except Exception:
        _SLOT.release()
        return ProxyScope.UNKNOWN
    try:
        return output.get(timeout=_WAIT_SECONDS)
    except Exception:
        return ProxyScope.UNKNOWN
