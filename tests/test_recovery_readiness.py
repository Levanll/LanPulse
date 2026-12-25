"""Synthetic UI confirmation tests only; no repair handler or native command."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n
from core.action_ids import ACTIONS, PROXY_PAUSED_IDS, NETBIOS_PAUSED_IDS

RENEW = "adapter.renew_dhcp"
STACK = ("tcp.reset_stack", "adapter.reset_stack")
RECOVERY = (RENEW, *STACK)
ALL_ACTIONS = list(ACTIONS)
ACTIVE_OTHER_ACTIONS = [aid for aid in ALL_ACTIONS if aid not in (*STACK, "mtu.optimize")
                        and aid not in (PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS)]


def _dialog_action(app, check, action):
    """Inspect an actual modal; callback errors are surfaced outside Qt."""
    from PySide6.QtCore import QTimer
    from app.ui.pages.repair import RepairConfirmationDialog
    errors = []

    def while_open():
        box = app.activeModalWidget()
        try:
            assert isinstance(box, RepairConfirmationDialog)
            check(box)
            action(box)
        except BaseException as e:
            errors.append(e)
            if box is not None:
                box.reject()

    QTimer.singleShot(0, while_open)
    return errors


def _paused_warning_action(app, ids):
    """Inspect the actual refusal modal, with no path to execute a paused action."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    from app.ui.pages.repair import RepairConfirmationDialog
    errors = []
    seen = []

    def while_open():
        box = app.activeModalWidget()
        try:
            assert isinstance(box, QMessageBox) and not isinstance(box, RepairConfirmationDialog)
            assert box.isVisible() and box.icon() == QMessageBox.Icon.Warning
            assert box.windowTitle() == i18n.t("page.repair.confirm_title")
            reasons = []
            if any(aid in PROXY_PAUSED_IDS for aid in ids):
                reasons.append(i18n.t("repair.proxy_pause.unavailable"))
            if any(aid in STACK for aid in ids):
                reasons.append(i18n.t("page.repair.confirm_stack_reset"))
            if any(aid in NETBIOS_PAUSED_IDS for aid in ids):
                reasons.append(i18n.t("repair.netbios_pause.unavailable"))
            assert box.text() == "\n\n".join(reasons)
            assert box.standardButtons() == QMessageBox.StandardButton.Ok
            button = box.button(QMessageBox.StandardButton.Ok)
            assert button is not None and button.isVisible() and button.isEnabled()
            seen.append(True)
            button.click()
        except BaseException as e:
            errors.append(e)
            if box is not None:
                box.reject()

    QTimer.singleShot(0, while_open)
    return errors, seen


