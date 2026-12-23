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


def _actions(monkeypatch, states, initially_enabled=True):
    policy = Mock(side_effect=states) if isinstance(states, list) else Mock(return_value=states)
    events = []
    values = {"ProxyEnable": int(initially_enabled), "ProxyServer": "SYNTHETIC",
              "ProxyOverride": "KEEP"}

    def read():
        events.append("read")
        return dict(values)

    def write(name, value):
        assert (name, value) == ("ProxyEnable", 0)
        events.append("write")
        values[name] = value

    def delete(name):
        assert name == "ProxyServer"
        events.append("delete")
        return values.pop(name, None) is not None

    def notify():
        events.append("notify")
        return True, "synthetic"

    monkeypatch.setattr(A, "read_proxy_scope", policy)
    monkeypatch.setattr(A, "read_proxy_state", read)
    monkeypatch.setattr(A, "_write_dword", write)
    monkeypatch.setattr(A, "_delete_value", delete)
    monkeypatch.setattr(A, "notify_proxy_changed", notify)
    return events, values, policy


def test_machine_unknown_preview_plan_apply_no_hkcu_or_notification(monkeypatch, tmp_path):
    for observed in (P.PER_MACHINE, P.UNKNOWN, None, "per_user"):
        events, _, _ = _actions(monkeypatch, observed)
        eng = E.RepairEngine(store=BackupStore(str(tmp_path / "bk")))
        for aid in IDS:
            action = REGISTRY.get(aid)
            available, reason = action.available(None)
            assert not available and reason
            preview = action.preview(None)
            assert preview.after == i18n.t("repair.proxy_scope.no_change")
            plan = eng.plan([aid], None)
            assert plan.action_ids == [] and plan.skipped_action_ids == [aid]
            result = action.apply(None)
            assert result.state is S.SKIPPED and action.verify(None)[0] is False
            assert events == []
        # Direct/manual read-only backup remains unchanged, even when blocked.
        backup = Mock()
        for aid in IDS:
            assert REGISTRY.get(aid).backup(backup, object(), None) == ["reg:wininet"]
        assert backup.capture_registry.call_count == 2
        for call in backup.capture_registry.call_args_list:
            assert call.args[1] == A.WININET_KEY_FULL


def test_allowed_scopes_existing_receipts_and_noop(monkeypatch):
    for observed in ALLOWED:
        for aid in IDS:
            events, values, _ = _actions(monkeypatch, observed)
            action = REGISTRY.get(aid)
            assert action.available(None) == (True, "")
            assert action.preview(None).before
            events.clear()
            result = action.apply(None)
            assert result.state is S.APPLIED and result.verified is None
            expected = ["read", "write", "delete", "read", "notify"] if aid == IDS[0] else ["read", "write", "notify"]
            assert events == expected
            assert values["ProxyEnable"] == 0 and values["ProxyOverride"] == "KEEP"
            assert ("ProxyServer" in values) is (aid == IDS[1])
            assert action.verify(None)[0] is True and events == expected + ["read"]
            assert action.verify(None)[0] is False  # one attempt's receipt cannot be reused
    events, _, _ = _actions(monkeypatch, P.PER_USER, initially_enabled=False)
    action = REGISTRY.get(IDS[1])
    assert action.apply(None).state is S.SKIPPED
    assert action.verify(None)[0] is False and events == ["read"]


def test_prewrite_scope_drift_including_two_permitted_states(monkeypatch):
    for aid in IDS:
        for changed in (P.PER_MACHINE, P.UNKNOWN, P.ABSENT_KEY, P.ABSENT_VALUE):
            events, values, _ = _actions(monkeypatch, [P.PER_USER, changed])
            action = REGISTRY.get(aid)
            result = action.apply(None)
            assert result.state is S.SKIPPED
            assert result.message == i18n.t("repair.proxy_scope.drift_before")
            assert events == ["read"] and values["ProxyEnable"] == 1
            assert action.verify(None)[0] is False
        events, _, _ = _actions(monkeypatch, [P.ABSENT_KEY, P.ABSENT_VALUE])
        assert REGISTRY.get(aid).apply(None).state is S.SKIPPED and events == ["read"]


