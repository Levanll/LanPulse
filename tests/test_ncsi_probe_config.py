"""Strict synthetic NCSI registry ABI projection and worker admission.

No actual registry/API/provider call, network, device read or write.
"""
from __future__ import annotations

import ctypes
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import ncsi_probe_config as svc


_LOCAL = r"SYSTEM\CurrentControlSet\Services\NlaSvc\Parameters\Internet"
_POLICY = r"SOFTWARE\Policies\Microsoft\Windows\NetworkConnectivityStatusIndicator"
_EXPECTED = ((_LOCAL, "EnableActiveProbing"),
             (_POLICY, "NoActiveProbe"),
             (_POLICY, "DisablePassivePolling"))
_EMPTY = ("unavailable",) * 3


def _write(pointer, value):
    ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32)).contents.value = value


def _get(pointer):
    return ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32)).contents.value


def _fake(rows, calls):
    def get(handle, key, name, flags, kind, data, size):
        assert type(handle) is ctypes.c_void_p
        # The fixed, sign-extended predefined handle on native x64.
        assert handle.value == 0xffffffff80000002
        assert flags == 0x30010010 and type(flags) is int
        assert _get(kind) == _get(data) == 0xffffffff and _get(size) == 4
        calls.append((key, name))
        row = rows.pop(0)
        if isinstance(row, BaseException):
            raise row
        status, kind_value, size_value, data_value = row
        _write(kind, kind_value)
        _write(size, size_value)
        _write(data, data_value)
        return status
    return get


def test_closed_ncsi_snapshot_and_no_effective_policy_inference():
    assert svc.valid_result(svc.NcsiProbeSnapshot())
    for cell in ("explicit_zero", "explicit_one", "absent", "other_dword",
                 "malformed", "access_denied", "unavailable"):
        for i in range(3):
            cells = list(_EMPTY)
            cells[i] = cell
            assert svc.valid_result(svc.NcsiProbeSnapshot("observed", tuple(cells)))
    for state in ("unavailable", "busy", "timeout", "incompatible", "session_blocked"):
        assert svc.valid_result(svc.NcsiProbeSnapshot(state))
        assert not svc.valid_result(svc.NcsiProbeSnapshot(state, ("explicit_one",) + _EMPTY[1:]))
    class Text(str):
        pass
    class Tuple(tuple):
        pass
    class Snapshot(svc.NcsiProbeSnapshot):
        pass
    for value in (None, True, 1, {}, Snapshot(), svc.NcsiProbeSnapshot("raw"),
                  svc.NcsiProbeSnapshot(Text("observed"), _EMPTY),
                  svc.NcsiProbeSnapshot("observed", Tuple(_EMPTY)),
                  svc.NcsiProbeSnapshot("observed", list(_EMPTY)),
                  svc.NcsiProbeSnapshot("observed", _EMPTY[:2]),
                  svc.NcsiProbeSnapshot("observed", _EMPTY + ("unavailable",)),
                  svc.NcsiProbeSnapshot("observed", (True,) + _EMPTY[1:]),
                  svc.NcsiProbeSnapshot("observed", (0,) + _EMPTY[1:]),
                  svc.NcsiProbeSnapshot("observed", (Text("absent"),) + _EMPTY[1:]),
                  svc.NcsiProbeSnapshot("observed", ("PRIVATE",) + _EMPTY[1:])):
        assert not svc.valid_result(value)
    # Local active on + policy active disable + passive policy absent are
    # independent configured values, not a derived effective decision.
    value = svc.NcsiProbeSnapshot("observed", ("explicit_one", "explicit_one", "absent"))
    assert svc.valid_result(value)
    assert tuple(vars(value)) == ("state", "cells")


