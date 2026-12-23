"""Synthetic DHCP address-layer verification; no native command or network read."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.models import ActionState, ActionResult
from core.repair import adapter_actions as aa, engine as E

ID = "adapter.renew_dhcp"
GUID = "{01234567-89AB-CDEF-0123-456789ABCDEF}"
OTHER = "{FEDCBA98-7654-3210-FEDC-BA9876543210}"


def adapter(ip="192.168.1.70", state="preferred", guid=GUID, name="EXAMPLE Ethernet"):
    return pw.AdapterInfo(name=name, description="Ethernet", status="Up",
                          if_index=17, interface_guid=guid, ipv4=[] if ip is None else [ip],
                          dhcp=True, ipv4_primary_address_state=state)


def context(primary=None):
    c = SimpleNamespace(primary=primary or adapter(), _cache={}, refresh_adapters=Mock())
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
    collect=Mock(side_effect=[[original],[early],[final]])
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
    assert collect.call_count==3
    item,=store.load(report.session_id).items
    assert item.kind=="dhcp" and item.payload["ipv4"]==["192.168.1.70"]
    assert item.payload["interface_guid"]==GUID
    assert report.rollback_hint==i18n.t("msg.renew.receipt",session=report.session_id)
    assert E.repair_summary_lines(report)[-1]==report.rollback_hint
    no_native.assert_not_called()


@pytest.mark.parametrize("renew_rc,early,expected_collections,key",[
    (5,None,1,None),
    (0,None,2,None),
    (0,adapter(None),2,"msg.renew_no_ip"),
    (0,adapter("169.254.1.7"),2,"msg.renew_apipa"),
])
def test_existing_early_failure_does_not_retry(tmp_path,monkeypatch,no_native,renew_rc,early,expected_collections,key):
    original=adapter()
    collect=Mock(side_effect=[[original],[] if early is None else [early]])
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
    collect=Mock(side_effect=[[original],[early],[final]])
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
    assert collect.call_count==3
    assert sorted(commands.call_args_list,key=str)==sorted([
        call(["ipconfig","/flushdns"],timeout=15),
        call(["ipconfig","/release",original.name],timeout=30.0),
        call(["ipconfig","/renew",original.name],timeout=60.0)],key=str)
    no_native.assert_not_called()
