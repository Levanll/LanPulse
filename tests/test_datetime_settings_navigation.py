"""Explicit date/time Settings review only for current certificate validity evidence."""
from __future__ import annotations

import ast
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import i18n_en, i18n_zh
from app.ui.pages import diagnose
from core import i18n, platform_win as pw
from core.models import CheckResult, DiagnosticReport, Metric, Severity


_VALIDITY_NOTES = ("check.web_timing.cert_not_yet_valid", "check.web_timing.cert_expired")


def test_exact_fixed_uri_and_caveats():
    source = ast.parse(Path(diagnose.__file__).read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(source)
                    if isinstance(node, ast.FunctionDef) and node.name == "_open_datetime_settings")
    assert [node.value for node in ast.walk(function)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("ms-settings:")] == ["ms-settings:dateandtime"]
    en, zh = i18n_en.CATALOG, i18n_zh.CATALOG
    for catalog in (en, zh):
        assert {key for key in catalog if key.startswith("diagnose.datetime_settings.")} == {
            "diagnose.datetime_settings.open", "diagnose.datetime_settings.tip",
            "diagnose.datetime_settings.unavailable"}
    for key in ("tip", "unavailable"):
        a = en["diagnose.datetime_settings." + key]
        b = zh["diagnose.datetime_settings." + key]
        assert "arbitrary time" in a and "bypass" in a and "managed" in a
        assert "随意修改时间" in b and "绕过证书校验" in b and "受管理" in b


class State(QObject):
    report_changed = Signal(object)
    report = None
    report_historical = False


def result(note=_VALIDITY_NOTES[0], *, check_id="web_timing", severity=Severity.CRITICAL,
           name="metric.web_tls_verification", ok=None, value="example.invalid", error="",
           advice=None):
    return CheckResult(check_id=check_id, title="Synthetic", category="Network",
                       severity=severity, summary="Synthetic",
                       metrics=[Metric(name, value, note, ok=ok)],
                       advice=["Review"] if advice is None else advice,
                       error=error)


