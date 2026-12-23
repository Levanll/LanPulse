"""DNS cache repair evidence/receipt tests. All commands mocked; no native run."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.models import ActionResult, ActionState
from core.repair import engine as E
from core.repair.base import REGISTRY
from core.repair.dns_actions import DnsFlushCacheAction

ID = "dns.flush_cache"
SENTINEL = "synthetic-cache-private.example"
S = ActionState


@pytest.fixture(autouse=True)
def synthetic_environment(monkeypatch):
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    forbidden = Mock(side_effect=AssertionError("no native command"))
    monkeypatch.setattr(pw, "run_cmd", forbidden)
    return forbidden


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_preview_and_rollback_do_not_read_cache(lang, synthetic_environment):
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        action = DnsFlushCacheAction()
        context = SimpleNamespace(cached=Mock(side_effect=AssertionError("no cache reads")))
        preview = action.preview(context)
        assert preview.before == i18n.t("preview.dns_flush.before_unknown")
        assert preview.after == i18n.t("preview.dns_flush.after")
        assert preview.note == i18n.t("preview.dns_flush.note")
        assert action.backup(None, None, context) == []
        assert action.verify(context) == (False, i18n.t("msg.dns_flush.verify_failed"))
        rollback = action.rollback(None, None, context)
        assert rollback.state is S.SKIPPED
        assert rollback.message == i18n.t("msg.no_rollback_needed")
        context.cached.assert_not_called()
        synthetic_environment.assert_not_called()
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("rc", [0, 5, -1, -2])
def test_command_receipt_and_session_no_raw_output(tmp_path, synthetic_environment, rc):
    store = BackupStore(root=str(tmp_path / "bk"))
    context = SimpleNamespace(refresh_adapters=Mock(), invalidate_snapshot=Mock())

    def fake_flush(argv, *, timeout):
        assert argv == ["ipconfig", "/flushdns"] and timeout == 15
        manifest = list((tmp_path / "bk").glob("*/manifest.json"))
        assert len(manifest) == 1
        assert json.loads(manifest[0].read_text(encoding="utf-8"))["items"] == []
        return rc, SENTINEL

    synthetic_environment.side_effect = fake_flush
    eng = E.RepairEngine(store=store)
    report = eng.execute(eng.plan([ID], context), context)
    result, = report.results
    synthetic_environment.assert_called_once_with(["ipconfig", "/flushdns"], timeout=15)
    context.refresh_adapters.assert_not_called()
    context.invalidate_snapshot.assert_not_called()
    assert result.state is (S.APPLIED if rc == 0 else S.FAILED)
    assert result.verified is (rc == 0)
    assert report.ok_count == int(rc == 0) and report.fail_count == int(rc != 0)
    assert report.partial is (rc != 0)
    if rc == 0:
        assert result.message == i18n.t("msg.dns_flush.done")
        assert result.detail == ["校验：" + i18n.t("msg.dns_cache_read_ok")]
    else:
        assert result.error == i18n.t("err.dns_flush_rc", rc=rc)
        assert result.detail == []
    assert SENTINEL not in json.dumps(report.to_dict(), ensure_ascii=False)
    assert report.rollback_hint == i18n.t("msg.dns_flush.summary_no_items", session=report.session_id)
    assert E.repair_summary_lines(report)[-1] == report.rollback_hint
    session = store.load(report.session_id)
    assert session.items == []
    assert session.restored_at is None


def test_bad_return_and_exception_reset_previous_success(monkeypatch, synthetic_environment):
    provider = Mock(side_effect=[(0, SENTINEL), OSError(SENTINEL), (True, SENTINEL), ("bad", SENTINEL)])
    monkeypatch.setattr(pw, "flush_dns_cache", provider)
    action = DnsFlushCacheAction()
    assert action.apply(None).state is S.APPLIED
    assert action.verify(None)[0]
    for _ in range(3):
        result = action.apply(None)
        assert result.state is S.FAILED
        assert result.error == i18n.t("msg.dns_flush.exception")
        assert SENTINEL not in json.dumps(result.to_dict())
        assert action.verify(None)[0] is False
    assert provider.call_count == 4
    synthetic_environment.assert_not_called()


@pytest.mark.parametrize("backup_failure", [False, True])
def test_mixed_session_other_items_still_backed_up_before_flush(tmp_path, monkeypatch,
                                                              synthetic_environment, backup_failure):
    other = "dns.set_public"
    original_get = REGISTRY.get
    calls = []

    class FakeOther:
        def available(self, ctx): return True, ""
        def backup(self, store, session, ctx):
            calls.append("backup")
            if backup_failure:
                raise RuntimeError("synthetic backup failure")
            store.capture_state(session, key="synthetic", kind="dns", label="synthetic",
                                payload={"synthetic": True})
        def apply(self, ctx):
            calls.append("other_apply")
            return ActionResult(action_id=other, state=S.FAILED, error="synthetic")
        def verify(self, ctx):
            raise AssertionError("failed command must not verify")

    monkeypatch.setattr(REGISTRY, "get", lambda aid, p=None:
                        FakeOther() if aid == other else original_get(aid, p))

    def flush(argv, *, timeout):
        calls.append("flush")
        manifest, = list((tmp_path / "bk").glob("*/manifest.json"))
        items = json.loads(manifest.read_text(encoding="utf-8"))["items"]
        assert len(items) == 1 and items[0]["action_id"] == other
        return 0, SENTINEL

    synthetic_environment.side_effect = flush
    store = BackupStore(root=str(tmp_path / "bk"))
    eng = E.RepairEngine(store=store)
    ctx = SimpleNamespace(refresh_adapters=Mock(), invalidate_snapshot=Mock())
    report = eng.execute(eng.plan([ID, other], ctx), ctx)
    ctx.refresh_adapters.assert_called_once_with()
    ctx.invalidate_snapshot.assert_called_once_with()
    if backup_failure:
        assert report.aborted and calls == ["backup"]
        synthetic_environment.assert_not_called()
    else:
        assert calls == ["backup", "flush", "other_apply"]
        assert report.results[0].state is S.APPLIED and report.results[1].state is S.FAILED
        assert report.partial
        assert report.rollback_hint == i18n.t("msg.dns_flush.summary_with_items", session=report.session_id)
        assert E.repair_summary_lines(report)[-1] == report.rollback_hint
        saved = store.load(report.session_id)
        assert [item.action_id for item in saved.items] == [other]
        assert SENTINEL not in json.dumps(report.to_dict(), ensure_ascii=False)


def test_dry_run_never_calls_flush(tmp_path, synthetic_environment):
    store = BackupStore(root=str(tmp_path / "bk"))
    eng = E.RepairEngine(store=store, dry_run=True)
    ctx = SimpleNamespace(refresh_adapters=Mock(), invalidate_snapshot=Mock())
    report = eng.execute(eng.plan([ID], ctx), ctx)
    assert report.dry_run and report.results == []
    assert store.load(report.session_id).items == []
    synthetic_environment.assert_not_called()


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_shared_confirmation_and_row_dont_claim_restored_access(monkeypatch, lang, synthetic_environment):
    from PySide6.QtWidgets import QApplication, QDialog
    from app.ui.pages.repair import ActionRow, confirm_repair_actions, RepairConfirmationDialog
    from core.action_ids import ACTIONS
    app = QApplication.instance() or QApplication(["dns-flush-test", "-platform", "offscreen"])
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        seen = []
        def cancel(box):
            seen.append(box.body.toPlainText())
            assert box.no_btn.isDefault()
            return QDialog.DialogCode.Rejected
        monkeypatch.setattr(RepairConfirmationDialog, "exec", cancel)
        assert not confirm_repair_actions(None, [ID], backup_root="synthetic")
        assert i18n.t("page.repair.confirm_dns_flush") in seen[-1]
        assert i18n.t("page.repair.confirm_dns_fresh_snapshot") not in seen[-1]
        assert i18n.t("backup.confirm_dns_registration") not in seen[-1]
        assert not confirm_repair_actions(None, ["dns.set_public"], backup_root="synthetic")
        assert i18n.t("page.repair.confirm_dns_flush") not in seen[-1]
        assert i18n.t("page.repair.confirm_public_dns") in seen[-1]
        assert i18n.t("page.repair.confirm_dns_fresh_snapshot") in seen[-1]
        assert i18n.t("backup.confirm_dns_registration") in seen[-1]
        assert not confirm_repair_actions(None, ["dns.restore_dhcp"], backup_root="synthetic")
        assert i18n.t("page.repair.confirm_dns_fresh_snapshot") in seen[-1]
        assert i18n.t("backup.confirm_dns_registration") in seen[-1]
        assert i18n.t("page.repair.confirm_public_dns") not in seen[-1]
        assert i18n.t("page.repair.confirm_dns_flush") not in seen[-1]
        assert not ACTIONS["dns.set_public"].default_selected
        row = ActionRow(ACTIONS[ID])
        message = i18n.t("msg.dns_flush.done")
        row.set_state(ActionResult(action_id=ID, state=S.APPLIED, verified=True, message=message))
        assert row.state_label.text() == message
        row.deleteLater()
        app.processEvents()
        synthetic_environment.assert_not_called()
    finally:
        i18n.set_language(previous)
