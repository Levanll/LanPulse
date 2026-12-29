"""Synthetic DHCP address-layer verification; no native command or network read."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.models import ActionState, ActionResult
from core.repair import adapter_actions as aa, engine as E

_COLLECT_ADAPTERS_PROJECTION = pw.collect_adapters  # real projection; mocked PS provider only
ID = "adapter.renew_dhcp"
GUID = "{01234567-89AB-CDEF-0123-456789ABCDEF}"
OTHER = "{FEDCBA98-7654-3210-FEDC-BA9876543210}"


def adapter(ip="192.168.1.70", state="preferred", guid=GUID, name="EXAMPLE Ethernet"):
    return pw.AdapterInfo(name=name, description="Ethernet", status="Up",
                          if_index=17, interface_guid=guid, ipv4=[] if ip is None else [ip],
                          dhcp=True, ipv4_dhcp_enabled=True,
                          dhcp_renew_identity_valid=True, ipv4_primary_address_state=state)


def context(primary=None):
    primary = primary or adapter()
    c = SimpleNamespace(primary=primary, adapters=[primary], _cache={}, refresh_adapters=Mock())
    aa.remember_target_guid(c, ID, GUID)
    return c


@pytest.fixture(autouse=True)
def no_native(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("no real system command"))
    monkeypatch.setattr(pw, "run_cmd", forbidden)
    monkeypatch.setattr(pw, "run_ps_json", forbidden)
    monkeypatch.setattr(pw, "collect_adapters", forbidden)
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    monkeypatch.setattr(aa.time, "sleep", forbidden)
    return forbidden


@pytest.mark.parametrize("ip,state,expected,key", [
    ("192.168.1.70", "preferred", True, "msg.verify_ip_ok"),
    ("100.64.3.5", "preferred", True, "msg.verify_ip_ok"),
    ("203.0.113.7", "preferred", True, "msg.verify_ip_ok"),
    ("192.168.1.70", "tentative", False, "msg.renew_verify_tentative"),
    ("192.168.1.70", "duplicate", False, "msg.renew_verify_nonpreferred"),
    ("192.168.1.70", "invalid", False, "msg.renew_verify_nonpreferred"),
    ("192.168.1.70", "deprecated", False, "msg.renew_verify_nonpreferred"),
    ("192.168.1.70", None, False, "msg.renew_verify_state_unknown"),
    ("192.168.1.70", "Preferred", False, "msg.renew_verify_state_unknown"),
    ("192.168.1.70", 4, False, "msg.renew_verify_state_unknown"),
    ("192.168.1.70", True, False, "msg.renew_verify_state_unknown"),
    (None, "preferred", False, "msg.verify_no_ip"),
    ("169.254.1.5", "preferred", False, "msg.verify_apipa"),
    ("169.254.bad", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("192.168.001.1", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    (" 192.168.1.70", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("::1", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("0.0.0.0", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("0.2.3.4", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("127.10.3.4", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("224.0.0.1", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("240.0.0.1", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    ("255.255.255.255", "preferred", False, "msg.renew_verify_invalid_ipv4"),
    (True, "preferred", False, "msg.renew_verify_invalid_ipv4"),
    (123, "preferred", False, "msg.renew_verify_invalid_ipv4"),
])
def test_verify_same_guid_unique_canonical_preferred(monkeypatch,no_native,ip,state,expected,key):
    latest = adapter(ip,state,guid=GUID.lower(),name="RENAMED")
    other = adapter("10.0.0.5","preferred",guid=OTHER,name="OTHER")
    collect = Mock(return_value=[other,latest])
    monkeypatch.setattr(pw,"collect_adapters",collect)
    c = context(other)
    actual,msg = aa.AdapterRenewDhcpAction().verify(c)
    assert actual is expected
    kwargs = {"name":latest.name,"ip":ip,"state":i18n.t("check.ip.state."+state) if type(state) is str else ""}
    assert msg == i18n.t(key,**kwargs)
    collect.assert_called_once_with()
    no_native.assert_not_called()


@pytest.mark.parametrize("case",["absent","ambiguous","missing_guid"])
def test_verify_never_substitutes_another_adapter(monkeypatch,no_native,case):
    other=adapter("10.0.0.5",guid=OTHER)
    c=context(other)
    if case=="ambiguous":
        rows=[other,adapter(),adapter(guid=GUID.lower(),name="DUPLICATE-GUID")]
    else:
        rows=[other]
    collect=Mock(return_value=rows)
    monkeypatch.setattr(pw,"collect_adapters",collect)
    if case=="missing_guid":
        c._cache.clear()
    assert aa.AdapterRenewDhcpAction().verify(c)==(False,i18n.t("msg.verify_no_adapter"))
    assert collect.call_count==(0 if case=="missing_guid" else 1)
    no_native.assert_not_called()


@pytest.mark.parametrize("early_state,final_state,release_rc",[
    ("tentative","preferred",0),
    (None,"preferred",5),
    ("duplicate","duplicate",0),
    ("tentative","tentative",0),
    ("preferred",None,0),
])
def test_engine_renew_exact_commands_single_verify_and_original_backup(tmp_path,monkeypatch,no_native,early_state,final_state,release_rc):
    original=adapter("192.168.1.70","preferred")
    early=adapter("192.168.1.71",early_state)
    final=adapter("192.168.1.71",final_state,name="RENAMED")
    released = adapter(None, None)
    released.dhcp = False
    collect=Mock(side_effect=[[original],[released],[early],[final]])
    commands=Mock(side_effect=[(release_rc,"synthetic"),(0,"synthetic")])
    pause=Mock()
    monkeypatch.setattr(pw,"collect_adapters",collect)
    monkeypatch.setattr(pw,"run_cmd",commands)
    monkeypatch.setattr(aa.time,"sleep",pause)
    store=BackupStore(str(tmp_path/"backups"))
    c=context(original)
    eng=E.RepairEngine(store=store)
    report=eng.execute(eng.plan([ID],c),c)
    result,=report.results
    passed=final_state=="preferred"
    assert result.state is (ActionState.APPLIED if passed else ActionState.FAILED)
    assert result.verified is passed and report.partial is (not passed)
    assert report.ok_count==int(passed) and report.fail_count==int(not passed)
    assert result.message==i18n.t("msg.renew_done",old="192.168.1.70",new="192.168.1.71")
    assert "网络已恢复" not in result.message and "network is back" not in result.message
    assert commands.call_args_list==[call(["ipconfig","/release",original.name],timeout=30.0),call(["ipconfig","/renew",original.name],timeout=60.0)]
    pause.assert_called_once_with(1.0)
    assert collect.call_count==4
    item,=store.load(report.session_id).items
    assert item.kind=="dhcp" and item.payload["ipv4"]==["192.168.1.70"]
    assert item.payload["interface_guid"]==GUID
    assert report.rollback_hint==i18n.t("msg.renew.receipt",session=report.session_id)
    assert E.repair_summary_lines(report)[-1]==report.rollback_hint
    no_native.assert_not_called()


@pytest.mark.parametrize("renew_rc,early,expected_collections,key",[
    (5,None,2,None),
    (0,None,3,None),
    (0,adapter(None),3,"msg.renew_no_ip"),
    (0,adapter("169.254.1.7"),3,"msg.renew_apipa"),
])
def test_existing_early_failure_does_not_retry(tmp_path,monkeypatch,no_native,renew_rc,early,expected_collections,key):
    original=adapter()
    released = adapter(None, None)
    released.dhcp = False
    collect=Mock(side_effect=[[original],[released],[] if early is None else [early]])
    commands=Mock(side_effect=[(0,"synthetic"),(renew_rc,"synthetic")])
    pause=Mock()
    monkeypatch.setattr(pw,"collect_adapters",collect)
    monkeypatch.setattr(pw,"run_cmd",commands)
    monkeypatch.setattr(aa.time,"sleep",pause)
    eng=E.RepairEngine(store=BackupStore(str(tmp_path/"bk")))
    c=context(original)
    report=eng.execute(eng.plan([ID],c),c)
    result,=report.results
    assert result.state is ActionState.FAILED and result.verified is False
    if key:
        assert result.message==i18n.t(key)
    assert commands.call_args_list==[call(["ipconfig","/release",original.name],timeout=30.0),call(["ipconfig","/renew",original.name],timeout=60.0)]
    pause.assert_called_once_with(1.0)
    assert collect.call_count==expected_collections
    assert report.rollback_hint==i18n.t("msg.renew.receipt",session=report.session_id)
    no_native.assert_not_called()


def test_renew_identity_eligibility_is_strict_without_trusting_normalization(monkeypatch, no_native):
    from core.dhcp_suggestions import (can_suggest_ipv4_renew, dhcp_target_identity,
                                       safe_dhcp_alias, resolve_dhcp_target)

    valid = adapter(name="示例 Ethernet 2")
    target = dhcp_target_identity(valid)
    assert target == (GUID.strip("{}").lower(), 17, valid.name)
    assert can_suggest_ipv4_renew(valid)
    assert resolve_dhcp_target([valid], target, require_origin=True) is valid
    assert "dhcp_renew_identity_valid" not in valid.to_dict()
    assert not can_suggest_ipv4_renew(valid.to_dict())
    # Only a scope-local qualification may restore suggestion provenance;
    # missing or non-boolean historical evidence never authorizes it.
    saved = dict(valid.to_dict(), dhcp_renew_qualified=True)
    assert can_suggest_ipv4_renew(saved)
    del saved["ipv4_dhcp_enabled"]
    assert not can_suggest_ipv4_renew(saved)
    for alias in ("", " Ethernet", "Ethernet ", "LAN*", "LAN?", 'LAN"', "-LAN",
                  "/LAN", "LAN\\\\X", "LAN\tX", "LAN\x85X", "LAN\u2028X",
                  "LAN\u202eX", "A"*257, None, 17):
        assert not safe_dhcp_alias(alias)
    for key, value in (("ipv4_dhcp_enabled", None), ("ipv4_dhcp_enabled", False),
                       ("ipv4_dhcp_enabled", 1), ("dhcp", False), ("dhcp", None),
                       ("status", "Disconnected"), ("is_virtual", True),
                       ("dhcp_renew_identity_valid", False), ("if_index", True),
                       ("if_index", "17"), ("if_index", 0), ("interface_guid", "guid"),
                       ("interface_guid", "00000000-0000-0000-0000-000000000000"),
                       ("interface_guid", GUID + " ")):
        candidate = adapter()
        setattr(candidate, key, value)
        assert not can_suggest_ipv4_renew(candidate)
    # Actual collector projection: normalized alias/index must not qualify.
    raw = {"Name": "EXAMPLE Ethernet", "Status": "Up", "ifIndex": 17,
           "InterfaceGuid": GUID, "IPv4Dhcp": "Enabled",
           "Ips": [{"IPAddress": "192.168.1.70", "PrefixLength": 24, "PrefixOrigin": 3}]}
    for changes in ({}, {"Name": " EXAMPLE Ethernet "}, {"ifIndex": "17"},
                    {"ifIndex": True}, {"InterfaceGuid": GUID + " "}):
        fake = Mock(return_value=[dict(raw, **changes)])
        monkeypatch.setattr(pw, "run_ps_json", fake)
        current, = _COLLECT_ADAPTERS_PROJECTION()
        assert current.dhcp_renew_identity_valid is (not changes)
        assert can_suggest_ipv4_renew(current) is (not changes)
        assert "dhcp_renew_identity_valid" not in current.to_dict()
        fake.assert_called_once_with(pw._ADAPTER_PS, timeout=40, require_output=True)

    # Actual live projection -> independent check evidence -> JSON -> analysis.
    # Synthetic APIPA + origin only exercises the pre-existing origin gate;
    # it does not claim that Windows normally labels APIPA origin as DHCP.
    import json
    from core.checks.adapter_check import AdapterCheck
    from core.checks.ip_check import IpConfigCheck
    from core.models import CheckResult, DiagnosticReport
    from core.rootcause import analyze, suggested_repair_actions

    apipa = dict(raw, Ips=[{"IPAddress": "169.254.1.5", "PrefixLength": 16,
                            "PrefixOrigin": 3, "AddressState": 4, "InterfaceIndex": 17}])

    def project(rows):
        monkeypatch.setattr(pw, "run_ps_json", Mock(return_value=rows))
        return _COLLECT_ADAPTERS_PROJECTION()

    def saved_result(check, primary, rows):
        r = check.run(SimpleNamespace(primary=primary, adapters=rows, allow_probe=False))
        return CheckResult.from_dict(json.loads(json.dumps(r.to_dict())))

    good, = project([apipa])
    ip = saved_result(IpConfigCheck(), good, [good])
    link = saved_result(AdapterCheck(), good, [good])
    assert ip.evidence["primary"]["dhcp_renew_qualified"] is True
    assert link.evidence["primary"]["dhcp_renew_qualified"] is True
    assert ip.action_ids == link.action_ids == [ID]
    assert suggested_repair_actions(DiagnosticReport(results=[ip, link])) == [ID]
    for changes in ({"Name": raw["Name"]+" "}, {"ifIndex": "17"},
                    {"InterfaceGuid": GUID+" "}):
        bad, = project([dict(apipa, **changes)])
        rejected = saved_result(AdapterCheck(), bad, [bad])
        assert dhcp_target_identity(bad) == dhcp_target_identity(good)
        assert rejected.evidence["primary"]["dhcp_renew_qualified"] is False
        assert rejected.action_ids == []
        assert not can_suggest_ipv4_renew(rejected.evidence["primary"])
        rejected.action_ids = [ID]  # stale suggestion cannot bypass provenance
        pair = [ip, rejected]
        assert analyze(pair).actions() == []
        assert suggested_repair_actions(DiagnosticReport(results=pair)) == []

    # Do not mistake a normalized duplicate for an unrelated adapter.
    duplicate_rows = project([apipa, dict(apipa, InterfaceGuid=GUID+" ")])
    for check in (IpConfigCheck(), AdapterCheck()):
        rejected = saved_result(check, duplicate_rows[0], duplicate_rows)
        assert rejected.evidence["primary"]["dhcp_renew_qualified"] is False
        assert rejected.action_ids == []

    # Preserve the old narrow no-address path only with existing DHCP
    # origin evidence + explicit mode; adapter check need not offer its own
    # APIPA action when there is no address to report.
    missing = adapter(None, None)
    missing.gateway = "192.168.1.1"
    no_ip = saved_result(IpConfigCheck(), missing, [missing])
    link = saved_result(AdapterCheck(), missing, [missing])
    assert no_ip.action_ids == [ID] and link.action_ids == []
    assert no_ip.evidence["primary"]["dhcp_renew_qualified"] is True
    assert link.evidence["primary"]["dhcp_renew_qualified"] is True
    assert suggested_repair_actions(DiagnosticReport(results=[no_ip, link])) == [ID]
    missing.dhcp = False
    assert saved_result(IpConfigCheck(), missing, [missing]).action_ids == []
    no_native.assert_not_called()


def test_unbound_or_stale_renew_plan_has_no_backup_or_command_side_effect(tmp_path, no_native):
    original = adapter()
    c = context(original)
    store = BackupStore(str(tmp_path/"bk"))
    store.begin = Mock(wraps=store.begin)
    eng = E.RepairEngine(store=store)
    with pytest.raises(ValueError):
        aa.AdapterRenewDhcpAction().apply(c)
    # Unbound plan must not even read a lazy context primary.
    read = Mock(side_effect=AssertionError("unexpected primary read"))
    class Unreadable:
        @property
        def primary(self):
            return read()
    report = eng.execute(E.RepairPlan(action_ids=[ID]), Unreadable())
    read.assert_not_called()
    assert report.aborted and not report.results and not report.session_id
    assert report.rollback_hint == i18n.t("repair.dhcp.no_change")
    store.begin.assert_not_called()
    plan = eng.plan([ID], c)
    assert plan.action_ids == [ID] and plan.dhcp_target is not None
    assert "dhcp_target" not in plan.to_dict() and plan.to_dict()["params"] == {}
    other = adapter(guid=OTHER, name="OTHER")
    c.primary, c.adapters = other, [other]
    report = eng.execute(plan, c)
    assert report.aborted and not report.results and not report.session_id
    store.begin.assert_not_called()
    # Manual snapshot remains a receipt, never an execution preparation.
    manual = BackupStore(str(tmp_path/"manual"))
    session = manual.begin(kind="manual")
    action = aa.AdapterRenewDhcpAction()
    action.backup(manual, session, context(original))
    assert manual.load(session.session_id).items[0].kind == "dhcp"
    with pytest.raises(ValueError):
        action.apply(context(original))
    # A manually prepared in-memory action consumes its binding even when
    # the fresh pre-release inventory read fails; no implicit retry.
    prepared = aa.AdapterRenewDhcpAction()
    prepared.bind_plan_target(plan.dhcp_target)
    prepared.backup(manual, manual.begin(kind="repair"), context(original))
    with pytest.raises(ValueError):
        prepared.apply(context(original))
    no_native.assert_called_once_with()
    no_native.reset_mock()
    with pytest.raises(ValueError):
        prepared.apply(context(original))
    no_native.assert_not_called()


def test_renew_plan_refresh_rejects_changed_target_before_capture(tmp_path, no_native):
    original = adapter()
    c = context(original)
    store = BackupStore(str(tmp_path/"bk"))
    store.capture_state = Mock(wraps=store.capture_state)
    eng = E.RepairEngine(store=store)
    plan = eng.plan([ID], c)

    def drift():
        other = adapter(guid=OTHER, name="OTHER")
        c.primary, c.adapters = other, [other]

    c.refresh_adapters.side_effect = drift
    report = eng.execute(plan, c)
    assert report.aborted and not report.results
    store.capture_state.assert_not_called()
    no_native.assert_not_called()


def test_renew_fresh_pre_release_ownership_stops_before_first_command(tmp_path, monkeypatch, no_native):
    original = adapter()
    c = context(original)
    ambiguous_guid = adapter(name="OTHER", guid=GUID.strip("{}").lower())
    ambiguous_guid.if_index = 18
    ambiguous_index = adapter(guid=OTHER, name="OTHER")
    ambiguous_alias = adapter(guid=OTHER, name=original.name.lower())
    ambiguous_alias.if_index = 18
    moved = adapter(name="RENAMED")
    changed_index = adapter()
    changed_index.if_index = 19
    disabled = adapter()
    disabled.ipv4_dhcp_enabled = False
    unknown = adapter()
    unknown.ipv4_dhcp_enabled = None
    invalid_raw = adapter()
    invalid_raw.dhcp_renew_identity_valid = False
    for n, rows in enumerate(([], [original, ambiguous_guid], [original, ambiguous_index],
                              [original, ambiguous_alias], [moved], [changed_index],
                              [disabled], [unknown], [invalid_raw])):
        collect = Mock(return_value=rows)
        monkeypatch.setattr(pw, "collect_adapters", collect)
        store = BackupStore(str(tmp_path/f"bk{n}"))
        eng = E.RepairEngine(store=store)
        report = eng.execute(eng.plan([ID],c), c)
        result, = report.results
        assert result.state is ActionState.FAILED and not result.verified and report.partial
        assert i18n.t("repair.dhcp.target_unconfirmed") in result.error
        collect.assert_called_once_with()
        item, = store.load(report.session_id).items
        assert item.payload["interface_guid"] == GUID and item.action_id == ID
        no_native.assert_not_called()


def test_renew_post_release_drift_never_targets_replacement_or_retries(tmp_path, monkeypatch, no_native):
    original = adapter()
    c = context(original)
    renamed = adapter(None, None, name="PRIVATE-RENAMED")
    replaced = adapter(None, None, guid=OTHER)
    duplicate = adapter(None, None, guid=OTHER, name=original.name.lower())
    duplicate.if_index = 18
    released = adapter(None, None)
    released.dhcp = False
    unknown = adapter(None, None)
    unknown.ipv4_dhcp_enabled = None
    disabled = adapter(None, None)
    disabled.ipv4_dhcp_enabled = False
    disconnected = adapter(None, None)
    disconnected.status = "Disconnected"
    cases = ([], [renamed], [replaced], [released, duplicate], [unknown], [disabled],
             [disconnected], RuntimeError("PRIVATE-ERROR"))
    for n, after in enumerate(cases):
        collect = Mock(side_effect=[[original], after])
        commands = Mock(return_value=(0 if n%2 == 0 else 5, "synthetic"))
        pause = Mock()
        monkeypatch.setattr(pw, "collect_adapters", collect)
        monkeypatch.setattr(pw, "run_cmd", commands)
        monkeypatch.setattr(aa.time, "sleep", pause)
        store = BackupStore(str(tmp_path/f"post{n}"))
        eng = E.RepairEngine(store=store)
        report = eng.execute(eng.plan([ID], c), c)
        result, = report.results
        assert result.state is ActionState.FAILED and result.verified is False and report.partial
        assert result.message == result.error == i18n.t("repair.dhcp.post_release_stop")
        assert "PRIVATE" not in str(result.to_dict())
        commands.assert_called_once_with(["ipconfig", "/release", original.name], timeout=30.0)
        pause.assert_called_once_with(1.0)
        assert collect.call_count == 2
        item, = store.load(report.session_id).items
        assert item.payload["interface_guid"] == GUID
        assert item.payload["alias"] == original.name and item.kind == "dhcp"
        assert report.rollback_hint == i18n.t("msg.renew.receipt", session=report.session_id)
    no_native.assert_not_called()


def test_renew_preferred_address_does_not_confirm_unknown_or_disabled_dhcp_mode(monkeypatch, no_native):
    c = context()
    for mode in (False, None, 1):
        latest = adapter("192.168.1.70", "preferred")
        latest.ipv4_dhcp_enabled = mode
        collect = Mock(return_value=[latest])
        monkeypatch.setattr(pw, "collect_adapters", collect)
        assert aa.AdapterRenewDhcpAction().verify(c) == (False, i18n.t("repair.dhcp.verify_mode_unconfirmed"))
        collect.assert_called_once_with()
    # Real projection with mocked provider, preserving duplicate rows even
    # when one raw GUID was padded and normalized to the valid GUID.
    raw = {"Name": "EXAMPLE Ethernet", "Status": "Up", "ifIndex": 17,
           "InterfaceGuid": GUID, "IPv4Dhcp": "Enabled",
           "Ips": [{"IPAddress": "192.168.1.70", "PrefixLength": 24,
                    "PrefixOrigin": 3, "AddressState": 4, "InterfaceIndex": 17}]}
    padded = dict(raw, InterfaceGuid=GUID+" ", Name="PADDED-ALIAS")
    monkeypatch.setattr(pw, "collect_adapters", _COLLECT_ADAPTERS_PROJECTION)
    for rows, valid in (([raw], True), ([padded], False), ([raw, padded], False)):
        provider = Mock(return_value=rows)
        monkeypatch.setattr(pw, "run_ps_json", provider)
        checked, message = aa.AdapterRenewDhcpAction().verify(c)
        assert checked is valid
        assert message == (i18n.t("msg.verify_ip_ok", name=raw["Name"], ip="192.168.1.70")
                           if valid else i18n.t("msg.verify_no_adapter"))
        provider.assert_called_once_with(pw._ADAPTER_PS, timeout=40, require_output=True)
    no_native.assert_not_called()


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_language_preview_and_receipt_scope(lang,no_native):
    previous=i18n.get_language()
    try:
        i18n.set_language(lang)
        action=aa.AdapterRenewDhcpAction()
        preview=action.preview(context())
        assert preview.note==i18n.t("preview.adapter_renew.note")
        assert ("rollback" in preview.note.lower() or "恢复 DHCP 租约" in preview.note or "restore a DHCP lease" in preview.note)
        result=ActionResult(action_id=ID,state=ActionState.FAILED,verified=False)
        report=E.RepairReport(session_id="synthetic-session",results=[result],partial=True)
        assert E.repair_summary_lines(report)[-1]==i18n.t("msg.renew.receipt",session=report.session_id)
        report.results.append(ActionResult(action_id="synthetic-other",state=ActionState.SKIPPED))
        assert E.repair_summary_lines(report)[-1]==i18n.t("msg.renew.receipt",session=report.session_id)
        report.results[-1].state=ActionState.APPLIED
        assert not E._dhcp_only_receipt(report)
        assert E.repair_summary_lines(report)[-1]!=i18n.t("msg.renew.receipt",session=report.session_id)
        assert i18n.t("msg.renew.mixed_caveat") in E.repair_summary_lines(report)
        no_native.assert_not_called()
    finally:
        i18n.set_language(previous)


def test_rollback_dhcp_backup_only_records_lease(tmp_path,no_native):
    store=BackupStore(str(tmp_path/"bk"))
    sess=store.begin(kind="repair")
    action=aa.AdapterRenewDhcpAction()
    action.backup(store,sess,context())
    store.save(sess)
    result=action.rollback(store,sess,context())
    assert result.state is ActionState.SKIPPED
    no_native.assert_not_called()


@pytest.mark.parametrize("lang",["en","zh"])
def test_visible_high_risk_confirmation_contains_lease_caveat(monkeypatch,no_native,lang):
    from PySide6.QtWidgets import QApplication,QDialog
    from app.ui.pages.repair import confirm_repair_actions,ActionRow,RepairConfirmationDialog
    from core.action_ids import ACTIONS

    app=QApplication.instance() or QApplication(["dhcp-test","-platform","offscreen"])
    previous=i18n.get_language()
    try:
        i18n.set_language(lang)
        seen=[]
        def cancel(box):
            seen.append(box.body.toPlainText())
            assert box.no_btn.isDefault()
            assert not box.yes_btn.isEnabled()
            assert box.recovery_ack is not None and not box.recovery_ack.isChecked()
            return QDialog.DialogCode.Rejected
        monkeypatch.setattr(RepairConfirmationDialog,"exec",cancel)
        assert not confirm_repair_actions(None,[ID],backup_root="synthetic")
        assert i18n.t("action.adapter.renew_dhcp.description") in seen[-1]
        row=ActionRow(ACTIONS[ID])
        assert not row is None
        row.deleteLater()
        app.processEvents()
        no_native.assert_not_called()
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("passed",[True,False])
def test_mixed_dns_flush_and_dhcp_receipt(tmp_path,monkeypatch,no_native,passed):
    original=adapter("192.168.1.70")
    early=adapter("192.168.1.71","tentative")
    final=adapter("192.168.1.71","preferred" if passed else "tentative")
    released = adapter(None, None)
    released.dhcp = False
    collect=Mock(side_effect=[[original],[released],[early],[final]])
    commands=Mock(return_value=(0,"synthetic"))
    pause=Mock()
    monkeypatch.setattr(pw,"collect_adapters",collect)
    monkeypatch.setattr(pw,"run_cmd",commands)
    monkeypatch.setattr(aa.time,"sleep",pause)
    eng=E.RepairEngine(store=BackupStore(str(tmp_path/"bk")))
    c=context(original)
    report=eng.execute(eng.plan(["dns.flush_cache",ID],c),c)
    assert sorted(result.action_id for result in report.results)==[ID,"dns.flush_cache"]
    assert report.partial is not passed
    caveat=i18n.t("msg.renew.mixed_caveat")
    assert report.rollback_hint.count(caveat)==1
    assert "\n".join(E.repair_summary_lines(report)).count(caveat)==1
    assert collect.call_count==4
    assert sorted(commands.call_args_list,key=str)==sorted([
        call(["ipconfig","/flushdns"],timeout=15),
        call(["ipconfig","/release",original.name],timeout=30.0),
        call(["ipconfig","/renew",original.name],timeout=60.0)],key=str)
    no_native.assert_not_called()



def _receipt_runner(tmp_path, monkeypatch, command_results, adapter_reads):
    original = adapter("192.168.1.70", "preferred")
    commands = Mock(side_effect=command_results)
    collect = Mock(side_effect=adapter_reads)
    pause = Mock()
    monkeypatch.setattr(pw, "run_cmd", commands)
    monkeypatch.setattr(pw, "collect_adapters", collect)
    monkeypatch.setattr(aa.time, "sleep", pause)
    store = BackupStore(str(tmp_path))
    c = context(original)
    eng = E.RepairEngine(store=store)
    report = eng.execute(eng.plan([ID], c), c)
    [result] = report.results
    [item] = store.load(report.session_id).items
    # Privacy change must not discard intentional target/lease backup data.
    assert item.kind == "dhcp"
    assert item.payload["interface_guid"] == GUID
    assert item.payload["alias"] == original.name
    assert item.payload["ipv4"] == ["192.168.1.70"]
    assert report.rollback_hint == i18n.t("msg.renew.receipt", session=report.session_id)
    return report, result, commands, collect, pause


def _receipt_reads():
    original = adapter("192.168.1.70", "preferred")
    released = adapter(None, None)
    released.dhcp = False
    early = adapter("192.168.1.71", "preferred")
    final = adapter("192.168.1.71", "preferred")
    return [[original], [released], [early], [final]]


def _assert_no_console_sentinel(report, result):
    for value in (str(result.to_dict()), str(report.to_dict()),
                  "\n".join(E.repair_summary_lines(report))):
        assert "PRIVATE-DHCP-CONSOLE" not in value
        assert "PRIVATE-DHCP-EXCEPTION" not in value
        assert "PRIVATE-DHCP-STATUS" not in value


def test_dhcp_receipt_numeric_phase_status_redaction_bilingual_no_extra_operations(tmp_path, monkeypatch, no_native):
    from app import i18n_en, i18n_zh
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    raw = "PRIVATE-DHCP-CONSOLE\nprivate-dns.example.invalid"
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            # Existing nonzero release policy still allows the planned renew
            # only after the fresh original target/mode admission passes.
            for n, (release_rc, renew_rc) in enumerate(((0, 0), (5, 0), (-1, 0), (-2, 0),
                                                        (0, 5), (0, -1), (0, -2))):
                report, result, commands, collect, pause = _receipt_runner(
                    tmp_path / f"{lang}-{n}", monkeypatch,
                    [(release_rc, raw), (renew_rc, raw)], _receipt_reads())
                passed = renew_rc == 0
                assert result.state is (ActionState.APPLIED if passed else ActionState.FAILED)
                assert result.verified is passed and report.partial is (not passed)
                assert report.ok_count == int(passed) and report.fail_count == int(not passed)
                assert commands.call_args_list == [
                    call(["ipconfig", "/release", "EXAMPLE Ethernet"], timeout=30.0),
                    call(["ipconfig", "/renew", "EXAMPLE Ethernet"], timeout=60.0)]
                pause.assert_called_once_with(1.0)
                assert collect.call_count == (4 if passed else 2)
                assert i18n.t("detail.ipconfig_rc", command="release", alias="EXAMPLE Ethernet",
                              rc=release_rc) in result.detail
                assert i18n.t("detail.ipconfig_rc", command="renew", alias="EXAMPLE Ethernet",
                              rc=renew_rc) in result.detail
                assert result.detail.count(i18n.t("repair.dhcp.output_omitted")) == 2
                assert ((i18n.t("repair.dhcp.release_uncertain", rc=release_rc) in result.detail)
                        == (release_rc != 0))
                for rc, key in ((-1, "repair.dhcp.command_timeout"),
                                (-2, "repair.dhcp.command_launch_failed")):
                    assert (i18n.t(key) in result.detail) == (rc in (release_rc, renew_rc))
                if passed:
                    assert result.message == i18n.t("msg.renew_done", old="192.168.1.70", new="192.168.1.71")
                    assert i18n.t("detail.ip_changed", old="192.168.1.70") in result.detail
                    assert not result.error
                else:
                    assert result.message == i18n.t("msg.renew_failed")
                    assert i18n.t("err.renew_failed", rc=renew_rc, out=i18n.t("repair.dhcp.output_omitted"),
                                  ip="192.168.1.70") in result.error
                    assert i18n.t("repair.dhcp.failure_next") in result.error
                _assert_no_console_sentinel(report, result)
        no_native.assert_not_called()
    finally:
        i18n.set_language(previous)


def test_dhcp_receipt_uncertain_phase_and_readback_exceptions_no_raw_leak_or_retry(tmp_path, monkeypatch, no_native):
    from app import i18n_en, i18n_zh
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    raw = "PRIVATE-DHCP-CONSOLE"
    bad_rc = "PRIVATE-DHCP-STATUS"
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            cases = (
                ([RuntimeError("PRIVATE-DHCP-EXCEPTION")], _receipt_reads()[:1],
                 1, 1, 0, "repair.dhcp.release_status_unconfirmed", None),
                ([(bad_rc, raw)], _receipt_reads()[:1],
                 1, 1, 0, "repair.dhcp.release_status_unconfirmed", None),
                ([(0, raw), RuntimeError("PRIVATE-DHCP-EXCEPTION")], _receipt_reads()[:2],
                 2, 2, 1, "repair.dhcp.renew_status_unconfirmed", None),
                ([(0, raw), (bad_rc, raw)], _receipt_reads()[:2],
                 2, 2, 1, "repair.dhcp.renew_status_unconfirmed", None),
                ([(5, raw)], [_receipt_reads()[0], []],
                 1, 2, 1, "repair.dhcp.post_release_stop", False),
                ([(0, raw), (0, raw)], _receipt_reads()[:3] + [RuntimeError("PRIVATE-DHCP-EXCEPTION")],
                 2, 4, 1, "repair.dhcp.verify_read_unconfirmed", False),
            )
            for n, (cmds, reads, nc, nr, sleeps, key, verified) in enumerate(cases):
                report, result, commands, collect, pause = _receipt_runner(
                    tmp_path / f"{lang}-{n}", monkeypatch, cmds, reads)
                assert result.state is ActionState.FAILED and result.verified is verified
                assert report.partial and report.fail_count == 1 and report.ok_count == 0
                assert commands.call_args_list == [
                    call(["ipconfig", "/release", "EXAMPLE Ethernet"], timeout=30.0),
                    call(["ipconfig", "/renew", "EXAMPLE Ethernet"], timeout=60.0)][:nc]
                assert collect.call_count == nr and pause.call_count == sleeps
                assert i18n.t(key) in result.error
                _assert_no_console_sentinel(report, result)
        no_native.assert_not_called()
    finally:
        i18n.set_language(previous)


def test_dhcp_early_failure_next_steps_and_actual_tooltip_do_not_expose_console(tmp_path, monkeypatch, no_native):
    from PySide6.QtWidgets import QApplication
    from app import i18n_en, i18n_zh
    from app.ui.pages.repair import ActionRow
    from core.action_ids import ACTIONS

    app = QApplication.instance() or QApplication(["dhcp-receipt", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    raw = "PRIVATE-DHCP-CONSOLE"
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            for n, (early, key) in enumerate((
                    ([], "msg.renew_adapter_missing"),
                    ([adapter(None)], "msg.renew_no_ip"),
                    ([adapter("169.254.1.7")], "msg.renew_apipa"))):
                report, result, commands, collect, pause = _receipt_runner(
                    tmp_path / f"{lang}-{n}", monkeypatch, [(0, raw), (0, raw)],
                    _receipt_reads()[:2] + [early])
                assert result.state is ActionState.FAILED and result.verified is False
                assert result.message == i18n.t(key)
                assert i18n.t("repair.dhcp.failure_next") in result.error
                if not early:
                    assert i18n.t("repair.dhcp.readback_target_unconfirmed", guid=GUID,
                                  alias="EXAMPLE Ethernet") in result.error
                assert commands.call_args_list == [
                    call(["ipconfig", "/release", "EXAMPLE Ethernet"], timeout=30.0),
                    call(["ipconfig", "/renew", "EXAMPLE Ethernet"], timeout=60.0)]
                assert collect.call_count == 3
                pause.assert_called_once_with(1.0)
                row = ActionRow(ACTIONS[ID])
                row.show()
                try:
                    row.set_state(result)
                    app.processEvents()
                    assert result.message in row.state_label.text()
                    assert row.state_label.toolTip() == result.error
                    assert "PRIVATE-DHCP-CONSOLE" not in row.state_label.toolTip()
                finally:
                    row.close()
                    row.deleteLater()
                    app.processEvents()
                _assert_no_console_sentinel(report, result)
        no_native.assert_not_called()
    finally:
        i18n.set_language(previous)
