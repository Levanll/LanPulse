"""Standalone DNS cache button: real Qt admission and mocked command only."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.models import DiagnosticReport
from core.repair.engine import RepairEngine, RepairPlan

ID = "dns.flush_cache"


@pytest.fixture
def window_fixture(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["dns-button-test", "-platform", "offscreen"])
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    monkeypatch.setattr(QMessageBox, "information", Mock())
    monkeypatch.setattr(QMessageBox, "critical", Mock())
    native = Mock(side_effect=AssertionError("unexpected native command"))
    monkeypatch.setattr(pw, "run_cmd", native)
    adapters = Mock(side_effect=AssertionError("adapter inventory unexpectedly read"))
    monkeypatch.setattr(pw, "collect_adapters", adapters)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False,
    })
    state = state_mod.AppState(settings=prefs)
    ctx = SimpleNamespace(
        refresh_adapters=Mock(side_effect=AssertionError("adapter refresh not permitted")),
        invalidate_snapshot=Mock(side_effect=AssertionError("snapshot invalidation not needed")),
    )
    monkeypatch.setattr(state, "create_context", Mock(return_value=ctx))
    monkeypatch.setattr(state, "run_diagnosis", Mock(side_effect=AssertionError("no automatic rescan")))
    window = mw.MainWindow(state, settings=prefs, elevated=False)
    window.show()
    window.switch_page(window.PAGE_DNS)
    window.repair_page.show_actions(["dns.set_public", "tcp.autotuning"])
    app.processEvents()
    try:
        yield SimpleNamespace(window=window, state=state, app=app, mw=mw, native=native,
                              adapters=adapters, ctx=ctx, audit=audit, prefs=prefs)
    finally:
        window._runner.wait()
        app.processEvents()
        window._runner.busy = False
        window._closing = False
        window.close()
        window.deleteLater()
        app.processEvents()


def click_flush(f):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QScrollArea
    page = f.window.dns_page
    page.findChild(QScrollArea).ensureWidgetVisible(page.btn_flush_cache)
    f.app.processEvents()
    QTest.mouseClick(page.btn_flush_cache, Qt.MouseButton.LeftButton)


@pytest.mark.parametrize("report_mode", ["none", "fresh", "historical"])
def test_real_standalone_entry_fixed_action_report_independent(window_fixture, monkeypatch, report_mode):
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QDialog
    from app.ui.pages.repair import RepairConfirmationDialog
    f = window_fixture
    w, state = f.window, f.state
    old = None if report_mode == "none" else DiagnosticReport(host="SYNTHETIC")
    if old is not None:
        state.set_report(old)
        if report_mode == "historical":
            state.mark_report_historical()
    snap = old.to_dict() if old else None
    w.repair_page.show_actions(["dns.set_public", "tcp.autotuning"])
    w.dns_page._select_plan("overseas")
    calls = []
    def accept(box):
        calls.append(box.body.toPlainText())
        assert box.no_btn.isDefault()
        assert box.recovery_ack is None
        assert i18n.t("page.repair.confirm_dns_flush") in box.body.toPlainText()
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(RepairConfirmationDialog, "exec", accept)

    def flush(argv, *, timeout):
        assert argv == ["ipconfig", "/flushdns"] and timeout == 15
        session, = state.store.list_sessions()
        assert not session.items
        return 0, "ignored synthetic output"

    f.native.side_effect = flush
    spy = QSignalSpy(w._runner.finished)
    previous = i18n.get_language()
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            w.dns_page.retranslate()
            assert w.dns_page.btn_flush_cache.text() == i18n.t("dns.flush_button")
            assert w.dns_page.flush_hint.text() == i18n.t("dns.flush_hint")
        f.native.assert_not_called()
        assert w.dns_page.btn_flush_cache.isEnabled()
        click_flush(f)
        assert w._runner.wait(2000)
        f.app.processEvents()
        assert spy.count() == 1 and len(calls) == 1
        f.native.assert_called_once_with(["ipconfig", "/flushdns"], timeout=15)
        f.adapters.assert_not_called()
        f.ctx.refresh_adapters.assert_not_called()
        f.ctx.invalidate_snapshot.assert_not_called()
        state.run_diagnosis.assert_not_called()
        assert w.stack.currentIndex() == w.PAGE_REPAIR
        assert list(w.repair_page._rows) == [ID] and w.repair_page._row_params == {}
        row = w.repair_page._rows[ID]
        assert row.state_label.text() == i18n.t("msg.dns_flush.done")
        assert row.check.isHidden() and not row.check.isEnabled()
        assert not w.repair_page.btn_run.isEnabled() and not w.repair_page.btn_dry.isEnabled()
        assert not w.repair_page.btn_select_none.isEnabled() and not w.repair_page.btn_select_safe.isEnabled()
        w.repair_page._emit(False)
        f.native.assert_called_once()
        assert w.dns_page._selected_plan == "overseas"
        assert state.report is old
        assert state.report_historical is (old is not None)
        assert old is None or old.to_dict() == snap
        assert f.prefs.get_bool("allow_network_probe") is False
        assert not w._runner.busy and w._pending_kind == ""
        # An ordinary new plan rebuild restores normal, non-receipt behavior.
        if old is not None:
            state.set_report(DiagnosticReport())
        w.repair_page.show_actions(["dns.set_public"])
        assert not w.repair_page._receipt_only
        assert not w.repair_page.btn_run.isEnabled()
        row = w.repair_page._rows["dns.set_public"]
        assert row.check.isEnabled() and not row.check.isChecked()
        w.repair_page._select_safe()
        assert not row.check.isChecked()
        row.check.setChecked(True)
        assert w.repair_page.btn_run.isEnabled()
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("event", ["cancel", "busy_before", "busy_after", "closing",
                                   "report_changed", "historical_changed", "page_changed"])
def test_reject_cancel_stale_or_busy_never_rebuild_or_run(window_fixture, monkeypatch, event):
    f = window_fixture
    w = f.window
    old_rows = dict(w.repair_page._rows)
    if event == "busy_before":
        w._runner.busy = True
    def confirm(*args, **kwargs):
        if event == "busy_after":
            w._runner.busy = True
        elif event == "closing":
            w._closing = True
        elif event == "report_changed":
            f.state.report = DiagnosticReport()
        elif event == "historical_changed":
            f.state.report_historical = True
        elif event == "page_changed":
            w.switch_page(w.PAGE_HOSTS)
        return event != "cancel"
    stub = Mock(side_effect=confirm)
    monkeypatch.setattr(f.mw, "confirm_repair_actions", stub)
    click_flush(f)
    assert stub.call_count == (0 if event == "busy_before" else 1)
    assert w.repair_page._rows == old_rows and not w.repair_page._receipt_only
    assert not w._dns_flush_confirming
    f.native.assert_not_called()
    f.state.create_context.assert_not_called()


def test_nested_reentry_only_admits_one_fixed_task(window_fixture, monkeypatch):
    f = window_fixture
    w = f.window
    def confirm(*args, **kwargs):
        w._request_dns_flush()
        assert w._dns_flush_confirming
        return True
    stub = Mock(side_effect=confirm)
    monkeypatch.setattr(f.mw, "confirm_repair_actions", stub)
    execute = Mock(return_value=True)
    monkeypatch.setattr(w, "_do_execute", execute)
    click_flush(f)
    stub.assert_called_once()
    assert stub.call_args.args[1] == [ID]
    execute.assert_called_once_with([ID], dry_run=False, params=None, servers=None)
    assert w.repair_page._receipt_only and list(w.repair_page._rows) == [ID]
    f.native.assert_not_called()


def test_runner_rejection_has_no_executable_receipt(window_fixture, monkeypatch):
    f = window_fixture
    w = f.window
    monkeypatch.setattr(f.mw, "confirm_repair_actions", Mock(return_value=True))
    runner = Mock(return_value=False)
    monkeypatch.setattr(w._runner, "run", runner)
    click_flush(f)
    runner.assert_called_once()
    assert runner.call_args.kwargs["ids"] == [ID]
    assert runner.call_args.kwargs["params"] is None
    assert runner.call_args.kwargs["servers"] is None
    assert runner.call_args.kwargs["cancellable"] is False
    assert w._pending_kind == "" and not w._runner.busy
    assert w.repair_page.phase_label.text() == i18n.t("dns.flush_not_started")
    assert w.repair_page._receipt_only and not w.repair_page.btn_run.isEnabled()
    assert not w.repair_page.btn_dry.isEnabled()
    f.native.assert_not_called()
    assert not f.state.store.list_sessions()


def test_session_save_failure_prevents_any_cache_command(tmp_path, monkeypatch):
    store = BackupStore(root=str(tmp_path / "bk"))
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    blocked = Mock(side_effect=OSError("synthetic disk error"))
    monkeypatch.setattr(store, "save", blocked)
    command = Mock()
    monkeypatch.setattr(pw, "run_cmd", command)
    ctx = SimpleNamespace(refresh_adapters=Mock(side_effect=AssertionError("no adapter")),
                          invalidate_snapshot=Mock(side_effect=AssertionError("no snapshot")))
    eng = RepairEngine(store=store)
    with pytest.raises(OSError):
        eng.execute(eng.plan([ID], ctx), ctx)
    blocked.assert_called_once()
    command.assert_not_called()
    ctx.refresh_adapters.assert_not_called()


def test_plan_with_skipped_other_still_refreshes(tmp_path, monkeypatch):
    store = BackupStore(root=str(tmp_path / "bk"))
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    command = Mock(return_value=(0, "ignored"))
    monkeypatch.setattr(pw, "run_cmd", command)
    ctx = SimpleNamespace(refresh_adapters=Mock(), invalidate_snapshot=Mock())
    eng = RepairEngine(store=store)
    report = eng.execute(RepairPlan(action_ids=[ID], skipped_action_ids=["synthetic_skipped"]), ctx)
    assert report.ok_count == report.skipped_count == 1
    ctx.refresh_adapters.assert_called_once()
    ctx.invalidate_snapshot.assert_called_once()
    command.assert_called_once_with(["ipconfig", "/flushdns"], timeout=15)


def test_parameterized_cache_request_is_not_refresh_exception(tmp_path, monkeypatch):
    store = BackupStore(root=str(tmp_path / "bk"))
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    command = Mock()
    monkeypatch.setattr(pw, "run_cmd", command)
    ctx = SimpleNamespace(refresh_adapters=Mock(), invalidate_snapshot=Mock())
    eng = RepairEngine(store=store)
    report = eng.execute(RepairPlan(action_ids=[ID], params={ID: {"unexpected": True}}), ctx)
    assert report.aborted
    ctx.refresh_adapters.assert_called_once()
    ctx.invalidate_snapshot.assert_called_once()
    command.assert_not_called()
