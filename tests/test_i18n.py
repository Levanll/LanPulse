"""i18n 与设置的单元测试。

锁住三件事：
  1. 两个语言包的 key 集合完全一致、无空值、占位符一致（否则运行时会抛异常或错位）
  2. 检测结果的文案能在切换语言后真的跟随（这是整项改造的目标）
  3. 设置能持久化、损坏文件不导致崩溃
"""
from __future__ import annotations

import json
import os
import string
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core.i18n as i18n  # noqa: E402
from app import i18n_en, i18n_zh  # noqa: E402


# --------------------------------------------------------------------------- #
class TestCatalogIntegrity:
    def test_key_sets_identical(self):
        zh, en = set(i18n_zh.CATALOG), set(i18n_en.CATALOG)
        assert zh == en, (
            f"仅中文有: {sorted(zh - en)[:10]}  仅英文有: {sorted(en - zh)[:10]}"
        )

    def test_no_empty_values(self):
        for name, cat in (("zh", i18n_zh.CATALOG), ("en", i18n_en.CATALOG)):
            empty = [k for k, v in cat.items() if not str(v).strip()]
            assert not empty, f"{name} 有空文案: {empty[:10]}"

    def test_placeholders_match(self):
        """同一 key 的 {placeholder} 集合必须一致，否则 .format() 会行为不一致。"""
        def ph(text: str) -> set[str]:
            return {
                name
                for _, name, _, _ in string.Formatter().parse(text)
                if name
            }

        bad = []
        for k, zh_text in i18n_zh.CATALOG.items():
            en_text = i18n_en.CATALOG.get(k, "")
            if ph(zh_text) != ph(en_text):
                bad.append((k, ph(zh_text), ph(en_text)))
        assert not bad, f"占位符不一致: {bad[:5]}"

    def test_catalog_not_trivially_small(self):
        assert len(i18n_zh.CATALOG) > 500


class TestRuntimeLookup:
    def test_switch_changes_result(self):
        orig = i18n.get_language()
        try:
            i18n.set_language("zh")
            zh = i18n.t("nav.overview")
            i18n.set_language("en")
            en = i18n.t("nav.overview")
            assert zh != en
            assert zh and en
        finally:
            i18n.set_language(orig)

    def test_missing_key_is_visible(self):
        """缺失必须显式暴露，不能静默退回英文——否则漏翻永远发现不了。"""
        out = i18n.t("__definitely_not_a_key__")
        assert out.startswith("\u27e6")

    def test_format_args_applied(self):
        text = i18n.t("settings.cleaned", n=3)
        assert "3" in text


