"""Paused stack compatibility and receipt safety; never reset or import a real registry."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import time

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.action_ids import STACK_RESET_IDS, ACTIONS
from core.backup import BackupItem, BackupSession, BackupStore
from core.models import ActionResult, ActionState as S, CheckResult, DiagnosticReport, Severity
from core.repair import engine as E, rollback as RB
from core.repair.base import REGISTRY
from core.repair.tcp_actions import TCPIP_PARAMS, WINSOCK_PARAMS
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions


@pytest.fixture
def no_native(monkeypatch):
    guard = Mock(side_effect=AssertionError("no native reset/import"))
    for name in ("run_cmd", "run_ps", "run_ps_json", "collect_adapters"):
        monkeypatch.setattr(pw, name, guard)
    monkeypatch.setattr(RB, "reg_import", guard)
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    yield guard
    guard.assert_not_called()


def item(key="reg:tcpip", owner="", hive=None):
    if hive is None:
        hive = TCPIP_PARAMS if key == "reg:tcpip" else WINSOCK_PARAMS
    return BackupItem(key, "registry", "Historical partial stack record",
                      {"hive_path": hive}, "synthetic.reg", owner)


def other():
    return BackupItem("tcp:heuristics", "tcp", "Other supported record", {"state": "disabled"},
                      action_id="tcp.heuristics")


def test_stack_receipt_key_owner_and_path_are_fail_closed_without_file_read(monkeypatch, no_native):
    # No snapshot reads or elevation gate needed for review-only stack records.
    monkeypatch.setattr(RB, "_verified_snapshot", no_native)
    monkeypatch.setattr(pw, "is_elevated", no_native)
    for key in ("reg:tcpip", "reg:winsock2"):
        for owner in ("", *sorted(STACK_RESET_IDS)):
            record = item(key, owner)
            assert RB.is_stack_item(record) and RB.is_review_only_item(record)
            for elevated in (None, False, True):
                r = RB.rollback_item(None, None, None, record, elevated=elevated)
                assert r.state is S.SKIPPED and r.verified is False and not r.error
                assert r.message == i18n.t("repair.stack.record_only")
            r = ActionResult("synthetic")
            assert RB._rollback_registry(None, None, record, r) == ""
            assert r.state is S.SKIPPED and r.verified is False
    cases = (
        replace(item(), kind="hosts"), replace(item(), action_id="proxy.reset"),
        replace(item(), key="reg:wininet"), replace(item(), key="REG:TCPIP"),
        replace(item(), payload={}), replace(item(), payload=None),
        item("reg:tcpip", hive=WINSOCK_PARAMS),
        replace(item(), key="unrelated", payload={"hive_path": TCPIP_PARAMS.lower()}),
        replace(item(), key="unrelated", payload={"hive_path": TCPIP_PARAMS.replace("HKLM", "HKEY_LOCAL_MACHINE")}),
        replace(item(), key="unrelated", payload={"hive_path": TCPIP_PARAMS + "\\Interfaces"}),
        replace(item(), key="reg:wininet", kind="tcp", payload={"hive_path": r"HKLM\SYSTEM\ControlSet001\Services\Tcpip\Parameters"}),
        replace(item(), key="unrelated", payload={"hive_path": r"Computer\HKEY_LOCAL_MACHINE\SYSTEM\ControlSet002\Services\WinSock2"}),
        replace(item(), key="unrelated", payload={"hive_path": r"SYSTEM\ControlSet003\Services"}),
        replace(item(), key="unrelated", payload={"hive_path": r"HKLM\SYSTEM\CurrentControlSet\Services"}),
        replace(item(), key="unrelated", payload={"hive_path": r"HKLM\SYSTEM"}),
        replace(item(), key="unrelated", payload={"hive_path": r"HKEY_LOCAL_MACHINE"}),
        replace(item(), key="unrelated", payload={"hive_path": r"HKLM\SYSTEM\CurrentControlSet\Services\DHCP\Parameters"}),
        replace(item(), key="unrelated", payload={"hive_path": r"HKLM\SYSTEM\ControlSet001\Services\NetBT\Parameters\Interfaces"}),
        replace(item(), key="unrelated", payload={"hive_path": "HKLM/SYSTEM/ControlSet001/Services/Tcpip/Parameters/"}),
        replace(item(), key="reg:wininet", kind="tcp", payload={"hive_path": r"HKLM:\SYSTEM\ControlSet001\Services\Tcpip\Parameters"}),
        replace(item(), key="unrelated", kind="hosts", payload={"hive_path": r"Registry::HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\WinSock2"}),
        replace(item(), key="unrelated", kind="dns", payload={"hive_path": r"\Registry\Machine\SYSTEM\ControlSet002\Services\DHCP\Parameters"}),
        replace(item(), action_id="TCP.RESET_STACK", key="unrelated", payload={}),
        replace(item(), key="unrelated", action_id="adapter.reset_stack", payload={"hive_path": "HKCU\\other"}),
    )
    for record in cases:
        assert RB.is_stack_item(record)
        r = RB.rollback_item(None, None, None, record, elevated=None)
        assert r.state is S.ROLLBACK_FAILED and r.verified is False
        assert i18n.t("repair.proxy_pause.snapshot_unconfirmed" if RB.is_proxy_item(record)
                      else "repair.stack.snapshot_unconfirmed") in r.error
    assert not RB.is_stack_item(other())
    from core.repair.proxy_actions import WININET_KEY_FULL
    wininet = BackupItem("reg:wininet","registry","Independent WinINET",{"hive_path":WININET_KEY_FULL})
    assert not RB.is_stack_item(wininet) and RB.is_review_only_item(wininet) and RB.is_proxy_item(wininet)
    for path in (r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                 r"Registry::HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                 r"\Registry\User\Synthetic\Software\Microsoft\Windows\CurrentVersion\Internet Settings"):
        assert not RB.is_stack_item(replace(wininet,payload={"hive_path":path}))
    unrelated = replace(wininet,payload={"hive_path":r"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters"})
    assert not RB.is_stack_item(unrelated)


def test_full_and_single_rollback_preserve_unrelated_entries_and_never_mark_stack_restored(tmp_path, monkeypatch, no_native):
    store = BackupStore(root=str(tmp_path / "bk"))
    session = store.begin(kind="synthetic")
    session.items.extend([item(), item("reg:winsock2", "adapter.reset_stack")])
    store.save(session)
    mark = Mock(side_effect=AssertionError("partial stack receipt cannot become restored"))
    monkeypatch.setattr(store, "mark_restored", mark)
    elevation = Mock(side_effect=AssertionError("review-only aggregate must not query elevation"))
    monkeypatch.setattr(pw, "is_elevated", elevation)
    report = E.RepairEngine(store=store).rollback(session.session_id, None)
    assert report.skipped_count == 2 and report.ok_count == report.fail_count == 0
    assert not report.marked_restored and store.load(session.session_id).restored_at is None
    assert all(r.verified is False for r in report.results)
    for aid in STACK_RESET_IDS:
        single = REGISTRY.get(aid).rollback(store, store.load(session.session_id), None)
        assert single.state is S.SKIPPED and single.verified is False
        assert i18n.t("repair.stack.record_only") in single.error
    elevation.assert_not_called()
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    session.items.extend([other(), replace(item(), key="reg:wininet", action_id="tcp.reset_stack")])
    store.save(session)
    independent = Mock(return_value="Synthetic independent restore")
    monkeypatch.setattr(RB, "_rollback_tcp", independent)
    report = E.RepairEngine(store=store).rollback(session.session_id, None)
    assert (report.ok_count, report.skipped_count, report.fail_count) == (1,2,1)
    assert not report.marked_restored and store.load(session.session_id).restored_at is None
    assert [r.state for r in report.results] == [S.ROLLBACK_FAILED,S.ROLLED_BACK,S.SKIPPED,S.SKIPPED]
    assert report.results[0].verified is False
    assert i18n.t("repair.stack.record_only") in E.rollback_summary_lines(report)
    assert "部分项目未能还原，可直接重试" not in "\n".join(E.rollback_summary_lines(report))
    independent.assert_called_once()
    for aid in STACK_RESET_IDS:
        single = REGISTRY.get(aid).rollback(store, store.load(session.session_id), None)
        assert single.state is S.ROLLBACK_FAILED and single.verified is False
        assert i18n.t("repair.proxy_pause.snapshot_unconfirmed") in single.error
    mark.assert_not_called()


def test_manual_backup_omits_both_stack_exports_but_keeps_independent_capture(tmp_path, monkeypatch, no_native):
    store = BackupStore(root=str(tmp_path / "bk"))
    monkeypatch.setattr(store, "capture_registry", no_native)
    original = REGISTRY.get
    class OtherAction:
        def backup(self, store, session, ctx):
            store.capture_state(session, key="tcp:heuristics", kind="tcp",
                                label="Other supported record", payload={"state":"disabled"})
            return ["tcp:heuristics"]
    monkeypatch.setattr(REGISTRY, "ids", lambda: [*sorted(STACK_RESET_IDS), "tcp.heuristics"])
    calls = []
    def get(aid, *args):
        calls.append(aid)
        return OtherAction() if aid == "tcp.heuristics" else original(aid,*args)
    monkeypatch.setattr(REGISTRY, "get", get)
    session = E.create_manual_backup(store, SimpleNamespace(primary=None))
    assert calls == ["tcp.heuristics"]
    saved = store.load(session.session_id)
    record, = saved.items
    assert record.key == "tcp:heuristics" and record.action_id == "tcp.heuristics"
    assert i18n.t("repair.stack.manual_omitted") in saved.note


def test_stale_stack_suggestions_and_analysis_do_not_consume_unrelated_actions(no_native):
    ids = sorted(STACK_RESET_IDS)
    row = CheckResult("dns_resolve","synthetic","network",severity=Severity.WARN,
                      action_ids=[*ids,"dns.flush_cache"])
    report = DiagnosticReport(results=[row])
    assert suggested_repair_actions(report) == ["dns.flush_cache"]
    assert row.action_ids == [*ids,"dns.flush_cache"]
    result = Analysis(root_causes=[RootCause("legacy","t","i","a",action_ids=[*ids,"dns.flush_cache"])])
    assert result.actions() == ["dns.flush_cache"]
    assert result.to_dict()["root_causes"][0]["action_ids"] == ["dns.flush_cache"]
    assert all(not STACK_RESET_IDS.intersection(rc.action_ids) for rc in analyze([row]).root_causes)


def test_bilingual_actual_paused_repair_rows_and_mixed_backup_confirmation(monkeypatch, no_native):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QMessageBox
    from app.ui.pages import backup as page_module
    from app.ui.pages.repair import ActionRow, confirm_repair_actions
    app = QApplication.instance() or QApplication(["stack-pause","-platform","offscreen"])
    record = item()
    mtu = BackupItem("mtu:synthetic","mtu","MTU record",{})
    only = BackupSession("only",1797979200.0,"repair","<synthetic>",items=[record,mtu],restored_at=1797979300.0)
    mixed = BackupSession("mixed",1797979200.0,"repair","<synthetic>",items=[record,mtu,other()],restored_at=1797979400.0)
    class State(QObject):
        backups_changed = Signal()
        store = SimpleNamespace(list_sessions=lambda:[only,mixed])
    old=i18n.get_language();page=page_module.BackupPage(State());seen=[];request=QSignalSpy(page.request_rollback)
    def cancel(d):
        seen.append(([x.text() for x in d.findChildren(QLabel)],
                     [x.toPlainText() for x in d.findChildren(QPlainTextEdit)]))
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog,"exec",cancel)
    warning=Mock()
    monkeypatch.setattr(QMessageBox,"warning",warning)
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate()
            for aid in STACK_RESET_IDS:
                row=ActionRow(ACTIONS[aid])
                assert not row.check.isEnabled() and not row.selected()
                row.set_enabled_row(True);row.set_selected(True)
                assert not row.check.isEnabled() and not row.selected() and not row.check.isChecked()
                row.check.setChecked(True)  # even a forged programmatic toggle cannot select it
                assert not row.selected()
                assert row.desc.text()==i18n.t("action."+aid+".description")
                assert not confirm_repair_actions(None,[aid],backup_root="<synthetic>")
                assert warning.call_args.args[-1]==i18n.t("page.repair.confirm_stack_reset")
                row.deleteLater()
            page.table.selectRow(0);app.processEvents()
            assert not page.btn_rollback.isEnabled()
            assert record.label in page.detail.toPlainText()
            historical_time=time.strftime("%Y-%m-%d %H:%M",time.localtime(only.restored_at))
            assert page.table.item(0,1).text()==only.kind+i18n.t("backup.stack_historical_suffix")
            assert i18n.t("backup.stack_historical_timestamp",time=historical_time) in page.detail.toPlainText()
            assert i18n.t("repair.stack.record_only") in page.detail.toPlainText()
            assert i18n.t("backup.mtu_record_only") in page.detail.toPlainText()
            page._do_rollback()
            assert not page_module._confirm_session_rollback(page,only)
            assert len(seen)==(0 if lang=="zh" else 1) and request.count()==0
            page.table.selectRow(1);app.processEvents()
            assert page.btn_rollback.isEnabled()
            historical_time=time.strftime("%Y-%m-%d %H:%M",time.localtime(mixed.restored_at))
            assert page.table.item(1,1).text()==mixed.kind+i18n.t("backup.stack_historical_suffix")
            assert i18n.t("backup.stack_historical_timestamp",time=historical_time) in page.detail.toPlainText()
            assert only.restored_at==1797979300.0 and mixed.restored_at==1797979400.0
            page._do_rollback()
            labels,plain=seen[-1]
            stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(mixed.created_at))
            assert i18n.t("backup.confirm_review_summary",n=3,skipped=2,
                          time=f"{stamp} ({mixed.session_id})") in labels
            assert "1. "+record.label+"\n2. MTU record\n3. Other supported record" in plain
            assert any(i18n.t("repair.stack.record_only") in text for text in plain)
            assert any(i18n.t("backup.mtu_record_only") in text for text in plain)
            assert request.count()==0
    finally:
        page.close();page.deleteLater();app.processEvents();i18n.set_language(old)
