"""Synthetic native ABI/Qt acceptance, never call the real Windows provider."""
from __future__ import annotations

import ctypes as ct
import socket
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import portal_hint as ph
from core.portal_hint import PortalHint as R


@pytest.mark.parametrize("level,expected", [
    (0, R.UNKNOWN), (1, R.NONE), (2, R.LOCAL), (3, R.INTERNET),
    (4, R.CONSTRAINED), (5, R.HIDDEN), (-1, R.UNAVAILABLE), (42, R.UNAVAILABLE),
])
def test_native_abi_and_status(monkeypatch, level, expected):
    assert ct.sizeof(ph.ConnectivityHint) == 12
    assert [getattr(ph.ConnectivityHint, name).offset for name, _ in ph.ConnectivityHint._fields_] == [0,4,8,9,10]
    monkeypatch.setattr(ph.sys, "platform", "win32")
    monkeypatch.setattr(ph.sys, "getwindowsversion", lambda: SimpleNamespace(build=19041), raising=False)

    def fill(ptr):
        hint = ct.cast(ptr, ct.POINTER(ph.ConnectivityHint)).contents
        hint.ConnectivityLevel = level
        hint.ConnectivityCost = 5
        hint.Roaming = 1
        return 0

    fn = Mock(side_effect=fill)
    loader = Mock(return_value=SimpleNamespace(GetNetworkConnectivityHint=fn))
    monkeypatch.setattr(ph.ct, "WinDLL", loader, raising=False)
    assert ph.native_hint() is expected
    loader.assert_called_once_with("iphlpapi.dll", winmode=0x800)
    assert fn.argtypes == [ct.POINTER(ph.ConnectivityHint)]
    assert fn.restype is ct.c_uint32
    fn.side_effect = lambda ptr: (fill(ptr), 5)[1]
    assert ph.native_hint() is R.UNAVAILABLE


def test_unsupported_and_failed(monkeypatch):
    loader = Mock(side_effect=AssertionError("must not load"))
    monkeypatch.setattr(ph.ct, "WinDLL", loader, raising=False)
    monkeypatch.setattr(ph.sys, "platform", "linux")
    assert ph.native_hint() is R.UNSUPPORTED
    monkeypatch.setattr(ph.sys, "platform", "win32")
    monkeypatch.setattr(ph.sys, "getwindowsversion", lambda: SimpleNamespace(build=18363), raising=False)
    assert ph.native_hint() is R.UNSUPPORTED
    loader.assert_not_called()
    monkeypatch.setattr(ph.sys, "getwindowsversion", lambda: SimpleNamespace(build=19041))
    loader.side_effect = None
    loader.return_value = SimpleNamespace()
    assert ph.native_hint() is R.UNSUPPORTED
    loader.side_effect = OSError("private sentinel")
    assert ph.native_hint() is R.UNAVAILABLE


def test_timeout_cancel_and_native_slot(monkeypatch):
    monkeypatch.setattr(ph, "_WAIT_SECONDS", .15)
    entered, release = Event(), Event()
    result = []

    def block():
        entered.set()
        assert release.wait(5)
        return R.CONSTRAINED

    native = Mock(side_effect=block)
    try:
        assert ph.read_hint(Event(), provider=native) is R.TIMEOUT
        assert entered.is_set()
        other = Mock(return_value=R.INTERNET)
        assert ph.read_hint(Event(), provider=other) is R.BUSY
        other.assert_not_called()
        release.set()
        assert ph._SLOT.acquire(timeout=2)
        ph._SLOT.release()
        assert ph.read_hint(Event(), provider=other) is R.INTERNET

        release.clear()
        entered.clear()
        monkeypatch.setattr(ph, "_WAIT_SECONDS", 3)
        cancel = Event()
        caller = Thread(target=lambda: result.append(ph.read_hint(cancel, provider=native)), daemon=True)
        caller.start()
        assert entered.wait(3)
        cancel.set()
        caller.join(2)
        assert result == [R.CANCELLED]
        assert ph.read_hint(Event(), provider=other) is R.BUSY
        assert ph.read_hint(cancel, provider=other) is R.CANCELLED
        release.set()
        assert ph._SLOT.acquire(timeout=2)
        ph._SLOT.release()
        assert ph.read_hint(Event(), provider=lambda: object()) is R.UNAVAILABLE
    finally:
        release.set()
        if ph._SLOT.acquire(timeout=2):
            ph._SLOT.release()


