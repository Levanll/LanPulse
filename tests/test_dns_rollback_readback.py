"""Synthetic DNS rollback readback. All adapter and setter calls are mocked."""
from dataclasses import replace
from unittest.mock import Mock

import pytest

from core import platform_win as pw
from core.backup import BackupStore, BackupItem
from core.models import ActionState
from core.repair import base, rollback as rb
from core.repair.engine import RepairEngine

A="192.0.2.53"
B="192.0.2.54"
C="192.0.2.55"
AD=pw.AdapterInfo(name="EXAMPLE-NEW",status="Up",if_index=17,interface_guid="test-guid")


def _text(servers,auto=False,lang="en"):
    if lang=="en":
        title='Configuration for interface "EXAMPLE-NEW"'
        source="DNS servers configured through DHCP" if auto else "Statically Configured DNS Servers"
    else:
        title='接口 "EXAMPLE-NEW" 的配置'
        source="通过 DHCP 配置的 DNS 服务器" if auto else "静态配置的 DNS 服务器"
    return title+"\n    "+source+": "+(servers[0] if servers else ("None" if lang=="en" else "无"))+"\n"+"".join("    "+s+"\n" for s in servers[1:])


@pytest.fixture
def synth(monkeypatch,tmp_path):
    import time
    monkeypatch.setattr(time,"sleep",lambda _:None)
    monkeypatch.setattr(pw,"is_elevated",lambda:True)
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE")
    store=BackupStore(str(tmp_path/"backup"))
    inv=Mock(return_value=[AD]);runner=Mock(return_value=_text([A,B]))
    static=Mock(return_value="");auto=Mock(return_value="")
    monkeypatch.setattr(pw,"collect_adapters",inv)
    monkeypatch.setattr(base,"run_or_raise",runner)
    monkeypatch.setattr(rb,"netsh_dns_static",static);monkeypatch.setattr(rb,"netsh_dns_dhcp",auto)
    monkeypatch.setattr(pw,"run_cmd",Mock(side_effect=AssertionError("unexpected native command")))
    monkeypatch.setattr(pw,"run_ps_json",Mock(side_effect=AssertionError("unexpected native query")))
    return store,inv,runner,static,auto


def _item(servers=None,auto=False,**fields):
    return BackupItem(key="dns:test-guid",kind="dns",label="DNS",
                      payload=dict(interface_guid="TEST-GUID",servers=[A,B] if servers is None else servers,
                                   was_dhcp=auto,**fields))


def test_legacy_backup_current_guid_and_ordered_static(synth):
    store,inv,runner,static,automatic=synth
    # A legacy manifest need not have action id, alias or index. New name/index
    # may differ from old values; reused old alias/another GUID must not be set.
    inv.return_value=[AD,replace(AD,name="EXAMPLE-OLD",if_index=18,interface_guid="other-guid")]
    for lang in ("en","zh"):
        for values,auto,expected in (([A,B],False,True),([B,A],False,False),([A,A,B],False,False),
                                     ([A,B,C],False,False),([A],False,False),([A,B],True,False)):
            runner.return_value=_text(values,auto,lang)
            item=_item(alias="EXAMPLE-OLD",interface_index=18)
            if expected: item=_item()
            result=rb.rollback_item(store,None,None,item,elevated=True)
            assert (result.state is ActionState.ROLLED_BACK and result.verified is True) is expected
            if not expected:assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
            assert static.call_args.args==("EXAMPLE-NEW",[A,B])
    assert static.call_count==12
    automatic.assert_not_called()


