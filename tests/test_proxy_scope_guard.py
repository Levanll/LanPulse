"""Synthetic HKCU proxy-scope guard; no real registry, proxy write, refresh or probe."""
from threading import Event, Lock, Thread
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
import sys

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, proxy_scope as scope
from core.backup import BackupStore
from core.models import ActionResult, ActionState as S
from core.repair import engine as E, proxy_actions as A
from core.repair.base import REGISTRY

P = scope.ProxyScope
IDS = ("proxy.reset", "proxy.restore_auto")
ALLOWED = (P.PER_USER, P.ABSENT_KEY, P.ABSENT_VALUE)


def test_scope_typed_only_zero_one_and_missing_separate():
    assert scope._classify((0, 4), 4) is P.PER_MACHINE
    assert scope._classify((1, 4), 4) is P.PER_USER

    class SubInt(int): pass
    class SubTuple(tuple): pass
    for record in ((2, 4), (255, 4), (-1, 4), (0xffffffff, 4), (True, 4),
                   (1, True), (1, 11), (1, 1), (1, 3), ("1", 4), (1.0, 4),
                   (SubInt(1), 4), (1, SubInt(4)), [1, 4], SubTuple((1, 4)),
                   (1,), (1, 4, "PRIVATE"), None, (b"PRIVATE", 4)):
        assert scope._classify(record, 4) is P.UNKNOWN
    for value in P:
        assert scope.permits_hkcu(value) is (value in ALLOWED)
    for value in (None, True, 1, "per_user"):
        assert not scope.permits_hkcu(value)


def _fake_registry(record=(1, 4)):
    reg = Mock()
    reg.HKEY_LOCAL_MACHINE = object()
    reg.KEY_QUERY_VALUE = 1
    reg.REG_DWORD = 4
    handle = MagicMock()
    key = object()
    handle.__enter__.return_value = key
    handle.__exit__.return_value = False
    reg.OpenKey.return_value = handle
    reg.QueryValueEx.return_value = record
    return reg, handle, key


def test_fake_fixed_scope_query_missing_access_close(monkeypatch):
    reg, handle, key = _fake_registry()
    assert scope._read_registry(reg) is P.PER_USER
    reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Policies\Microsoft\Windows\CurrentVersion\Internet Settings", 0, reg.KEY_QUERY_VALUE)
    reg.QueryValueEx.assert_called_once_with(key, "ProxySettingsPerUser")
    handle.__enter__.assert_called_once_with()
    handle.__exit__.assert_called_once_with(None, None, None)
    assert [call[0] for call in reg.method_calls] == ["OpenKey", "QueryValueEx"]
    for exc, expected in ((FileNotFoundError("PRIVATE"), P.ABSENT_KEY),
                          (PermissionError("PRIVATE"), P.UNKNOWN),
                          (OSError("PRIVATE"), P.UNKNOWN)):
        reg, _, _ = _fake_registry()
        reg.OpenKey.side_effect = exc
        assert scope._read_registry(reg) is expected
        reg.QueryValueEx.assert_not_called()
    for exc, expected in ((FileNotFoundError("PRIVATE"), P.ABSENT_VALUE),
                          (PermissionError("PRIVATE"), P.UNKNOWN),
                          (RuntimeError("PRIVATE"), P.UNKNOWN)):
        reg, handle, _ = _fake_registry()
        reg.QueryValueEx.side_effect = exc
        assert scope._read_registry(reg) is expected
        handle.__exit__.assert_called_once()
    for missing in (False, True):
        reg, handle, _ = _fake_registry()
        if missing:
            reg.QueryValueEx.side_effect = FileNotFoundError("PRIVATE")
        handle.__exit__.side_effect = OSError("PRIVATE")
        assert scope._read_registry(reg) is P.UNKNOWN
    reg, _, _ = _fake_registry((0, 4))
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(scope, "sys", SimpleNamespace(platform="linux"))
    assert scope._read_local() is scope.read_proxy_scope() is P.UNKNOWN
    reg.OpenKey.assert_not_called()
    monkeypatch.setattr(scope, "sys", SimpleNamespace(platform="win32"))
    assert scope._read_local() is P.PER_MACHINE
    reg.OpenKey.assert_called_once()


