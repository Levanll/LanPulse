"""Paused WinINET receipt safety, synthetic metadata only."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import time

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.action_ids import ACTIONS, PROXY_PAUSED_IDS
from core.backup import BackupItem, BackupSession, BackupStore
from core.models import ActionResult, ActionState as S, CheckResult, DiagnosticReport, Severity
from core.repair import engine as E, rollback as RB
from core.repair.base import REGISTRY
from core.repair.proxy_actions import WININET_KEY_FULL
from core.repair.tcp_actions import TCPIP_PARAMS
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions


def old_item(owner=""):
    return BackupItem("reg:wininet", "registry", "Historical proxy export",
                      {"hive_path": WININET_KEY_FULL}, "synthetic.reg", owner)


def guard(monkeypatch):
    native = Mock(side_effect=AssertionError("paused record cannot access system or snapshot"))
    for name in ("run_cmd", "run_ps", "run_ps_json", "collect_adapters", "is_elevated"):
        monkeypatch.setattr(pw, name, native)
    monkeypatch.setattr(RB, "reg_import", native)
    monkeypatch.setattr(RB, "_verified_snapshot", native)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    return native


def test_exact_legacy_proxy_records_and_competing_aliases_no_file_or_elevation(monkeypatch):
    native = guard(monkeypatch)
    for owner in ("", *sorted(PROXY_PAUSED_IDS)):
        record = old_item(owner)
        assert RB.is_proxy_item(record) and RB.is_review_only_item(record)
        for elevated in (None, False, True):
            result = RB.rollback_item(None, None, None, record, elevated=elevated)
            assert result.state is S.SKIPPED and result.verified is False and not result.error
            assert result.message == i18n.t("repair.proxy_pause.record_only")
        stub = ActionResult("synthetic")
        assert RB._rollback_registry(None, None, record, stub) == ""
        assert stub.state is S.SKIPPED and stub.verified is False
    paths = (
        r"HKCU", r"HKEY_CURRENT_USER\Software", r"HKCU:\Software\Microsoft",
        r"Registry::HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        r"Computer\HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings\Connections",
        r"Registry::HKCU:\Software\Microsoft\Windows\CurrentVersion",
        r"HKU", r"HKEY_USERS\S-1-5-21-1-2-3-4",
        r"HKU:\S-1-5-21-1-2-3-4\Software\Microsoft\Windows",
        r"Registry::HKEY_USERS\S-1-5-21-1-2-3-4\Software\Microsoft\Windows\CurrentVersion\Internet Settings\Connections",
        r"\Registry\User\S-1-5-21-1-2-3-4\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        r"HKCU/Software/Microsoft/Windows/CurrentVersion/Internet Settings/",
    )
    conflicts = (
        replace(old_item(), kind="hosts"), replace(old_item(), action_id="tcp.autotuning"),
        replace(old_item(), action_id="tcp.reset_stack"), replace(old_item(), action_id="mtu.optimize"),
        replace(old_item(), key="REG:WININET"), replace(old_item(), key="tcp:autotuning"),
        replace(old_item(), key="reg:tcpip"), replace(old_item(), key="mtu:synthetic"),
        replace(old_item(), payload={}), replace(old_item(), payload=None),
        replace(old_item(), payload={"hive_path": TCPIP_PARAMS}),
        replace(old_item("PROXY.RESET"), key="unrelated", payload={}),
        *(replace(old_item(), key="unrelated", kind="dns", payload={"hive_path": path}) for path in paths),
    )
    for record in conflicts:
        assert RB.is_proxy_item(record) and RB.is_review_only_item(record)
        result = RB.rollback_item(None, None, None, record, elevated=None)
        assert result.state is S.ROLLBACK_FAILED and result.verified is False
        assert i18n.t("repair.proxy_pause.snapshot_unconfirmed") in result.error
    for path in (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet SettingsOther",
                 r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer",
                 r"HKLM\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                 r"HKU\Synthetic\Software\Microsoft\Windows\CurrentVersion\Internet Settings"):
        assert not RB.is_proxy_item(replace(old_item(), key="unrelated", payload={"hive_path":path}))
    native.assert_not_called()


def test_full_and_direct_rollback_continue_independent_records_without_false_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    store = BackupStore(root=str(tmp_path))
    session = store.begin(kind="synthetic")
    session.items.extend([old_item(), old_item("proxy.restore_auto")])
    store.save(session)
    native = guard(monkeypatch)
    mark = Mock(side_effect=AssertionError("review-only receipt cannot be marked restored"))
    monkeypatch.setattr(store, "mark_restored", mark)
    report = E.RepairEngine(store=store).rollback(session.session_id, None)
    assert report.ok_count == report.fail_count == 0 and report.skipped_count == 2
    assert not report.marked_restored and store.load(session.session_id).restored_at is None
    assert all(r.verified is False for r in report.results)
    for aid in PROXY_PAUSED_IDS:
        action = REGISTRY.get(aid)
        single = action.rollback(store, store.load(session.session_id), None)
        assert single.state is S.SKIPPED and single.verified is False
        assert i18n.t("repair.proxy_pause.record_only") in single.error
        empty = action.rollback(store, SimpleNamespace(items=[]), None)
        assert empty.state is S.SKIPPED and empty.verified is False
    native.assert_not_called()
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    independent = BackupItem("tcp:heuristics", "tcp", "Independent", {"state":"disabled"},
                             action_id="tcp.heuristics")
    # Wrong-kind/other-owner record must not reach the independent dispatcher.
    conflict = replace(old_item("tcp.heuristics"), kind="tcp", key="tcp:heuristics")
    session.items.extend([independent, conflict])
    store.save(session)
    restored = Mock(return_value="Synthetic independent restore")
    monkeypatch.setattr(RB, "_rollback_tcp", restored)
    report = E.RepairEngine(store=store).rollback(session.session_id, None)
    assert [r.state for r in report.results] == [S.ROLLBACK_FAILED, S.ROLLED_BACK, S.SKIPPED, S.SKIPPED]
    assert (report.ok_count, report.skipped_count, report.fail_count) == (1,2,1)
    assert not report.marked_restored and store.load(session.session_id).restored_at is None
    assert report.results[0].verified is False
    restored.assert_called_once()
    assert restored.call_args.args[2] == independent
    assert i18n.t("repair.proxy_pause.record_only") in E.rollback_summary_lines(report)
    assert "部分项目未能还原，可直接重试" not in "\n".join(E.rollback_summary_lines(report))
    for aid in PROXY_PAUSED_IDS:
        single = REGISTRY.get(aid).rollback(store, store.load(session.session_id), None)
        assert single.state is S.ROLLBACK_FAILED and single.verified is False
        assert i18n.t("repair.proxy_pause.snapshot_unconfirmed") in single.error
    assert restored.call_count == 1
    mark.assert_not_called()
    native.assert_not_called()


def test_unknown_retired_registry_full_singleton_and_mixed_no_native_or_file(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    store = BackupStore(root=str(tmp_path))
    session = store.begin(kind="synthetic")
    unknown = BackupItem("reg:other", "registry", "Unconfirmed registry",
                         {"hive_path":r"HKLM\Software\Synthetic"}, "reg/missing.reg", "future.registry")
    session.items.append(unknown)
    store.save(session)
    native = guard(monkeypatch)
    # Neither generic registry kind nor an HKCU-looking unrelated path is
    # authority to import, read a file, ask elevation, or mark as a valid skip.
    for record in (unknown, replace(unknown, payload={}),
                   replace(unknown, payload=None), replace(unknown, kind="REGISTRY"),
                   replace(unknown, kind=" registry "),
                   replace(unknown, payload={"hive_path":r"HKCU\Software\Synthetic"})):
        assert RB.is_unconfirmed_registry_item(record) and RB.is_review_only_item(record)
        assert not RB.is_proxy_item(record) and not RB.is_stack_item(record)
        for elevated in (None, False, True):
            result = RB.rollback_item(None, None, None, record, elevated=elevated)
            assert result.action_id == "rollback:registry" and result.state is S.ROLLBACK_FAILED
            assert result.verified is False and result.error == i18n.t("repair.registry.retired_unconfirmed")
        result = ActionResult("synthetic")
        assert RB._rollback_registry(None, None, record, result) == ""
        assert result.state is S.ROLLBACK_FAILED and result.verified is False
    mark = Mock(side_effect=AssertionError("unconfirmed registry cannot become restored"))
    monkeypatch.setattr(store, "mark_restored", mark)
    report = E.RepairEngine(store=store).rollback(session.session_id,None)
    assert (report.ok_count,report.skipped_count,report.fail_count)==(0,0,1)
    assert not report.marked_restored and store.load(session.session_id).restored_at is None
    aggregate = RB.rollback_items_of_kind(store,session,None,kind="registry",action_id="future.registry")
    assert aggregate.state is S.ROLLBACK_FAILED and aggregate.verified is False
    assert i18n.t("repair.registry.retired_unconfirmed") in aggregate.error
    assert i18n.t("repair.registry.retired_unconfirmed") in E.rollback_summary_lines(report)
    assert "部分项目未能还原，可直接重试" not in "\n".join(E.rollback_summary_lines(report))
    native.assert_not_called()
    monkeypatch.setattr(pw,"is_elevated",lambda:True)
    independent=BackupItem("tcp:heuristics","tcp","Independent",{"state":"disabled"},action_id="tcp.heuristics")
    session.items.append(independent)
    store.save(session)
    restored=Mock(return_value="Synthetic independent restore")
    monkeypatch.setattr(RB,"_rollback_tcp",restored)
    mixed=E.RepairEngine(store=store).rollback(session.session_id,None)
    assert [r.state for r in mixed.results]==[S.ROLLED_BACK,S.ROLLBACK_FAILED]
    assert (mixed.ok_count,mixed.skipped_count,mixed.fail_count)==(1,0,1)
    assert not mixed.marked_restored and store.load(session.session_id).restored_at is None
    assert mixed.results[-1].verified is False
    restored.assert_called_once()
    assert restored.call_args.args[2]==independent
    mark.assert_not_called()
    native.assert_not_called()


def test_main_window_direct_ui_gate_before_context_or_runner(monkeypatch):
    from app.ui.main_window import MainWindow
    native = guard(monkeypatch)
    toast = Mock()
    class NoAccess:
        def __getattr__(self,name):
            native(name)
    fake = SimpleNamespace(_closing=False, toast=toast, _runner=NoAccess(), state=NoAccess())
    for aid in PROXY_PAUSED_IDS:
        for ids in ([aid], ["dns.flush_cache",aid]):
            assert MainWindow._do_execute(fake,ids) is False
            toast.show_message.assert_called_with(i18n.t("repair.proxy_pause.unavailable"))
    for ids in (["proxy.reset","tcp.reset_stack"], ["adapter.reset_stack","proxy.restore_auto"]):
        assert MainWindow._do_execute(fake,ids) is False
        toast.show_message.assert_called_with(i18n.t("repair.proxy_pause.unavailable")
                                             + "\n\n" + i18n.t("page.repair.confirm_stack_reset"))
    # MainWindow's suggestion gateway must filter stale caller-provided IDs as well.
    fake.state = SimpleNamespace(suggested_actions=lambda:[*PROXY_PAUSED_IDS,"dns.flush_cache"])
    assert MainWindow._suggested_with_params(fake)==(["dns.flush_cache"],{})
    native.assert_not_called()


def test_stale_proxy_actions_do_not_leak_into_suggestions_or_analysis(monkeypatch):
    native = guard(monkeypatch)
    ids = sorted(PROXY_PAUSED_IDS)
    row = CheckResult("dns_resolve","Synthetic","network",severity=Severity.WARN,
                      action_ids=[*ids,"dns.flush_cache"])
    report = DiagnosticReport(results=[row])
    assert suggested_repair_actions(report) == ["dns.flush_cache"]
    assert row.action_ids == [*ids,"dns.flush_cache"]
    result = Analysis(root_causes=[RootCause("legacy","t","i","a",action_ids=[*ids,"dns.flush_cache"])])
    assert result.actions() == ["dns.flush_cache"]
    assert result.to_dict()["root_causes"][0]["action_ids"] == ["dns.flush_cache"]
    assert result.root_causes[0].action_ids == [*ids,"dns.flush_cache"]
    assert all(PROXY_PAUSED_IDS.isdisjoint(rc.action_ids) for rc in analyze([row]).root_causes)
    native.assert_not_called()


def test_actual_bilingual_paused_rows_and_old_mixed_backup_confirmation(monkeypatch):
    from PySide6.QtCore import QObject, Signal, QPoint
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QMessageBox
    from app.ui.pages import backup as page_module
    from app.ui.pages.repair import ActionRow, RepairPage, confirm_repair_actions
    from app.ui.theme import QSS
    native = guard(monkeypatch)
    app = QApplication.instance() or QApplication(["proxy-pause","-platform","offscreen"])
    record = old_item()
    other = BackupItem("tcp:heuristics","tcp","Independent supported record",{"state":"disabled"})
    only = BackupSession("only",1797979200.0,"repair","<synthetic>",items=[record],restored_at=1797979300.0)
    mixed = BackupSession("mixed",1797979200.0,"repair","<synthetic>",items=[record,other],restored_at=1797979400.0)
    class State(QObject):
        backups_changed = Signal()
        report_changed = Signal(object)
        report = DiagnosticReport(results=[])
        report_historical = False
        store = SimpleNamespace(list_sessions=lambda:[only,mixed],root="<synthetic>")
        def suggested_actions(self):
            return [*sorted(PROXY_PAUSED_IDS), "dns.flush_cache"]
    old=i18n.get_language()
    state=State()
    page=page_module.BackupPage(state)
    repair=RepairPage(state)
    for widget in (page,repair):
        widget.setStyleSheet(QSS); widget.resize(1080,700); widget.show()
    seen=[];request=QSignalSpy(page.request_rollback);repair_request=QSignalSpy(repair.request_execute)
    compact = False
    saw_shrink = False

    def natural_height(label):
        # Independent ordinary QLabel outside the layout, with the same QSS
        # selector/effective rendering attributes and no imposed minimum.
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
            ref.setTextInteractionFlags(label.textInteractionFlags())
            ref.setText(label.text())
            ref.ensurePolished()
            assert ref.minimumHeight() == ref.minimumWidth() == 0
            assert ref.font() == label.font()
            assert ref.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
            assert ref.contentsMargins() == label.contentsMargins()
            assert ref.frameWidth() == label.frameWidth()
            assert ref.margin() == label.margin() and ref.indent() == label.indent()
            assert ref.alignment() == label.alignment() and ref.objectName() == label.objectName()
            assert ref.wordWrap() == label.wordWrap() and ref.textFormat() == label.textFormat()
            assert ref.textInteractionFlags() == label.textInteractionFlags() and ref.text() == label.text()
            return ref.heightForWidth(label.width())
        finally:
            ref.deleteLater()

    def fit(row, aid, lang, compact):
        # Only ordinary bounded event processing; never resize a live label
        # or force its layout. Require two consecutive stable valid samples.
        label = row.desc
        prior = None
        for _ in range(10):
            app.processEvents()
            QTest.qWait(2)
            natural = natural_height(label) if label.width() > 0 else -1
            sample = (row.width(), row.height(), label.width(), label.height(),
                      label.minimumHeight(), label.heightForWidth(label.width()), natural)
            if (natural > 0 and label.minimumHeight() == natural
                    and label.height() >= natural and sample == prior):
                break
            prior = sample
        else:
            raise AssertionError(("paused row layout", lang, compact, aid, sample))
        assert row.isVisible() and label.isVisible() and label.wordWrap()
        assert label.width() > 0 and label.height() >= label.heightForWidth(label.width()) >= natural > 0
        assert row.rect().contains(label.mapTo(row,QPoint(0,0)))
        assert row.rect().contains(label.mapTo(row,QPoint(label.width()-1,label.height()-1)))
        return sample

    def cancel(d):
        font=QFont(d.font())
        if compact:
            font.setPointSizeF(max(12.0,font.pointSizeF()*1.5)); d.setFont(font)
        d.resize(520 if compact else 620,420);d.show();app.processEvents()
        seen.append(([x.text() for x in d.findChildren(QLabel)],
                     [x.toPlainText() for x in d.findChildren(QPlainTextEdit)]))
        for box in d.findChildren(QPlainTextEdit):
            assert box.isVisible() and box.viewport().width()>0 and box.viewport().height()>0
            assert d.rect().contains(box.mapTo(d, QPoint(0,0)))
            assert d.rect().contains(box.mapTo(d, QPoint(box.width()-1,box.height()-1)))
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog,"exec",cancel)
    warning=Mock()
    monkeypatch.setattr(QMessageBox,"warning",warning)
    try:
        for lang in ("zh","en"):
            for compact in (False, True):
                for widget in (page,repair):
                    font=QFont(app.font())
                    if compact:
                        font.setPointSizeF(max(12.0,font.pointSizeF()*1.5))
                    widget.setFont(font)
                    widget.resize(1080 if compact else 1440,700 if compact else 900)
                seen_before=len(seen)
                i18n.set_language(lang);page.retranslate();repair.retranslate()
                repair._rebuild([*sorted(PROXY_PAUSED_IDS),"dns.flush_cache"])
                for aid in PROXY_PAUSED_IDS:
                    row=repair._rows[aid]
                    assert not row.check.isEnabled() and not row.selected()
                    row.set_enabled_row(True);row.set_selected(True)
                    assert not row.check.isEnabled() and not row.selected() and not row.check.isChecked()
                    row.check.setChecked(True)
                    assert not row.selected()
                    assert row.desc.text()==i18n.t("action."+aid+".description")
                    fit(row, aid, lang, compact)
                    assert not confirm_repair_actions(None,[aid,"dns.flush_cache"],backup_root="<synthetic>")
                    assert warning.call_args.args[-1]==i18n.t("repair.proxy_pause.unavailable")
                    assert aid not in repair.selected_ids()
                # Same live labels, actual host width in both directions and
                # full text restored after a shorter fit; owned minimum must
                # shrink to the independent natural size, never self-clamp.
                for aid in PROXY_PAUSED_IDS:
                    row = repair._rows[aid]
                    original_text = row.desc.text()
                    before = fit(row, aid, lang, compact)
                    repair.resize(1440 if compact else 1080, 900 if compact else 700)
                    changed = fit(row, aid, lang, compact)
                    assert changed[2] != before[2]
                    repair.resize(1080 if compact else 1440, 700 if compact else 900)
                    fit(row, aid, lang, compact)
                    original_font = QFont(row.desc.font())
                    row.desc.setText("Short")
                    short = fit(row, aid, lang, compact)
                    row.desc.setText(original_text)
                    restored = fit(row, aid, lang, compact)
                    assert row.desc.text() == i18n.t("action."+aid+".description")
                    assert row.desc.font() == original_font
                    assert short[2] == restored[2] and short[4] <= restored[4]
                    if short[6] < restored[6]:
                        assert short[4] < restored[4] and short[3] < restored[3]
                        saw_shrink = True
                repair._select_all(False); assert repair.selected_ids()==[]
                repair._select_safe(); assert repair.selected_ids()==["dns.flush_cache"]
                repair._select_all(True); assert repair.selected_ids()==["dns.flush_cache"]
                assert repair_request.count()==0
                page.table.selectRow(0);app.processEvents()
                assert not page.btn_rollback.isEnabled()
                assert record.label in page.detail.toPlainText()
                stamp=time.strftime("%Y-%m-%d %H:%M",time.localtime(only.restored_at))
                assert page.table.item(0,1).text()==only.kind+i18n.t("backup.proxy_historical_suffix")
                assert i18n.t("backup.proxy_historical_timestamp",time=stamp) in page.detail.toPlainText()
                assert i18n.t("repair.proxy_pause.record_only") in page.detail.toPlainText()
                page._do_rollback()
                assert not page_module._confirm_session_rollback(page,only)
                assert len(seen)==seen_before and request.count()==0
                page.table.selectRow(1);app.processEvents()
                assert page.btn_rollback.isEnabled()
                stamp=time.strftime("%Y-%m-%d %H:%M",time.localtime(mixed.restored_at))
                assert page.table.item(1,1).text()==mixed.kind+i18n.t("backup.proxy_historical_suffix")
                assert i18n.t("backup.proxy_historical_timestamp",time=stamp) in page.detail.toPlainText()
                assert only.restored_at==1797979300.0 and mixed.restored_at==1797979400.0
                page._do_rollback()
                labels,plain=seen[-1]
                stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(mixed.created_at))
                assert i18n.t("backup.confirm_review_summary",n=2,skipped=1,
                              time=f"{stamp} ({mixed.session_id})") in labels
                assert "1. "+record.label+"\n2. Independent supported record" in plain
                assert any(i18n.t("repair.proxy_pause.record_only") in text for text in plain)
                assert request.count()==0 and len(seen)==seen_before+1
        assert saw_shrink
        native.assert_not_called()
    finally:
        for widget in (page,repair):
            widget.close();widget.deleteLater()
        app.processEvents();i18n.set_language(old)


def test_actual_bilingual_unknown_registry_only_disabled_and_mixed_warning(monkeypatch):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit
    from app.ui.pages import backup as page_module
    from app.ui.theme import QSS
    native=guard(monkeypatch)
    app=QApplication.instance() or QApplication(["registry-review","-platform","offscreen"])
    unknown=BackupItem("reg:other","registry","Unconfirmed registry",
                       {"hive_path":r"HKCU\Software\Synthetic"})
    other=BackupItem("tcp:heuristics","tcp","Independent",{"state":"disabled"})
    only=BackupSession("only",1797979200.0,"repair","<synthetic>",items=[unknown],restored_at=1797979300.0)
    mixed=BackupSession("mixed",1797979200.0,"repair","<synthetic>",items=[unknown,other],restored_at=1797979400.0)
    class State(QObject):
        backups_changed=Signal()
        store=SimpleNamespace(list_sessions=lambda:[only,mixed])
    page=page_module.BackupPage(State())
    page.setStyleSheet(QSS);page.resize(1080,700);page.show()
    request=QSignalSpy(page.request_rollback)
    seen=[]
    def cancel(dialog):
        seen.append(([label.text() for label in dialog.findChildren(QLabel)],
                     [box.toPlainText() for box in dialog.findChildren(QPlainTextEdit)]))
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog,"exec",cancel)
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate()
            before=len(seen)
            page.table.selectRow(0);app.processEvents()
            assert not page.btn_rollback.isEnabled()
            assert unknown.label in page.detail.toPlainText()
            assert i18n.t("repair.registry.retired_unconfirmed") in page.detail.toPlainText()
            stamp=time.strftime("%Y-%m-%d %H:%M",time.localtime(only.restored_at))
            assert i18n.t("backup.registry_historical_timestamp",time=stamp) in page.detail.toPlainText()
            assert page.table.item(0,1).text()==only.kind+i18n.t("backup.proxy_historical_suffix")
            page._do_rollback()
            assert not page_module._confirm_session_rollback(page,only)
            assert len(seen)==before and request.count()==0
            page.table.selectRow(1);app.processEvents()
            assert page.btn_rollback.isEnabled()
            page._do_rollback()
            labels,plain=seen[-1]
            stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(mixed.created_at))
            assert i18n.t("backup.confirm_unconfirmed_registry_summary",n=2,skipped=1,
                          time=f"{stamp} ({mixed.session_id})") in labels
            assert any(i18n.t("repair.registry.retired_unconfirmed") in text for text in plain)
            assert "1. "+unknown.label+"\n2. "+other.label in plain
            assert request.count()==0 and len(seen)==before+1
            assert only.restored_at==1797979300.0 and mixed.restored_at==1797979400.0
        native.assert_not_called()
    finally:
        page.close();page.deleteLater();app.processEvents();i18n.set_language(old)