@pytest.mark.parametrize("language,ids,extra,needs_recovery", [
    ("en", [RENEW], False, True),
    ("zh", [RENEW], False, True),
    ("en", [RENEW], True, True),
    ("zh", [RENEW], True, True),
    ("en", [STACK[0]], False, True),
    ("zh", [STACK[0]], False, True),
    ("en", [STACK[1]], False, True),
    ("zh", [STACK[1]], False, True),
    ("en", [RENEW, *STACK, "dns.flush_cache"], True, True),
    ("zh", [RENEW, *STACK, "dns.flush_cache"], True, True),
    ("en", ALL_ACTIONS, False, True),
    ("zh", ALL_ACTIONS, False, True),
    ("en", ALL_ACTIONS, True, True),
    ("zh", ALL_ACTIONS, True, True),
    ("en", ["dns.flush_cache"], True, False),
    ("zh", ["dns.flush_cache"], True, False),
    ("en", ["hosts.restore_default"], True, False),
    ("zh", ["hosts.restore_default"], True, False),
    ("en", ["hosts.restore_default"], False, False),
    ("zh", ["hosts.restore_default"], False, False),
])
def test_actual_repair_confirmation_gate(language, ids, extra, needs_recovery):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import confirm_repair_actions, requires_recovery_ack
    from core.models import RiskLevel

    app = QApplication.instance() or QApplication(["recovery-dialog", "-platform", "offscreen"])
    previous = i18n.get_language()
    i18n.set_language(language)
    # Every prior stack-containing case now proves actual refusal. Mixed
    # requests must refuse as submitted; a separately submitted active-only
    # list must still satisfy every existing positive confirmation invariant.
    if any(aid in (*STACK, *PROXY_PAUSED_IDS, *NETBIOS_PAUSED_IDS) for aid in ids):
        try:
            errors, seen = _paused_warning_action(app, ids)
            result = confirm_repair_actions(None, ids, backup_root="<synthetic>", extra_confirm_high_risk=extra)
            assert not errors, errors
            assert seen == [True] and result is False
            ids = [aid for aid in ids if aid in ACTIVE_OTHER_ACTIONS]
        except BaseException:
            i18n.set_language(previous)
            raise
        if not ids:
            i18n.set_language(previous)
            return
        needs_recovery = RENEW in ids

    high = any(ACTIONS[aid].risk is RiskLevel.HIGH for aid in ids)
    needs_ack = needs_recovery or high and extra
    detail_note = ("Synthetic review detail. " * 80).strip() if ids == ACTIVE_OTHER_ACTIONS else ""

    def inspect(box):
        yes = box.yes_btn
        no = box.no_btn
        body = box.body.toPlainText()
        acks = tuple(cb for cb in (box.recovery_ack, box.high_ack) if cb is not None)
        assert (box.recovery_ack is not None) == needs_recovery
        assert (box.high_ack is not None) == (high and extra)
        assert box.isVisible() and yes.isVisible() and no.isVisible()
        assert box.body.isReadOnly() and no.isDefault() and not yes.autoDefault()
        assert box.body.isVisible()
        assert box.width() <= box.screen().availableGeometry().width()
        assert box.height() <= box.screen().availableGeometry().height()
        assert box.width() <= 700 and box.height() <= 620
        for control in (box.body, yes, no):
            assert box.rect().contains(control.mapTo(box, control.rect().topLeft()))
            assert box.rect().contains(control.mapTo(box, control.rect().bottomRight()))
        assert box.windowTitle() == i18n.t("page.repair.confirm_title")
        assert yes.text() == i18n.t("btn.confirm_execute")
        assert no.text() == i18n.t("btn.no")
        assert i18n.t("page.repair.confirm_head", n=len(ids)) in body
        assert i18n.t("page.repair.confirm_backup", path="<synthetic>") in body
        for aid in ids:
            assert i18n.t(f"action.{aid}.title") in body
        assert (i18n.t("page.repair.confirm_recovery_access") in body) == needs_recovery
        assert (i18n.t("page.repair.confirm_stack_reset") in body) == any(aid in STACK for aid in ids)
        assert (i18n.t(f"action.{RENEW}.description") in body) == (RENEW in ids)
        assert (i18n.t("page.repair.confirm_dns_flush") in body) == ("dns.flush_cache" in ids)
        if high:
            assert i18n.t("page.repair.confirm_high", n=sum(ACTIONS[aid].risk is RiskLevel.HIGH for aid in ids)) in body
        assert requires_recovery_ack(ids) == needs_recovery
        assert yes.isEnabled() == (not needs_ack)
        if ids == ACTIVE_OTHER_ACTIONS:
            assert detail_note and detail_note in body
            assert box.body.verticalScrollBar().maximum() > 0
            box.body.verticalScrollBar().setValue(box.body.verticalScrollBar().maximum())
            assert yes.isVisible() and no.isVisible()
        if needs_ack:
            assert acks
            for checkbox in acks:
                assert checkbox.isVisible() and not checkbox.isChecked()
                key = "page.repair.confirm_recovery_ack" if checkbox is box.recovery_ack else "page.repair.confirm_high_ack"
                label = box._ack_labels[checkbox]
                assert checkbox.accessibleName() == label.text() == i18n.t(key)
                assert not checkbox.text() and label.wordWrap() and label.buddy() is checkbox
                assert label.height() >= label.heightForWidth(label.width())
                for control in (checkbox, label):
                    assert control.isVisible()
                    assert box.rect().contains(control.mapTo(box, control.rect().topLeft()))
                    assert box.rect().contains(control.mapTo(box, control.rect().bottomRight()))
                QTest.mouseClick(label, Qt.MouseButton.RightButton)
                assert not checkbox.isChecked()
                QTest.mouseClick(label, Qt.MouseButton.LeftButton)
                assert checkbox.isChecked()
                QTest.mouseClick(label, Qt.MouseButton.LeftButton)
                assert not checkbox.isChecked()
            QTest.mouseClick(yes, Qt.MouseButton.LeftButton)
            assert box.isVisible() and not yes.isEnabled()
            box.body.setFocus()
            QTest.keyClick(box.body, Qt.Key.Key_Tab)
            assert box.focusWidget() is acks[0]
            for index, checkbox in enumerate(acks):
                assert box.focusWidget() is checkbox
                QTest.keyClick(checkbox, Qt.Key.Key_Space)
                assert checkbox.isChecked()
                assert yes.isEnabled() == (index == len(acks) - 1)
                QTest.keyClick(checkbox, Qt.Key.Key_Tab)
            assert box.focusWidget() is yes
            for checkbox in acks:
                QTest.keyClick(checkbox, Qt.Key.Key_Space)
                assert not checkbox.isChecked() and not yes.isEnabled()
        else:
            assert not acks

    try:
        errors = _dialog_action(app, inspect, lambda box: QTest.keyClick(box, Qt.Key.Key_Escape))
        result = confirm_repair_actions(None, ids, backup_root="<synthetic>", extra_confirm_high_risk=extra, detail_note=detail_note)
        assert not errors, errors
        assert result is False

        def cancel_enter(box):
            box.no_btn.setFocus()
            QTest.keyClick(box.no_btn, Qt.Key.Key_Return)
        errors = _dialog_action(app, inspect, cancel_enter)
        result = confirm_repair_actions(None, ids, backup_root="<synthetic>", extra_confirm_high_risk=extra, detail_note=detail_note)
        assert not errors, errors
        assert result is False

        def acknowledge_and_run(box):
            for checkbox in (box.recovery_ack, box.high_ack):
                if checkbox is not None:
                    checkbox.click()
            box.yes_btn.setFocus()
            QTest.keyClick(box.yes_btn, Qt.Key.Key_Space)

        errors = _dialog_action(app, inspect, acknowledge_and_run)
        result = confirm_repair_actions(None, ids, backup_root="<synthetic>", extra_confirm_high_risk=extra, detail_note=detail_note)
        assert not errors, errors
        assert result is True
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_repair_page_cancel_and_dry_run_do_not_start_repair(language):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import RepairPage

    class State(QObject):
        report_changed = Signal(object)
        report_historical = False
        store = SimpleNamespace(root="synthetic")
        settings = SimpleNamespace(get_bool=lambda _: False)

    app = QApplication.instance() or QApplication(["recovery-page", "-platform", "offscreen"])
    previous = i18n.get_language()
    i18n.set_language(language)
    state = State()
    page = RepairPage(state)
    spy = QSignalSpy(page.request_execute)  # Deliberately not connected to execution.
    page.resize(1080, 700)
    page.show()
    app.processEvents()
    try:
        page.show_actions(list(RECOVERY))
        assert not page.selected_ids()
        for aid in RECOVERY:
            page._rows[aid].set_selected(True)
        for aid in STACK:
            assert not page._rows[aid].check.isEnabled()
            assert not page._rows[aid].selected()
            assert page._rows[aid].desc.text() == i18n.t(f"action.{aid}.description")
        assert page.selected_ids() == [RENEW]
        assert page.btn_run.isEnabled()

        def inspect(box):
            assert not box.yes_btn.isEnabled()
            assert not box.recovery_ack.isChecked()
            assert box.parent() is page
            assert box.width() <= 700 and box.height() <= 620
            label = box._ack_labels[box.recovery_ack]
            assert label.height() >= label.heightForWidth(label.width())
            for control in (box.body, box.recovery_ack, label, box.yes_btn, box.no_btn):
                assert control.isVisible()
                assert box.rect().contains(control.mapTo(box, control.rect().bottomRight()))

        errors = _dialog_action(app, inspect, lambda box: box.no_btn.click())
        page.btn_run.click()
        assert not errors, errors
        assert spy.count() == 0
        assert page.selected_ids() == [RENEW]

        # Dry run stays a dry run, with no acknowledgement or actual executor.
        page.btn_dry.click()
        assert spy.count() == 1 and spy.at(0) == [[RENEW], True, {}]
        assert page.selected_ids() == [RENEW]

        def accept(box):
            box.recovery_ack.click()
            box.yes_btn.click()

        errors = _dialog_action(app, inspect, accept)
        page.btn_run.click()
        assert not errors, errors
        assert spy.count() == 2 and spy.at(1) == [[RENEW], False, {}]
        assert page.selected_ids() == [RENEW]
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        i18n.set_language(previous)


