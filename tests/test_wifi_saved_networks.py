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
    lines = ("scope", "identity_symptom", "identity_review", "identity_privacy",
             "password", "managed", "disruption", "no_change")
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
    assert en["wifi_saved.settings"] == "Open Settings"
    assert zh["wifi_saved.settings"] == "打开系统设置"
    assert "Windows Settings" in en["wifi_saved.identity_review"]
    assert "Windows 设置" in zh["wifi_saved.identity_review"]
    assert "Manage known networks" in en["wifi_saved.unavailable"]
    assert "管理已知网络" in zh["wifi_saved.unavailable"]
    for key, en_terms, zh_terms in (
        ("identity_symptom", ("portal", "reserved address", "network administrator", "does not establish a cause"),
         ("门户", "保留地址", "网络管理员", "不能确定原因")),
        ("identity_review", ("Review only", "Random hardware addresses", "Manage known networks", "ask IT"),
         ("仅查看", "随机硬件地址", "管理已知网络", "咨询 IT")),
        ("identity_privacy", ("protect privacy", "Do not disable", "This guide does not read MAC addresses, Wi-Fi network names or saved Wi-Fi profile settings"),
         ("保护隐私", "不要", "本指引不读取 MAC 地址、Wi-Fi 网络名称或已保存的 Wi-Fi 配置文件设置")),
    ):
        assert all(term in en["wifi_saved." + key] for term in en_terms)
        assert all(term in zh["wifi_saved." + key] for term in zh_terms)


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
        # New guidance is ordinary text, not a control that could open Settings.
        assert len(dialog.labels) == 8
        for key in ("identity_symptom", "identity_review", "identity_privacy"):
            label = dialog.labels[saved._WARNING_KEYS.index(key)]
            assert label.objectName() == "saved_wifi_" + key
            assert label.wordWrap() and label.textFormat() == Qt.TextFormat.PlainText
            assert label.focusPolicy() == Qt.FocusPolicy.NoFocus
        launch.assert_not_called()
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
            assert dialog.open_button.text() == dialog.open_button.accessibleName() == i18n.t("wifi_saved.settings")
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



