"""Actual Qt navigation and stale-owner checks; no real Windows launch or provider."""
from __future__ import annotations

import ast
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import i18n_en, i18n_zh
from app.ui.pages import wifi_saved_networks as saved
from app.ui.pages.scenario import ScenarioPage
from core import i18n, platform_win as pw


def test_fixed_settings_uri_and_bilingual_scope():
    tree = ast.parse(Path(saved.__file__).read_text(encoding="utf-8"))
    literals = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                and isinstance(node.value, str) and node.value.startswith("ms-settings:")]
    assert literals == ["ms-settings:network-wifisettings"]
    lines = ("scope", "password", "managed", "disruption", "no_change")
    assert saved._WARNING_KEYS == lines
    for catalog in (i18n_en.CATALOG, i18n_zh.CATALOG):
        assert {key for key in catalog if key.startswith("wifi_saved.")} == {
            "wifi_saved." + key for key in (*lines, "open", "description",
                                            "title", "settings", "unavailable")
        }
        assert all(catalog["wifi_saved." + key] for key in lines)
    en = i18n_en.CATALOG
    zh = i18n_zh.CATALOG
    assert "password" in en["wifi_saved.password"] and "密码" in zh["wifi_saved.password"]
    assert "managed" in en["wifi_saved.managed"] and "受管理" in zh["wifi_saved.managed"]
    assert "interrupt" in en["wifi_saved.disruption"] and "中断" in zh["wifi_saved.disruption"]
    assert "does not read, forget, reconnect or change" in en["wifi_saved.no_change"]
    assert "不读取、忘记、重连或修改" in zh["wifi_saved.no_change"]
    assert "Manage known networks" in en["wifi_saved.unavailable"]
    assert "管理已知网络" in zh["wifi_saved.unavailable"]


@pytest.fixture
def surface(monkeypatch):
    app = QApplication.instance() or QApplication(["saved-wifi", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    i18n.set_language("en")
    launch, warning = Mock(), Mock()
    monkeypatch.setattr(saved.os, "startfile", launch, raising=False)
    monkeypatch.setattr(saved.QMessageBox, "warning", warning)
    forbidden = Mock(side_effect=AssertionError("no network, provider or process"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"),
                      (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo"),
                      (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(obj, attr, forbidden)
    report = object()
    page = ScenarioPage(SimpleNamespace(report=report))
    page.resize(1080, 700)
    page.show()
    page.activateWindow()
    app.setActiveWindow(page)
    app.processEvents()
    button = page.wifi_saved_networks
    page._scenario_scroll.ensureWidgetVisible(button, 12, 80)
    app.processEvents()
    try:
        yield app, page, button, report, launch, warning, forbidden
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(old)
        app.processEvents()


def _open(surface, inspect, keyboard=False):
    app, page, button, *_ = surface
    errors = []
    seen = []

    def visit():
        dialog = button._dialog
        try:
            assert dialog is not None and dialog is app.activeModalWidget() and dialog.isVisible()
            seen.append(dialog)
            inspect(dialog)
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, visit)
    page.activateWindow()
    app.setActiveWindow(page)
    button.setFocus()
    if keyboard:
        QTest.keyClick(button, Qt.Key.Key_Space)
    else:
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert seen and not errors, errors
    assert button._dialog is None and not button._opening
    if button.isVisible() and button.isEnabled():
        assert page.focusWidget() is button


def test_explicit_review_mouse_keyboard_language_and_no_other_effect(surface):
    app, page, button, report, launch, warning, forbidden = surface
    assert button.text() == button.accessibleName() == i18n.t("wifi_saved.open")
    assert button.accessibleDescription()
    assert page._diagnostic_index_targets()["wifi_saved"] == (button, button)

    def no_launch(dialog):
        assert len(dialog.labels) == 5
        assert all(label.text() == i18n.t("wifi_saved." + key)
                   for label, key in zip(dialog.labels, saved._WARNING_KEYS))
        assert not dialog.open_button.autoDefault()
        button._view()  # cannot open a competing dialog
        assert button._dialog is dialog
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.retranslate()
            app.processEvents()
            assert button.accessibleName() == i18n.t("wifi_saved.open")
            assert all(label.text() == i18n.t("wifi_saved." + key)
                       for label, key in zip(dialog.labels, saved._WARNING_KEYS))
            assert dialog.open_button.text() == i18n.t("wifi_saved.settings")
            launch.assert_not_called()
        QTest.keyClick(dialog, Qt.Key.Key_Escape)

    _open(surface, no_launch, keyboard=True)
    launch.assert_not_called()

    def accept_without_request(dialog):
        dialog.accept()

    _open(surface, accept_without_request)
    launch.assert_not_called()

    def explicit_mouse(dialog):
        QTest.mouseClick(dialog.open_button, Qt.MouseButton.LeftButton)

    _open(surface, explicit_mouse)
    launch.assert_called_once_with("ms-settings:network-wifisettings")

    def explicit_key(dialog):
        dialog.open_button.setFocus()
        QTest.keyClick(dialog.open_button, Qt.Key.Key_Space)

    _open(surface, explicit_key, keyboard=True)
    assert launch.call_count == 2
    assert all(call.args == ("ms-settings:network-wifisettings",) for call in launch.call_args_list)
    warning.assert_not_called()
    forbidden.assert_not_called()
    assert page.state.report is report


def test_stale_hidden_disabled_and_replacement_dialog_acceptance(surface):
    app, page, button, report, launch, warning, forbidden = surface

    def hide_then_show(dialog):
        page.hide()
        page.show()
        app.processEvents()
        assert not dialog.isVisible()
        dialog.requested = True  # emulate a delayed accepted callback
        dialog.accept()

    _open(surface, hide_then_show)
    launch.assert_not_called()

    def disable_then_enable(dialog):
        button.setEnabled(False)
        button.setEnabled(True)
        app.processEvents()
        assert not dialog.isVisible()
        dialog.requested = True
        dialog.accept()

    _open(surface, disable_then_enable, keyboard=True)
    launch.assert_not_called()
    page.hide()
    button._view()
    launch.assert_not_called()
    page.show()
    app.processEvents()
    warning.assert_not_called()
    forbidden.assert_not_called()
    assert page.state.report is report


def test_bilingual_sanitized_failure_and_no_auto_retry(surface, monkeypatch):
    app, page, button, report, launch, warning, forbidden = surface
    for lang in ("zh", "en"):
        i18n.set_language(lang)
        page.retranslate()
        app.processEvents()
        launch.side_effect = OSError("private detail must not be displayed")
        before = launch.call_count
        _open(surface, lambda dialog: QTest.mouseClick(dialog.open_button, Qt.MouseButton.LeftButton))
        assert launch.call_count == before + 1
        warning.assert_called_with(button, i18n.t("err.open_failed"), i18n.t("wifi_saved.unavailable"))
        assert "private detail" not in warning.call_args.args[2]
    monkeypatch.delattr(saved.os, "startfile", raising=False)
    _open(surface, lambda dialog: QTest.mouseClick(dialog.open_button, Qt.MouseButton.LeftButton))
    warning.assert_called_with(button, i18n.t("err.open_failed"), i18n.t("wifi_saved.unavailable"))
    forbidden.assert_not_called()
    assert page.state.report is report