def test_ui_explicit_and_transient():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from app import i18n_en, i18n_zh
    from app.ui.pages.scenario import ScenarioPage
    from core import i18n
    app = QApplication.instance() or QApplication(["portal-test", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    sentinel = object()
    page = ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(1100, 760)
        page.show()
        app.processEvents()
        start, stop = QSignalSpy(page.portal_hint_requested), QSignalSpy(page.portal_hint_stop_requested)
        page.retranslate()
        assert start.count() == stop.count() == 0
        assert page.portal_hint_result.isHidden() and not page.btn_portal_hint_stop.isEnabled()
        page.destination_input.setText("example.com")
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_portal_hint)
        QTest.mouseClick(page.btn_portal_hint, Qt.MouseButton.LeftButton)
        assert start.count() == 1
        page.begin_portal_hint()
        assert not page.btn_portal_hint.isEnabled() and page.btn_portal_hint_stop.isEnabled()
        QTest.mouseClick(page.btn_portal_hint_stop, Qt.MouseButton.LeftButton)
        assert stop.count() == 1
        page.stop_portal_hint()
        assert not page.btn_portal_hint.isEnabled() and not page.btn_portal_hint_stop.isEnabled()
        for value in R:
            page.finish_portal_hint(value)
            assert page.btn_portal_hint.isEnabled() and not page.btn_portal_hint_stop.isEnabled()
            for lang in ("en","zh"):
                i18n.set_language(lang)
                page.retranslate()
                assert page.portal_hint_result.text() == i18n.t("portal_hint." + value.value)
                assert i18n.t("portal_hint.caution") in page.portal_hint.text()
        page.finish_portal_hint(None)
        assert page.portal_hint_result.isHidden()
        assert page.destination_input.text() == "example.com"
        assert page.btn_destination.isEnabled()
        assert page.state.report is sentinel
        assert start.count() == stop.count() == 1
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def test_main_window_local_hint_cancel_close(tmp_path, monkeypatch):
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from core import platform_win as pw
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["portal-main", "-platform", "offscreen"])
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    socket_mock = Mock(side_effect=AssertionError("no socket allowed"))
    resolver = Mock(side_effect=AssertionError("no DNS allowed"))
    monkeypatch.setattr(socket, "socket", socket_mock)
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    entered, release, returned = Event(), Event(), Event()

    def provider():
        entered.set()
        try:
            assert release.wait(5)
            return R.CONSTRAINED
        finally:
            returned.set()

    native = Mock(side_effect=provider)
    monkeypatch.setattr(ph, "native_hint", native)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False,
    })
    state = state_mod.AppState(settings=prefs)
    window = mw.MainWindow(state, settings=prefs)
    page = window.scenario_page
    window.show()
    window.switch_page(window.PAGE_SCENARIO)
    finished = QSignalSpy(window._runner.finished)
    cancelled = QSignalSpy(window._runner.cancelled)
    try:
        native.assert_not_called()
        page.btn_portal_hint.click()
        assert entered.wait(5)
        assert window._runner.busy and window._pending_kind == "portal_hint"
        window._on_observation_requested()
        window._on_destination_requested("example.com")
        assert window._pending_kind == "portal_hint"
        page.btn_portal_hint_stop.click()
        assert window._runner.wait(1000)
        app.processEvents()
        assert finished.count() == 1
        assert page._portal_hint_result is R.CANCELLED
        assert not page.btn_destination.isEnabled()
        assert ph.read_hint(Event(), provider=Mock()) is R.BUSY
        release.set()
        assert returned.wait(5)
        assert ph._SLOT.acquire(timeout=1)
        ph._SLOT.release()
        # A fresh explicit read after the cancelled native call really ended.
        entered.clear()
        returned.clear()
        page.btn_portal_hint.click()
        assert entered.wait(5) and returned.wait(5)
        assert window._runner.wait(1000)
        app.processEvents()
        assert finished.count() == 2
        assert page._portal_hint_result is R.CONSTRAINED
        assert ph._SLOT.acquire(timeout=1)
        ph._SLOT.release()

        # Closing after a native result but before delivery discards it.
        entered.clear()
        release.clear()
        returned.clear()
        page.btn_portal_hint.click()
        assert entered.wait(5)
        release.set()
        assert returned.wait(5)
        assert window._runner.wait(1000) and window._runner.busy
        assert not window.close()
        app.processEvents()
        assert cancelled.count() == 1 and finished.count() == 2
        assert page.portal_hint_result.isHidden() and not window.isVisible()
        assert state.report is None and native.call_count == 3
        assert prefs.get_bool("allow_network_probe") is False
        resolver.assert_not_called()
        socket_mock.assert_not_called()
        assert not any(call.kwargs.get("target") == "portal_hint" for call in audit.call_args_list)
    finally:
        release.set()
        window._runner.wait()
        app.processEvents()
        window.close()
        window.deleteLater()
        app.processEvents()