def test_scope_late_read_stays_in_one_slot(monkeypatch):
    monkeypatch.setattr(scope, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(scope, "_SLOT", Lock())
    monkeypatch.setattr(scope, "_WAIT_SECONDS", 0.02)
    entered, release = Event(), Event()
    workers, calls = [], []

    def create(**kw):
        worker = Thread(**kw)
        workers.append(worker)
        return worker

    def read():
        calls.append(True)
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
            return P.PER_MACHINE
        return P.PER_USER

    monkeypatch.setattr(scope, "Thread", create)
    monkeypatch.setattr(scope, "_read_local", read)
    try:
        assert scope.read_proxy_scope() is P.UNKNOWN
        assert entered.wait(2) and scope._SLOT.locked()
        assert scope.read_proxy_scope() is P.UNKNOWN
        assert calls == [True] and len(workers) == 1
    finally:
        release.set()
        for worker in workers:
            worker.join(5)
    assert not scope._SLOT.locked() and not workers[0].is_alive()
    monkeypatch.setattr(scope, "_WAIT_SECONDS", 1.0)
    assert scope.read_proxy_scope() is P.PER_USER
    workers[-1].join(5)
    assert calls == [True, True]
    monkeypatch.setattr(scope, "Thread", Mock(side_effect=RuntimeError("PRIVATE")))
    assert scope.read_proxy_scope() is P.UNKNOWN and not scope._SLOT.locked()


def _blocked(monkeypatch):
    guard = Mock(side_effect=AssertionError("paused action cannot use native or file operations"))
    for name in ("run_cmd", "run_ps", "run_ps_json", "collect_adapters", "is_elevated"):
        monkeypatch.setattr(pw, name, guard)
    monkeypatch.setattr(scope, "read_proxy_scope", guard)
    monkeypatch.setitem(sys.modules, "winreg", SimpleNamespace(OpenKey=guard, QueryValueEx=guard,
                                                              SetValueEx=guard, DeleteValue=guard))
    return guard


def test_machine_unknown_and_all_permitted_scopes_are_now_paused(monkeypatch, tmp_path):
    native = _blocked(monkeypatch)
    eng = E.RepairEngine(store=BackupStore(str(tmp_path / "bk")))
    for aid in IDS:
        action = REGISTRY.get(aid)
        available, reason = action.available(None)
        assert not available and reason == i18n.t("repair.proxy_pause.unavailable")
        assert action.preview(None).after == reason
        plan = eng.plan([aid], None)
        assert plan.action_ids == [] and plan.skipped_action_ids == [aid]
        with pytest.raises(ValueError, match=""):
            action.apply(None)
        with pytest.raises(ValueError, match=""):
            action.backup(Mock(), None, None)
        assert action.verify(None) == (False, reason)
    native.assert_not_called()


def test_paused_direct_methods_never_access_context_or_store(monkeypatch):
    native = _blocked(monkeypatch)
    class NoAccess:
        def __getattr__(self, name):
            native(name)
    for aid in IDS:
        action = REGISTRY.get(aid)
        assert not action.available(NoAccess())[0]
        preview = action.preview(NoAccess())
        assert preview.before == preview.note == i18n.t("repair.proxy_pause.record_only")
        with pytest.raises(ValueError) as exc:
            action.backup(NoAccess(), NoAccess(), NoAccess())
        assert str(exc.value) == i18n.t("repair.proxy_pause.unavailable")
        with pytest.raises(ValueError) as exc:
            action.apply(NoAccess())
        assert str(exc.value) == i18n.t("repair.proxy_pause.unavailable")
        assert action.verify(NoAccess())[0] is False
    native.assert_not_called()


def test_direct_and_mixed_legacy_plans_abort_before_begin(tmp_path, monkeypatch):
    native = _blocked(monkeypatch)
    store = BackupStore(str(tmp_path / "bk"))
    monkeypatch.setattr(store, "begin", native)
    monkeypatch.setattr(store, "capture_registry", native)
    monkeypatch.setattr(store, "save", native)
    for dry in (True, False):
        for aid in IDS:
            for ids in ([aid], ["dns.flush_cache", aid], [aid, "dns.flush_cache"]):
                report = E.RepairEngine(store=store, dry_run=dry).execute(E.RepairPlan(ids), None)
                assert report.aborted and report.abort_reason == i18n.t("repair.proxy_pause.unavailable")
                assert report.session_id == "" and report.results == []
                assert report.planned_action_count == len(ids)
                planned = E.RepairEngine(store=store, dry_run=dry).plan(ids, None)
                assert aid in planned.skipped_action_ids
                report = E.RepairEngine(store=store, dry_run=dry).execute(planned, None)
                assert report.aborted and not report.session_id and not report.results
        for ids in (["proxy.reset", "tcp.reset_stack"], ["adapter.reset_stack", "proxy.restore_auto"]):
            engine=E.RepairEngine(store=store,dry_run=dry)
            for plan in (E.RepairPlan(ids), engine.plan(ids,None)):
                report=engine.execute(plan,None)
                assert report.aborted and not report.session_id and not report.results
                assert report.abort_reason == (i18n.t("repair.proxy_pause.unavailable")
                                               + "\n\n" + i18n.t("repair.stack.paused"))
    native.assert_not_called()


def test_manual_backup_omits_paused_actions_but_other_capture_survives(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    store = BackupStore(str(tmp_path / "bk"))
    native = Mock(side_effect=AssertionError("no native registry export"))
    monkeypatch.setattr(store, "capture_registry", native)
    original = REGISTRY.get
    calls = []
    class Independent:
        def backup(self, store, session, ctx):
            store.capture_state(session, key="tcp:heuristics", kind="tcp",
                                label="Independent", payload={"state": "disabled"})
            return ["tcp:heuristics"]
    def get(aid, *args):
        calls.append(aid)
        return Independent() if aid == "tcp.heuristics" else original(aid, *args)
    monkeypatch.setattr(REGISTRY, "get", get)
    monkeypatch.setattr(REGISTRY, "ids", lambda: [*IDS, "tcp.heuristics"])
    session = E.create_manual_backup(store, SimpleNamespace(primary=None))
    assert calls == ["tcp.heuristics"]
    saved = store.load(session.session_id)
    record, = saved.items
    assert record.key == "tcp:heuristics" and record.action_id == "tcp.heuristics"
    assert i18n.t("repair.proxy_pause.manual_omitted") in saved.note
    native.assert_not_called()


def test_historical_mixed_caution_retained_without_automatic_proxy_restore(monkeypatch):
    native = _blocked(monkeypatch)
    for aid in IDS:
        for other in ("dns.flush_cache", "adapter.renew_dhcp", "synthetic.failed"):
            rows = [ActionResult(aid, S.FAILED, verified=False),
                    ActionResult(other, S.FAILED if other == "synthetic.failed" else S.APPLIED)]
            mixed = E.RepairReport(results=rows, partial=True, session_id="mixed")
            lines = E.repair_summary_lines(mixed)
            assert i18n.t("repair.proxy_scope.partial_backup_hint", session="mixed") in lines
            if other == "adapter.renew_dhcp":
                assert i18n.t("msg.renew.mixed_caveat") in lines
            if other == "synthetic.failed":
                assert i18n.t("repair.proxy_scope.mixed_other") in lines
    native.assert_not_called()


def test_legacy_registry_import_helper_cannot_call_native(monkeypatch):
    from core.repair import base
    native = _blocked(monkeypatch)
    monkeypatch.setattr(base, "run_or_raise", native)
    for path in ("", "synthetic.reg"):
        with pytest.raises(ValueError) as exc:
            base.reg_import(path)
        assert str(exc.value) == i18n.t("repair.proxy_pause.record_only")
    native.assert_not_called()


def test_bilingual_reasons_no_policy_edit_or_guaranteed_restoration(monkeypatch):
    native = _blocked(monkeypatch)
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    old = i18n.get_language()
    try:
        for language in ("zh", "en"):
            i18n.set_language(language)
            for aid in IDS:
                action = REGISTRY.get(aid)
                reason = action.available(None)[1]
                assert reason == action.preview(None).after == action.verify(None)[1]
                assert "HKCU" in reason and "⟦" not in reason
                with pytest.raises(ValueError) as exc:
                    action.apply(None)
                assert str(exc.value) == reason
            caution = i18n.t("repair.proxy_scope.partial_backup_hint", session="synthetic")
            assert ("不保证" if language == "zh" else "does not guarantee") in caution
            assert ("不自动导入" if language == "zh" else "automatic import") in caution
    finally:
        i18n.set_language(old)
    native.assert_not_called()
