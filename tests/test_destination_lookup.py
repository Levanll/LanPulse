"""All resolver calls are fake; this feature has no TCP/HTTP path."""
from threading import Event
from time import monotonic
from unittest.mock import Mock
from types import SimpleNamespace
import socket

import pytest

from core import destination_lookup as lookup

R = lookup.LookupResult
_MAX_HOSTNAME = ".".join(["a" * 63] * 3 + ["b" * 61])
_TOO_LONG_HOSTNAME = ".".join(["a" * 63] * 4)


@pytest.mark.parametrize("value", [
    "", "localhost", "foo.local", "a.home.arpa", "foo.onion", "foo.internal",
    "foo.invalid", "foo.test", "foo.alt", "foo.example", "1.2.3.4",
    "0x7f.0x1", "0x7f.0x0.0x0.0x1", "0177.0.0.1", "::1", "[::1]",
    "https://example.com", "example.com/a", "user@example.com",
    "example.com:443", "example.com?", "example.com#x", "example.com ",
    " example.com", "example.com\n", "foo..com", "foo.com..", "-foo.com",
    "foo-.com", "_foo.com", "例子.com", "foo.123", "a" * 64 + ".com",
    _TOO_LONG_HOSTNAME, None,
])
def test_invalid_no_resolution(value):
    resolver = Mock(side_effect=AssertionError("must not resolve"))
    assert lookup.normalize_hostname(value) is None
    assert lookup.lookup_hostname(value, Event(), resolver=resolver) is R.UNAVAILABLE
    resolver.assert_not_called()


@pytest.mark.parametrize(("raw", "canonical"), [
    ("ExAmPlE.COM.", "example.com"), ("xn--fiqs8s.example.com", "xn--fiqs8s.example.com"),
    (_MAX_HOSTNAME, _MAX_HOSTNAME),
])
def test_normalize_valid(raw, canonical):
    assert lookup.normalize_hostname(raw) == canonical


def ipv4(ip):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))


def ipv6(ip, scope=0):
    return (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, 0, 0, scope))


