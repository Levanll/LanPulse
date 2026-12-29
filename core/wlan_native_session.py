"""Shared isolated fixed WLAN child admission; no provider call here.

Only feature-specific fixed scripts may use this private gate. A successful
zero-exit drain is the only receipt that allows a future native attempt after launch.
"""
from __future__ import annotations

import ctypes
import os
import re
import struct
import subprocess
import sysconfig
import threading
from typing import Callable, TypeVar

from . import platform_win as pw

_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.ASCII)
_ZERO = "00000000-0000-0000-0000-000000000000"
_TIMEOUT = 5.0
_KILL_WAIT = 1.0


def valid_guid(value: object) -> bool:
    """Canonical lowercase D form only, not zero; no trimming or coercion."""
    return type(value) is str and _GUID.fullmatch(value) is not None and value != _ZERO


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


# No overlapping native attempts across radio, PHY capability and AutoConfig, including
# while timeout cleanup is in flight.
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


_T = TypeVar("_T")


def _read_fixed_child(*, feature: str, interface_guid: object,
                      on_state: Callable[[str], _T],
                      on_output: Callable[[object], _T]) -> _T:
    """Private admission for the three fixed WLAN observation scripts only.

    The result callback owns the feature's closed schema; raw subprocess
    output does not leave that callback or enter the common launch state.
    """
    global _SEALED
    if type(feature) is not str or feature not in ("radio", "phy_capability", "autoconfig"):
        return on_state("incompatible")
    if not valid_guid(interface_guid):
        return on_state("invalid_input")
    try:
        if not _supported_process():
            return on_state("incompatible")
    except Exception:
        return on_state("incompatible")
    if not _LOCK.acquire(blocking=False):
        return on_state("busy")
    process = None
    uncertain = False
    try:
        if _SEALED:
            return on_state("session_blocked")
        exe = _system_powershell()
        if not exe:
            return on_state("incompatible")
        # Fixed internal feature dispatch, no caller-supplied command. Deferred
        # imports avoid a cycle while the feature modules import this gate.
        if feature == "radio":
            from .wlan_radio_status import _READ_PS as script
        elif feature == "phy_capability":
            from .wlan_phy_capability import _READ_PS as script
        else:
            from .wlan_autoconfig import _READ_PS as script
        # Once construction is attempted, even an exception class alone does
        # not prove the child was never created. Seal on any uncertain exit.
        uncertain = True
        process = subprocess.Popen(
            [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=pw.CREATE_NO_WINDOW,
        )
        try:
            # Exactly 37 ASCII bytes, well below the redirected pipe capacity.
            output, _ = process.communicate((interface_guid + "\n").encode("ascii"), timeout=_TIMEOUT)
        except subprocess.TimeoutExpired:
            _abandon(process)
            return on_state("timeout")
        code = process.returncode
        if type(code) is not int or code != 0:
            _abandon(process)
            return on_state("unavailable")
        uncertain = False  # A successful drain and exact zero exit are known.
        return on_output(output)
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
            return on_state("unavailable")
        raise
    finally:
        _LOCK.release()
