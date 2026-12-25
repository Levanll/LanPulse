"""NetBIOS receipt pause, synthetic records and actual offscreen UI only."""
from dataclasses import replace
from types import SimpleNamespace, ModuleType
from unittest.mock import Mock
import sys
import time

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.action_ids import NETBIOS_PAUSED_IDS
from core.backup import BackupItem, BackupSession, BackupStore
from core.models import ActionResult, ActionState as S, DiagnosticReport
from core.repair import engine as E, rollback as RB
from core.repair.base import REGISTRY

ID = "netbios.disable_public"
GUID = "{AAAAAAAA-0000-0000-0000-000000000001}"


def old_item(owner="", original=1, guid=GUID):
    return BackupItem("reg:netbt.snapshot", "netbios", "Historical NetBIOS record",
                      {"interface_guid": guid, "existed": original is not None, "original": original},
                      "state/missing.json", owner)


def guard(monkeypatch):
    native = Mock(side_effect=AssertionError("paused record cannot access system or snapshot"))
    for name in ("run_cmd", "run_ps", "run_ps_json", "collect_adapters", "is_elevated"):
        monkeypatch.setattr(pw, name, native)
    monkeypatch.setattr(RB, "reg_import", native)
    monkeypatch.setattr(RB, "_verified_snapshot", native)
    fake = ModuleType("winreg")
    for name in ("OpenKey", "QueryValueEx", "CreateKeyEx", "SetValueEx", "DeleteValue", "DeleteKey"):
        setattr(fake, name, native)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    return native