def test_direct_ui_confirmation_cannot_skip_recovery_ack(monkeypatch):
    from app.ui import main_window as ui
    window = Mock(elevated=True)
    window._runner.busy = False
    window.settings.get_bool.return_value = False
    confirmation = Mock(return_value=False)
    monkeypatch.setattr(ui, "confirm_repair_actions", confirmation)

    for aid in RECOVERY:
        ui.MainWindow._execute_ids(window, [aid], confirm=False)
        assert confirmation.call_args.args[1] == [aid]
        assert confirmation.call_args.kwargs["extra_confirm_high_risk"] is False
    window._do_execute.assert_not_called()
    assert confirmation.call_count == len(RECOVERY)

    # Compatibility for unrelated explicit direct callers is unchanged.
    ui.MainWindow._execute_ids(window, ["dns.flush_cache"], confirm=False)
    assert confirmation.call_count == len(RECOVERY)
    window._do_execute.assert_called_once_with(["dns.flush_cache"], dry_run=False, params=None, servers=None)


def test_unchecked_accept_result_is_rejected(monkeypatch):
    from PySide6.QtWidgets import QApplication, QDialog
    from app.ui.pages.repair import RepairConfirmationDialog, confirm_repair_actions
    app = QApplication.instance() or QApplication(["recovery-accept", "-platform", "offscreen"])
    monkeypatch.setattr(RepairConfirmationDialog, "exec", lambda _dialog: QDialog.DialogCode.Accepted)
    assert not confirm_repair_actions(None, [RENEW], backup_root="synthetic", extra_confirm_high_risk=False)
    assert not confirm_repair_actions(None, ["hosts.restore_default"], backup_root="synthetic", extra_confirm_high_risk=True)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_acknowledgement_wraps_for_large_font_without_growing_dialog(language, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAccessible, QFont, QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCheckBox, QWidget
    from app.ui.pages.repair import RepairConfirmationDialog, confirm_repair_actions

    app = QApplication.instance() or QApplication(["recovery-wrap", "-platform", "offscreen"])
    prev = i18n.get_language()
    i18n.set_language(language)
    parent = QWidget()
    parent.resize(1080, 700)
    parent.show()
    # Force each actual label's font metrics beyond the intended dialog width.
    # A top-level child dialog does not necessarily inherit its parent's font.
    original_init = RepairConfirmationDialog.__init__
    def large_ack_labels(dialog, *args, **kwargs):
        original_init(dialog, *args, **kwargs)
        for label in dialog._ack_labels.values():
            font = QFont(label.font())
            for size in range(10, 81):
                font.setPointSize(size)
                if QFontMetrics(font).horizontalAdvance(label.text()) > 760:
                    break
            label.setFont(font)
    monkeypatch.setattr(RepairConfirmationDialog, "__init__", large_ack_labels)
    app.processEvents()

    def inspect(box):
        assert box.width() <= 700 and box.height() <= 620
        assert box.no_btn.isDefault() and not box.yes_btn.isEnabled()
        assert box.body.verticalScrollBar().maximum() > 0
        for cb in (box.recovery_ack, box.high_ack):
            assert isinstance(cb, QCheckBox)
            label = box._ack_labels[cb]
            assert label.wordWrap() and label.height() >= label.heightForWidth(label.width())
            assert label.text() == cb.accessibleName()
            advance = QFontMetrics(label.font()).horizontalAdvance(label.text())
            assert advance > 760 and advance > label.width()
            wide_width = max(2 * label.width(), 2 * advance, 1600)
            unwrapped_height = label.heightForWidth(wide_width)
            wrapped_height = label.heightForWidth(label.width())
            assert 0 < unwrapped_height < wrapped_height <= label.height()
            accessible = QAccessible.queryAccessibleInterface(cb)
            assert accessible.role() == QAccessible.Role.CheckBox
            assert accessible.text(QAccessible.Text.Name) == label.text()
            for control in (cb, label, box.yes_btn, box.no_btn):
                assert control.isVisible()
                assert box.rect().contains(control.mapTo(box, control.rect().topLeft()))
                assert box.rect().contains(control.mapTo(box, control.rect().bottomRight()))
            assert not cb.isChecked()
        label = box._ack_labels[box.recovery_ack]
        QTest.mouseClick(label, Qt.MouseButton.LeftButton)
        assert box.recovery_ack.isChecked() and not box.high_ack.isChecked()
        assert not box.yes_btn.isEnabled()
        box.high_ack.setFocus()
        QTest.keyClick(box.high_ack, Qt.Key.Key_Space)
        assert box.yes_btn.isEnabled()
        QTest.mouseClick(label, Qt.MouseButton.LeftButton)
        assert not box.yes_btn.isEnabled()

    try:
        errors = _dialog_action(app, inspect, lambda box: QTest.keyClick(box, Qt.Key.Key_Escape))
        result = confirm_repair_actions(parent, ACTIVE_OTHER_ACTIONS, backup_root="synthetic",
                                        extra_confirm_high_risk=True,
                                        detail_note=("Synthetic review detail. " * 80).strip())
        assert not errors, errors
        assert not result
    finally:
        parent.close()
        parent.deleteLater()
        app.processEvents()
        i18n.set_language(prev)
