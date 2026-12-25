"""Actual Qt geometry for the two responsive ScenarioPage button rows."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw


def _settle(app):
    from PySide6.QtTest import QTest
    for _ in range(5):
        app.processEvents()
        QTest.qWait(15)


def _size(top, app, width, height):
    top.resize(width, height)
    _settle(app)
    assert (top.width(), top.height()) == (width, height)


def _natural(button):
    return button.minimumSize().expandedTo(button.minimumSizeHint()).expandedTo(button.sizeHint())


def _rows(page):
    root = page.layout()
    nav_layout = root.itemAt(0).widget().layout()
    nav = nav_layout.itemAt(1).layout()
    panel = page.btn_adapter_counter.parentWidget()
    body = panel.layout()
    assert body is panel.body and body.itemAt(4).layout() is not None
    counter = body.itemAt(4).layout()
    return ((nav, (page.btn_jump_proxy, page.btn_jump_lan, page.btn_jump_dns)),
            (counter, (page.btn_adapter_counter, page.btn_adapter_counter_stop)))


def _fit(row, buttons):
    required = [_natural(button) for button in buttons]
    margins = row.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    assert row.count() == len(buttons)
    assert row.hasHeightForWidth()
    gap = row.spacing()
    width = row.geometry().width()
    assert row.minimumSize().width() == max(size.width() for size in required)
    assert row.sizeHint().width() == sum(size.width() for size in required) + gap * (len(buttons) - 1)
    horizontal = width >= sum(size.width() for size in required) + gap * (len(buttons) - 1)
    height = (max(size.height() for size in required) if horizontal else
              sum(size.height() for size in required) + gap * (len(buttons) - 1))
    assert row.heightForWidth(width) == row.minimumHeightForWidth(width) == height
    assert row.geometry().height() >= height
    for index, (button, natural) in enumerate(zip(buttons, required)):
        assert row.itemAt(index).widget() is button
        assert button.isVisible()
        assert button.width() >= natural.width() and button.height() >= natural.height()
        assert row.geometry().contains(button.geometry())
        if index:
            previous = buttons[index - 1]
            if horizontal:
                assert button.x() == previous.x() + previous.width() + gap
                assert abs(button.geometry().center().y() - previous.geometry().center().y()) <= 1
            else:
                assert button.x() == previous.x()
                assert button.y() == previous.y() + previous.height() + gap
        if not horizontal:
            assert button.width() == width
    return horizontal


def _reach(page, app, nav, counter):
    from PySide6.QtCore import QPoint
    # Navigation is outside the scrolling surface; all four corners must
    # remain directly reachable even when the inner content needs scrolling.
    for button in nav:
        for corner in (button.rect().topLeft(), button.rect().topRight(),
                       button.rect().bottomLeft(), button.rect().bottomRight()):
            assert page.rect().contains(button.mapTo(page, corner))
    scroll = page._scenario_scroll
    viewport = scroll.viewport()
    for button in counter:
        # On a genuinely narrower or enlarged viewport, each corner can
        # require its own horizontal scroll. Do not claim simultaneous fit.
        for corner in (button.rect().topLeft(), button.rect().topRight(),
                       button.rect().bottomLeft(), button.rect().bottomRight()):
            pt = button.mapTo(scroll.widget(), corner)
            scroll.ensureVisible(pt.x(), pt.y(), 2, 2)
            _settle(app)
            assert viewport.rect().contains(button.mapTo(viewport, corner))
        if button.width() <= viewport.width() and button.height() <= viewport.height():
            center = button.mapTo(scroll.widget(), QPoint(button.width() // 2, button.height() // 2))
            scroll.ensureVisible(center.x(), center.y(), (button.width() + 1) // 2, (button.height() + 1) // 2)
            _settle(app)
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().topLeft()))
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().bottomRight()))


def _sample(page, app, require_no_horizontal):
    (nav_row, nav), (counter_row, counter) = _rows(page)
    assert nav_row.spacing() == 6 and counter_row.spacing() == 12
    assert all(button.objectName() == "Ghost" and not button.autoDefault() for button in nav + counter)
    for button in nav:
        assert button.accessibleName() == button.text() and button.accessibleDescription()
    assert tuple(button.text() for button in counter) == (
        i18n.t("adapter_counter.start"), i18n.t("adapter_counter.stop"))
    modes = _fit(nav_row, nav), _fit(counter_row, counter)
    if require_no_horizontal:
        assert page._scenario_scroll.horizontalScrollBar().maximum() == 0
    _reach(page, app, nav, counter)
    return modes


def _forbid(monkeypatch):
    import socket
    import subprocess
    forbidden = Mock(side_effect=AssertionError("unexpected live operation"))
    for owner, name in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"),
                        (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo"),
                        (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(owner, name, forbidden)
    return forbidden


def _ownership_lifecycle(app):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QPushButton, QWidget, QWidgetItem
    from shiboken6 import delete, isValid
    from app.ui.pages.scenario import _ResponsiveButtonRow
    owner = QWidget()
    row = _ResponsiveButtonRow(6)
    owner.setLayout(row)
    released = QPushButton("One", owner)
    retained = QPushButton("Two", owner)
    row.addWidget(released)
    row.addWidget(retained)
    first = row.itemAt(0)
    second = row.itemAt(1)
    assert type(first) is type(second) is QWidgetItem
    assert row.takeAt(-1) is None and row.takeAt(9) is None
    assert row.takeAt(0) is first and row.count() == 1 and row.itemAt(0) is second
    assert isValid(first) and released.parentWidget() is owner
    delete(first)  # The caller owns this taken item, not its button.
    assert not isValid(first) and isValid(released) and released.parentWidget() is owner
    row.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(app)
    assert not isValid(row) and not isValid(second)
    assert isValid(released) and isValid(retained)
    assert released.parentWidget() is owner and retained.parentWidget() is owner
    owner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(app)
    assert not isValid(released) and not isValid(retained)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_responsive_rows_real_standalone_geometry_and_actions(language, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app = QApplication.instance() or QApplication(["responsive-rows", "-platform", "offscreen"])
    forbidden = _forbid(monkeypatch)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    page = None
    try:
        i18n.set_language(language)
        sentinel = object()
        page = ScenarioPage(SimpleNamespace(report=sentinel))
        page.setStyleSheet(QSS)
        page.show()
        page.activateWindow()
        _size(page, app, 1100, 640)
        rows = _rows(page)
        assert _sample(page, app, True) == (True, True)
        _size(page, app, 810, 640)
        assert _sample(page, app, True) == ((False, False) if language == "en" else (True, True))
        nav, counter = rows[0][1], rows[1][1]
        nav[0].setFocus()
        QTest.keyClick(nav[0], Qt.Key.Key_Tab)
        assert nav[1].hasFocus()
        QTest.keyClick(nav[1], Qt.Key.Key_Tab)
        assert nav[2].hasFocus()
        _size(page, app, 570, 460)
        assert nav[2].hasFocus()
        assert _sample(page, app, False)[0] is False
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (nav, counter)
        # Existing signals and idle/running/stopping enablement, with no
        # MainWindow connected to these synthetic clicks.
        start, stop = counter
        start_spy = QSignalSpy(page.adapter_counter_requested)
        stop_spy = QSignalSpy(page.adapter_counter_stop_requested)
        assert start.isEnabled() and not stop.isEnabled()
        start.click()
        assert start_spy.count() == 1 and stop_spy.count() == 0
        page.begin_adapter_counter()
        assert not start.isEnabled() and stop.isEnabled()
        _settle(app)
        _sample(page, app, False)
        stop.click()
        assert start_spy.count() == stop_spy.count() == 1
        page.stop_adapter_counter()
        assert not start.isEnabled() and not stop.isEnabled()
        page.finish_adapter_counter(None)
        assert start.isEnabled() and not stop.isEnabled()
        assert nav[2].hasFocus()
        i18n.set_language("zh" if language == "en" else "en")
        page.retranslate()
        _size(page, app, 810, 640)
        assert nav[2].hasFocus()
        assert _sample(page, app, True) == ((True, True) if language == "en" else (False, False))
        i18n.set_language(language)
        page.retranslate()
        _size(page, app, 1100, 640)
        assert nav[2].hasFocus()
        assert _sample(page, app, True) == (True, True)
        assert page.state.report is sentinel
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (nav, counter)
        forbidden.assert_not_called()
        # Exercise transferred items independently of the live buttons:
        # returned item is the caller's, retained item is disposed on the
        # native row's destruction even if Python still has its wrapper.
        _ownership_lifecycle(app)
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(previous)
        _settle(app)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_responsive_rows_actual_main_font_cycle(language, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from app.ui.theme import QSS
    from core.models import CheckResult, DiagnosticReport, Severity
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["responsive-main", "-platform", "offscreen"])
    forbidden = _forbid(monkeypatch)
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    window = None
    try:
        i18n.set_language(language)
        prefs = Settings(str(tmp_path / "prefs.json"), {"auto_scan_on_start": False,
                         "allow_network_probe": False, "check_updates": False})
        state = state_mod.AppState(settings=prefs)
        window = mw.MainWindow(state, settings=prefs, elevated=False)
        window.setStyleSheet(QSS)
        window.resize(1080, 700)
        window.show()
        window.switch_page(window.PAGE_SCENARIO)
        window.retranslate()
        page = window.scenario_page
        page.retranslate()
        sentinel = DiagnosticReport(results=[CheckResult("synthetic", "Synthetic", "network",
                                    severity=Severity.WARN, summary="Synthetic only")])
        state.report = sentinel
        baseline = sentinel.to_json(indent=2)
        _size(window, app, 1080, 700)
        normal = _sample(page, app, True)
        assert normal == ((False, False) if language == "en" else (True, True))
        rows = _rows(page)
        controls = rows[0][1] + rows[1][1]
        styles = tuple(button.styleSheet() for button in controls)
        normal_font = tuple(button.font().pointSizeF() for button in controls)
        window.activateWindow()
        focused = rows[0][1][2]
        focused.setFocus()
        _settle(app)
        assert focused.hasFocus()
        try:
            for button, style in zip(controls, styles):
                button.setStyleSheet(style + ";font-size:20pt;")
            _size(window, app, 1080, 700)
            assert focused.hasFocus()
            assert all(button.font().pointSizeF() > size for button, size in zip(controls, normal_font))
            enlarged = _sample(page, app, False)
            assert enlarged[0] is False
            i18n.set_language("zh" if language == "en" else "en")
            window.retranslate()
            page.retranslate()
            _size(window, app, 1080, 700)
            assert focused.hasFocus()
            _sample(page, app, False)
        finally:
            for button, style in zip(controls, styles):
                button.setStyleSheet(style)
            i18n.set_language(language)
            window.retranslate()
            page.retranslate()
            _size(window, app, 1080, 700)
        assert focused.hasFocus()
        assert tuple(button.styleSheet() for button in controls) == styles
        assert tuple(button.font().pointSizeF() for button in controls) == normal_font
        assert _sample(page, app, True) == normal
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (rows[0][1], rows[1][1])
        assert state.report is sentinel and sentinel.to_json(indent=2) == baseline
        assert not window._runner.busy
        audit.assert_not_called()
        forbidden.assert_not_called()
    finally:
        if window is not None:
            window.close()
            window.deleteLater()
        i18n.set_language(previous)
        _settle(app)
