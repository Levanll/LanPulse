"""Explicit read-only configured global IPv6 mask, not effective policy or connectivity."""
from __future__ import annotations

from dataclasses import dataclass
from queue import Queue
import sys
from threading import Lock, Thread

from .i18n import t


_KEY = r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters"
_VALUE = "DisabledComponents"
_WAIT_SECONDS = 2.0
_SLOT = Lock()
_DOCUMENTED = {
    0x00: "explicit_default",
    0x20: "prefer_ipv4",
    0x01: "tunnels_disabled",
    0x10: "native_disabled",
    0x11: "native_tunnels_disabled",
    0xff: "broad_disabled",
}
_STATES = frozenset((*_DOCUMENTED.values(), "absent", "other_mask",
                     "outside_range", "malformed", "unavailable"))


@dataclass(frozen=True)
class IPv6PolicySnapshot:
    state: str = "unavailable"


@dataclass(frozen=True)
class IPv6PolicyReadResult:
    owner: object
    snapshot: IPv6PolicySnapshot


def valid_result(value: object) -> bool:
    return (type(value) is IPv6PolicySnapshot and type(value.state) is str
            and value.state in _STATES)


def _classify(record: object, dword_kind: int) -> IPv6PolicySnapshot:
    if type(record) is not tuple or len(record) != 2:
        return IPv6PolicySnapshot("malformed")
    value, kind = record
    if (type(kind) is not int or kind != dword_kind or type(value) is not int
            or not 0 <= value <= 0xffffffff):
        return IPv6PolicySnapshot("malformed")
    if value > 0xff:
        return IPv6PolicySnapshot("outside_range")
    return IPv6PolicySnapshot(_DOCUMENTED.get(value, "other_mask"))


def _missing_value(exc: OSError) -> bool:
    code = getattr(exc, "winerror", None)
    return code == 2 if code is not None else isinstance(exc, FileNotFoundError)


def _read_registry(reg) -> IPv6PolicySnapshot:
    # Exactly one fixed local query; an unexpected native value may be
    # allocated by QueryValueEx before type checking. Never expose that value.
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, _KEY, 0, reg.KEY_QUERY_VALUE) as key:
            try:
                record = reg.QueryValueEx(key, _VALUE)
            except OSError as exc:
                result = IPv6PolicySnapshot("absent") if _missing_value(exc) else IPv6PolicySnapshot()
            else:
                result = _classify(record, reg.REG_DWORD)
        # Only report absence/observation after the handle context closed.
        return result
    except Exception:
        return IPv6PolicySnapshot()


def _read_local() -> IPv6PolicySnapshot:
    if sys.platform != "win32":
        return IPv6PolicySnapshot()
    try:
        import winreg
        return _read_registry(winreg)
    except Exception:
        return IPv6PolicySnapshot()


def read_ipv6_global_policy() -> IPv6PolicySnapshot:
    # Bound waiting, not native call duration. Retain the slot until the
    # actual worker has returned from the read and closed the handle.
    if sys.platform != "win32" or not _SLOT.acquire(blocking=False):
        return IPv6PolicySnapshot()
    try:
        output = Queue(maxsize=1)

        def worker() -> None:
            result = IPv6PolicySnapshot()
            try:
                observed = _read_local()
                if valid_result(observed):
                    result = observed
            except Exception:
                pass
            finally:
                try:
                    output.put_nowait(result)
                finally:
                    _SLOT.release()

        Thread(target=worker, daemon=True, name="lanpulse-ipv6-global-policy").start()
    except Exception:
        _SLOT.release()
        return IPv6PolicySnapshot()
    try:
        return output.get(timeout=_WAIT_SECONDS)
    except Exception:
        return IPv6PolicySnapshot()


def read_owned_ipv6_policy(*, owner: object) -> IPv6PolicyReadResult:
    return IPv6PolicyReadResult(owner, read_ipv6_global_policy())


def status_key(value: IPv6PolicySnapshot) -> str:
    if not valid_result(value):
        return "malformed"
    return value.state if value.state in ("malformed", "unavailable") else "result"


def display_lines(value: IPv6PolicySnapshot) -> list[str]:
    if not valid_result(value):
        value = IPv6PolicySnapshot("malformed")
    return [t("ipv6_global_policy.row", state=t("ipv6_global_policy.state." + value.state)),
            t("ipv6_global_policy.caution")]