def test_fixed_native_binding_and_x64_guard_without_provider():
    fake_sys = SimpleNamespace(platform="win32")
    fake_struct = SimpleNamespace(calcsize=Mock(return_value=8))
    fake_sysconfig = SimpleNamespace(get_platform=Mock(return_value="win-amd64"))
    with patch.object(svc, "sys", fake_sys), patch.object(svc, "struct", fake_struct), \
         patch.object(svc, "sysconfig", fake_sysconfig), patch.object(svc.ctypes, "sizeof", return_value=2):
        assert svc._supported_process()
        fake_struct.calcsize.assert_called_once_with("P")
        fake_sysconfig.get_platform.assert_called_once_with()
        fake_sysconfig.get_platform.return_value = "win-arm64"
        assert not svc._supported_process()
        fake_sysconfig.get_platform.return_value = "win-amd64"
        fake_struct.calcsize.return_value = 4
        assert not svc._supported_process()
        fake_struct.calcsize.return_value = 8
        fake_sys.platform = "linux"
        assert not svc._supported_process()
        fake_sys.platform = "win32"
        with patch.object(svc.ctypes, "sizeof", return_value=4):
            assert not svc._supported_process()
    # On actual Windows formal CI the ctypes sizes are real, no API is used.
    assert ctypes.sizeof(ctypes.c_uint32) == ctypes.sizeof(ctypes.c_int32) == 4
    if svc.sys.platform == "win32":
        assert ctypes.sizeof(ctypes.c_wchar) == 2
        assert ctypes.sizeof(ctypes.c_void_p) == 8
    get = Mock()
    library = SimpleNamespace(RegGetValueW=get)
    with patch.object(svc.ctypes, "WinDLL", return_value=library, create=True) as load:
        bound = svc._bind_getter()
        assert bound == (library, get)
        load.assert_called_once_with("advapi32.dll", winmode=0x00000800)
        p32 = ctypes.POINTER(ctypes.c_uint32)
        assert get.argtypes == (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                ctypes.c_uint32, p32, ctypes.c_void_p, p32)
        assert get.restype is ctypes.c_int32
        get.assert_not_called()
    with patch.object(svc, "_supported_process", return_value=False), \
         patch.object(svc, "_bind_getter") as bind:
        assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("incompatible")
        bind.assert_not_called()
    with patch.object(svc, "_supported_process", side_effect=RuntimeError("PRIVATE")), \
         patch.object(svc, "_bind_getter") as bind:
        assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("incompatible")
        bind.assert_not_called()


def test_exact_three_fixed_reads_four_bytes_and_closed_error_states():
    calls = []
    rows = [(0, 4, 4, 0), (0, 4, 4, 1), (0, 4, 4, 0xfedcba98)]
    value = svc._capture_fixed(_fake(rows, calls), threading.Event())
    assert value == svc.NcsiProbeSnapshot("observed", ("explicit_zero", "explicit_one", "other_dword"))
    assert calls == list(_EXPECTED) and not rows and svc.valid_result(value)
    assert "4275878552" not in repr(value) and "fedcba98" not in repr(value)
    for row, expected in (
        ((2, 4, 4, 1), "absent"),
        ((5, 4, 4, 1), "access_denied"),
        ((234, 4, 0xffffffff, 1), "malformed"),
        ((1630, 4, 4, 1), "malformed"),
        ((3, 4, 4, 1), "unavailable"),  # not exact FILE_NOT_FOUND
        ((87, 4, 4, 1), "unavailable"),
        ((-1, 4, 4, 0), "unavailable"),
        ((False, 4, 4, 0), "unavailable"),
        ((None, 4, 4, 0), "unavailable"),
        ((0, 3, 4, 1), "malformed"),  # REG_BINARY is not DWORD
        ((0, 1, 4, 1), "malformed"),
        ((0, 4, 0, 1), "malformed"),
        ((0, 4, 3, 1), "malformed"),
        ((0, 4, 5, 1), "malformed"),
        ((0, 4, 0xffffffff, 1), "malformed"),
        ((0, 4, 4, 0xffffffff), "other_dword"),
        (RuntimeError("PRIVATE"), "unavailable"),
    ):
        for field in range(3):
            rows = [row]; calls = []
            assert svc._query_fixed(_fake(rows, calls), field) == expected
            assert calls == [_EXPECTED[field]] and not rows
    get = Mock()
    for bad in (None, False, True, -1, 3, 4, "0", "PRIVATE"):
        assert svc._query_fixed(get, bad) == "unavailable"
    get.assert_not_called()
    # Distinct independent failures continue the exact three reads, without
    # exposing or using failed response fields or inferring effective state.
    calls = []
    rows = [(2, 4, 4, 1), RuntimeError("PRIVATE"), (5, 4, 4, 1)]
    assert svc._capture_fixed(_fake(rows, calls), threading.Event()) == svc.NcsiProbeSnapshot(
        "observed", ("absent", "unavailable", "access_denied"))
    assert calls == list(_EXPECTED)
    abandon = threading.Event(); abandon.set()
    get = Mock()
    assert svc._capture_fixed(get, abandon) == svc.NcsiProbeSnapshot("timeout")
    get.assert_not_called()
    with patch.object(svc, "_bind_getter", side_effect=RuntimeError("PRIVATE")) as bind:
        assert svc._read_local(threading.Event()) == svc.NcsiProbeSnapshot()
        bind.assert_called_once_with()
    with patch.object(svc, "_bind_getter") as bind:
        assert svc._read_local(abandon) == svc.NcsiProbeSnapshot("timeout")
        bind.assert_not_called()


def _wait_slot(slot):
    end = time.monotonic() + 4
    while time.monotonic() < end:
        if slot.acquire(blocking=False):
            slot.release()
            return
        time.sleep(0.005)
    raise AssertionError("worker did not drain")