def test_automatic_mode_requires_explicit_source_not_historical_list(synth):
    store,inv,runner,static,automatic=synth
    for lang in ("en","zh"):
        for values,auto,expected in (([C],True,True),([],True,True),([A,B],False,False),([],False,False)):
            runner.return_value=_text(values,auto,lang)
            result=rb.rollback_item(store,None,None,_item([A,B],True),elevated=True)
            assert (result.state is ActionState.ROLLED_BACK and result.verified is True) is expected
            if not expected:assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    static.assert_not_called();assert automatic.call_count==8
    runner.side_effect=RuntimeError("private sentinel")
    result=rb.rollback_item(store,None,None,_item([],True),elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    assert "private sentinel" not in result.error and automatic.call_count==9


def test_invalid_backup_and_identity_no_setters(synth):
    store,inv,runner,static,auto=synth
    for bad in (_item(servers=[]),_item(servers=[A,A]),_item(servers=[True]),
                _item(servers=A),_item(auto="true"),_item(servers=["not an IP"])):
        result=rb.rollback_item(store,None,None,bad,elevated=True)
        assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    for missing in ("interface_guid","was_dhcp","servers"):
        item=_item();item.payload.pop(missing)
        assert rb.rollback_item(store,None,None,item,elevated=True).state is ActionState.ROLLBACK_FAILED
    inv.assert_not_called()
    for current in ([], [replace(AD,interface_guid="other")], [replace(AD,is_virtual=True)],
                    [AD,replace(AD,name="OTHER")], [AD,replace(AD,interface_guid="other",if_index=18)],
                    [AD,replace(AD,name="OTHER",interface_guid="other")]):
        inv.return_value=current
        assert rb.rollback_item(store,None,None,_item(),elevated=True).state is ActionState.ROLLBACK_FAILED
    static.assert_not_called();auto.assert_not_called();runner.assert_not_called()


def test_identity_changes_after_setter_stop_readback_or_confirmation(synth):
    store,inv,runner,static,auto=synth
    replacement=replace(AD,interface_guid="other")
    inv.side_effect=[[AD],[replacement]]
    result=rb.rollback_item(store,None,None,_item(),elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    static.assert_called_once();runner.assert_not_called()
    inv.side_effect=[[AD],[AD],[replacement]]
    result=rb.rollback_item(store,None,None,_item(),elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    assert static.call_count==2 and runner.call_count==1


def test_engine_failure_retains_backup_no_new_restored_marker(synth):
    store,inv,runner,static,auto=synth
    session=store.begin(kind="synthetic")
    item=store.capture_state(session,key="dns:test-guid",kind="dns",label="DNS",payload=_item().payload)
    item.action_id="dns.set_public";store.save(session)
    path=store.snapshot_path(session,item.file_name,"state")
    from pathlib import Path
    raw=Path(path).read_bytes()
    runner.return_value=_text([B,A])
    report=RepairEngine(store=store).rollback(session.session_id,None)
    assert report.results[0].state is ActionState.ROLLBACK_FAILED and report.results[0].verified is False
    assert store.load(session.session_id).restored_at is None and Path(path).read_bytes()==raw
    static.assert_called_once_with("EXAMPLE-NEW",[A,B]);auto.assert_not_called()
    before=inv.call_count
    result=rb.rollback_item(store,session,None,item,elevated=False)
    assert result.state is ActionState.SKIPPED and inv.call_count==before
    static.assert_called_once()

def test_setter_failure_does_not_readback_and_verified_success_marks_restored(synth):
    store,inv,runner,static,auto=synth
    static.side_effect=RuntimeError("synthetic setter failure")
    result=rb.rollback_item(store,None,None,_item(),elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    assert inv.call_count==1;runner.assert_not_called();static.assert_called_once()
    static.reset_mock();static.side_effect=None;static.return_value=""
    session=store.begin(kind="synthetic")
    item=store.capture_state(session,key="dns:test-guid",kind="dns",label="DNS",payload=_item().payload)
    item.action_id="dns.set_public";store.save(session)
    runner.return_value=_text([A,B])
    report=RepairEngine(store=store).rollback(session.session_id,None)
    assert report.results[0].state is ActionState.ROLLED_BACK and report.results[0].verified is True
    assert store.load(session.session_id).restored_at is not None
    static.assert_called_once_with("EXAMPLE-NEW",[A,B]);auto.assert_not_called()
