"""Legacy suggestion and wording regressions; no real provider or registry writes."""
from types import SimpleNamespace
from unittest.mock import Mock
import sys
from types import ModuleType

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
    from PySide6.QtWidgets import QApplication, QMessageBox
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

        # Historical ID remains visible but cannot be selected or dispatched.
        page.show_actions([ID, "dns.flush_cache"])
        row = page._rows[ID]
        assert row.title.text() == i18n.t("action.netbios.disable_public.title")
        assert row.desc.text() == i18n.t("action.netbios.disable_public.description")
        assert not row.check.isChecked()
        page._select_safe()
        assert page.selected_ids() == ["dns.flush_cache"]
        page._select_all(True)
        assert page.selected_ids() == ["dns.flush_cache"]
        assert not row.check.isEnabled()
        row.check.click()
        row.set_selected(True)
        row.set_enabled_row(True)
        assert ID not in page.selected_ids() and not row.check.isEnabled()
        seen = Mock()
        monkeypatch.setattr(RepairConfirmationDialog, "exec", Mock(side_effect=AssertionError("no confirm for paused action")))
        monkeypatch.setattr(QMessageBox, "warning", seen)
        assert not confirm_repair_actions(None, [ID], backup_root="synthetic")
        assert seen.call_args.args[-1] == i18n.t("repair.netbios_pause.unavailable")
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        i18n.set_language(old)


GUID = "{AAAAAAAA-0000-0000-0000-000000000001}"
OTHER = "{AAAAAAAA-0000-0000-0000-000000000002}"
NULL_GUID = "{00000000-0000-0000-0000-000000000000}"


def _ctx(guid):
    return SimpleNamespace(primary=SimpleNamespace(name="synthetic", interface_guid=guid, is_virtual=False))


def forbidden_native(monkeypatch):
    from core import platform_win as pw
    sentinel = Mock(side_effect=AssertionError("paused action must not read/write/inspect privilege"))
    fake = ModuleType("winreg")
    for name in ("OpenKey", "QueryValueEx", "CreateKeyEx", "SetValueEx", "DeleteValue", "DeleteKey"):
        setattr(fake, name, sentinel)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    for name in ("collect_adapters", "run_cmd", "is_elevated"):
        monkeypatch.setattr(pw, name, sentinel)
    return sentinel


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
def test_netbios_preview_and_all_prior_value_modes_are_now_inert(language, before, expected_key, monkeypatch):
    from core.repair.base import REGISTRY
    sentinel = forbidden_native(monkeypatch)
    old = i18n.get_language()
    i18n.set_language(language)
    action = REGISTRY.get(ID)
    ctx = _ctx(GUID)
    # No configured mode, even a previously supported exact DWORD, authorizes
    # a native read or write for this paused action.
    ctx.primary.original = before
    try:
        reason = i18n.t("repair.netbios_pause.unavailable")
        assert action.available(ctx) == (False, reason)
        preview = action.preview(ctx)
        assert preview.before == i18n.t("repair.netbios_pause.record_only")
        assert preview.after == preview.note == reason
        store = Mock()
        with pytest.raises(ValueError) as err:
            action.backup(store, object(), ctx)
        assert str(err.value) == reason
        store.capture_state.assert_not_called()
        with pytest.raises(ValueError) as err:
            action.apply(ctx)
        assert str(err.value) == reason
        assert action.verify(ctx) == (False, reason)
        assert action.verify(_ctx(OTHER)) == (False, reason)
        sentinel.assert_not_called()
    finally:
        i18n.set_language(old)


def test_prepared_backup_cannot_prepare_or_apply_even_when_guid_matches(monkeypatch):
    sentinel = forbidden_native(monkeypatch)
    action = netbios_actions.NetbiosDisablePublicAction()
    store = Mock()
    for guid in (GUID, GUID.strip("{}").lower(), GUID):
        with pytest.raises(ValueError):
            action.backup(store, object(), _ctx(guid))
        with pytest.raises(ValueError):
            action.apply(_ctx(guid))
        assert not action.verify(_ctx(guid))[0]
    store.capture_state.assert_not_called()
    sentinel.assert_not_called()


@pytest.mark.parametrize("target", [OTHER, "", "invalid", None, NULL_GUID])
def test_prepared_backup_target_change_or_invalid_guid_refuses_write(target, monkeypatch):
    sentinel = forbidden_native(monkeypatch)
    action = netbios_actions.NetbiosDisablePublicAction()
    store = Mock()
    for guid in (GUID, target, GUID):
        with pytest.raises(ValueError):
            action.backup(store, object(), _ctx(guid))
        with pytest.raises(ValueError):
            action.apply(_ctx(guid))
        assert not action.verify(_ctx(guid))[0]
    store.capture_state.assert_not_called()
    sentinel.assert_not_called()


def test_failed_backup_does_not_become_unprepared_direct_apply(monkeypatch):
    sentinel = forbidden_native(monkeypatch)
    store = Mock()
    store.capture_state.side_effect = OSError("synthetic backup failure")
    action = netbios_actions.NetbiosDisablePublicAction()
    with pytest.raises(ValueError):
        action.backup(store, object(), _ctx(GUID))
    store.capture_state.assert_not_called()
    with pytest.raises(ValueError):
        action.apply(_ctx(GUID))
    assert not action.verify(_ctx(GUID))[0]
    sentinel.assert_not_called()


@pytest.mark.parametrize("mode", ["setter_failure", "skip", "malformed", "backup"])
def test_new_attempt_never_has_a_successful_applied_guid(mode, monkeypatch):
    sentinel = forbidden_native(monkeypatch)
    action = netbios_actions.NetbiosDisablePublicAction()
    ctx = _ctx("invalid" if mode == "malformed" else GUID)
    ctx.primary.original = 2 if mode == "skip" else 1
    for _ in range(2):
        if mode == "backup":
            store = Mock()
            with pytest.raises(ValueError):
                action.backup(store, object(), ctx)
            store.capture_state.assert_not_called()
        with pytest.raises(ValueError):
            action.apply(ctx)
        assert not action.verify(ctx)[0]
        assert not action.verify(_ctx(GUID))[0]
    sentinel.assert_not_called()


def test_malformed_or_null_guid_cannot_prepare_backup_or_apply(monkeypatch):
    sentinel = forbidden_native(monkeypatch)
    for malformed in (None, "", "invalid", 123, NULL_GUID):
        action = netbios_actions.NetbiosDisablePublicAction()
        store = Mock()
        with pytest.raises(ValueError):
            action.backup(store, object(), _ctx(malformed))
        store.capture_state.assert_not_called()
        assert not action.verify(_ctx(GUID))[0]
        with pytest.raises(ValueError):
            action.apply(_ctx(malformed))
    sentinel.assert_not_called()