def test_exact_legacy_metadata_values_guid_aliases_and_competing_kinds_without_native(monkeypatch):
    native = guard(monkeypatch)
    for owner in ("", ID):
        for original in (None, 0, 1, 2):
            for guid in (GUID, GUID.strip("{}").lower()):
                record = old_item(owner, original, guid)
                assert RB.is_netbios_item(record) and RB.is_review_only_item(record)
                for elevated in (None, False, True):
                    result = RB.rollback_item(None, None, None, record, elevated=elevated)
                    assert result.state is S.SKIPPED and result.verified is False and not result.error
                    assert result.message == i18n.t("repair.netbios_pause.record_only")
                stub = ActionResult("synthetic")
                assert RB._dispatch(None, None, None, record, stub) == ""
                assert stub.state is S.SKIPPED and stub.verified is False
    record = old_item()
    conflicts = (
        *(replace(record, kind=k) for k in ("hosts", "dns", "firewall", "tcp", "mtu", "dhcp", "winhttp", "registry", "NETBIOS", " netbt ")),
        *(replace(record, key=k) for k in ("hosts", "firewall:profiles", "tcp:autotuning", "mtu:synthetic", "reg:tcpip", "reg:wininet", " REG:NETBT.SNAPSHOT ", "reg:netbios.snapshot")),
        *(replace(record, action_id=a) for a in ("hosts.restore_default", "dns.restore_dhcp", "tcp.autotuning", "proxy.reset", "tcp.reset_stack", "mtu.optimize", "firewall.ensure_enabled", " NETBIOS.DISABLE_PUBLIC ")),
        replace(record, payload=None), replace(record, payload={}),
        replace(record, payload={**record.payload, "hive_path": r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\Parameters"}),
        replace(record, payload={**record.payload, "existed": 1}),
        replace(record, payload={**record.payload, "original": True}),
        replace(record, payload={**record.payload, "original": 1.0}),
        replace(record, payload={**record.payload, "original": "1"}),
        replace(record, payload={**record.payload, "original": 3}),
        replace(record, payload={**record.payload, "original": None}),
        replace(record, payload={**record.payload, "existed": False}),
        *(replace(record, payload={**record.payload, "interface_guid": g}) for g in
          ("{00000000-0000-0000-0000-000000000000}", "AAAAAAAA000000000000000000000001", " " + GUID, GUID + "\n", None, True, GUID[1:], GUID[:-1])),
        replace(record, key="unrelated", kind="NETBIOS", action_id="", payload={}),
        replace(record, key="reg:netbios", kind="dns", action_id="", payload={}),
        replace(record, key="unrelated", kind="dns", action_id="NETBIOS.DISABLE_PUBLIC", payload={}),
    )
    for item in conflicts:
        assert RB.is_netbios_item(item) and RB.is_review_only_item(item)
        for elevated in (None, False, True):
            result = RB.rollback_item(None, None, None, item, elevated=elevated)
            assert result.state is S.ROLLBACK_FAILED and result.verified is False
            assert result.error == i18n.t("repair.netbios_pause.snapshot_unconfirmed")
        stub = ActionResult("synthetic")
        assert RB._rollback_registry(None, None, item, stub) == ""
        assert stub.state is S.ROLLBACK_FAILED and stub.verified is False
    # Explicit NetBT scope even with a false active kind/key/owner is a
    # competing record. Older stack/proxy scope precedence remains a failure.
    paths = (
        r"HKLM",
        r"HKEY_LOCAL_MACHINE\SYSTEM",
        r"HKLM:\SYSTEM\CurrentControlSet\Services\NetBT\Parameters",
        r"Registry::HKEY_LOCAL_MACHINE\SYSTEM\ControlSet001\Services\NetBT\Parameters\Interfaces",
        r"Registry::HKLM:\SYSTEM\CurrentControlSet\Services\NetBT",
        r"Computer\HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces\Tcpip_{AAAAAAAA-0000-0000-0000-000000000001}",
        r"\Registry\Machine\SYSTEM\ControlSet002\Services\NetBT\Parameters",
        r"HKLM/SYSTEM/CurrentControlSet/Services/NetBT/Parameters/Interfaces/",
    )
    for path in paths:
        item = BackupItem("tcp:heuristics", "tcp", "Scope conflict", {"hive_path": path},
                          action_id="tcp.heuristics")
        assert RB.is_netbios_item(item) and RB.is_review_only_item(item)
        result = RB.rollback_item(None, None, None, item)
        assert result.state is S.ROLLBACK_FAILED and result.verified is False
        key = "repair.stack.snapshot_unconfirmed" if RB.is_stack_item(item) else "repair.netbios_pause.snapshot_unconfirmed"
        assert result.error == i18n.t(key)
        direct = ActionResult("synthetic")
        assert RB._dispatch(None, None, None, item, direct) == ""
        assert direct.state is S.ROLLBACK_FAILED and direct.verified is False
    for path in (r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT2\Parameters",
                 r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\ParametersOther",
                 r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\Other",
                 r"HKCU\SYSTEM\CurrentControlSet\Services\NetBT\Parameters",
                 r"HKLM\SYSTEM\ControlSetAAA\Services\NetBT\Parameters"):
        item = BackupItem("tcp:heuristics", "tcp", "Different scope", {"hive_path": path}, action_id="tcp.heuristics")
        assert not RB.is_netbios_item(item) and not RB.is_review_only_item(item)
    # Generic metadata used by unrelated action receipts is not a classifier.
    unrelated = BackupItem("tcp:heuristics", "tcp", "Independent", record.payload, action_id="tcp.heuristics")
    assert not RB.is_netbios_item(unrelated) and not RB.is_review_only_item(unrelated)
    native.assert_not_called()


def test_duplicate_and_competing_session_records_fail_with_independent_restore_once(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    store = BackupStore(root=str(tmp_path))
    session = store.begin(kind="synthetic")
    record = old_item()
    session.items = [record]
    store.save(session)
    native = guard(monkeypatch)
    mark = Mock(side_effect=AssertionError("review-only receipt cannot be marked restored"))
    monkeypatch.setattr(store, "mark_restored", mark)
    monkeypatch.setattr(store, "snapshot_path", native)
    eng = E.RepairEngine(store=store)
    report = eng.rollback(session.session_id, None)
    assert (report.ok_count, report.skipped_count, report.fail_count) == (0,1,0)
    assert not report.marked_restored and report.results[0].verified is False
    assert i18n.t("repair.netbios_pause.record_only") in E.rollback_summary_lines(report)
    action = REGISTRY.get(ID)
    single = action.rollback(store, store.load(session.session_id), None)
    assert single.state is S.SKIPPED and single.verified is False
    empty = action.rollback(store, SimpleNamespace(items=[]), None)
    assert empty.state is S.ROLLBACK_FAILED and empty.verified is False
    assert empty.error == i18n.t("repair.netbios_pause.snapshot_unconfirmed")
    for kind, owner in (("netbios", "future"), (" NETBT ", "future"), ("NETBIOS", ""), ("other", " NETBIOS.DISABLE_PUBLIC ")):
        empty_other = RB.rollback_items_of_kind(store, SimpleNamespace(items=[]), None, kind=kind, action_id=owner)
        assert empty_other.state is S.ROLLBACK_FAILED and empty_other.verified is False
        assert empty_other.error == i18n.t("repair.netbios_pause.snapshot_unconfirmed")
    session.items = [record, old_item(ID, 2)]
    store.save(session)
    duplicate = eng.rollback(session.session_id, None)
    assert (duplicate.ok_count, duplicate.skipped_count, duplicate.fail_count) == (0,0,2)
    assert all(r.verified is False for r in duplicate.results)
    assert not duplicate.marked_restored
    assert action.rollback(store, store.load(session.session_id), None).state is S.ROLLBACK_FAILED
    assert "部分项目未能还原，可直接重试" not in "\n".join(E.rollback_summary_lines(duplicate))
    native.assert_not_called()

    # A wrong-kind NetBIOS record that claims an active key/owner disqualifies
    # its competing active entry, not a genuinely independent record.
    independent = BackupItem("tcp:heuristics", "tcp", "Independent", {"level": "disabled"}, action_id="tcp.heuristics")
    active_conflict = BackupItem("firewall:profiles", "firewall", "Competing", {"profiles": {}}, action_id="firewall.ensure_enabled")
    conflict = replace(record, kind="netbios", key=active_conflict.key, action_id=active_conflict.action_id)
    session.items = [active_conflict, conflict]
    store.save(session)
    invalid = eng.rollback(session.session_id, None)
    assert (invalid.ok_count, invalid.skipped_count, invalid.fail_count) == (0,0,2)
    assert not invalid.marked_restored and all(r.verified is False for r in invalid.results)
    direct = REGISTRY.get("firewall.ensure_enabled").rollback(store, store.load(session.session_id), None)
    assert direct.state is S.ROLLBACK_FAILED and direct.verified is False
    # A marker -> same key B -> same owner C chain is not a set of
    # independent supported records. No one-hop classification escape.
    bridge = BackupItem(active_conflict.key, "firewall", "Bridge", {},
                        action_id=" TCP.HEURISTICS ")
    leaf = BackupItem("tcp:heuristics", "tcp", "Leaf", {"level": "disabled"},
                      action_id="tcp.heuristics")
    session.items = [conflict, bridge, leaf]
    store.save(session)
    assert all(RB.is_netbios_item(item, session) and RB.is_review_only_item(item, session)
               for item in session.items)
    transitive = eng.rollback(session.session_id, None)
    assert (transitive.ok_count, transitive.skipped_count, transitive.fail_count) == (0,0,3)
    assert not transitive.marked_restored and all(r.verified is False for r in transitive.results)
    persisted = store.load(session.session_id)
    leaf_direct = REGISTRY.get("tcp.heuristics").rollback(store, persisted, None)
    assert leaf_direct.state is S.ROLLBACK_FAILED and leaf_direct.verified is False
    leaf_dispatch = ActionResult("synthetic")
    assert RB._dispatch(None, persisted, None, persisted.items[-1], leaf_dispatch) == ""
    assert leaf_dispatch.state is S.ROLLBACK_FAILED and leaf_dispatch.verified is False
    detached = replace(persisted.items[-1])
    assert RB.rollback_item(None, persisted, None, detached).state is S.ROLLBACK_FAILED
    # Scope-only wrong active-kind label must seed the same transitive
    # exclusion and preserve historical stack overlap failure precedence.
    scoped = BackupItem(active_conflict.key, "firewall", "Scoped conflict",
                        {"hive_path": r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\Parameters"},
                        action_id=active_conflict.action_id)
    session.items = [scoped, bridge, leaf]
    store.save(session)
    scoped_report = eng.rollback(session.session_id, None)
    assert (scoped_report.ok_count, scoped_report.skipped_count, scoped_report.fail_count) == (0,0,3)
    assert not scoped_report.marked_restored and all(r.verified is False for r in scoped_report.results)
    assert scoped_report.results[-1].error == i18n.t("repair.stack.snapshot_unconfirmed")
    assert REGISTRY.get("tcp.heuristics").rollback(store, store.load(session.session_id), None).verified is False
    # Count duplicate positions, not only distinct objects. Empty owner/key
    # placeholders and generic matching payload fields never join the graph.
    repeated = SimpleNamespace(items=[record, record])
    assert RB.rollback_item(None, repeated, None, record).state is S.ROLLBACK_FAILED
    empty_placeholder = BackupItem("", "tcp", "Unrelated placeholder", record.payload)
    assert not RB.is_netbios_item(empty_placeholder, SimpleNamespace(items=[record, empty_placeholder]))
    native.assert_not_called()
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    restored = Mock(return_value="Synthetic independent restore")
    monkeypatch.setattr(RB, "_rollback_tcp", restored)
    session.items = [record, independent]
    store.save(session)
    mixed = eng.rollback(session.session_id, None)
    assert [r.state for r in mixed.results] == [S.ROLLED_BACK, S.SKIPPED]
    assert not mixed.marked_restored and not store.load(session.session_id).restored_at
    restored.assert_called_once()
    assert restored.call_args.args[2] == independent
    mark.assert_not_called()
    native.assert_not_called()


def test_pause_plan_manual_and_direct_main_window_gates(monkeypatch, tmp_path):
    from app.ui.main_window import MainWindow
    native = guard(monkeypatch)
    store = Mock()
    engine = E.RepairEngine(store=store)
    class NoAccess:
        def __getattr__(self, name):
            native(name)
    ctx = NoAccess()
    reason = i18n.t("repair.netbios_pause.unavailable")
    for dry in (False, True):
        engine.dry_run = dry
        plan = engine.plan([ID, "dns.flush_cache"], ctx)
        assert plan.skipped_action_ids == [ID] and plan.action_ids == ["dns.flush_cache"]
        for choice in (plan, E.RepairPlan(action_ids=[ID]), E.RepairPlan(action_ids=["dns.flush_cache", ID])):
            rep = engine.execute(choice, ctx)
            assert rep.aborted and rep.abort_reason == rep.rollback_hint == reason
            assert not rep.session_id and not rep.results
    mixed = engine.execute(E.RepairPlan(action_ids=[ID, "proxy.reset", "tcp.reset_stack"]),ctx)
    assert mixed.aborted and mixed.abort_reason == "\n\n".join(
        i18n.t(k) for k in ("repair.proxy_pause.unavailable", "repair.stack.paused", "repair.netbios_pause.unavailable"))
    store.begin.assert_not_called()
    fake = SimpleNamespace(_closing=False, toast=Mock(), _runner=ctx, state=ctx)
    assert MainWindow._do_execute(fake, [ID, "dns.flush_cache"]) is False
    assert fake.toast.show_message.call_args.args[-1] == reason
    assert MainWindow._execute_ids(fake, [ID], confirm=False) is None
    assert fake.toast.show_message.call_args.args[-1] == reason
    assert MainWindow._do_execute(fake, [ID, "proxy.reset", "tcp.reset_stack"]) is False
    assert fake.toast.show_message.call_args.args[-1] == "\n\n".join(
        i18n.t(k) for k in ("repair.proxy_pause.unavailable", "page.repair.confirm_stack_reset", "repair.netbios_pause.unavailable"))
    native.assert_not_called()
    # Real manual backup loop with synthetic local files; other action
    # candidates stubbed to isolate omission and preserve the original loop.
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    real_store = BackupStore(root=str(tmp_path))
    monkeypatch.setattr(REGISTRY, "ids", lambda: [ID])
    forbidden_backup = Mock(side_effect=AssertionError("manual backup must omit paused action"))
    monkeypatch.setattr(type(REGISTRY.get(ID)), "backup", forbidden_backup)
    manual = E.create_manual_backup(real_store, SimpleNamespace(primary=None))
    assert not manual.items and i18n.t("repair.netbios_pause.manual_omitted") in manual.note
    assert not real_store.load(manual.session_id).items
    forbidden_backup.assert_not_called()
    native.assert_not_called()


def test_actual_bilingual_netbios_paused_row_and_old_mixed_backup_confirmation(monkeypatch):
    from PySide6.QtCore import QObject, Signal, QPoint
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QMessageBox
    from app.ui.pages import backup as page_module
    from app.ui.pages.repair import ActionRow, RepairPage, confirm_repair_actions
    from app.ui.theme import QSS
    native = guard(monkeypatch)
    app = QApplication.instance() or QApplication(["netbios-pause","-platform","offscreen"])
    record = old_item()
    other = BackupItem("tcp:heuristics","tcp","Independent supported record",{"state":"disabled"})
    only = BackupSession("only",1797979200.0,"repair","<synthetic>",items=[record],restored_at=1797979300.0)
    mixed = BackupSession("mixed",1797979200.0,"repair","<synthetic>",items=[record,other],restored_at=1797979400.0)
    duplicate = replace(old_item(ID, 2), label="Conflicting historical NetBIOS record")
    conflicting = BackupSession("conflicting",1797979200.0,"repair","<synthetic>",items=[record,duplicate,other])
    class State(QObject):
        backups_changed = Signal()
        report_changed = Signal(object)
        report = DiagnosticReport(results=[])
        report_historical = False
        store = SimpleNamespace(list_sessions=lambda:[only,mixed,conflicting],root="<synthetic>")
        def suggested_actions(self):
            return [*sorted(NETBIOS_PAUSED_IDS), "dns.flush_cache"]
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
                repair._rebuild([*sorted(NETBIOS_PAUSED_IDS),"dns.flush_cache"])
                for aid in NETBIOS_PAUSED_IDS:
                    row=repair._rows[aid]
                    assert not row.check.isEnabled() and not row.selected()
                    row.set_enabled_row(True);row.set_selected(True)
                    assert not row.check.isEnabled() and not row.selected() and not row.check.isChecked()
                    row.check.setChecked(True)
                    assert not row.selected()
                    assert row.desc.text()==i18n.t("action."+aid+".description")
                    fit(row, aid, lang, compact)
                    assert not confirm_repair_actions(None,[aid,"dns.flush_cache"],backup_root="<synthetic>")
                    assert warning.call_args.args[-1]==i18n.t("repair.netbios_pause.unavailable")
                    assert aid not in repair.selected_ids()
                # Same live labels, actual host width in both directions and
                # full text restored after a shorter fit; owned minimum must
                # shrink to the independent natural size, never self-clamp.
                for aid in NETBIOS_PAUSED_IDS:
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
                assert page.table.item(0,1).text()==only.kind+i18n.t("backup.netbios_historical_suffix")
                assert i18n.t("backup.netbios_historical_timestamp",time=stamp) in page.detail.toPlainText()
                assert i18n.t("repair.netbios_pause.record_only") in page.detail.toPlainText()
                page._do_rollback()
                assert not page_module._confirm_session_rollback(page,only)
                assert len(seen)==seen_before and request.count()==0
                page.table.selectRow(1);app.processEvents()
                assert page.btn_rollback.isEnabled()
                stamp=time.strftime("%Y-%m-%d %H:%M",time.localtime(mixed.restored_at))
                assert page.table.item(1,1).text()==mixed.kind+i18n.t("backup.netbios_historical_suffix")
                assert i18n.t("backup.netbios_historical_timestamp",time=stamp) in page.detail.toPlainText()
                assert only.restored_at==1797979300.0 and mixed.restored_at==1797979400.0
                page._do_rollback()
                labels,plain=seen[-1]
                stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(mixed.created_at))
                assert i18n.t("backup.confirm_review_summary",n=2,skipped=1,
                              time=f"{stamp} ({mixed.session_id})") in labels
                assert "1. "+record.label+"\n2. Independent supported record" in plain
                assert any(i18n.t("repair.netbios_pause.record_only") in text for text in plain)
                assert request.count()==0 and len(seen)==seen_before+1
                # Invalid duplicate records count as unavailable, not valid
                # skips. The actual mixed warning names failure explicitly.
                page.table.selectRow(2);app.processEvents()
                assert page.btn_rollback.isEnabled()
                page._do_rollback()
                labels,plain=seen[-1]
                stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(conflicting.created_at))
                summary=i18n.t("backup.confirm_review_summary",n=3,skipped=2,
                              time=f"{stamp} ({conflicting.session_id})")
                assert summary in labels
                assert ("冲突记录将失败" if lang=="zh" else "conflicting records will fail") in summary
                assert any(i18n.t("repair.netbios_pause.record_only") in text for text in plain)
                assert "1. "+record.label+"\n2. "+duplicate.label+"\n3. Independent supported record" in plain
                assert request.count()==0 and len(seen)==seen_before+2
        assert saw_shrink
        native.assert_not_called()
    finally:
        for widget in (page,repair):
            widget.close();widget.deleteLater()
        app.processEvents();i18n.set_language(old)

