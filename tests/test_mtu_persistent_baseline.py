"""MTU persistent policy is not reconstructible from an ActiveStore receipt."""
from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.backup import BackupItem, BackupStore
from core.models import ActionState
from core.repair import base
from core.repair import engine as E
from core.repair import rollback as RB
from core.repair.mtu_actions import MtuOptimizeAction

ID = "mtu.optimize"
GUID = "{00000000-0000-0000-0000-000000000001}"


@pytest.fixture
def no_native(monkeypatch):
    guard = Mock(side_effect=AssertionError("unexpected system operation"))
    for name in ("collect_adapters", "run_cmd", "run_ps_json"):
        monkeypatch.setattr(pw, name, guard)
    monkeypatch.setattr(base, "run_or_raise", guard)
    monkeypatch.setattr(pw, "computer_name", lambda: "synthetic")
    monkeypatch.setattr(pw, "is_elevated", Mock(return_value=True))
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    yield guard
    guard.assert_not_called()


class NoContext:
    @property
    def primary(self):
        raise AssertionError("no primary read")

    @property
    def adapters(self):
        raise AssertionError("no adapter read")

    @property
    def _cache(self):
        raise AssertionError("no stale verification receipt read")


def item(**changes):
    payload = {"interface_guid": GUID, "interface_index": 17,
               "alias": "Synthetic LAN", "mtu": 1492}
    payload.update(changes)
    return BackupItem(key="mtu:" + GUID, kind="mtu", label="Synthetic record",
                      payload=payload)


def test_mtu_advanced_actions_never_read_or_write_when_persistent_baseline_unknown(no_native):
    action = MtuOptimizeAction(1400)
    ctx = NoContext()
    previous = i18n.get_language()
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            reason = i18n.t("repair.mtu.persistent_baseline_unavailable")
            assert action.available(ctx) == (False, reason)
            preview = action.preview(ctx)
            assert preview.before == i18n.t("common.unknown")
            assert preview.after == i18n.t("repair.mtu.requested_unavailable", value=1400)
            assert preview.note == i18n.t("preview.mtu.note")
            capture = Mock(side_effect=AssertionError("no advanced backup"))
            with pytest.raises(ValueError) as error:
                action.backup(SimpleNamespace(capture_state=capture), None, ctx)
            assert str(error.value) == reason
            capture.assert_not_called()
            with pytest.raises(ValueError) as error:
                action.apply(ctx)
            assert str(error.value) == reason
            assert action.verify(ctx) == (False, reason)
            with pytest.raises(ValueError) as error:
                base.netsh_mtu_set("Synthetic LAN", 1400)
            assert str(error.value) == reason
    finally:
        i18n.set_language(previous)
    pw.is_elevated.assert_not_called()


def test_mtu_plan_skips_explicit_action_and_forged_plan_aborts_before_all_backups(no_native):
    store = SimpleNamespace(begin=Mock(side_effect=AssertionError("no session")))
    engine = E.RepairEngine(store=store)
    plan = engine.plan([(ID, {"target_mtu": 1400}), "dns.flush_cache"], NoContext())
    assert plan.action_ids == ["dns.flush_cache"] and plan.skipped_action_ids == [ID]
    assert plan.params == {}
    assert i18n.t("repair.mtu.persistent_baseline_unavailable") in plan.notes[0]
    for action_ids in ([ID], ["dns.flush_cache", ID]):
        forged = E.RepairPlan(action_ids=action_ids, params={ID: {"target_mtu": 1400}})
        report = engine.execute(forged, NoContext())
        assert report.aborted is True and not report.results and not report.session_id
        assert report.abort_reason == i18n.t("repair.mtu.persistent_baseline_unavailable")
        store.begin.assert_not_called()
    pw.is_elevated.assert_not_called()


