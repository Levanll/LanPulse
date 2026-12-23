"""Legacy suggestion and wording regressions; no real provider or registry writes."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n
from core.action_ids import ACTIONS
from core.models import ActionState, CheckResult, DiagnosticReport, Severity
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions
from core.repair import netbios_actions

ID = "netbios.disable_public"


def check(cid, severity, actions=()):
    return CheckResult(cid, cid, "synthetic", severity=severity,
                       action_ids=list(actions))


def test_netbios_legacy_suggestions_never_recommended_or_exported_as_derived_actions():
    stale = [ID, "dns.flush_cache", ID, "tcp.autotuning"]
    entries = [
        check("legacy_unknown", Severity.WARN, stale),
        check("dns_hijack", Severity.CRITICAL, stale),
        check("hosts", Severity.OK),
        check("dns_server", Severity.WARN, [ID, "dns.flush_cache"]),
    ]
    report = DiagnosticReport(results=entries)
    assert suggested_repair_actions(report) == ["dns.flush_cache", "tcp.autotuning"]
    analysis = analyze(entries)
    cause = next(c for c in analysis.root_causes if c.rule_id == "dns_hijack")
    assert cause.action_ids == ["dns.flush_cache", "tcp.autotuning"]
    assert ID not in analysis.actions()
    assert all(ID not in row["action_ids"] for row in analysis.to_dict()["root_causes"])
    assert entries[1].action_ids == stale  # Original historical evidence remains intact.
    legacy = Analysis(root_causes=[RootCause("legacy", "x", "x", "x", action_ids=stale)])
    assert legacy.actions() == ["dns.flush_cache", "tcp.autotuning"]
    assert legacy.to_dict()["root_causes"][0]["action_ids"] == ["dns.flush_cache", "tcp.autotuning"]
    assert legacy.root_causes[0].action_ids == stale


@pytest.mark.parametrize("language", ["en", "zh"])
def test_netbios_plan_filter_and_manual_checkbox_confirmation(language, monkeypatch):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication, QDialog
    from app.ui.main_window import MainWindow
    from app.ui.pages.repair import RepairPage, RepairConfirmationDialog, confirm_repair_actions

    class State(QObject):
        report_changed = Signal(object)
        report_historical = False
        def suggested_actions(self):
            return [ID, "dns.flush_cache", "tcp.autotuning"]

    app = QApplication.instance() or QApplication(["netbios-guidance", "-platform", "offscreen"])
    old = i18n.get_language()
    i18n.set_language(language)
    state = State()
    page = RepairPage(state)
    try:
        report = DiagnosticReport(results=[check("legacy", Severity.WARN, [ID])])
        page.on_report(report)
        assert list(page._rows) == ["dns.flush_cache", "tcp.autotuning"]
        fake = SimpleNamespace(state=state)
        assert MainWindow._suggested_with_params(fake) == (["dns.flush_cache", "tcp.autotuning"], {})
        assert ACTIONS[ID].default_selected is False

        # Explicit compatibility caller can still show/select the historical ID;
        # neither default nor aggregate "safe" selection opts into it.
        page.show_actions([ID, "dns.flush_cache"])
        row = page._rows[ID]
        assert row.title.text() == i18n.t("action.netbios.disable_public.title")
        assert row.desc.text() == i18n.t("action.netbios.disable_public.description")
        assert not row.check.isChecked()
        page._select_safe()
        assert page.selected_ids() == ["dns.flush_cache"]
        page._select_all(True)
        assert page.selected_ids() == ["dns.flush_cache"]
        row.check.click()
        assert ID in page.selected_ids()
        seen = []
        def cancel(dialog):
            seen.append(dialog.body.toPlainText())
            assert dialog.no_btn.isDefault()
            assert dialog.recovery_ack is None and dialog.high_ack is None
            return QDialog.DialogCode.Rejected
        monkeypatch.setattr(RepairConfirmationDialog, "exec", cancel)
        assert not confirm_repair_actions(None, [ID], backup_root="synthetic")
        assert i18n.t("action.netbios.disable_public.description") in seen[0]
        assert i18n.t("preview.netbios.note") in seen[0]
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        i18n.set_language(old)


@pytest.mark.parametrize("language,before,expected_key", [
    ("en", None, "before_unset"),
    ("en", 0, "value_dhcp"),
    ("en", 1, "value_on"),
    ("en", 2, "value_off"),
    ("zh", None, "before_unset"),
    ("zh", 0, "value_dhcp"),
    ("zh", 1, "value_on"),
    ("zh", 2, "value_off"),
])
def test_netbios_preview_receipt_and_readback_are_registry_facts_only(language, before, expected_key, monkeypatch):
    from core.repair.base import REGISTRY
    old = i18n.get_language()
    i18n.set_language(language)
    guid = "{AAAAAAAA-0000-0000-0000-000000000001}"
    other_guid = "{00000000-0000-0000-0000-000000000002}"
    # No IP attribute on either primary: preview must not infer network category.
    primary = SimpleNamespace(name="synthetic", interface_guid=guid, is_virtual=False)
    other = SimpleNamespace(name="other", interface_guid=other_guid, is_virtual=False)
    ctx = SimpleNamespace(primary=primary)
    read = Mock(return_value=before)
    write = Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    action = REGISTRY.get(ID)
    try:
        preview = action.preview(ctx)
        assert preview.before == i18n.t("preview.netbios." + expected_key)
        assert preview.after == i18n.t("preview.netbios.after", value=2)
        assert preview.note == i18n.t("preview.netbios.note")
        assert preview.note == i18n.t("preview.netbios.note_public") == i18n.t("preview.netbios.note_private")
        read.assert_called_once_with(guid)
        write.assert_not_called()

        result = action.apply(ctx)
        if before == 2:
            assert result.state is ActionState.SKIPPED
            assert result.message == i18n.t("msg.netbios_already")
            write.assert_not_called()
        else:
            assert result.state is ActionState.APPLIED
            assert result.message == i18n.t("msg.netbios_done", adapter=primary.name)
            assert i18n.t("detail.netbios_takes_effect") in result.detail
            assert i18n.t("detail.netbios_path", path=netbios_actions._full_path(guid)) in result.detail
            write.assert_called_once_with(guid, 2)

        # No successful setter for a skipped action, or different current GUID,
        # must never report verified even if the other registry value is 2.
        ctx.primary = other
        read.reset_mock()
        read.return_value = 2
        assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_target"))
        read.assert_not_called()
        equivalent = guid.strip("{}").lower()
        ctx.primary = SimpleNamespace(name="renamed", interface_guid=equivalent, is_virtual=False)
        if before == 2:
            assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_target"))
            read.assert_not_called()
        else:
            assert action.verify(ctx) == (True, i18n.t("msg.netbios_verify_ok", value=2))
            read.assert_called_once_with(equivalent)
            read.return_value = None
            assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_missing"))
            read.return_value = 1
            assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_fail", value=1, expected=2))
        for bad in (None, "", "bad", 123, "{00000000-0000-0000-0000-000000000000}"):
            ctx.primary = SimpleNamespace(name="bad", interface_guid=bad, is_virtual=False)
            read.reset_mock()
            assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_target"))
            read.assert_not_called()
        ctx.primary = None
        assert action.verify(ctx) == (False, i18n.t("msg.netbios_verify_target"))
        read.assert_not_called()
    finally:
        i18n.set_language(old)

GUID = "{AAAAAAAA-0000-0000-0000-000000000001}"
OTHER = "{AAAAAAAA-0000-0000-0000-000000000002}"
NULL_GUID = "{00000000-0000-0000-0000-000000000000}"


def _ctx(guid):
    return SimpleNamespace(primary=SimpleNamespace(name="synthetic", interface_guid=guid, is_virtual=False))


def test_prepared_backup_guid_matches_write_without_changing_schema(monkeypatch):
    read = Mock(return_value=1)
    write = Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    store, session = Mock(), object()
    action = netbios_actions.NetbiosDisablePublicAction()
    assert action.backup(store, session, _ctx(GUID)) == ["reg:netbt.snapshot"]
    store.capture_state.assert_called_once_with(session, key="reg:netbt.snapshot", kind="netbios",
        label="NetBIOS 网卡配置", payload={"interface_guid": GUID, "existed": True, "original": 1})
    equivalent = GUID.strip("{}").lower()
    assert action.apply(_ctx(equivalent)).state is ActionState.APPLIED
    write.assert_called_once_with(equivalent, 2)
    read.return_value = 2
    assert action.verify(_ctx(GUID))[0] is True
    # The prepared backup is one attempt, not reusable. A failed second apply
    # clears previous applied identity and may not use stale backup data.
    read.reset_mock()
    with pytest.raises(RuntimeError):
        action.apply(_ctx(GUID))
    assert not action.verify(_ctx(GUID))[0]
    read.assert_not_called()
    write.assert_called_once()


@pytest.mark.parametrize("target", [OTHER, "", "invalid", None, NULL_GUID])
def test_prepared_backup_target_change_or_invalid_guid_refuses_write(target, monkeypatch):
    read = Mock(return_value=1)
    write = Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    action = netbios_actions.NetbiosDisablePublicAction()
    action.backup(Mock(), object(), _ctx(GUID))
    read.reset_mock()
    with pytest.raises((RuntimeError, ValueError)):
        action.apply(_ctx(target))
    assert not action.verify(_ctx(GUID))[0]
    read.assert_not_called()
    write.assert_not_called()
    # Even returning to the old GUID requires a fresh prepared backup.
    with pytest.raises(RuntimeError):
        action.apply(_ctx(GUID))
    read.assert_not_called()
    write.assert_not_called()


def test_failed_backup_does_not_become_unprepared_direct_apply(monkeypatch):
    read, write = Mock(return_value=1), Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    store = Mock()
    store.capture_state.side_effect = OSError("synthetic backup failure")
    action = netbios_actions.NetbiosDisablePublicAction()
    with pytest.raises(OSError):
        action.backup(store, object(), _ctx(GUID))
    read.reset_mock()
    with pytest.raises(RuntimeError):
        action.apply(_ctx(GUID))
    assert not action.verify(_ctx(GUID))[0]
    read.assert_not_called()
    write.assert_not_called()


@pytest.mark.parametrize("mode", ["setter_failure", "skip", "malformed", "backup"])
def test_new_attempt_clears_applied_guid_and_never_reuses_prior_verification(mode, monkeypatch):
    read, write = Mock(return_value=1), Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    action = netbios_actions.NetbiosDisablePublicAction()
    assert action.apply(_ctx(GUID)).state is ActionState.APPLIED  # existing explicit compatibility caller
    read.return_value = 2
    assert action.verify(_ctx(GUID))[0]
    write.reset_mock()
    if mode == "setter_failure":
        read.return_value = 1
        write.side_effect = OSError("synthetic write failure")
        with pytest.raises(OSError):
            action.apply(_ctx(GUID))
        write.assert_called_once_with(GUID, 2)
    elif mode == "skip":
        assert action.apply(_ctx(GUID)).state is ActionState.SKIPPED
        write.assert_not_called()
    elif mode == "malformed":
        with pytest.raises(ValueError):
            action.apply(_ctx("invalid"))
        write.assert_not_called()
    else:
        action.backup(Mock(), object(), _ctx(GUID))
        write.assert_not_called()
    read.reset_mock()
    read.return_value = 2
    assert not action.verify(_ctx(GUID))[0]
    read.assert_not_called()


def test_malformed_or_null_guid_cannot_prepare_backup_or_apply(monkeypatch):
    read, write = Mock(return_value=1), Mock()
    monkeypatch.setattr(netbios_actions, "_read_options", read)
    monkeypatch.setattr(netbios_actions, "_write_options", write)
    for malformed in (None, "", "invalid", 123, NULL_GUID):
        action = netbios_actions.NetbiosDisablePublicAction()
        store = Mock()
        with pytest.raises((RuntimeError, ValueError)):
            action.backup(store, object(), _ctx(malformed))
        store.capture_state.assert_not_called()
        assert not action.verify(_ctx(GUID))[0]
        with pytest.raises((RuntimeError, ValueError)):
            action.apply(_ctx(malformed))
    read.assert_not_called()
    write.assert_not_called()
