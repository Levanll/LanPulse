"""Only a user click may request the fixed Settings page; no actual OS launch."""
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import i18n_en, i18n_zh
from app.ui.pages import diagnose
from core import i18n
from core.models import CheckResult, DiagnosticReport, Severity


class State(QObject):
    report_changed = Signal(object)
    report = None
    report_historical = False


def result(check_id="proxy", severity=Severity.WARN, advice=None, error=""):
    return CheckResult(check_id=check_id, title="Synthetic", category="Network",
                       severity=severity, summary="Synthetic",
                       advice=advice if advice is not None else ["Review"], error=error)


@pytest.fixture
def surface(monkeypatch):
    app = QApplication.instance() or QApplication(["proxy-settings", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    i18n.set_language("zh")
    state = State()
    launch, warning = Mock(), Mock()
    monkeypatch.setattr(diagnose.os, "startfile", launch, raising=False)
    monkeypatch.setattr(diagnose.QMessageBox, "warning", warning)
    page = diagnose.DiagnosePage(state)
    page.resize(1000, 700)
    page.show()
    app.processEvents()
    try:
        yield app, state, page, launch, warning
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def test_explicit_navigation_guard_selection_and_language(surface):
    app, state, page, launch, warning = surface
    button = page.btn_proxy_settings
    assert button.isHidden()
    raw = "<a href='https://example.invalid'>ms-settings:network-wifi</a>"
    results = [result("ip"), result(advice=[raw]), result(severity=Severity.CRITICAL),
               result(error="Synthetic failure"), result(severity=Severity.SKIP),
               result(advice=[]), result(severity=Severity.INFO)]
    report = DiagnosticReport(results=results)
    state.report = report
    state.report_changed.emit(report)
    snapshot = report.to_dict()
    assert button.isHidden()
    page.table.selectRow(1)
    app.processEvents()
    assert button.isVisible() and button.text() == "打开 Windows 代理设置"
    assert raw in page.detail_view.toPlainText()
    launch.assert_not_called()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    launch.assert_called_once_with("ms-settings:network-proxy")
    warning.assert_not_called()
    i18n.set_language("en")
    page.retranslate()
    app.processEvents()
    assert page.table.selectionModel().selectedRows()[0].row() == 1
    assert button.isVisible() and button.text() == "Open Windows proxy settings"
    assert "does not change configuration" in button.toolTip()
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert launch.call_count == 2
    assert all(call.args == ("ms-settings:network-proxy",) for call in launch.call_args_list)
    for row in (0, 3, 4, 5, 6):
        page.table.selectRow(row)
        app.processEvents()
        assert button.isHidden()
        page._open_proxy_settings()  # late activation may not open a stale or irrelevant detail
        assert launch.call_count == 2
    page.table.selectRow(2)
    app.processEvents()
    assert button.isVisible()
    page.table.clearSelection()
    assert button.isHidden()
    page._open_proxy_settings()
    assert launch.call_count == 2
    page.table.selectRow(1)
    assert button.isVisible()
    state.report_historical = True
    page._open_proxy_settings()
    page.retranslate()
    assert button.isHidden() and launch.call_count == 2
    state.report_historical = False
    page.retranslate()
    assert button.isVisible()
    assert report.to_dict() == snapshot
    state.report = DiagnosticReport(results=[])
    page._open_proxy_settings()  # report replaced before the UI receives a signal
    assert button.isHidden() and launch.call_count == 2
    state.report_changed.emit(state.report)
    assert button.isHidden()
    warning.assert_not_called()


def test_unavailable_launch_sanitized_bilingual_fallback(surface, monkeypatch):
    app, state, page, launch, warning = surface
    report = DiagnosticReport(results=[result()])
    state.report = report
    state.report_changed.emit(report)
    snapshot = report.to_dict()
    for language in ("zh", "en"):
        i18n.set_language(language)
        page.retranslate()
        app.processEvents()
        assert page.btn_proxy_settings.isVisible()
        for error in (OSError("private detail must not appear"), NotImplementedError):
            launch.side_effect = error
            page.btn_proxy_settings.click()
            warning.assert_called_with(page, i18n.t("err.open_failed"),
                                       i18n.t("diagnose.proxy_settings.unavailable"))
        count = launch.call_count
        with monkeypatch.context() as patch:
            patch.setattr(diagnose.os, "startfile", None)
            page.btn_proxy_settings.click()
        assert launch.call_count == count
        warning.assert_called_with(page, i18n.t("err.open_failed"),
                                   i18n.t("diagnose.proxy_settings.unavailable"))
    assert all(call.args == ("ms-settings:network-proxy",) for call in launch.call_args_list)
    assert warning.call_count == 6
    assert not any("private detail" in str(call.args) for call in warning.call_args_list)
    assert state.report is report and report.to_dict() == snapshot