@pytest.mark.parametrize("case", [
    'ipv4_duplicate', 'ipv6', 'both', 'mixed', 'loopback',
    'multicast', 'cgnat', 'unspecified', 'ipv6_loopback', 'mapped',
    'scoped', 'empty_list', 'empty_string', 'dict', 'none',
    'wrong_family', 'bad_sockaddr',
])
def test_typed_outcomes_only(case, monkeypatch):
    cases = {
        'ipv4_duplicate': ([ipv4("8.8.8.8"), ipv4("8.8.8.8")], R.IPV4),
        'ipv6': ([ipv6("2001:4860:4860::8888")], R.IPV6),
        'both': ([ipv4("8.8.8.8"), ipv6("2001:4860:4860::8888")], R.BOTH),
        'mixed': ([ipv4("8.8.8.8"), ipv4("192.168.0.1")], R.NONPUBLIC),
        'loopback': ([ipv4("127.0.0.1")], R.NONPUBLIC),
        'multicast': ([ipv4("224.0.0.1")], R.NONPUBLIC),
        'cgnat': ([ipv4("100.64.0.1")], R.NONPUBLIC),
        'unspecified': ([ipv4("0.0.0.0")], R.NONPUBLIC),
        'ipv6_loopback': ([ipv6("::1")], R.NONPUBLIC),
        'mapped': ([ipv6("::ffff:8.8.8.8")], R.NONPUBLIC),
        'scoped': ([ipv6("fe80::1", 1)], R.NONPUBLIC),
        'empty_list': ([], R.NO_ADDRESS),
        'empty_string': ("", R.UNAVAILABLE),
        'dict': ({}, R.UNAVAILABLE),
        'none': (None, R.UNAVAILABLE),
        'wrong_family': ([ipv4("2001:db8::1")], R.UNAVAILABLE),
        'bad_sockaddr': ([(socket.AF_INET, socket.SOCK_STREAM, 6, "", "bad")], R.UNAVAILABLE),
    }
    rows, expected = cases[case]
    prohibited = Mock(side_effect=AssertionError("no actual socket or resolver"))
    monkeypatch.setattr(socket, "socket", prohibited)
    monkeypatch.setattr(socket, "getaddrinfo", prohibited)
    resolver = Mock(return_value=rows)
    assert lookup.lookup_hostname("EXAMPLE.COM.", Event(), resolver=resolver) is expected
    resolver.assert_called_once_with("example.com.", None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    prohibited.assert_not_called()


@pytest.mark.parametrize("case", [
    'noname', 'again', 'no_errno', 'generic',
])
def test_errors_are_static(case, caplog):
    cases = {
        'noname': (socket.gaierror(socket.EAI_NONAME, "private sentinel"), R.NO_ADDRESS),
        'again': (socket.gaierror(socket.EAI_AGAIN, "private sentinel"), R.UNAVAILABLE),
        'no_errno': (socket.gaierror("private sentinel"), R.UNAVAILABLE),
        'generic': (RuntimeError("private sentinel"), R.UNAVAILABLE),
    }
    exc, expected = cases[case]
    assert lookup.lookup_hostname("example.com", Event(),
                                  resolver=Mock(side_effect=exc)) is expected
    assert "private sentinel" not in caplog.text


def test_cancel_before_dispatch():
    cancel = Event()
    cancel.set()
    resolver = Mock()
    assert lookup.lookup_hostname("example.com", cancel, resolver=resolver) is R.CANCELLED
    resolver.assert_not_called()


def test_hung_thread_retains_slot_until_native_returns(monkeypatch):
    import threading
    monkeypatch.setattr(lookup, "_LOOKUP_SECONDS", 0.08)
    entered, release, returned = Event(), Event(), Event()
    actual_thread = threading.Thread

    def fake_thread(*args, **kwargs):
        target = kwargs["target"]

        def track():
            try:
                target()
            finally:
                returned.set()

        return actual_thread(target=track, daemon=True, name=kwargs["name"])

    monkeypatch.setattr(lookup, "Thread", fake_thread)
    def slow(*args):
        entered.set()
        assert release.wait(5)
        return [ipv4("8.8.8.8")]

    try:
        start = monotonic()
        assert lookup.lookup_hostname("example.com", Event(), resolver=slow) is R.TIMEOUT
        assert entered.is_set() and monotonic() - start < 1
        another = Mock()
        assert lookup.lookup_hostname("second.com", Event(), resolver=another) is R.BUSY
        another.assert_not_called()
    finally:
        release.set()
        assert returned.wait(5)
    assert lookup.lookup_hostname("second.com", Event(),
                                  resolver=Mock(return_value=[])) is R.NO_ADDRESS


def test_thread_start_failure_releases_slot(monkeypatch):
    fail = Mock()
    fail.return_value.start.side_effect = RuntimeError("private sentinel")
    with monkeypatch.context() as patch:
        patch.setattr(lookup, "Thread", fail)
        assert lookup.lookup_hostname("example.com", Event(), resolver=Mock()) is R.UNAVAILABLE
    assert lookup.lookup_hostname("example.com", Event(),
                                  resolver=Mock(return_value=[])) is R.NO_ADDRESS


def test_cancel_pending_discards_result_and_retains_slot(monkeypatch):
    import threading
    cancel, entered, release, returned = Event(), Event(), Event(), Event()
    actual_thread = threading.Thread

    def fake_thread(*args, **kwargs):
        target = kwargs["target"]

        def track():
            try:
                target()
            finally:
                returned.set()
        return actual_thread(target=track, daemon=True)

    monkeypatch.setattr(lookup, "Thread", fake_thread)
    def slow(*args):
        entered.set()
        assert release.wait(5)
        return [ipv4("8.8.8.8")]
    outcomes = []
    caller = actual_thread(target=lambda: outcomes.append(
        lookup.lookup_hostname("example.com", cancel, resolver=slow)), daemon=True)
    caller.start()
    try:
        assert entered.wait(5)
        cancel.set()
        caller.join(1)
        assert outcomes == [R.CANCELLED]
        assert lookup.lookup_hostname("second.com", Event(), resolver=Mock()) is R.BUSY
    finally:
        release.set()
        assert returned.wait(5)


def test_main_window_admission_cancel_and_sanitization():
    from app.ui import main_window as mw
    page, runner, settings = Mock(), Mock(busy=False), Mock()
    prefs = {"allow_network_probe": False, "check_updates": False}
    settings.get_bool.side_effect = prefs.__getitem__
    runner.run.return_value = True
    sentinel = object()
    window = SimpleNamespace(_closing=False, _runner=runner, _pending_kind="",
                             _destination_cancel=None, settings=settings,
                             scenario_page=page, state=SimpleNamespace(report=sentinel),
                             toast=Mock(), pt=Mock(), update_bar=Mock(),
                             _flush_pending_update_check=Mock())
    mw.MainWindow._on_destination_requested(window, "example.com")
    runner.run.assert_not_called()
    prefs["allow_network_probe"] = True
    mw.MainWindow._on_destination_requested(window, "https://example.com")
    runner.run.assert_not_called()
    runner.busy = True
    window._pending_kind = "repair"
    mw.MainWindow._on_destination_requested(window, "example.com")
    assert window._pending_kind == "repair"
    runner.run.assert_not_called()
    runner.busy = False
    mw.MainWindow._on_destination_requested(window, "Example.COM.")
    cancel = window._destination_cancel
    runner.run.assert_called_once_with(mw.lookup_hostname, hostname="example.com", cancel=cancel)
    prefs["allow_network_probe"] = False
    mw.MainWindow._on_setting_changed(window, "allow_network_probe")
    assert cancel.is_set()
    runner.cancel.assert_called_once_with()
    prefs["allow_network_probe"] = True
    mw.MainWindow._dispatch_task_done(window, R.BOTH)
    page.finish_destination.assert_called_with(None)
    mw.MainWindow._on_destination_requested(window, "example.com")
    mw.MainWindow._dispatch_task_failed(window, "private sentinel")
    page.finish_destination.assert_called_with(R.UNAVAILABLE)
    mw.MainWindow._on_destination_requested(window, "example.com")
    mw.MainWindow._dispatch_task_done(window, R.BOTH)
    page.finish_destination.assert_called_with(R.BOTH)
    mw.MainWindow._on_destination_requested(window, "example.com")
    window._closing = True
    mw.MainWindow._dispatch_task_done(window, R.IPV4)
    page.finish_destination.assert_called_with(None)
    assert window.state.report is sentinel


def test_ui_explicit_and_transient():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from app import i18n_en, i18n_zh
    from app.ui.pages.scenario import ScenarioPage
    from core import i18n
    app = QApplication.instance() or QApplication(["destination-test", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    sentinel = object()
    page = ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(1100, 760)
        page.show()
        app.processEvents()
        spy = QSignalSpy(page.destination_requested)
        page.destination_input.setText("example.com")
        QTest.keyClick(page.destination_input, Qt.Key.Key_Return)
        page.retranslate()
        assert spy.count() == 0
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_destination)
        QTest.mouseClick(page.btn_destination, Qt.MouseButton.LeftButton)
        assert spy.count() == 1
        page.begin_destination()
        assert not page.destination_input.isEnabled() and not page.btn_destination.isEnabled()
        page.finish_destination(R.IPV4)
        for language in ("en", "zh"):
            i18n.set_language(language)
            page.retranslate()
            assert page.destination_result.text() == i18n.t("destination.ipv4")
        page.destination_input.setText("second.com")
        assert page.destination_result.isHidden()
        page.begin_destination()
        page.destination_input.setText("changed.com")
        page.finish_destination(R.BOTH)
        assert page.destination_result.isHidden()
        page.begin_destination()
        page.set_destination_allowed(False)
        page.finish_destination(R.BOTH)
        assert not page.btn_destination.isEnabled()
        assert page.destination_result.text() == i18n.t("destination.disabled")
        page.set_destination_allowed(True)
        assert page.destination_result.isHidden() and page.btn_destination.isEnabled()
        assert spy.count() == 1 and page.state.report is sentinel
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def test_real_main_window_settings_cancel_and_close(tmp_path, monkeypatch):
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from core import platform_win as pw
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["destination-main", "-platform", "offscreen"])
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(socket, "socket", Mock(side_effect=AssertionError("no socket allowed")))
    entered, release, returned = Event(), Event(), Event()
    def resolve(*args):
        entered.set()
        try:
            assert release.wait(5)
            return [ipv4("8.8.8.8")]
        finally:
            returned.set()
    resolver = Mock(side_effect=resolve)
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": True, "check_updates": False,
    })
    state = state_mod.AppState(settings=prefs)
    window = mw.MainWindow(state, settings=prefs)
    page = window.scenario_page
    window.show()
    window.switch_page(window.PAGE_SCENARIO)
    cancelled = QSignalSpy(window._runner.cancelled)
    finished = QSignalSpy(window._runner.finished)
    try:
        page.destination_input.setText("example.com")
        page.btn_destination.click()
        assert entered.wait(5)
        assert window._runner.busy and not page.btn_destination.isEnabled()
        prefs.set("allow_network_probe", False)
        window._on_setting_changed("allow_network_probe")
        assert window._runner.wait(1000)
        app.processEvents()
        assert cancelled.count() == 1 and finished.count() == 0
        assert not page.btn_destination.isEnabled() and state.report is None
        prefs.set("allow_network_probe", True)
        window._on_setting_changed("allow_network_probe")
        assert page.btn_destination.isEnabled() and page.destination_result.isHidden()
        release.set()
        assert returned.wait(5)
        # Wait for the fake native resolver's lock to release after its return.
        assert lookup._SLOT.acquire(timeout=1)
        lookup._SLOT.release()
        resolver.reset_mock()
        entered.clear()
        release.clear()
        returned.clear()
        page.destination_input.setText("second.com")
        page.btn_destination.click()
        assert entered.wait(5)
        release.set()
        assert returned.wait(5)
        # Work has returned but its Qt result signal has not been dispatched yet.
        assert window._runner.wait(1000)
        assert window._runner.busy
        assert not window.close()
        app.processEvents()
        assert cancelled.count() == 2 and finished.count() == 0
        assert not window.isVisible() and page.destination_result.isHidden()
        assert state.report is None
        resolver.assert_called_once_with("second.com.", None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        assert not any(call.kwargs.get("target") == "destination" for call in audit.call_args_list)
    finally:
        release.set()
        window._runner.wait()
        app.processEvents()
        window.close()
        window.deleteLater()
        app.processEvents()
