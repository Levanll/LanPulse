"""Verify the DNS action label and hint through the Qt controls, offline."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from app.ui.pages.dns import DNS_PLANS, DnsPage
from core import i18n


class _State(QObject):
    report_changed = Signal(object)
    report = None


def test_dns_action_copy_tracks_language_and_keeps_the_selected_plan():
    app = QApplication.instance() or QApplication(["dns-action-copy", "-platform", "offscreen"])
    old_language = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        page = DnsPage(_State())
        spy = QSignalSpy(page.request_apply_plan)
        assert page.btn_apply.text() == "Apply selected plan"

        for index, plan in enumerate(DNS_PLANS):
            page._select_plan(plan["id"])
            for language in ("zh", "en"):
                i18n.set_language(language)
                page.retranslate()
                assert spy.count() == index
                if plan["servers"]:
                    assert page.btn_apply.text() == {
                        "zh": "应用所选方案", "en": "Apply selected plan",
                    }[language]
                    assert " / ".join(plan["servers"]) in page.plan_hint.text()
                    assert page.plan_hint.text().startswith({
                        "zh": "将把当前上网网卡", "en": "Change DNS on the current Internet adapter",
                    }[language])
                else:
                    assert page.btn_apply.text() == {
                        "zh": "恢复自动获取", "en": "Restore automatic DNS",
                    }[language]
                    assert page.plan_hint.text().startswith({
                        "zh": "将把 DNS 恢复为由 DHCP", "en": "Restore automatic DNS from DHCP",
                    }[language])
                assert {"zh": "DoH/DoT 及回退设置不在本备份范围内",
                        "en": "DoH/DoT and fallback settings are outside this backup"}[language] in page.plan_hint.text()

            # No actual change handler is connected; only observe the signal.
            page.btn_apply.click()
            assert spy.at(index) == [plan["id"], plan["servers"]]
        _check_keyboard_plan_choice(page, app)
    finally:
        i18n.set_language(old_language)
        if page is not None:
            page.close()
            page.deleteLater()
        app.processEvents()


def _check_keyboard_plan_choice(page, app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QRadioButton

    page._select_plan("ali_tencent")
    spy = QSignalSpy(page.request_apply_plan)
    page.resize(1024, 768)
    page.show()
    page.btn_apply.setFocus()
    app.processEvents()
    for _ in range(8):
        QTest.keyClick(app.focusWidget(), Qt.Key.Key_Tab)
        if isinstance(app.focusWidget(), QRadioButton):
            break
    assert isinstance(app.focusWidget(), QRadioButton)
    assert app.focusWidget() is page._plan_controls["ali_tencent"]
    assert app.focusWidget().isChecked()

    # Direction keys follow the visible 2-by-2 layout. Selecting is not applying.
    for key, expected in (
        (Qt.Key.Key_Right, "dns114"), (Qt.Key.Key_Down, "dhcp"),
        (Qt.Key.Key_Left, "overseas"), (Qt.Key.Key_Right, "dhcp"),
    ):
        QTest.keyClick(app.focusWidget(), key)
        assert page._selected_plan == expected
        assert app.focusWidget() is page._plan_controls[expected]
        assert [pid for pid, choice in page._plan_controls.items() if choice.isChecked()] == [expected]
        assert spy.count() == 0

    dhcp = page._plan_controls["dhcp"]
    accessible = QAccessible.queryAccessibleInterface(dhcp)
    assert accessible.role() == QAccessible.Role.RadioButton
    assert accessible.text(QAccessible.Text.Name) == "Automatic (router-assigned)"
    i18n.set_language("zh")
    page.retranslate()
    assert dhcp.isChecked() and app.focusWidget() is dhcp
    assert accessible.text(QAccessible.Text.Name) == "自动获取（路由器下发）"
    assert page.btn_apply.text() == "恢复自动获取"

    # The checked choice is the group's single tab stop in either direction.
    QTest.keyClick(dhcp, Qt.Key.Key_Tab)
    assert app.focusWidget() is page.btn_apply
    QTest.keyClick(page.btn_apply, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert app.focusWidget() is dhcp
    QTest.keyClick(dhcp, Qt.Key.Key_Tab)
    assert app.focusWidget() is page.btn_apply and spy.count() == 0
    QTest.keyClick(page.btn_apply, Qt.Key.Key_Space)
    assert spy.count() == 1 and spy.at(0) == ["dhcp", []]

    card = page._plan_cards["dns114"]
    QTest.mouseClick(card, Qt.MouseButton.RightButton, pos=QPoint(2, 2))
    assert page._selected_plan == "dhcp"
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert page._selected_plan == "dns114" and page._plan_controls["dns114"].isChecked()
    assert spy.count() == 1


def test_dns_encryption_scope_in_actual_confirmations_and_readback_copy():
    """Only existing DNS address changes/rollback show the new scope; no setters."""
    from PySide6.QtCore import QPoint, QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QWidget
    from app.ui.pages.backup import _confirm_session_rollback
    from app.ui.pages.repair import RepairConfirmationDialog, confirm_repair_actions
    from core.backup import BackupItem, BackupSession
    from core.i18n import t

    app = QApplication.instance() or QApplication(["dns-encryption-copy", "-platform", "offscreen"])
    old = i18n.get_language()
    parent = QWidget()
    parent.resize(813, 700)
    parent.show()
    app.processEvents()

    def inspect_modal(call, check):
        seen, errors = [], []
        def inspect():
            seen.append(True)
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, QDialog)
                check(dialog)
            except BaseException as exc:
                errors.append(exc)
            finally:
                if dialog is not None:
                    dialog.reject()
        def watchdog():
            errors.append(AssertionError("confirmation did not close after inspection"))
            for widget in app.topLevelWidgets():
                if isinstance(widget, QDialog) and widget.isVisible():
                    widget.reject()
        timer = QTimer(parent)
        timer.setSingleShot(True)
        timer.timeout.connect(watchdog)
        timer.start(5000)
        try:
            QTimer.singleShot(0, inspect)
            assert call() is False
            assert seen == [True] and not errors, errors
        finally:
            timer.stop()
            timer.deleteLater()

    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            scope = ("不备份 DoH/DoT 模板" if lang == "zh"
                     else "DoH/DoT templates, upgrade/fallback and policy are not backed up")
            cancel_advice = ("若必须使用加密 DNS，请取消" if lang == "zh"
                             else "If encrypted DNS is required, cancel")
            no_downgrade = ("不要为排障关闭加密或启用未加密回退" if lang == "zh"
                            else "Do not disable encryption or enable unencrypted fallback")
            rollback_limit = ("未确认这些设置恢复" if lang == "zh"
                              else "their restoration is unverified")

            def check_repair(dialog, address_change):
                assert isinstance(dialog, RepairConfirmationDialog)
                assert dialog.body.isReadOnly() and dialog.body.isVisible()
                body = dialog.body.toPlainText()
                for fragment in (scope, cancel_advice, no_downgrade, rollback_limit):
                    assert (fragment in body) == address_change
                if address_change:
                    assert t("page.repair.confirm_dns_fresh_snapshot") in body
                    assert t("backup.confirm_dns_registration") in body
                else:
                    assert t("page.repair.confirm_dns_flush") in body
                assert dialog.no_btn.isVisible() and dialog.no_btn.isDefault()
                assert dialog.rect().contains(dialog.no_btn.mapTo(dialog, QPoint(dialog.no_btn.width()-1, dialog.no_btn.height()-1)))

            for ids, address_change in ((["dns.set_public"], True),
                                        (["dns.restore_dhcp"], True),
                                        (["dns.flush_cache"], False)):
                inspect_modal(lambda: confirm_repair_actions(parent, ids, backup_root="synthetic"),
                              lambda dialog: check_repair(dialog, address_change))

            observed_fonts = []
            def check_backup(dialog, address_change):
                panes = {w.accessibleName(): w for w in dialog.findChildren(QPlainTextEdit)}
                assert len(dialog.findChildren(QPlainTextEdit)) == 2
                assert set(panes) == {t("backup.confirm_items_accessible"), t("backup.confirm_warning_accessible")}
                detail = panes[t("backup.confirm_items_accessible")]
                tail = panes[t("backup.confirm_warning_accessible")]
                assert detail.toPlainText() == "1. Synthetic item" and detail.isReadOnly()
                assert tail.isReadOnly() and tail.isVisible() and tail.tabChangesFocus()
                assert tail.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
                assert any(w.isVisible() and w.text() == t("backup.confirm_warning_accessible")
                           for w in dialog.findChildren(QLabel))
                expected = ([t("backup.confirm_dns_registration")] if address_change else []) + [t("backup.confirm_tail")]
                assert tail.toPlainText() == "\n".join(expected)
                for fragment in (scope, cancel_advice, rollback_limit):
                    assert (fragment in tail.toPlainText()) == address_change
                assert dialog.height() <= parent.height() and dialog.width() <= 620
                assert detail.viewport().height() > 0 and tail.viewport().height() > 0
                assert tail.horizontalScrollBar().maximum() == 0
                assert dialog.rect().contains(tail.mapTo(dialog, QPoint(0, 0)))
                assert dialog.rect().contains(tail.mapTo(dialog, QPoint(tail.width()-1, tail.height()-1)))
                assert dialog.rect().contains(detail.mapTo(dialog, QPoint(0, 0)))
                assert dialog.rect().contains(detail.mapTo(dialog, QPoint(detail.width()-1, detail.height()-1)))
                assert detail.mapTo(dialog, QPoint(0, detail.height()-1)).y() < tail.mapTo(dialog, QPoint(0, 0)).y()
                # The warning starts at its top and is actually reachable, not just retained in text.
                assert tail.verticalScrollBar().value() == 0
                tail.moveCursor(QTextCursor.MoveOperation.Start); app.processEvents()
                tail.verticalScrollBar().setValue(0); app.processEvents()
                assert tail.verticalScrollBar().value() == 0 and tail.viewport().rect().intersects(tail.cursorRect())
                tail.moveCursor(QTextCursor.MoveOperation.End); app.processEvents()
                tail.verticalScrollBar().setValue(tail.verticalScrollBar().maximum()); app.processEvents()
                assert tail.verticalScrollBar().value() == tail.verticalScrollBar().maximum()
                assert tail.viewport().rect().intersects(tail.cursorRect())
                no = [w for w in dialog.findChildren(QPushButton) if w.text() == t("backup.confirm_cancel")]
                assert len(no) == 1 and no[0].isVisible() and no[0].isDefault()
                button = no[0]
                assert dialog.rect().contains(button.mapTo(dialog, QPoint(button.width()-1, button.height()-1)))
                assert tail.mapTo(dialog, QPoint(0, tail.height()-1)).y() < button.mapTo(dialog, QPoint(0, 0)).y()
                if address_change:
                    font = tail.font()
                    observed_fonts.append((font.pointSizeF(), font.pixelSize(), tail.fontMetrics().height(),
                                           tail.verticalScrollBar().maximum()))

            for kind, address_change in (("dns", True), ("registry", False)):
                session = BackupSession("synthetic", 0, "repair", "synthetic",
                    items=[BackupItem("synthetic", kind, "Synthetic item", {})])
                inspect_modal(lambda: _confirm_session_rollback(parent, session),
                              lambda dialog: check_backup(dialog, address_change))

            # Stress the actual backup modal at its nominal narrow width with a
            # measured 25% larger label/button font, preserving the default Cancel.
            point, pixel, baseline_height, _ = observed_fonts[0]
            if point > 0:
                size = f"{point * 1.25:.2f}pt"
            else:
                assert pixel > 0
                size = f"{max(pixel + 1, round(pixel * 1.25))}px"
            parent.setStyleSheet(f"QLabel, QPlainTextEdit, QPushButton {{ font-size: {size}; }}")
            try:
                session = BackupSession("synthetic", 0, "repair", "synthetic",
                    items=[BackupItem("synthetic", "dns", "Synthetic item", {})])
                inspect_modal(lambda: _confirm_session_rollback(parent, session),
                              lambda dialog: check_backup(dialog, True))
                assert len(observed_fonts) == 2 and observed_fonts[-1][2] > baseline_height
                assert observed_fonts[-1][3] > 0  # Stress really needs warning scrolling.
            finally:
                parent.setStyleSheet("")

            preview = t("preview.dns_config.registration_preserved")
            assert ("DoH/DoT 及回退设置不在本备份范围内" if lang == "zh"
                    else "DoH/DoT and fallback settings are outside this backup") in preview
            for key in ("msg.dns_config.auto_confirmed", "msg.dns_config.auto_empty",
                        "msg.dns_config.static_confirmed"):
                assert ("未验证 DNS 加密" if lang == "zh" else "DNS encryption was not verified") in t(key)
            assert ("未验证 DNS 加密或原加密设置是否恢复" if lang == "zh"
                    else "DNS encryption and restoration of prior encryption settings were not verified") in t("msg.dns_rollback.verified")
    finally:
        parent.close()
        parent.deleteLater()
        i18n.set_language(old)
        app.processEvents()