@pytest.fixture
def surface(monkeypatch):
    app = QApplication.instance() or QApplication(["datetime-settings", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    i18n.set_language("zh")
    state = State()
    launch, warning = Mock(), Mock()
    monkeypatch.setattr(diagnose.os, "startfile", launch, raising=False)
    monkeypatch.setattr(diagnose.QMessageBox, "warning", warning)
    forbidden = Mock(side_effect=AssertionError("no provider, network, process or clock command"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"),
                      (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo"),
                      (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(obj, attr, forbidden)
    page = diagnose.DiagnosePage(state)
    page.resize(1000, 700)
    page.show()
    page.activateWindow()
    app.setActiveWindow(page)
    app.processEvents()
    try:
        yield app, state, page, launch, warning, forbidden
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def _select(surface, row):
    app, _, page, *_ = surface
    page.table.selectRow(row)
    app.processEvents()


def test_current_exact_neutral_validity_selection_and_language(surface):
    app, state, page, launch, warning, forbidden = surface
    button = page.btn_datetime_settings
    assert button.isHidden()
    raw = '<a href="ms-settings:network-reset">untrusted text</a>'
    rows = [
        result(_VALIDITY_NOTES[0], value=raw),
        result(_VALIDITY_NOTES[1], severity=Severity.WARN),
        result("check.web_timing.cert_self_signed"),
        result("check.web_timing.cert_issuer_path"),
        result("check.web_timing.cert_hostname_mismatch"),
        result("check.web_timing.cert_ip_mismatch"),
        result("check.web_timing.cert_unknown"),
        result("This certificate has expired."),
        result(name="metric.web_target"),
        result(ok=False),
        result(ok=True),
        result(value=" "),
        result(check_id="gateway"),
        result(error="Synthetic provider failure"),
        result(severity=Severity.SKIP),
        result(severity=Severity.INFO),
        result(advice=[]),
        result(check_id="proxy", severity=Severity.WARN),
    ]
    report = DiagnosticReport(results=rows)
    state.report = report
    state.report_changed.emit(report)
    snapshot = report.to_dict()
    _select(surface, 0)
    assert button.isVisible() and not page.btn_proxy_settings.isVisible()
    assert button.text() == "核对 Windows 日期和时间"
    assert button.accessibleName() == button.text() and button.accessibleDescription() == button.toolTip()
    assert raw in page.detail_view.toPlainText()
    launch.assert_not_called()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    launch.assert_called_once_with("ms-settings:dateandtime")

    i18n.set_language("en")
    page.retranslate()
    app.processEvents()
    assert page.table.selectionModel().selectedRows()[0].row() == 0
    assert button.isVisible() and button.text() == "Review Windows date and time"
    assert button.accessibleName() == button.text()
    assert "does not prove" in button.toolTip()
    _select(surface, 1)
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFontMetrics
    page.resize(900, 650)
    normal = QFontMetrics(button.font()).height()
    button.setStyleSheet(f"font-size:{max(16, (normal * 5 + 3) // 4)}px;")
    app.processEvents()
    assert page.size() == QSize(900, 650)
    assert QFontMetrics(button.font()).height() > normal
    assert button.width() >= max(button.sizeHint().width(),
                                 QFontMetrics(button.font()).horizontalAdvance(button.text()))
    assert button.parentWidget().rect().contains(button.geometry())
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert launch.call_count == 2
    assert all(call.args == ("ms-settings:dateandtime",) for call in launch.call_args_list)

    for row in range(2, len(rows)):
        _select(surface, row)
        assert button.isHidden(), row
        page._open_datetime_settings()  # late or stale callback cannot activate
        assert launch.call_count == 2
    assert page.btn_proxy_settings.isVisible()  # old independent action preserved
    assert report.to_dict() == snapshot
    warning.assert_not_called()
    forbidden.assert_not_called()


def test_stale_report_hidden_filter_page_and_malformed_metric_guard(surface):
    app, state, page, launch, warning, forbidden = surface
    current = result()
    report = DiagnosticReport(results=[current, result(severity=Severity.OK)])
    state.report = report
    state.report_changed.emit(report)
    button = page.btn_datetime_settings
    _select(surface, 0)
    assert button.isVisible()

    page.table.clearSelection()
    assert button.isHidden()
    page._open_datetime_settings()
    _select(surface, 0)
    page.filter_combo.setCurrentIndex(page.filter_combo.findData("ok"))
    app.processEvents()
    assert button.isHidden()
    page._open_datetime_settings()
    page.filter_combo.setCurrentIndex(page.filter_combo.findData("all"))
    _select(surface, 0)
    assert button.isVisible()

    page.hide()
    page._open_datetime_settings()
    page.show()
    app.processEvents()
    page.retranslate()
    _select(surface, 0)
    assert button.isVisible()
    state.report_historical = True
    page._open_datetime_settings()
    assert button.isHidden()
    state.report_historical = False
    page.retranslate()
    _select(surface, 0)

    # Mutate the already-rendered exact result so the guard must recheck the
    # metric at click time; never pass malformed objects through UI rendering.
    original = current.metrics
    fake = SimpleNamespace(name="metric.web_tls_verification", value="example.invalid",
                           note=_VALIDITY_NOTES[0], ok=None)
    for altered in ([fake], [original[0], fake], [Metric("metric.web_tls_verification", None,
                                                           _VALIDITY_NOTES[0], ok=None)],
                    tuple(original)):
        assert button.isVisible()
        current.metrics = altered
        page._open_datetime_settings()
        assert button.isHidden()
        current.metrics = original
        page.retranslate()
        _select(surface, 0)
    assert button.isVisible()
    state.report = DiagnosticReport(results=[])  # replacement before UI signal
    page._open_datetime_settings()
    assert button.isHidden()
    state.report_changed.emit(state.report)
    assert button.isHidden()
    launch.assert_not_called()
    warning.assert_not_called()
    forbidden.assert_not_called()


def test_unavailable_settings_sanitized_bilingual_manual_path(surface, monkeypatch):
    app, state, page, launch, warning, forbidden = surface
    report = DiagnosticReport(results=[result()])
    state.report = report
    state.report_changed.emit(report)
    snapshot = report.to_dict()
    for lang in ("zh", "en"):
        i18n.set_language(lang)
        page.retranslate()
        _select(surface, 0)
        assert page.btn_datetime_settings.isVisible()
        launch.side_effect = OSError("private detail must not be displayed")
        count = launch.call_count
        QTest.mouseClick(page.btn_datetime_settings, Qt.MouseButton.LeftButton)
        assert launch.call_count == count + 1
        warning.assert_called_with(page, i18n.t("err.open_failed"),
                                   i18n.t("diagnose.datetime_settings.unavailable"))
        assert "private detail" not in warning.call_args.args[2]
    monkeypatch.delattr(diagnose.os, "startfile", raising=False)
    QTest.mouseClick(page.btn_datetime_settings, Qt.MouseButton.LeftButton)
    warning.assert_called_with(page, i18n.t("err.open_failed"),
                               i18n.t("diagnose.datetime_settings.unavailable"))
    assert report.to_dict() == snapshot
    forbidden.assert_not_called()
