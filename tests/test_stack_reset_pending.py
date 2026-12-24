"""Synthetic reset receipts only: no registry export, native reset, show or reboot."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n, platform_win as pw
from core.action_ids import ACTIONS, STACK_RESET_IDS, stack_restart_pending
from core.backup import BackupStore
from core.models import ActionResult, ActionState as S
from core.repair import engine as E
from core.repair.base import REGISTRY

IDS = ("tcp.reset_stack", "adapter.reset_stack")


@pytest.fixture(autouse=True)
def forbidden_native(monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    provider = Mock(side_effect=AssertionError("no native command"))
    monkeypatch.setattr(pw, "run_cmd", provider)
    return provider


def synthetic_store(tmp_path, monkeypatch):
    store = BackupStore(root=str(tmp_path / "bk"))
    hives = []

    def capture(session, hive_path, *, key, label):
        hives.append(hive_path)
        return store.capture_state(session, key=key, kind="synthetic",
                                   label=label, payload={"fixture": True})
    monkeypatch.setattr(store, "capture_registry", capture)
    return store, hives


@pytest.mark.parametrize("aid,outcome", [
    ("tcp.reset_stack", "pending"),
    ("adapter.reset_stack", "pending"),
    ("tcp.reset_stack", "first_fail"),
    ("adapter.reset_stack", "first_fail"),
    ("tcp.reset_stack", "second_fail"),
    ("adapter.reset_stack", "second_fail"),
    ("tcp.reset_stack", "show_fail"),
    ("adapter.reset_stack", "show_fail"),
    ("tcp.reset_stack", "show_exception"),
    ("adapter.reset_stack", "show_exception"),
])
def test_historical_action_engine_receipt(forbidden_native, aid, outcome):
    # Preserve historical semantic receipts, not invocation of now-paused
    # actions. No fabricated current command or provider evidence.
    pending = outcome == "pending"
    result = ActionResult(aid, S.APPLIED if pending else S.FAILED,
                          verified=None if pending else False,
                          message=i18n.t("repair.stack.dispatched") if pending else "historical failure",
                          error="" if pending else outcome)
    report = E.RepairReport(session_id="historical", results=[result], partial=not pending,
                            rollback_hint=i18n.t("repair.stack.backup_hint", session="historical") if pending else "")
    assert result.action_id == aid
    assert result.state is (S.APPLIED if pending else S.FAILED)
    assert result.verified is (None if pending else False)
    assert stack_restart_pending(result) is pending
    assert report.pending_restart_count == report.ok_count == int(pending)
    assert report.completed_count == report.verified_count == 0
    assert report.fail_count == int(not pending)
    assert report.partial is (not pending) and not report.aborted
    assert "pending_restart_count" not in report.to_dict()
    assert "completed_count" not in report.to_dict()
    assert "verified_count" not in report.to_dict()
    assert report.to_dict()["results"][0]["verified"] is (None if pending else False)
    if pending:
        assert i18n.t("repair.stack.pending_detail") in E.repair_summary_lines(report)
        assert i18n.t("repair.stack.backup_caveat") in E.repair_summary_lines(report)
    else:
        assert result.error
        assert i18n.t("repair.stack.pending_detail") not in E.repair_summary_lines(report)
    forbidden_native.assert_not_called()


@pytest.mark.parametrize("aid", ["tcp.reset_stack", "adapter.reset_stack"])
def test_paused_direct_actions_and_forged_plans_never_start(tmp_path, monkeypatch, forbidden_native, aid):
    store, hives = synthetic_store(tmp_path, monkeypatch)
    action = REGISTRY.get(aid)
    ctx = SimpleNamespace()
    assert action.available(ctx) == (False, i18n.t("repair.stack.paused"))
    assert action.preview(ctx).after == i18n.t("repair.stack.paused")
    with pytest.raises(ValueError) as error:
        action.backup(store, None, ctx)
    assert str(error.value) == i18n.t("repair.stack.paused")
    with pytest.raises(ValueError) as error:
        action.apply(ctx)
    assert str(error.value) == i18n.t("repair.stack.paused")
    assert action.verify(ctx) == (False, i18n.t("repair.stack.paused"))
    for dry in (False, True):
        eng = E.RepairEngine(store=store, dry_run=dry)
        plan = eng.plan([aid, "dns.flush_cache"], ctx)
        assert plan.action_ids == ["dns.flush_cache"] and plan.skipped_action_ids == [aid]
        assert any(i18n.t("repair.stack.paused") in note for note in plan.notes)
        report = eng.execute(E.RepairPlan([aid, "dns.flush_cache"]), ctx)
        assert report.aborted and report.abort_reason == i18n.t("repair.stack.paused")
        assert report.results == [] and not report.session_id
        assert report.pending_restart_count == report.verified_count == report.ok_count == 0
    assert hives == [] and not list((tmp_path / "bk").glob("*/manifest.json"))
    forbidden_native.assert_not_called()


def test_missing_other_verifier_is_still_failure(tmp_path, monkeypatch, forbidden_native):
    class FakeOther:
        def backup(self, *args): return []
        def apply(self, ctx): return ActionResult("synthetic.other", state=S.APPLIED)
        def verify(self, ctx): return None, "synthetic missing verification"

    monkeypatch.setattr(REGISTRY, "get", lambda *args: FakeOther())
    store = BackupStore(root=str(tmp_path / "bk"))
    report = E.RepairEngine(store=store).execute(E.RepairPlan(["synthetic.other"]), None)
    result, = report.results
    assert result.state is S.FAILED and result.verified is False
    assert report.partial and report.fail_count == 1
    assert report.pending_restart_count == report.ok_count == report.verified_count == 0
    forbidden_native.assert_not_called()


@pytest.mark.parametrize("aid", ["tcp.reset_stack", "adapter.reset_stack"])
def test_historical_mixed_failure_backup_hint(forbidden_native, aid):
    report = E.RepairReport(session_id="historical", partial=True,
                            results=[ActionResult("synthetic.failure", S.FAILED, error="historical failure"),
                                     ActionResult(aid, S.APPLIED, verified=None)])
    assert report.partial and report.fail_count == report.pending_restart_count == 1
    lines = E.repair_summary_lines(report)
    assert i18n.t("repair.stack.partial_backup_hint", session="historical") in lines
    assert i18n.t("repair.stack.backup_caveat") in lines
    assert report.results[0].state is S.FAILED and report.results[1].verified is None
    forbidden_native.assert_not_called()


@pytest.mark.parametrize("lang,dns_mixed", [
    ("zh", False),
    ("en", False),
    ("zh", True),
    ("en", True),
])
def test_mixed_summary_preserves_fail_skip_receipt(lang, dns_mixed, forbidden_native):
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        assert STACK_RESET_IDS == frozenset(IDS)
        other = "dns.flush_cache" if dns_mixed else "tcp.autotuning"
        rows = [ActionResult(IDS[0], S.APPLIED, verified=None),
                ActionResult(other, S.APPLIED, verified=True),
                ActionResult("synthetic.failed", S.FAILED, verified=False),
                ActionResult("synthetic.skipped", S.SKIPPED, message="skip-reason")]
        report = E.RepairReport(session_id="synthetic", results=rows, partial=True,
                                rollback_hint="synthetic backup receipt")
        assert report.ok_count == 2 and report.completed_count == report.verified_count == 1
        assert report.pending_restart_count == report.fail_count == report.skipped_count == 1
        lines = E.repair_summary_lines(report)
        assert lines[0] == i18n.t("repair.stack.summary", completed=1, pending=1)
        assert "失败 1 项" in lines and "跳过 1 项" in lines and "• skip-reason" in lines
        assert lines.count(i18n.t("repair.stack.pending_detail")) == 1
        if dns_mixed:
            assert lines[-1] == report.rollback_hint
        else:
            assert i18n.t("repair.stack.partial_backup_hint", session=report.session_id) in lines
        assert "恢复原状" not in "\n".join(lines)
        assert not stack_restart_pending(ActionResult("other", S.APPLIED, verified=None))
        assert not stack_restart_pending(ActionResult(IDS[0], S.SKIPPED, verified=None))
        assert not stack_restart_pending(ActionResult(IDS[0], S.FAILED, verified=False))
        assert not stack_restart_pending(ActionResult(IDS[0], S.ROLLED_BACK, verified=None))
        forbidden_native.assert_not_called()
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("lang,aid", [
    ("zh", "tcp.reset_stack"),
    ("en", "tcp.reset_stack"),
    ("zh", "adapter.reset_stack"),
    ("en", "adapter.reset_stack"),
])
def test_actual_row_and_history_audit(lang, aid, monkeypatch, forbidden_native):
    from PySide6.QtWidgets import QApplication
    from app.ui import main_window as ui, state as ui_state
    from app.ui.pages import report as report_page
    from PySide6.QtGui import QColor
    from app.ui.pages.repair import ActionRow
    from app.ui.theme import T
    app = QApplication.instance() or QApplication(["stack-receipt", "-platform", "offscreen"])
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        row = ActionRow(ACTIONS[aid])
        result = ActionResult(aid, S.APPLIED, verified=None,
                              message=i18n.t("repair.stack.dispatched"))
        row.set_state(result)
        row.resize(max(600, row.minimumSizeHint().width()), row.sizeHint().height())
        row.show()
        app.processEvents()
        assert row.state_label.isVisible()
        assert row.state_label.text() == i18n.t("repair.stack.pending_row")
        assert row.state_label.toolTip() == i18n.t("repair.stack.pending_detail")
        assert T.WARN in row.state_label.styleSheet()
        assert row.restart_warn.isVisible()
        row.set_state(ActionResult(aid, S.FAILED, verified=False, error="synthetic failure"))
        assert row.state_label.text() != i18n.t("repair.stack.pending_row")
        assert row.state_label.toolTip() == "synthetic failure"
        row.close()
        row.deleteLater()

        monkeypatch.setattr(ui_state, "BackupStore", Mock())
        state = ui_state.AppState()
        old = object()
        state.report = old
        state.context = object()
        invalidated = Mock()
        state.report_invalidated.connect(invalidated)
        window = Mock()
        window.state = state
        audit = Mock()
        box = Mock()
        monkeypatch.setattr(ui, "write_audit", audit)
        monkeypatch.setattr(ui, "QMessageBox", box)
        report = E.RepairReport(results=[result], session_id="synthetic")
        ui.MainWindow._render_repair_report(window, report, False)
        assert state.report is old and state.report_historical and state.context is None
        assert state.suggested_actions() == []
        invalidated.assert_called_once()
        window.repair_page.update_result.assert_called_once_with(result)
        assert audit.call_args.kwargs["ok"] is None
        assert audit.call_args.kwargs["detail"] == i18n.t("repair.stack.audit", completed=0,
                                                         pending=1, failed=0, skipped=0)
        pending_record = dict(audit.call_args.kwargs)
        assert report_page.ReportPage._result_label(pending_record["ok"]) == "—"
        box.warning.assert_called_once()
        assert box.warning.call_args.args[1] == i18n.t("repair.stack.pending_title")
        assert i18n.t("repair.stack.pending_detail") in box.warning.call_args.args[2]
        box.information.assert_not_called()

        skipped = ActionResult("synthetic.skipped", S.SKIPPED, message="skip")
        failed = ActionResult("synthetic.failed", S.FAILED, verified=False)
        records = [pending_record]
        for other, expected_ok, failed_count, skip_count in (
                ([skipped], None, 0, 1), ([failed, skipped], False, 1, 1)):
            mixed = E.RepairReport(results=[result, *other], session_id="synthetic",
                                   partial=bool(failed_count))
            ui.MainWindow._render_repair_report(window, mixed, False)
            record = dict(audit.call_args.kwargs)
            assert record["ok"] is expected_ok
            assert record["detail"] == i18n.t("repair.stack.audit", completed=0,
                                              pending=1, failed=failed_count, skipped=skip_count)
            records.append(record)
        # Real report table consumer: the two neutral receipts are not red
        # failures; mixed actual failure stays red. No audit file read/write.
        aborted = E.RepairReport(aborted=True, results=[result], abort_reason="synthetic")
        ui.MainWindow._render_repair_report(window, aborted, False)
        assert audit.call_args.kwargs["ok"] is False
        report_state = ui_state.AppState()
        monkeypatch.setattr(report_page, "read_audit", lambda limit: records)
        page = report_page.ReportPage(report_state)
        assert page.table.rowCount() == 3
        for index in (0, 1):
            item = page.table.item(index, 3)
            assert item.text() == "—" and item.foreground().color() == QColor(T.TEXT_FAINT)
        item = page.table.item(2, 3)
        assert item.text() == i18n.t("report.fail") and item.foreground().color() == QColor(T.DANGER)
        page.close()
        page.deleteLater()
        app.processEvents()
        forbidden_native.assert_not_called()
    finally:
        i18n.set_language(previous)