def test_mtu_manual_backup_remains_active_record_only_and_rejects_malformed_values(tmp_path, monkeypatch, no_native):
    monkeypatch.setattr(E, "REGISTRY", SimpleNamespace(ids=lambda: []))
    store = BackupStore(root=str(tmp_path / "backups"))
    valid = pw.AdapterInfo(name="Synthetic LAN", if_index=17, interface_guid=GUID,
                           is_virtual=False, mtu=1492)
    session = E.create_manual_backup(store, SimpleNamespace(primary=valid))
    original, = store.load(session.session_id).items
    assert original.kind == "mtu" and original.key == "mtu:" + GUID
    assert original.payload == item().payload
    assert original.label == i18n.t("repair.mtu.manual_record", name=valid.name)
    for bad in (True, 67, 65536, "1492", -1):
        invalid = pw.AdapterInfo(name=valid.name, if_index=17, interface_guid=GUID,
                                 is_virtual=False, mtu=bad)
        failed = E.create_manual_backup(store, SimpleNamespace(primary=invalid))
        assert not store.load(failed.session_id).items
        assert i18n.t("repair.mtu.snapshot_unconfirmed") in failed.note
    virtual = pw.AdapterInfo(name=valid.name, if_index=17, interface_guid=GUID,
                             is_virtual=True, mtu=1492)
    assert not E.create_manual_backup(store, SimpleNamespace(primary=virtual)).items


def test_mtu_legacy_and_advanced_records_remain_skipped_even_when_elevated(no_native):
    legacy = item()
    advanced = replace(item(target_mtu=1400), action_id=ID)
    for record in (legacy, advanced):
        for elevated in (None, False, True):
            result = RB.rollback_item(None, None, NoContext(), record, elevated=elevated)
            assert result.state is ActionState.SKIPPED and result.verified is False
            assert result.message == i18n.t("repair.mtu.receipt_only", value=1492)
            assert not result.error
    pw.is_elevated.assert_not_called()


def test_mtu_malformed_records_fail_without_guessing_identity_or_value(no_native):
    variants = [
        item(mtu=True), item(mtu=0), item(mtu=65536), item(mtu="1492"),
        item(mtu=67), item(mtu=1492.0), item(interface_index=True),
        item(interface_index=0), item(alias="LAN*"), item(alias=" LAN"),
        item(interface_guid=GUID + " "), item(interface_guid="00000000-0000-0000-0000-000000000000"),
        item(target_mtu=1501), item(target_mtu=True),
        replace(item(), key="mtu:{00000000-0000-0000-0000-000000000002}"),
        replace(item(), key="dns:" + GUID), replace(item(), kind="registry"),
        replace(item(), action_id="proxy.reset"),
    ]
    for record in variants:
        result = RB.rollback_item(None, None, NoContext(), record, elevated=True)
        assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
        assert result.error == "ValueError: " + i18n.t(
            "repair.proxy_pause.snapshot_unconfirmed" if RB.is_proxy_item(record)
            else "repair.mtu.snapshot_unconfirmed")
    pw.is_elevated.assert_not_called()


def test_mtu_full_and_single_rollback_never_mark_active_receipt_restored(tmp_path, monkeypatch, no_native):
    store = BackupStore(root=str(tmp_path / "backups"))
    session = store.begin(kind="synthetic")
    record = store.capture_state(session, key=item().key, kind="mtu",
                                 label=item().label, payload=item().payload)
    record.action_id = ID
    store.save(session)
    mark = Mock(side_effect=AssertionError("active-only receipt cannot be restored"))
    store.mark_restored = mark
    report = E.RepairEngine(store=store).rollback(session.session_id, NoContext())
    result, = report.results
    assert result.state is ActionState.SKIPPED and result.verified is False
    assert report.skipped_count == 1 and not report.marked_restored
    assert store.load(session.session_id).restored_at is None
    single = MtuOptimizeAction(1400).rollback(store, store.load(session.session_id), NoContext())
    assert single.state is ActionState.SKIPPED and single.verified is False
    assert i18n.t("repair.mtu.receipt_only", value=1492) in single.error
    mark.assert_not_called()
    other = store.capture_state(session, key="tcp:heuristics", kind="tcp",
                                label="Synthetic other", payload={"state": "disabled"})
    other.action_id = "tcp.heuristics"
    store.save(session)
    other_restore = Mock(return_value="Synthetic independent restore")
    monkeypatch.setattr(RB, "_rollback_tcp", other_restore)
    mixed = E.RepairEngine(store=store).rollback(session.session_id, NoContext())
    assert mixed.ok_count == 1 and mixed.skipped_count == 1 and mixed.fail_count == 0
    assert [r.state for r in mixed.results] == [ActionState.ROLLED_BACK, ActionState.SKIPPED]
    assert not mixed.marked_restored and store.load(session.session_id).restored_at is None
    other_restore.assert_called_once()
    mark.assert_not_called()
    malformed = SimpleNamespace(items=[replace(item(), kind="registry", action_id=ID)])
    direct = MtuOptimizeAction(1400).rollback(store, malformed, NoContext())
    assert direct.state is ActionState.ROLLBACK_FAILED and direct.verified is False
    assert i18n.t("repair.mtu.snapshot_unconfirmed") in direct.error