def test_real_thread_timeout_keeps_slot_and_stops_next_read_then_drains():
    entered = threading.Event(); release = threading.Event()
    slot = threading.Lock(); sealed = threading.Event(); calls = []
    owner = object(); second = object()
    def blocked(*args):
        entered.set()
        assert release.wait(8)
        return _fake([(0, 4, 4, 1)], calls)(*args)
    fake_binding = Mock(return_value=(object(), blocked))
    with patch.object(svc, "_SLOT", slot), patch.object(svc, "_SEALED", sealed), \
         patch.object(svc, "_supported_process", return_value=True), \
         patch.object(svc, "_bind_getter", fake_binding), patch.object(svc, "_WAIT_SECONDS", 1.0):
        try:
            result = svc.read_owned_ncsi_probe_config(owner=owner)
            assert entered.wait(4)
            assert result.owner is owner and result.snapshot == svc.NcsiProbeSnapshot("timeout")
            assert slot.locked() and not sealed.is_set()
            assert svc.read_owned_ncsi_probe_config(owner=second) == svc.NcsiProbeReadResult(
                second, svc.NcsiProbeSnapshot("busy"))
            fake_binding.assert_called_once_with()
            assert not calls
        finally:
            release.set()
        _wait_slot(slot)
        # Only the pending first call returns. No second or third after the
        # timeout, and no late snapshot escapes into the next owner.
        assert calls == [_EXPECTED[0]] and not sealed.is_set()
        calls.clear()
        fake_binding.return_value = (object(), _fake([(0, 4, 4, 0), (2, 0, 0, 0),
                                                     (0, 4, 4, 1)], calls))
        with patch.object(svc, "_WAIT_SECONDS", 4):
            fresh = svc.read_owned_ncsi_probe_config(owner=second)
        assert fresh.owner is second and fresh.snapshot == svc.NcsiProbeSnapshot(
            "observed", ("explicit_zero", "absent", "explicit_one"))
        _wait_slot(slot)
        assert calls == list(_EXPECTED) and fake_binding.call_count == 2
        assert not sealed.is_set()


def test_uncertain_thread_start_latches_before_native_admission_and_construction_safe():
    slot = threading.Lock(); sealed = threading.Event()
    real_thread = threading.Thread
    started = []
    class StartedThenFailed:
        def __init__(self, **kwargs):
            self.actual = real_thread(**kwargs)
            started.append(self.actual)
        def start(self):
            self.actual.start()
            raise RuntimeError("PRIVATE")
    with patch.object(svc, "_SLOT", slot), patch.object(svc, "_SEALED", sealed), \
         patch.object(svc, "_supported_process", return_value=True), \
         patch.object(svc, "_read_local") as read:
        with patch.object(svc, "Thread", side_effect=RuntimeError("PRIVATE")) as construct:
            assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot()
            construct.assert_called_once()
            read.assert_not_called()
            assert not slot.locked() and not sealed.is_set()
            assert not svc.session_blocked()
        with patch.object(svc, "Thread", StartedThenFailed):
            assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("session_blocked")
        assert len(started) == 1
        started[0].join(4)
        assert not started[0].is_alive() and sealed.is_set() and not slot.locked()
        assert svc.session_blocked()
        read.assert_not_called()
        with patch.object(svc, "Thread") as construct:
            assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("session_blocked")
            construct.assert_not_called()
    # A start failure with no worker conservatively retains the slot and
    # seals this feature until the process ends; never release or retry it.
    slot = threading.Lock(); sealed = threading.Event()
    with patch.object(svc, "_SLOT", slot), patch.object(svc, "_SEALED", sealed), \
         patch.object(svc, "_supported_process", return_value=True), \
         patch.object(svc, "_read_local") as read:
        thread = Mock()
        thread.start.side_effect = RuntimeError("PRIVATE")
        with patch.object(svc, "Thread", return_value=thread) as construct:
            assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("session_blocked")
            assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot("session_blocked")
            construct.assert_called_once(); thread.start.assert_called_once()
        assert sealed.is_set() and slot.locked()
        read.assert_not_called()


def test_worker_failure_and_invalid_payload_no_raw_or_slot_retention():
    slot = threading.Lock(); sealed = threading.Event()
    with patch.object(svc, "_SLOT", slot), patch.object(svc, "_SEALED", sealed), \
         patch.object(svc, "_supported_process", return_value=True), \
         patch.object(svc, "_WAIT_SECONDS", 4):
        for bad in (RuntimeError("PRIVATE"), SystemExit("PRIVATE"), KeyboardInterrupt("PRIVATE")):
            with patch.object(svc, "_read_local", side_effect=bad):
                assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot()
                _wait_slot(slot)
        for bad in (None, "PRIVATE", svc.NcsiProbeSnapshot("observed", ("PRIVATE",) + _EMPTY[1:])):
            with patch.object(svc, "_read_local", return_value=bad):
                assert svc.read_ncsi_probe_config() == svc.NcsiProbeSnapshot()
                _wait_slot(slot)
        assert not sealed.is_set()