def test_actual_bilingual_narrow_dialog_large_text_and_initial_close_focus(surface):
    """No settings launch from focus, scrolling, Tab traversal, or closing."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QLabel

    app, page, button, report, launch, warning, forbidden = surface

    def settle():
        for _ in range(6):
            app.processEvents()
            QTest.qWait(8)

    def natural_height(label):
        # Independent fresh QLabel avoids reusing _GuideText's owned minimum.
        ref = QLabel(label.parentWidget())
        try:
            ref.setObjectName(label.objectName())
            ref.setStyleSheet(label.styleSheet())
            ref.setFont(label.font())
            ref.setTextFormat(label.textFormat())
            ref.setWordWrap(label.wordWrap())
            ref.setAlignment(label.alignment())
            ref.setMargin(label.margin())
            ref.setIndent(label.indent())
            ref.setFrameStyle(label.frameStyle())
            ref.setContentsMargins(label.contentsMargins())
            ref.setSizePolicy(label.sizePolicy())
            ref.setText(label.text())
            ref.ensurePolished()
            assert ref.minimumHeight() == 0
            assert ref.font() == label.font()
            return ref.heightForWidth(label.width())
        finally:
            ref.deleteLater()

    for lang in ("en", "zh"):
        i18n.set_language(lang)
        page.retranslate()
        app.processEvents()

        def close_initially(dialog):
            # Observe the default real keyboard focus before manipulating it.
            for _ in range(30):
                app.processEvents()
                if dialog.focusWidget() is dialog.close_button and dialog.close_button.hasFocus():
                    break
                QTest.qWait(10)
            assert dialog.focusWidget() is dialog.close_button and dialog.close_button.hasFocus()
            launch.assert_not_called()
            QTest.keyClick(dialog.close_button, Qt.Key.Key_Space)
            assert not dialog.isVisible()

        _open(surface, close_initially, keyboard=True)

        def geometry_and_navigation(dialog):
            controls = (*dialog.labels, dialog.open_button, dialog.close_button)
            styles = tuple(control.styleSheet() for control in controls)
            normal_heights = tuple(QFontMetrics(control.font()).height() for control in controls)

            def profile(width, height, enlarged, numerator=5, denominator=4):
                for control, style, normal in zip(controls, styles, normal_heights):
                    control.setStyleSheet(style + (f"\nfont-size:{max(16, (normal * numerator + denominator - 1) // denominator)}px;"
                                                   if enlarged else ""))
                dialog.resize(width, height)
                settle()
                def size_failure():
                    # Inspect only fixed synthetic dimensions on failure.
                    # Keep the original exact-size oracle and event sequence.
                    try:
                        def pair(value):
                            return value.width(), value.height()
                        return {
                            "profile": (lang, enlarged, numerator, denominator, width, height),
                            "dialog": (pair(dialog.size()), pair(dialog.minimumSize()),
                                       pair(dialog.minimumSizeHint()), pair(dialog.layout().minimumSize())),
                            "children": tuple(
                                (role, pair(widget.size()), pair(widget.minimumSize()),
                                 pair(widget.minimumSizeHint()), pair(widget.sizeHint()),
                                 widget.sizePolicy().horizontalPolicy().value,
                                 QFontMetrics(widget.font()).horizontalAdvance(widget.text())
                                 if role != "scroll" else 0)
                                for role, widget in (("scroll", dialog.scroll),
                                                     ("open", dialog.open_button),
                                                     ("close", dialog.close_button))),
                        }
                    except Exception:
                        return (lang, enlarged, numerator, denominator, width, height, "unavailable")
                assert dialog.size() == QSize(width, height), size_failure()
                heights = tuple(QFontMetrics(control.font()).height() for control in controls)
                assert (all(now > before for now, before in zip(heights, normal_heights))
                        if enlarged else heights == normal_heights)
                scroll = dialog.scroll
                viewport = scroll.viewport()
                assert scroll.horizontalScrollBar().maximum() == 0
                last = None
                for label in dialog.labels:
                    # Timer-driven _GuideText HFW adjustment must be stable and
                    # match a clean QLabel, not its own possibly stale minimum.
                    settle()
                    actual, expected = label.height(), natural_height(label)
                    assert label.width() > 0 and actual >= expected == label.minimumHeight() > 0
                    assert last is None or last.geometry().bottom() < label.geometry().top()
                    last = label
                    if label.height() <= viewport.height():
                        scroll.ensureWidgetVisible(label, 0, 0)
                        settle()
                        assert viewport.rect().contains(label.mapTo(viewport, label.rect().topLeft()))
                        assert viewport.rect().contains(label.mapTo(viewport, label.rect().bottomRight()))
                    else:
                        for local in (label.rect().topLeft(), label.rect().bottomRight()):
                            point = label.mapTo(scroll.widget(), local)
                            scroll.ensureVisible(point.x(), point.y(), 1, 1)
                            settle()
                            assert viewport.rect().contains(label.mapTo(viewport, local))
                    assert label.wordWrap()
                    assert label.textFormat() == Qt.TextFormat.PlainText
                for control in (dialog.open_button, dialog.close_button):
                    assert dialog.rect().contains(control.geometry())
                    assert control.width() >= max(control.sizeHint().width(),
                                                  QFontMetrics(control.font()).horizontalAdvance(control.text()))
                assert dialog.scroll.geometry().bottom() < dialog.open_button.geometry().top()
                assert dialog.open_button.geometry().bottom() < dialog.close_button.geometry().top()
                launch.assert_not_called()

            profile(520, 365, False)
            profile(380, 310, True)
            profile(380, 310, True, numerator=8, denominator=5)
            profile(520, 365, False)
            # Traverse actual keyboard focus; never use setFocus to synthesize
            # reaching Open, and never launch while simply tabbing.
            for _ in range(12):
                if dialog.open_button.hasFocus():
                    break
                focus = app.focusWidget()
                assert focus is not None and (focus is dialog or dialog.isAncestorOf(focus))
                QTest.keyClick(focus, Qt.Key.Key_Tab)
                settle()
                launch.assert_not_called()
            assert dialog.open_button.hasFocus()
            # Cancel with Escape after focus traverses the Open button.
            QTest.keyClick(dialog.open_button, Qt.Key.Key_Escape)
            assert not dialog.isVisible()

        _open(surface, geometry_and_navigation, keyboard=True)
        launch.assert_not_called()
    warning.assert_not_called()
    forbidden.assert_not_called()
    assert page.state.report is report