def test_mtu_closed_loop_tools_stop_before_any_snapshot_or_fabrication(no_native, capsys):
    root = Path(__file__).resolve().parents[1] / "tools"
    # Execute only the exact relevant source functions, not the real tool
    # module initializers or any native code.
    tree = ast.parse((root / "closed_loop_v12.py").read_text(encoding="utf-8"))
    names = {"run_one", "_fabricate_mtu", "_restore_mtu"}
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in funcs} == names
    module = ast.Module(body=ast.parse("from __future__ import annotations").body + funcs, type_ignores=[])
    forbidden = Mock(side_effect=AssertionError("no native fixture"))
    ns = {"log": Mock(), "snapshot": forbidden, "FABRICATE": {ID: (forbidden, forbidden)}}
    exec(compile(module, "closed_loop_v12.py", "exec"), ns)
    outcome = ns["run_one"](ID, None, NoContext(), 1)
    assert outcome["action_id"] == ID and not outcome["applied"] and not outcome["rolled_back"]
    assert not outcome["zero_diff"] and not outcome["states"]
    for name, args in (("_fabricate_mtu", ()), ("_restore_mtu", ("synthetic",))):
        with pytest.raises(RuntimeError, match="persistent baseline unavailable"):
            ns[name](*args)
    forbidden.assert_not_called()
    # Dedicated entry is a standalone refusal: no imports or stateful helper.
    dedicated = ast.parse((root / "closed_loop_mtu.py").read_text(encoding="utf-8"))
    main = next(n for n in dedicated.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    ns2 = {}
    exec(compile(ast.Module(body=[main], type_ignores=[]), "closed_loop_mtu.py", "exec"), ns2)
    assert ns2["main"]() == 6
    assert "未进行系统写入" in capsys.readouterr().out

def test_mtu_receipt_page_keeps_history_and_mixed_confirmation_truthful(monkeypatch, no_native):
    import time
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit
    from core.backup import BackupSession
    from app.ui.pages import backup as page_module

    app = QApplication.instance() or QApplication(["mtu-receipt", "-platform", "offscreen"])
    record = item()
    only = BackupSession("synthetic-only", 1797979200.0, "repair", "<synthetic>",
                         items=[record], restored_at=1797979300.0)
    mixed = BackupSession("synthetic-mixed", 1797979200.0, "repair", "<synthetic>",
                          items=[record, BackupItem("tcp:heuristics", "tcp", "Other record", {"state": "disabled"}, action_id="tcp.heuristics")])
    class State(QObject):
        backups_changed = Signal()
        store = SimpleNamespace(list_sessions=lambda: [only, mixed])

    previous = i18n.get_language()
    state = State()
    page = page_module.BackupPage(state)
    request = QSignalSpy(page.request_rollback)
    seen = []
    def cancel(dialog):
        seen.append((
            [x.text() for x in dialog.findChildren(QLabel)],
            [x.toPlainText() for x in dialog.findChildren(QPlainTextEdit)],
        ))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", cancel)
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.retranslate()
            page.table.selectRow(0)
            app.processEvents()
            assert not page.btn_rollback.isEnabled()
            assert page.btn_rollback.text() == i18n.t("backup.restore_unavailable")
            assert record.label in page.detail.toPlainText()
            assert i18n.t("backup.mtu_record_only") in page.detail.toPlainText()
            assert page.table.item(0, 2).toolTip() == i18n.t("backup.mtu_record_only")
            page._do_rollback()
            assert not page_module._confirm_session_rollback(page, only)
            assert len(seen) == (0 if lang == "zh" else 1)
            assert request.count() == 0
            page.table.selectRow(1)
            app.processEvents()
            assert page.btn_rollback.isEnabled()
            assert i18n.t("backup.mtu_record_only") in page.detail.toPlainText()
            page._do_rollback()
            labels, plain = seen[-1]
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mixed.created_at))
            assert i18n.t("backup.confirm_mtu_summary", n=2, skipped=1,
                          time=f"{stamp} ({mixed.session_id})") in labels
            assert "1. " + record.label + "\n2. Other record" in plain
            assert any(i18n.t("backup.mtu_record_only") in x for x in plain)
            assert request.count() == 0
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        i18n.set_language(previous)