def test_postwrite_scope_drift_exact_no_later_effects(monkeypatch):
    cases = {
        IDS[0]: ((3, ["read", "write"]),
                 (4, ["read", "write", "delete"]),
                 (5, ["read", "write", "delete", "read"]),
                 (6, ["read", "write", "delete", "read"]),
                 (7, ["read", "write", "delete", "read", "notify"])),
        IDS[1]: ((3, ["read", "write"]), (4, ["read", "write", "notify"])),
    }
    for aid, checkpoints in cases.items():
        for index, expected in checkpoints:
            for drift in (P.UNKNOWN, P.PER_MACHINE, P.ABSENT_VALUE):
                events, values, reader = _actions(monkeypatch, [P.PER_USER] * (index - 1) + [drift])
                action = REGISTRY.get(aid)
                result = action.apply(None)
                assert result.state is S.FAILED and result.verified is False
                assert result.error == i18n.t("repair.proxy_scope.drift_after")
                assert events == expected and values["ProxyEnable"] == 0
                assert action.verify(None)[0] is False
                assert reader.call_count == index and events == expected


def test_verification_drift_and_failed_attempt_cannot_reuse_receipt(monkeypatch):
    for aid, count in ((IDS[0], 7), (IDS[1], 4)):
        for index in (count + 1, count + 2):
            events, _, reader = _actions(monkeypatch, [P.PER_USER] * (index - 1) + [P.ABSENT_KEY])
            action = REGISTRY.get(aid)
            assert action.apply(None).state is S.APPLIED
            old = list(events)
            assert action.verify(None) == (False, i18n.t("repair.proxy_scope.verify_unconfirmed"))
            assert events == old + (["read"] if index == count + 2 else [])
            assert action.verify(None)[0] is False and reader.call_count == index
        events, _, reader = _actions(monkeypatch, P.PER_USER)
        action = REGISTRY.get(aid)
        assert action.apply(None).state is S.APPLIED
        # A second failed write attempt clears prior receipt, even on exception.
        monkeypatch.setattr(A, "_write_dword", Mock(side_effect=OSError("synthetic")))
        monkeypatch.setattr(A, "read_proxy_state", lambda: {"ProxyEnable": 1})
        with pytest.raises(OSError):
            action.apply(None)
        before = reader.call_count
        assert action.verify(None)[0] is False and reader.call_count == before


def test_engine_plan_then_drift_and_mixed_caution(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    monkeypatch.setattr(pw, "run_cmd", Mock(side_effect=AssertionError("no command")))
    store = BackupStore(str(tmp_path / "bk"))
    # Exercise the real action.backup through an entirely synthetic capture.
    def capture(session, path, *, key, label):
        assert path == A.WININET_KEY_FULL
        return store.capture_state(session, key=key, kind="synthetic", label=label,
                                   payload={"fixture": True})
    monkeypatch.setattr(store, "capture_registry", capture)
    for aid in IDS:
        events, values, _ = _actions(monkeypatch, [P.PER_USER, P.PER_MACHINE])
        eng = E.RepairEngine(store=store)
        plan = eng.plan([aid], None)
        assert plan.action_ids == [aid]
        report = eng.execute(plan, None)
        assert report.results[0].state is S.SKIPPED and not report.partial
        assert events == [] and values["ProxyEnable"] == 1
        assert store.load(report.session_id).items[0].action_id == aid

        events, _, _ = _actions(monkeypatch, [P.PER_USER, P.PER_USER, P.UNKNOWN])
        report = eng.execute(E.RepairPlan([aid]), None)
        assert report.partial and report.fail_count == 1 and report.ok_count == 0
        assert events == ["read", "write"] and store.load(report.session_id).items
        caution = i18n.t("repair.proxy_scope.partial_backup_hint", session=report.session_id)
        assert caution in report.rollback_hint and caution in E.repair_summary_lines(report)
        assert "恢复原状" not in report.rollback_hint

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


def test_bilingual_reasons_no_policy_edit_or_guaranteed_restoration(monkeypatch):
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    old = i18n.get_language()
    try:
        for language in ("zh", "en"):
            i18n.set_language(language)
            for observed in (P.PER_MACHINE, P.UNKNOWN):
                events, _, _ = _actions(monkeypatch, observed)
                for aid in IDS:
                    action = REGISTRY.get(aid)
                    reason = action.available(None)[1]
                    assert reason == action.preview(None).before == action.apply(None).message
                    assert "HKCU" in reason and "⟦" not in reason
                assert events == []
            caution = i18n.t("repair.proxy_scope.partial_backup_hint", session="synthetic")
            assert ("不保证" if language == "zh" else "does not guarantee") in caution
    finally:
        i18n.set_language(old)