# --------------------------------------------------------------------------- #
class TestResultRetranslation:
    """检测结果在切换语言后要能跟随——这是本次改造的核心命题。"""

    def _result(self):
        from core.models import CheckResult

        return CheckResult(
            check_id="demo",
            title="check.adapter.title",
            category="check.adapter.category",
            summary="静态文案",
            summary_key="check.ip.summary_ok",
            summary_args={"ip": "1.2.3.4", "prefix": 24, "mode": "value.static"},
        )

    def test_summary_follows_language(self, monkeypatch):
        from app.ui.i18n_ui import tr_result_summary

        orig = i18n.get_language()
        try:
            i18n.set_language("zh")
            zh = tr_result_summary(self._result())
            i18n.set_language("en")
            en = tr_result_summary(self._result())
        finally:
            i18n.set_language(orig)
        assert zh != en
        assert "1.2.3.4/24" in zh and "1.2.3.4/24" in en
        # 嵌套的 value.* key 必须被翻译，不能露出原始 key
        assert "value.static" not in zh
        assert "value.static" not in en
        self._check_audit_page_language_switch(monkeypatch)
        self._check_audit_read_failure(monkeypatch)
        self._check_audit_keyboard_navigation(monkeypatch)
        self._check_full_report_confirmation(monkeypatch)
        self._check_export_audit_write_failure(monkeypatch)
        self._check_report_export_preference(monkeypatch)
        self._check_backup_language_switch(monkeypatch)
        self._check_manual_backup_completion_feedback(monkeypatch)
        self._check_backup_keyboard_tab_preserves_selection(monkeypatch)
        self._check_environment_status_text()
        self._check_repair_pledge_language_switch()

    def _check_repair_pledge_language_switch(self):
        from PySide6.QtCore import QObject, Signal
        from PySide6.QtWidgets import QApplication
        from app.ui.pages.repair import RepairPage

        class State(QObject):
            report_changed = Signal(object)

        app = QApplication.instance() or QApplication(["repair-pledge", "-platform", "offscreen"])
        orig = i18n.get_language()
        page = None
        try:
            i18n.set_language("zh")
            state = State()
            page = RepairPage(state)
            assert page.pledge.text() == i18n.t("page.repair.pledge")
            for phrase in ("支持的修复先完成所需备份", "必要备份失败则不执行修改",
                           "完整协议栈重置及自动回滚暂不可用", "旧部分记录仅供核对"):
                assert phrase in page.pledge.text()
            assert not page.btn_run.isEnabled() and not page.btn_dry.isEnabled()
            i18n.set_language("en")
            page.retranslate()
            assert page.pledge.text() == i18n.t("page.repair.pledge")
            for phrase in ("Supported fixes require their backups first.", "If a necessary backup fails, no fixes are applied.",
                           "Full-stack reset and automatic stack rollback are paused", "old partial records are for review only"):
                assert phrase in page.pledge.text()
            assert not page.btn_run.isEnabled() and not page.btn_dry.isEnabled()
            i18n.set_language("zh")
            page.retranslate()
            assert page.pledge.text() == i18n.t("page.repair.pledge")
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
            i18n.set_language(orig)

    def _check_environment_status_text(self):
        from types import SimpleNamespace

        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel

        from app.ui.main_window import _EnvDialog
        from app.ui.theme import T

        app = QApplication.instance() or QApplication(["env-status-text", "-platform", "offscreen"])
        before = i18n.get_language()
        values = ("ok", "warn", "critical", "unrecognized")
        checks = [
            SimpleNamespace(name=f"synthetic {n}", severity=severity, detail="same synthetic detail",
                            ok=severity == "ok", fix_hint="synthetic hint" if n == 1 else "")
            for n, severity in enumerate(values)
        ]
        try:
            for locale in ("zh", "en"):
                i18n.set_language(locale)
                dialog = _EnvDialog(checks)
                dialog.show()
                try:
                    app.processEvents()
                    widths = []
                    for index, severity in enumerate(values):
                        exact_name = f"synthetic {index}"
                        [label] = [label for label in dialog.findChildren(QLabel) if label.text() == exact_name]
                        layout = label.parentWidget().layout()
                        status = layout.itemAt(0).widget()
                        detail = layout.itemAt(2).widget()
                        expected = i18n.t(f"sev.{severity}") if severity != "unrecognized" else i18n.t("common.unknown")
                        assert status.isVisible() and status.text() == expected
                        interface = QAccessible.queryAccessibleInterface(status)
                        assert interface.text(QAccessible.Text.Name) == expected
                        colors = (T.ACCENT, T.WARN, T.DANGER, T.TEXT_FAINT)
                        assert status.styleSheet() == f"color:{colors[index]};"
                        assert status.width() >= status.fontMetrics().horizontalAdvance(expected)
                        widths.append(status.width())
                        assert detail.text() == "same synthetic detail"
                    assert len(set(widths)) == 1
                    assert any("synthetic hint" in label.text() for label in dialog.findChildren(QLabel))
                    close = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Close)
                    QTest.mouseClick(close, Qt.MouseButton.LeftButton)
                    assert not dialog.isVisible()
                finally:
                    dialog.close()
                    dialog.deleteLater()
                    app.processEvents()
        finally:
            i18n.set_language(before)

    def _check_export_audit_write_failure(self, monkeypatch):
        from core.settings import Settings
        from types import SimpleNamespace
        from unittest.mock import Mock

        from PySide6.QtCore import QObject, QTimer, Signal
        from PySide6.QtWidgets import QApplication, QMessageBox

        from app import report as exporter_module
        from app.ui import main_window
        from app.ui.pages import report as page_module
        from core.models import DiagnosticReport

        class State(QObject):
            report_changed = Signal(object)
            report = DiagnosticReport(host="synthetic")
            report_historical = False

        app = QApplication.instance() or QApplication(["report-export-audit", "-platform", "offscreen"])
        original_language = i18n.get_language()
        saved_path = "synthetic-report.html"
        audit_marker = "synthetic-private-audit-path"
        try:
            for outcome, language in (
                ("saved", "en"), ("audit-denied", "en"), ("audit-denied", "zh"),
                ("export-denied", "en"), ("audit-unexpected", "en"),
            ):
                i18n.set_language(language)
                with monkeypatch.context() as fixture:
                    reads = []
                    fixture.setattr(page_module, "read_audit", lambda limit: reads.append(limit) or [])
                    fake_export = Mock(return_value=saved_path)
                    if outcome == "export-denied":
                        fake_export.side_effect = PermissionError("synthetic export destination")
                    fixture.setattr(exporter_module, "ReportExporter", lambda: SimpleNamespace(export=fake_export))

                    audit = Mock()
                    if outcome == "audit-denied":
                        audit.side_effect = PermissionError(audit_marker)
                    elif outcome == "audit-unexpected":
                        audit.side_effect = RuntimeError("synthetic unexpected audit error")
                    fixture.setattr(main_window, "write_audit", audit)
                    logger = Mock()
                    fixture.setattr(main_window, "log", logger)

                    success = Mock()
                    success.exec.return_value = QMessageBox.StandardButton.Ok
                    result_box = Mock(return_value=success)
                    result_box.StandardButton = QMessageBox.StandardButton
                    fixture.setattr(main_window, "QMessageBox", result_box)
                    forbidden = Mock(side_effect=AssertionError("unexpected Explorer launch"))
                    fixture.setattr(main_window.pw, "run_cmd", forbidden)

                    settings = Settings("synthetic-unused-prefs.json", {})
                    page = page_module.ReportPage(State(), export_settings=settings)
                    window = SimpleNamespace(state=page.state, settings=settings, report_page=page)
                    dispatch_errors = []

                    def dispatch(request):
                        try:
                            assert page_module.valid_export_request(request)
                            assert request.owner is page._export_owner and request is page._pending_export
                            assert request.report is page.state.report and request.settings is settings
                            assert request.fmt == "html" and request.decision == "include"
                            main_window.MainWindow._export_report(window, request)
                        except Exception as exc:
                            dispatch_errors.append(exc)
                        finally:
                            assert page._pending_export is None and page._export_owner is request.owner

                    def visible_box():
                        return next((b for b in page.findChildren(QMessageBox) if b.isVisible()), None)

                    def select_save():
                        box = visible_box()
                        if box is not None:
                            save = next((b for b in box.buttons()
                                         if b.text() == i18n.t("report.export_confirm.save")
                                         and box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole), None)
                            (save.click if save is not None else box.reject)()

                    def reject_unexpected_modal():
                        box = visible_box()
                        if box is not None:
                            box.reject()

                    watchdog = QTimer(page)
                    watchdog.setSingleShot(True)
                    watchdog.timeout.connect(reject_unexpected_modal)
                    try:
                        page.request_export.connect(dispatch)
                        watchdog.start(2000)
                        QTimer.singleShot(0, select_save)
                        page.export_buttons["html"].click()
                        fake_export.assert_called_once_with(page.state.report, "html")
                        assert page._export_owner is None and page._pending_export is None
                        assert settings.get("report_include_evidence") is True
                        forbidden.assert_not_called()
                        if outcome == "export-denied":
                            audit.assert_not_called()
                            result_box.assert_not_called()
                            result_box.warning.assert_called_once()
                        else:
                            audit.assert_called_once_with(
                                event="export", target="HTML 报告", detail=saved_path, ok=True,
                            )
                            result_box.warning.assert_not_called()
                        if outcome in ("saved", "audit-denied"):
                            result_box.assert_called_once_with(window)
                            success.setWindowTitle.assert_called_once_with("导出成功")
                            success.setText.assert_called_once_with(f"报告已保存到：\n{saved_path}")
                            success.setStandardButtons.assert_called_once_with(
                                QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Ok,
                            )
                            success.exec.assert_called_once()
                            logger.assert_not_called()
                            if outcome == "audit-denied":
                                success.setInformativeText.assert_called_once_with({
                                    "en": "The report was saved, but the export could not be recorded in the audit log.",
                                    "zh": "报告已保存，但未能将本次导出记录写入审计日志。",
                                }[language])
                                assert audit_marker not in str(success.mock_calls)
                            else:
                                success.setInformativeText.assert_not_called()
                        elif outcome == "audit-unexpected":
                            result_box.assert_not_called()
                        if outcome == "audit-unexpected":
                            assert len(dispatch_errors) == 1 and type(dispatch_errors[0]) is RuntimeError
                        else:
                            assert not dispatch_errors
                        assert reads == ([300, 300] if outcome == "saved" else [300])
                    finally:
                        watchdog.stop()
                        page.close()
                        page.deleteLater()
                        app.processEvents()
        finally:
            i18n.set_language(original_language)

    def _check_report_export_preference(self, monkeypatch):
        from types import SimpleNamespace

        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

        from app.ui.main_window import MainWindow
        from app.ui.pages import report as page_module
        from app.ui.theme import QSS
        from core.models import DiagnosticReport

        class State(QObject):
            report_changed = Signal(object)
            report = None

        monkeypatch.setattr(page_module, "read_audit", lambda _: [])
        app = QApplication.instance() or QApplication(["report-export-default", "-platform", "offscreen"])
        state = State()
        values = {"report_format": "json"}
        state.settings = SimpleNamespace(get=values.get, get_bool=lambda _key: True)
        host = QWidget()
        host.setStyleSheet(QSS)
        layout = QVBoxLayout(host)
        before = QPushButton("Synthetic preceding control")
        layout.addWidget(before)
        page = page_module.ReportPage(state)
        layout.addWidget(page)
        captured = []
        monkeypatch.setattr(page, "_confirm_full_export", captured.append)
        window = SimpleNamespace(settings=state.settings, report_page=page)
        controls = dict(page.export_buttons)
        original_language = i18n.get_language()

        def order():
            widgets = [page._export_button_row.itemAt(i).widget() for i in range(3)]
            return [next(fmt for fmt, button in controls.items() if button is widget) for widget in widgets]

        try:
            i18n.set_language("en")
            page.retranslate()
            tip = controls["text"].toolTip()
            assert "excerpts from warnings and critical results" in tip and "HTML or JSON" in tip
            host.show()
            app.processEvents()
            for button in controls.values():
                assert not button.isEnabled()
                button.click()
            before.setFocus()
            QTest.keyClick(before, Qt.Key.Key_Tab)
            assert app.focusWidget() not in controls.values()
            assert not captured

            state.report = DiagnosticReport(host="synthetic")
            state.report_changed.emit(state.report)
            before.setFocus()
            QTest.keyClick(before, Qt.Key.Key_Tab)
            assert app.focusWidget() is controls["json"]
            assert order() == ["json", "html", "text"]
            assert controls["json"].objectName() == "Primary"
            QTest.keyClick(controls["json"], Qt.Key.Key_Space)
            assert captured == ["json"]
            QTest.keyClick(controls["json"], Qt.Key.Key_Tab)
            assert app.focusWidget() is controls["html"]

            values["report_format"] = "text"
            MainWindow._on_setting_changed(window, "backup_keep_unrelated")
            assert order() == ["json", "html", "text"]
            MainWindow._on_setting_changed(window, "report_format")
            assert order() == ["text", "html", "json"]
            assert controls["text"].objectName() == "Primary"
            assert page.export_buttons == controls and app.focusWidget() is controls["html"]
            assert captured == ["json"]
            QTest.keyClick(controls["html"], Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert app.focusWidget() is controls["text"]
            i18n.set_language("zh")
            page.retranslate()
            assert app.focusWidget() is controls["text"] and controls["text"].text() == "导出 TXT"
            tip = controls["text"].toolTip()
            assert "仅包含异常或严重检测项的证据摘录" in tip and "HTML 或 JSON" in tip
            for fmt in ("text", "html", "json"):
                controls[fmt].click()
            assert captured == ["json", "text", "html", "json"]

            for invalid in ("unsupported", [], None):
                values["report_format"] = invalid
                MainWindow._on_setting_changed(window, "*")
                assert order() == ["html", "json", "text"]
                assert controls["html"].objectName() == "Primary"
            MainWindow._on_setting_changed(SimpleNamespace(settings=state.settings), "report_format")
            assert captured == ["json", "text", "html", "json"]
        finally:
            host.close()
            host.deleteLater()
            app.processEvents()
            i18n.set_language(original_language)

    def _check_full_report_confirmation(self, monkeypatch):
        from copy import deepcopy
        from core.settings import Settings

        from PySide6.QtCore import QObject, Qt, QTimer, Signal
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QMessageBox
        from app.ui.pages import report as page_module
        from core.models import DiagnosticReport

        class State(QObject):
            report_changed = Signal(object)
            report = None

        monkeypatch.setattr(page_module, "read_audit", lambda _: [])
        app = QApplication.instance() or QApplication(["report-confirm", "-platform", "offscreen"])
        state = State()
        settings = Settings("synthetic-unused-prefs.json", {})
        page = page_module.ReportPage(state, export_settings=settings)
        emitted = []
        notices = []

        def receive(request):
            assert page_module.valid_export_request(request)
            assert request.owner is page._export_owner and request is page._pending_export
            assert request.report is state.report and request.historical is state.report_historical
            assert request.settings is settings and request.policy is True
            assert page.consume_export_request(request)
            assert page._pending_export is None and page._export_owner is request.owner
            assert not page.consume_export_request(request)
            emitted.append(request)

        page.request_export.connect(receive)
        monkeypatch.setattr(QMessageBox, "information",
                            lambda parent, title, message: notices.append((title, message)))
        original_language = i18n.get_language()
        fixture = DiagnosticReport(host="synthetic-private.local", elevated=False)
        cases = (("en", False), ("en", True), ("zh", False), ("zh", True))
        try:
            def unexpected_box(*args, **kwargs):
                raise AssertionError("No report must not open export confirmation")

            with monkeypatch.context() as unavailable:
                unavailable.setattr(page_module, "QMessageBox", unexpected_box)
                for fmt, button in page.export_buttons.items():
                    assert not button.isEnabled()
                    button.click()
                    page._confirm_full_export(fmt)
                assert not emitted

            for language, historical in cases:
                i18n.set_language(language)
                for fmt in ("html", "json", "text"):
                    actions = ("return", "escape", "save", "replace", "clear")
                    if not historical:
                        actions += ("invalidate",)
                    for action in actions:
                        state.report = fixture
                        state.report_historical = historical
                        state.report_changed.emit(fixture)
                        assert page.export_buttons[fmt].isEnabled()
                        errors = []
                        seen = []

                        def active_box():
                            return next((box for box in page.findChildren(QMessageBox) if box.isVisible()), None)

                        def act():
                            box = active_box()
                            if box is None:
                                return
                            try:
                                assert box.textFormat() == Qt.TextFormat.PlainText
                                message = (i18n.t("report.export_confirm.message") + "\n\n"
                                           + i18n.t("report.export_confirm.evidence_on"))
                                if historical:
                                    message += "\n\n" + i18n.t("report.export_confirm.historical")
                                    if fmt == "json":
                                        message += "\n\n" + {
                                            "en": "The JSON file will not indicate that the app marked this checkup as historical.",
                                            "zh": "导出的 JSON 文件不会标注该体检已被应用标记为历史记录。",
                                        }[language]
                                assert box.text() == message
                                assert "synthetic-private.local" not in box.text()
                                upload_scope, sync_scope = {
                                    "en": ("LanPulse does not upload the file", "that service may still copy it"),
                                    "zh": ("LanPulse 不会上传该文件", "相关服务仍可能复制该文件"),
                                }[language]
                                assert upload_scope in box.text()
                                assert sync_scope in box.text()
                                cancel = box.defaultButton()
                                assert cancel is box.escapeButton()
                                assert box.buttonRole(cancel) == QMessageBox.ButtonRole.RejectRole
                                seen.append(True)
                                if action == "return":
                                    QTest.keyClick(box, Qt.Key.Key_Return)
                                elif action == "escape":
                                    QTest.keyClick(box, Qt.Key.Key_Escape)
                                else:
                                    if action == "replace":
                                        state.report = deepcopy(fixture)
                                        assert state.report == fixture and state.report is not fixture
                                        state.report_changed.emit(state.report)
                                    elif action == "invalidate":
                                        state.report_historical = True
                                        assert state.report is fixture
                                    elif action == "clear":
                                        state.report = None
                                    buttons = {b.text(): b for b in box.buttons()}
                                    assert len(buttons) == 3
                                    assert i18n.t("report.export_confirm.save_omit") in buttons
                                    save = buttons[i18n.t("report.export_confirm.save")]
                                    assert box.buttonRole(save) == QMessageBox.ButtonRole.AcceptRole
                                    QTest.mouseClick(save, Qt.MouseButton.LeftButton)
                                assert not box.isVisible()
                            except Exception as exc:
                                errors.append(exc)
                                box.reject()

                        def stop_waiting():
                            box = active_box()
                            if box is not None:
                                box.reject()

                        fallback = QTimer()
                        fallback.setSingleShot(True)
                        fallback.timeout.connect(stop_waiting)
                        fallback.start(2500)
                        QTimer.singleShot(0, act)
                        try:
                            page.export_buttons[fmt].click()
                        finally:
                            fallback.stop()
                        if errors:
                            raise errors[0]
                        assert seen == [True]
                        assert len(emitted) == (1 if action == "save" else 0), action
                        if emitted:
                            [request] = emitted
                            assert request.fmt == fmt and request.decision == "include"
                            assert request.report is fixture and request.historical is historical
                        assert page._export_owner is None and page._pending_export is None
                        assert settings.get("report_include_evidence") is True
                        expected_notice = (i18n.t("report.export_title"),
                                           i18n.t("report.export_confirm.changed"))
                        assert notices == ([expected_notice]
                                           if action in ("replace", "invalidate", "clear") else [])
                        emitted.clear()
                        notices.clear()
        finally:
            i18n.set_language(original_language)
            page.close()

    def _check_audit_keyboard_navigation(self, monkeypatch):
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from app.ui.pages import report as page_module

        class State(QObject):
            report_changed = Signal(object)
            report = None

        reads = []

        def read(limit):
            reads.append(limit)
            return [
                {"event": "rollback", "target": "fixture alpha", "ts_text": "2026-01-02 03:04:05"},
                {"event": "rollback", "target": "fixture beta", "ts_text": "2025-01-02 03:04:05"},
                {"event": "repair", "target": f"fixture repair first pass {len(reads)}"},
                {"event": "repair", "target": f"fixture repair second pass {len(reads)}", "ts_text": None},
                {"event": "scan", "target": "fixture legacy time", "ts_text": "local clock unavailable"},
                {"event": "scan", "target": "fixture long legacy time", "ts_text": "x" * 50},
            ]

        monkeypatch.setattr(page_module, "read_audit", read)
        app = QApplication.instance() or QApplication(["audit-keys", "-platform", "offscreen"])
        state = State()
        page = page_module.ReportPage(state)
        try:
            assert page.table.item(4, 0).text() == "local clock unavailable"
            assert page.table.item(5, 0).text() == "x" * 31 + "…"
            page.filter.setCurrentIndex(2)
            page.show()
            table = page.table
            table.setFocus()
            table.setCurrentCell(0, 0)
            app.processEvents()

            def assert_row(row, marker):
                assert table.currentRow() == row
                assert [index.row() for index in table.selectionModel().selectedRows()] == [row]
                assert marker in page.audit_detail.toPlainText()

            assert [table.item(row, 0).text() for row in range(2)] == [
                "2026-01-02 03:04:05", "2025-01-02 03:04:05",
            ]
            assert_row(0, "fixture alpha")
            QTest.keyClick(table, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
            assert_row(1, "fixture beta")
            assert '"ts_text": "2025-01-02 03:04:05"' in page.audit_detail.toPlainText()
            QTest.keyClick(table, Qt.Key.Key_Up)
            assert_row(0, "fixture alpha")
            QTest.keyClick(table, Qt.Key.Key_Down)
            assert_row(1, "fixture beta")

            # A different filter reuses row numbers but not record identities.
            page.filter.setCurrentIndex(1)
            assert [table.item(row, 0).text() for row in range(2)] == ["", ""]
            assert not page.audit_detail.toPlainText()
            assert table.currentRow() == -1
            assert not table.selectionModel().selectedRows()
            QTest.keyClick(table, Qt.Key.Key_Down)
            assert_row(0, "fixture repair first pass 1")
            QTest.keyClick(table, Qt.Key.Key_Down)
            assert_row(1, "fixture repair second pass 1")
            assert reads == [300]

            # Refresh keeps the filter but replaces every synthetic record.
            page.btn_refresh.click()
            assert page.filter.currentIndex() == 1
            assert not page.audit_detail.toPlainText()
            assert table.currentRow() == -1
            assert not table.selectionModel().selectedRows()
            QTest.keyClick(table, Qt.Key.Key_Down)
            assert_row(0, "fixture repair first pass 2")
            assert reads == [300, 300]
        finally:
            page.close()

    def _check_audit_read_failure(self, monkeypatch):
        import io
        import json
        import stat
        from types import SimpleNamespace
        from app import logging_setup
        from PySide6.QtCore import QObject, Signal
        from PySide6.QtWidgets import QApplication
        from app.ui.pages import report as page_module

        class State(QObject):
            report_changed = Signal(object)
            report = None

        marker = "synthetic-private-path"
        first = {"event": "repair", "target": "first synthetic", "ok": True}
        second = {"event": "backup", "target": "second synthetic", "ok": None}
        replacement = {"event": "rollback", "target": "replacement synthetic", "ok": False}
        states = iter((PermissionError(marker), [first, second], PermissionError(marker), [replacement]))
        reads = []

        def read(limit):
            reads.append(limit)
            result = next(states)
            opens = []
            def fake_stat(path):
                assert path == marker
                if isinstance(result, OSError):
                    raise result
                return SimpleNamespace(st_mode=stat.S_IFREG)

            def fake_open(path, mode, **kwargs):
                assert (path, mode) == (marker, "r")
                opens.append(path)
                return io.StringIO("\n".join(json.dumps(row) for row in reversed(result)))

            # Model stdlib isfile's suppression of stat errors for the old implementation.
            with monkeypatch.context() as fixture:
                fixture.setattr(logging_setup, "audit_path", lambda: marker)
                fixture.setattr(logging_setup, "os", SimpleNamespace(
                    stat=fake_stat, path=SimpleNamespace(isfile=lambda _: not isinstance(result, OSError)),
                ))
                fixture.setattr(logging_setup, "open", fake_open, raising=False)
                rows = logging_setup.read_audit(limit)
            if not isinstance(result, OSError):
                assert opens == [marker]
            return rows

        monkeypatch.setattr(page_module, "read_audit", read)
        app = QApplication.instance() or QApplication(["audit-read-failure", "-platform", "offscreen"])
        language = i18n.get_language()
        page = None
        try:
            i18n.set_language("en")
            page = page_module.ReportPage(State())
            page.resize(900, 650)
            page.show()
            app.processEvents()
            assert page.table.rowCount() == 0
            assert page.audit_count.isVisible() and page.audit_count.wordWrap()
            assert page.audit_count.text() == "Could not read audit history. Refresh to try again."
            assert marker not in page.audit_count.text()

            page.btn_refresh.click()
            assert page.table.rowCount() == 2 and page.audit_count.text() == i18n.t("report.count", n=2)
            page.table.selectRow(0)
            detail = page.audit_detail.toPlainText()
            assert json.loads(detail) == first
            page.btn_refresh.click()
            assert page.table.rowCount() == 2 and page.table.currentRow() == 0
            assert page.audit_detail.toPlainText() == detail
            assert page.audit_count.text() == "Could not refresh audit history. Showing previously loaded records."
            assert marker not in page.audit_count.text()

            i18n.set_language("zh")
            page.retranslate()
            assert page.audit_detail.toPlainText() == detail
            assert page.audit_count.text() == "无法刷新审计记录，当前显示上次读取的记录。"
            page.filter.setCurrentIndex(3)  # Backup only
            assert page.table.rowCount() == 1
            assert "上次读取" in page.audit_count.text()
            page.table.selectRow(0)
            assert json.loads(page.audit_detail.toPlainText()) == second
            page.filter.setCurrentIndex(0)
            page.btn_refresh.click()
            assert page.table.rowCount() == 1 and page.audit_count.text() == i18n.t("report.count", n=1)
            page.table.selectRow(0)
            assert json.loads(page.audit_detail.toPlainText()) == replacement
            assert reads == [300] * 4
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
                app.processEvents()
            i18n.set_language(language)

    def _check_audit_page_language_switch(self, monkeypatch):
        import io
        import stat
        import json
        from types import SimpleNamespace
        from app import logging_setup
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from app.ui.pages import report as page_module
        from core.checkup_comparison import CheckupComparison, compare_checkups
        from core.models import CheckResult, DiagnosticReport, Severity

        class State(QObject):
            report_changed = Signal(object)
            report = DiagnosticReport(host="<synthetic>", elevated=False)

        audit = [
            {"event": "repair", "target": "synthetic repair", "ok": True},
            {"event": "rollback", "target": "synthetic rollback", "ok": False},
            {"event": "backup", "target": "synthetic backup", "ok": None},
        ]
        reads = []
        path = "synthetic-audit.jsonl"
        lines = [
            json.dumps(audit[2]), 'null', json.dumps(audit[1]), '42',
            '["not a record"]', '{"truncated":', json.dumps(audit[0]), '"text"',
        ]

        def fixture_open(file, mode, *, encoding, errors):
            assert (file, mode, encoding, errors) == (path, "r", "utf-8", "replace")
            return io.StringIO("\n".join(lines))

        def read_fixture(limit):
            with monkeypatch.context() as fixture:
                fixture.setattr(logging_setup, "audit_path", lambda: path)
                fixture.setattr(logging_setup, "os", SimpleNamespace(
                    stat=lambda file: SimpleNamespace(st_mode=stat.S_IFREG if file == path else stat.S_IFDIR),
                    path=SimpleNamespace(isfile=lambda file: file == path),
                ))
                fixture.setattr(logging_setup, "open", fixture_open, raising=False)
                return logging_setup.read_audit(limit)

        # Absence, disappearance and a nonregular entry are not I/O failures.
        def absent(_path):
            raise FileNotFoundError(path)

        for fake_stat, opened_on_race in (
            (absent, False),
            (lambda _: SimpleNamespace(st_mode=stat.S_IFDIR), False),
            (lambda _: SimpleNamespace(st_mode=stat.S_IFIFO), False),
            (lambda _: SimpleNamespace(st_mode=stat.S_IFREG), True),
        ):
            opened = []

            def gone_after_stat(*args, **kwargs):
                opened.append(args[0])
                raise FileNotFoundError(path)

            with monkeypatch.context() as fixture:
                fixture.setattr(logging_setup, "audit_path", lambda: path)
                fixture.setattr(logging_setup, "os", SimpleNamespace(
                    stat=fake_stat, path=SimpleNamespace(isfile=lambda _: opened_on_race),
                ))
                fixture.setattr(logging_setup, "open", gone_after_stat, raising=False)
                assert logging_setup.read_audit() == []
            assert opened == ([path] if opened_on_race else [])

        # The limit counts real audit objects, not valid JSON scalars/arrays.
        for limit in (0, 1, 2, 300):
            assert read_fixture(limit) == audit[:limit]

        def read(limit):
            reads.append(limit)
            return read_fixture(limit)

        monkeypatch.setattr(page_module, "read_audit", read)
        app = QApplication.instance() or QApplication(["report-language-test", "-platform", "offscreen"])
        orig = i18n.get_language()
        page = None
        try:
            i18n.set_language("zh")
            state = State()
            page = page_module.ReportPage(state)
            accessible_filter = QAccessible.queryAccessibleInterface(page.filter)
            assert accessible_filter.text(QAccessible.Text.Description) == "审计事件筛选"
            accessible_table = QAccessible.queryAccessibleInterface(page.table)
            accessible_detail = QAccessible.queryAccessibleInterface(page.audit_detail)
            assert accessible_table.text(QAccessible.Text.Name) == "操作审计流水"
            assert accessible_detail.text(QAccessible.Text.Name) == "审计事件详情"
            page.filter.setCurrentIndex(2)
            page.show()
            page.table.setFocus()
            QTest.keyClick(page.table, Qt.Key.Key_Down)
            assert page.filter.currentText() == i18n.t("report.filter.rollback")
            assert page.table.rowCount() == 1
            assert page.table.item(0, 3).text() == i18n.t("report.fail")
            detail = page.audit_detail.toPlainText()
            assert "synthetic rollback" in detail
            for language, description in (("en", "Audit event filter"), ("zh", "审计事件筛选")):
                i18n.set_language(language)
                page.retranslate()
                assert page.filter.currentIndex() == 2 and page.table.rowCount() == 1
                assert page.filter.currentText() == i18n.t("report.filter.rollback")
                assert accessible_filter.text(QAccessible.Text.Description) == description
                names = (("Operation audit trail", "Audit event details") if language == "en"
                         else ("操作审计流水", "审计事件详情"))
                assert accessible_table.text(QAccessible.Text.Name) == names[0]
                assert accessible_detail.text(QAccessible.Text.Name) == names[1]
                assert accessible_filter.text(QAccessible.Text.Value) == page.filter.currentText()
                assert page.table.horizontalHeaderItem(3).text() == i18n.t("report.col_result")
                assert page.audit_count.text() == i18n.t("report.count", n=1)
                assert page.table.item(0, 3).text() == i18n.t("report.fail")
                assert page.table.currentRow() == 0 and page.audit_detail.toPlainText() == detail
                assert i18n.t("report.summary_unelevated") in page.report_summary.text()
                assert "<synthetic>" in page.report_summary.text()
                assert page.report_summary.textFormat() == Qt.TextFormat.PlainText
                assert i18n.t("dashboard.status_no_score") in page.report_summary.text()
            state.report.results.append(
                CheckResult(check_id="usable", title="Usable", category="Test", severity=Severity.OK),
            )
            state.report_changed.emit(state.report)
            for language, counts, privilege in (
                ("en", "1 assessed, 0 unavailable", " | ran without administrator privileges"),
                ("zh", "已评估 1 项，0 项未评估", "｜以普通权限运行"),
            ):
                i18n.set_language(language)
                page.retranslate()
                summary = page.report_summary.text()
                assert counts in summary
                assert summary.endswith(privilege)
            state.report.results.append(
                CheckResult(check_id="skipped", title="Skipped", category="Test", severity=Severity.SKIP),
            )
            state.report_changed.emit(state.report)
            for language, counts, privilege in (
                ("en", "1 assessed, 1 unavailable", " | ran without administrator privileges"),
                ("zh", "已评估 1 项，1 项未评估", "｜以普通权限运行"),
            ):
                i18n.set_language(language)
                page.retranslate()
                summary = page.report_summary.text()
                assert i18n.t("dashboard.status_partial_score", score=100) in summary
                assert counts in summary
                assert summary.endswith(privilege)
            i18n.set_language("en")
            page.retranslate()
            for index, event, severity in ((0, "repair", "report.ok"),
                                           (1, "repair", "report.ok"),
                                           (3, "backup", None)):
                page.filter.setCurrentIndex(index)
                assert page.table.rowCount() == (3 if index == 0 else 1)
                assert page.table.item(0, 1).text() == event
                assert page.table.item(0, 3).text() == (i18n.t(severity) if severity else "—")
            assert not page.audit_detail.toPlainText()
            # Tab leaves the audit grid without silently selecting the next record.
            page.filter.setCurrentIndex(0)
            page.activateWindow()
            app.processEvents()
            page.btn_refresh.setFocus()
            assert app.focusWidget() is page.btn_refresh
            QTest.keyClick(page.btn_refresh, Qt.Key.Key_Tab)
            assert app.focusWidget() is page.table
            page.table.setCurrentCell(1, page.table.columnCount() - 1)
            selected = page.table.item(1, 0).data(Qt.ItemDataRole.UserRole)
            assert selected == audit[1]
            detail = page.audit_detail
            original_json = detail.toPlainText()
            assert json.loads(original_json) == selected
            QTest.keyClick(page.table, Qt.Key.Key_Tab)
            assert app.focusWidget() is detail
            assert page.table.selectionModel().selectedRows()[0].row() == 1
            assert detail.toPlainText() == original_json
            assert detail.isReadOnly()
            assert detail.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
            QTest.keyClick(detail, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
            QTest.keyClick(detail, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
            assert detail.textCursor().selectedText() == "{"
            QTest.keyClick(detail, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert app.focusWidget() is page.table
            assert page.table.selectionModel().selectedRows()[0].row() == 1
            assert detail.toPlainText() == original_json
            QTest.keyClick(page.table, Qt.Key.Key_Up)
            assert page.table.selectionModel().selectedRows()[0].row() == 0
            assert json.loads(detail.toPlainText()) == audit[0]

            comparison = page.comparison_summary
            assert comparison.isHidden()
            state.checkup_comparison = CheckupComparison(True, 1, 2, 3, 4)
            state.report_changed.emit(state.report)
            assert not comparison.isHidden()
            for language in ("zh", "en"):
                i18n.set_language(language)
                page.retranslate()
                assert i18n.t("report.comparison_counts", lower=1, higher=2, same=3, excluded=4) in comparison.text()
                assert i18n.t("report.comparison_caution") in comparison.text()
                assert comparison.textFormat() == Qt.TextFormat.PlainText
            for result, key in ((CheckupComparison(False), "report.comparison_scope_differs"),
                                (CheckupComparison(True, excluded=1), "report.comparison_no_match")):
                state.checkup_comparison = result
                state.report_changed.emit(state.report)
                assert i18n.t(key) in comparison.text()
            before = DiagnosticReport(checkup_scope=("full", False, "auto", 1.0, "tw"))
            state.report.checkup_scope = ("web", False, "auto", 1.0, "hk")
            state.checkup_comparison = compare_checkups(before, state.report)
            state.report_changed.emit(state.report)
            for language, message in (
                ("zh", "无法对比前后体检：检测场景不同；实际区域配置不同。"),
                ("en", "Before/after comparison unavailable: checkup scenario differs; effective regional profile differs."),
            ):
                i18n.set_language(language)
                page.retranslate()
                assert comparison.text() == message
            state.report.checkup_scope = None
            state.checkup_comparison = compare_checkups(before, state.report)
            state.report_changed.emit(state.report)
            assert comparison.text() == "Before/after comparison unavailable: checkup scope was not recorded or is invalid."
            state.checkup_comparison = None
            state.report_changed.emit(state.report)
            assert comparison.isHidden() and not comparison.text()
            assert reads == [300]  # Retranslation must not reread local audit data.
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
                app.processEvents()
            i18n.set_language(orig)

    def _check_backup_language_switch(self, monkeypatch):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtGui import QAccessible
        from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QPushButton
        from app.ui.pages.backup import BackupPage
        from core.backup import BackupItem, BackupSession, rollback_confirmation_fingerprint

        class State(QObject):
            backups_changed = Signal()

        app = QApplication.instance() or QApplication(["backup-language-test", "-platform", "offscreen"])
        state = State()
        restored = BackupSession("synthetic-restored", 1_700_000_000, "repair", "<synthetic folder>",
                                 note="Synthetic note", restored_at=1_700_000_500)
        restorable = BackupSession("synthetic-hosts", 1_700_000_001, "repair", "<synthetic folder>",
                                   host="<synthetic host>", items=[
                                       BackupItem("sample", "hosts", "<synthetic item>",
                                                  {"created_file": True}),
                                   ])
        state.store = SimpleNamespace(list_sessions=Mock(return_value=[restored, restorable]))
        orig = i18n.get_language()
        page = None
        emitted = []
        shown = []
        decision = QDialog.DialogCode.Rejected

        def fake_exec(box):
            labels=box.findChildren(QLabel)
            panes={pane.accessibleName():pane for pane in box.findChildren(QPlainTextEdit)}
            assert len(box.findChildren(QPlainTextEdit))==2
            assert set(panes)=={i18n.t("backup.confirm_items_accessible"),i18n.t("backup.confirm_warning_accessible")}
            items=panes[i18n.t("backup.confirm_items_accessible")]
            warnings=panes[i18n.t("backup.confirm_warning_accessible")]
            assert items.isReadOnly() and warnings.isReadOnly()
            assert items.toPlainText()=="1. <synthetic item>"
            assert warnings.toPlainText()==i18n.t("backup.confirm_hosts_created")+"\n"+i18n.t("backup.confirm_tail")
            body="\n".join(label.text() for label in labels)+"\n"+items.toPlainText()+"\n"+warnings.toPlainText()
            defaults=[button.text() for button in box.findChildren(QPushButton) if button.isDefault()]
            assert len(defaults)==1
            assert all(label.textFormat()==Qt.TextFormat.PlainText for label in labels)
            shown.append((box.windowTitle(),body,defaults[0],Qt.TextFormat.PlainText))
            return decision

        def assert_accessible_region_names():
            for widget, name in ((page.table, "backup.accessible.sessions"),
                                 (page.detail, "backup.accessible.details")):
                expected = i18n.t(name)
                assert widget.accessibleName() == expected
                interface = QAccessible.queryAccessibleInterface(widget)
                assert interface is not None and interface.text(QAccessible.Text.Name) == expected

        monkeypatch.setattr(QDialog, "exec", fake_exec)
        try:
            i18n.set_language("zh")
            page = BackupPage(state)
            assert_accessible_region_names()
            page.request_rollback.connect(lambda sid,digest: emitted.append((sid,digest)))
            assert not page.btn_rollback.isEnabled()
            assert page._current_session() is restored
            page.table.selectRow(1)
            for language in ("en", "zh"):
                i18n.set_language(language)
                page.retranslate()
                assert_accessible_region_names()
                assert page.table.horizontalHeaderItem(0).text() == i18n.t("backup.col_time")
                assert page.count_label.text() == i18n.t("backup.count", n=2)
                assert page.table.selectionModel().selectedRows()[0].row() == 1
                assert page._current_session() is restorable
                assert i18n.t("backup.host") in page.detail.toPlainText()
                assert "<synthetic host>" in page.detail.toPlainText()
                assert "<synthetic item>" in page.detail.toPlainText()
                assert page.btn_rollback.isEnabled()
                page._do_rollback()
                title, body, default, fmt = shown[-1]
                assert title == i18n.t("backup.confirm_title")
                assert default == i18n.t("backup.confirm_cancel")
                assert fmt == Qt.TextFormat.PlainText
                assert i18n.t("backup.confirm_hosts_created") in body
                assert i18n.t("backup.confirm_tail") in body
                assert not emitted
            decision = QDialog.DialogCode.Accepted
            newest = BackupSession("synthetic-newest", 1_700_000_002, "repair", "<synthetic folder>",
                                   items=[BackupItem("sample", "hosts", "<different item>", {})])
            state.store.list_sessions.assert_called_once_with()
            state.store.list_sessions.return_value = [newest, restored, restorable]
            state.backups_changed.emit()
            assert page.table.selectionModel().selectedRows()[0].row() == 2
            assert page._current_session() is restorable
            assert "<synthetic item>" in page.detail.toPlainText()
            page._do_rollback()
            assert emitted == [("synthetic-hosts",rollback_confirmation_fingerprint(restorable))]
            assert "<synthetic item>" in shown[-1][1] and "<different item>" not in shown[-1][1]
            state.store.list_sessions.return_value = [newest, restored]
            n_dialogs = len(shown)
            for _ in range(2):
                page.refresh()
                assert page._current_session() is None
                assert not page.table.selectionModel().selectedRows()
                assert not page.table.currentIndex().isValid()
                assert not page.btn_rollback.isEnabled()
                assert "<synthetic item>" not in page.detail.toPlainText()
                page._do_rollback()
                assert len(shown) == n_dialogs and emitted == [("synthetic-hosts",rollback_confirmation_fingerprint(restorable))]
            state.store.list_sessions.return_value = []
            page.refresh()
            assert i18n.t("backup.empty_title") in page.detail.toPlainText()
            assert not page.btn_rollback.isEnabled()
            i18n.set_language("en")
            page.retranslate()
            assert i18n.t("backup.empty_title") in page.detail.toPlainText()
            assert not page.btn_rollback.isEnabled()
            assert state.store.list_sessions.call_count == 5
            state.store.list_sessions.return_value = [newest]
            page.refresh()
            assert page._current_session() is None
            assert not page.btn_rollback.isEnabled()
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
                app.processEvents()
            i18n.set_language(orig)

    def _check_manual_backup_completion_feedback(self, monkeypatch):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

        from app.ui import main_window
        from core.backup import BackupItem, BackupSession

        app = QApplication.instance() or QApplication(["backup-feedback", "-platform", "offscreen"])
        previous_language = i18n.get_language()
        audit = Mock()
        monkeypatch.setattr(main_window, "write_audit", audit)
        try:
            for locale in ("en", "zh"):
                i18n.set_language(locale)
                for mode in ("empty", "audit-error", "nonempty", "worker-error"):
                    window = QWidget()
                    window._pending_kind = "backup"
                    window._dispatch_task_done = lambda value: main_window.MainWindow._dispatch_task_done(window, value)
                    window._dispatch_task_failed = lambda msg: main_window.MainWindow._dispatch_task_failed(window, msg)
                    window.pt = Mock()
                    window.state = SimpleNamespace(set_last_backup=Mock(), report_historical=False)
                    window.toast = Mock()
                    window.backup_page = Mock()
                    window._set_status = Mock()
                    warning_expected = mode in ("empty", "audit-error")
                    def after_dispatch():
                        visible = [box for box in window.findChildren(QMessageBox) if box.isVisible()]
                        assert bool(visible) == warning_expected
                    window._flush_pending_update_check = Mock(side_effect=after_dispatch)
                    audit.reset_mock(side_effect=True)
                    session = BackupSession("fixture-id", 1, "manual", "PRIVATE-PATH", note="PRIVATE-NOTE")
                    critical = Mock()
                    monkeypatch.setattr(QMessageBox, "critical", critical)
                    window.show()
                    try:
                        if mode == "worker-error":
                            main_window.MainWindow._on_task_failed(window, "synthetic failure")
                            critical.assert_called_once()
                            audit.assert_not_called()
                            window.state.set_last_backup.assert_not_called()
                            window.toast.show_message.assert_not_called()
                        else:
                            ok = mode == "nonempty"
                            if ok:
                                session.items.append(BackupItem("fixture", "fixture", "item", {}))
                            if mode == "audit-error":
                                audit.side_effect = OSError("synthetic audit disk error")
                                with pytest.raises(OSError, match="synthetic audit disk error"):
                                    main_window.MainWindow._on_task_done(window, session)
                            else:
                                main_window.MainWindow._on_task_done(window, session)
                            critical.assert_not_called()
                            window.state.set_last_backup.assert_called_once_with(session)
                            window.backup_page.refresh.assert_called_once_with()
                            audit.assert_called_once()
                            assert audit.call_args.kwargs["ok"] is ok
                            assert audit.call_args.kwargs["session_id"] == "fixture-id"
                            if ok:
                                window.toast.show_message.assert_called_once()
                            else:
                                window.toast.show_message.assert_not_called()
                                [box] = [box for box in window.findChildren(QMessageBox) if box.isVisible()]
                                assert box.windowModality() is Qt.WindowModality.WindowModal
                                assert box.icon() is QMessageBox.Icon.Warning
                                assert box.windowTitle() == i18n.t("msg.backup_empty_title")
                                assert box.text() == i18n.t("msg.backup_empty_body")
                                assert "PRIVATE" not in box.text()
                                QTest.keyClick(box, Qt.Key.Key_Return)
                                assert not any(b.isVisible() for b in window.findChildren(QMessageBox))
                        window.pt.stop.assert_called_once()
                        window._flush_pending_update_check.assert_called_once()
                        assert window._pending_kind == ""
                    finally:
                        window.close()
                        window.deleteLater()
                        app.processEvents()
        finally:
            i18n.set_language(previous_language)

    def _check_backup_keyboard_tab_preserves_selection(self, monkeypatch):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtTest import QSignalSpy, QTest
        from PySide6.QtWidgets import QApplication

        from app.ui.pages.backup import BackupPage
        from core.backup import BackupItem, BackupSession

        class State(QObject):
            backups_changed = Signal()

        app = QApplication.instance() or QApplication(["backup-keyboard", "-platform", "offscreen"])
        sessions = [
            BackupSession(f"synthetic-{index}", 1_700_000_000 + index, "manual", "<synthetic folder>",
                          items=[BackupItem("fixture", "fixture", f"fixture-note-{index}", {})])
            for index in range(3)
        ]
        state = State()
        state.store = SimpleNamespace(list_sessions=Mock(return_value=sessions))
        forbidden = Mock(side_effect=AssertionError("keyboard focus must not initiate rollback"))
        monkeypatch.setattr(BackupPage, "_do_rollback", forbidden)
        page = BackupPage(state)
        rollback = QSignalSpy(page.request_rollback)
        create = QSignalSpy(page.request_create)
        page.resize(1100, 650)
        page.show()
        try:
            page.btn_new.setFocus()
            app.processEvents()
            QTest.keyClick(page.btn_new, Qt.Key.Key_Tab)
            assert app.focusWidget() is page.table
            assert page._current_session() is sessions[0]

            QTest.keyClick(page.table, Qt.Key.Key_Down)
            QTest.keyClick(page.table, Qt.Key.Key_Right)
            QTest.keyClick(page.table, Qt.Key.Key_Right)
            assert (page.table.currentRow(), page.table.currentColumn()) == (1, 2)
            assert page._current_session() is sessions[1]
            QTest.keyClick(page.table, Qt.Key.Key_Tab)
            assert page._current_session() is sessions[1]
            assert app.focusWidget() is page.detail and "fixture-note-1" in page.detail.toPlainText()
            original_language = i18n.get_language()
            try:
                for language in ("en", "zh"):
                    i18n.set_language(language)
                    page.retranslate()
                    assert app.focusWidget() is page.detail and page._current_session() is sessions[1]
                    assert page.detail.isReadOnly()
                    QTest.keyClick(page.detail, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
                    QTest.keyClick(
                        page.detail, Qt.Key.Key_End,
                        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
                    )
                    assert "fixture-note-1" in page.detail.textCursor().selectedText()
            finally:
                i18n.set_language(original_language)
                page.retranslate()
            QTest.keyClick(page.detail, Qt.Key.Key_Tab)
            assert app.focusWidget() is page.btn_rollback
            assert page._current_session() is sessions[1]
            QTest.keyClick(page.btn_rollback, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert app.focusWidget() is page.detail
            QTest.keyClick(page.detail, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert app.focusWidget() is page.table and page._current_session() is sessions[1]
            QTest.keyClick(page.table, Qt.Key.Key_Up)
            assert page._current_session() is sessions[0]
            assert rollback.count() == 0 and create.count() == 0
            forbidden.assert_not_called()
            state.store.list_sessions.assert_called_once_with()
        finally:
            page.close()
            page.deleteLater()
            app.processEvents()

    def _check_diagnosis_language_and_selection(self):
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from app.ui.pages.diagnose import DiagnosePage
        from core.models import DiagnosticReport, Severity

        def check_accessible_severity(page, results):
            table = page.table
            expected = [i18n.t("sev.failed") if result.failed else i18n.t(f"sev.{result.severity.value}") for result in results]
            interface = QAccessible.queryAccessibleInterface(table)
            cells = [interface.child(i) for i in range(interface.childCount())]
            names = [cell.text(QAccessible.Text.Name) for cell in cells
                     if cell is not None and cell.role() == QAccessible.Role.Cell]
            for row, label in enumerate(expected):
                item = table.item(row, 1)
                assert not item.text()  # Still drawn only by the visible badge.
                assert item.data(Qt.ItemDataRole.AccessibleTextRole) == label
                assert label in names
                badge = table.cellWidget(row, 1).layout().itemAt(0).widget()
                assert badge._sev == ("failed" if results[row].failed else results[row].severity.value)

        def check_chips(page):
            pairs = [
                (page.summary_chips.itemAt(i).widget(), page.summary_chips.itemAt(i + 1).widget())
                for i in range(0, page.summary_chips.count(), 2)
            ]
            chips = {badge._sev: (badge.toolTip(), count.text()) for badge, count in pairs}
            assert chips["failed"] == (i18n.t("page.diagnose.chip_tip", label=i18n.t("sev.failed"), n=2), "×2")
            assert chips["skip"] == (i18n.t("page.diagnose.chip_tip", label=i18n.t("sev.skip"), n=1), "×1")
            assert "critical" not in chips  # The old failed result is not a graded warning.

        class State(QObject):
            report_changed = Signal(object)
            report = None

        app = QApplication.instance() or QApplication(["diagnosis-locale-test", "-platform", "offscreen"])
        page = None
        orig = i18n.get_language()
        try:
            i18n.set_language("zh")
            state = State()
            page = DiagnosePage(state)
            first = self._result()
            second = self._result()
            second.severity = Severity.CRITICAL
            second.evidence = {"lab": "<synthetic marker>" + "X" * 4200}
            second.error = "<synthetic error>"
            skipped = self._result()
            skipped.severity = Severity.SKIP
            failed_skip = self._result()
            failed_skip.severity = Severity.SKIP
            failed_skip.error = "synthetic registry failure"
            results = [first, second, skipped, failed_skip]
            state.report = DiagnosticReport(host="<synthetic pc>", results=results)
            raw_snapshot = state.report.to_dict()
            score_before = state.report.score
            state.report_changed.emit(state.report)
            page.resize(1000, 700)
            page.show()
            page.table.setFocus()
            app.processEvents()
            QTest.keyClick(page.table, Qt.Key.Key_Down)
            assert page.table.currentRow() == 1
            check_accessible_severity(page, results)
            check_chips(page)
            assert page.detail_badge._sev == "failed"
            detail_zh = page.detail_view.toPlainText()
            assert "静态文案" not in detail_zh
            assert "已截断" in detail_zh and "<synthetic marker>" in detail_zh
            i18n.set_language("en")
            page.retranslate()
            assert page.table.selectionModel().selectedRows()[0].row() == 1
            assert page.table.horizontalHeaderItem(0).text() == i18n.t("diagnose.col_check")
            check_accessible_severity(page, results)
            check_chips(page)
            assert page.detail_badge._sev == "failed"
            detail_en = page.detail_view.toPlainText()
            assert detail_en != detail_zh and "(truncated)" in detail_en
            assert "<synthetic marker>" in detail_en and "Check failed: <synthetic error>" in detail_en
            assert page.table.columnWidth(1) >= page.table.cellWidget(1, 1).layout().itemAt(0).widget().width()
            QTest.keyClick(page.table, Qt.Key.Key_Tab)
            detail = page.detail_view
            assert app.focusWidget() is detail
            QTest.keyClick(detail, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
            QTest.keyClick(
                detail, Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
            )
            assert "Check failed: <synthetic error>" in detail.textCursor().selectedText()
            assert detail.isReadOnly()
            assert not detail.openExternalLinks()
            assert detail.textInteractionFlags() == (
                Qt.TextInteractionFlag.TextBrowserInteraction | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            QTest.keyClick(detail, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert app.focusWidget() is page.table
            assert page.table.currentRow() == 1
            assert detail.toPlainText() == detail_en
            QTest.keyClick(page.table, Qt.Key.Key_Down)
            assert page.table.currentRow() == 2 and page.detail_badge._sev == "skip"
            assert "Check failed:" not in detail.toPlainText()
            assert state.report.to_dict() == raw_snapshot and state.report.score == score_before

            state.report = DiagnosticReport(host="new synthetic pc", results=[])
            state.report_changed.emit(state.report)
            assert not page.detail_view.toPlainText()
            assert page.detail_title.text() == i18n.t("diagnose.pick_one")
            assert page.detail_badge.isHidden()
            assert page.table.rowCount() == 0
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
                app.processEvents()
            i18n.set_language(orig)

    def test_no_placeholder_leaks(self):
        from app.ui.i18n_ui import tr_result_summary

        orig = i18n.get_language()
        try:
            for lang in ("zh", "en"):
                i18n.set_language(lang)
                out = tr_result_summary(self._result())
                assert "{" not in out, f"{lang} 出现未填充占位符: {out}"
        finally:
            i18n.set_language(orig)
        self._check_diagnosis_language_and_selection()


class TestArgResolver:
    def test_plain_values_pass_through(self):
        from core.i18n_args import resolve_args

        out = resolve_args({"ip": "10.0.0.1", "n": 3})
        assert out == {"ip": "10.0.0.1", "n": 3}

    def test_key_values_translated(self):
        from core.i18n_args import resolve_args

        orig = i18n.get_language()
        try:
            i18n.set_language("en")
            out = resolve_args({"mode": "value.static"})
            assert out["mode"] == i18n_en.CATALOG["value.static"]
        finally:
            i18n.set_language(orig)

    def test_parts_joined(self):
        from core.i18n_args import resolve_args

        out = resolve_args({"profiles_parts": ["profile.domain", "profile.public"]})
        assert "profiles" in out
        assert out["profiles"]


# --------------------------------------------------------------------------- #
class TestSettings:
    @pytest.fixture
    def settings(self, tmp_path):
        from core.settings import load_settings

        return load_settings(str(tmp_path / "settings.json"))

    def test_defaults_when_missing(self, settings):
        assert settings.get("language") == "auto"
        assert settings.get_int("backup_keep") == 30

    def test_persist_roundtrip(self, settings, tmp_path):
        from core.settings import load_settings

        settings.set("language", "en")
        again = load_settings(str(tmp_path / "settings.json"))
        assert again.get("language") == "en"

    def test_corrupt_file_does_not_crash(self, tmp_path):
        from core.settings import load_settings

        p = tmp_path / "settings.json"
        p.write_text("{ this is not json", encoding="utf-8")
        s = load_settings(str(p))
        assert s.get("language") == "auto"
        # 损坏文件应被备份，避免用户无感知地丢失原设置
        assert (tmp_path / "settings.json.invalid").is_file()

    def test_change_listener_fires(self, settings):
        seen = []
        settings.on_change(lambda k, v: seen.append((k, v)))
        settings.set("language", "en")
        assert seen == [("language", "en")]

    def test_unknown_keys_preserved(self, settings):
        settings.set("future_option", 42)
        assert settings.get("future_option") == 42
