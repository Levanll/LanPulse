"""Synthetic DNS repair receipts; never execute actual native setters or probes."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw
from core.models import ActionState
from core.repair import base, dns_actions as da
from core.repair.engine import RepairEngine
from core.repair.engine import RepairPlan
from core.backup import BackupStore

A="192.0.2.53"
B="192.0.2.54"
C="192.0.2.55"
AD=pw.AdapterInfo(name="EXAMPLE",status="Up",if_index=17,interface_guid="test-guid")


def text(servers,dhcp=False,lang="en"):
    heading='Configuration for interface "EXAMPLE"' if lang=="en" else '接口 "EXAMPLE" 的配置'
    if lang=="en":
        source="DNS servers configured through DHCP" if dhcp else "Statically Configured DNS Servers"
    else:
        source="通过 DHCP 配置的 DNS 服务器" if dhcp else "静态配置的 DNS 服务器"
    first=servers[0] if servers else ("None" if lang=="en" else "无")
    return heading+"\n    "+source+": "+first+"\n"+"".join("    "+s+"\n" for s in servers[1:])


@pytest.fixture
def synth(monkeypatch,tmp_path):
    import time
    monkeypatch.setattr(time,"sleep",lambda _:None)
    store=BackupStore(str(tmp_path/"backups"))
    ctx=SimpleNamespace(primary=AD,elevated=True)
    runner=Mock(return_value=text([A,B]))
    inventory=Mock(return_value=[AD])
    static=Mock(return_value="")
    automatic=Mock(return_value="")
    monkeypatch.setattr(base,"run_or_raise",runner)
    monkeypatch.setattr(pw,"collect_adapters",inventory)
    monkeypatch.setattr(da,"netsh_dns_static",static)
    monkeypatch.setattr(da,"netsh_dns_dhcp",automatic)
    monkeypatch.setattr(pw,"run_ps_json",Mock(side_effect=AssertionError("unexpected native query")))
    monkeypatch.setattr(pw,"run_cmd",Mock(side_effect=AssertionError("unexpected native command")))
    return SimpleNamespace(store=store,ctx=ctx,runner=runner,inventory=inventory,static=static,automatic=automatic)


def started(s,action):
    session=s.store.begin(kind="synthetic")
    keys=action.backup(s.store,session,s.ctx)
    assert len(keys)==1
    assert action.apply(s.ctx).state is ActionState.APPLIED
    return s.store.load(session.session_id)


def test_strict_readback_source_and_order_in_english_and_chinese(synth):
    s=synth
    action=da.DnsSetPublicAction([A,B]);session=started(s,action)
    assert session.items[0].payload=={"interface_guid":"test-guid","interface_index":17,
                                     "alias":"EXAMPLE","servers":[A,B],"was_dhcp":False}
    s.static.assert_called_once_with("EXAMPLE",[A,B])
    for lang in ("en","zh"):
        for servers,mode,expected in (([A,B],False,True),([B,A],False,False),
                                     ([A,A,B],False,False),([A,B,C],False,False),
                                     ([A],False,False),([],False,False),([A,B],True,False)):
            s.runner.return_value=text(servers,mode,lang)
            assert action.verify(s.ctx)[0] is expected
    s.automatic.assert_not_called()
    # Duplicate rejection is verification-only; backup default behavior unchanged.
    s.runner.return_value=text([A,A,B])
    assert base.read_dns_config("EXAMPLE",strict_source=True)==([A,B],False)
    with pytest.raises(RuntimeError):
        base.read_dns_config("EXAMPLE",strict_source=True,reject_duplicates=True)


def test_auto_mode_requires_explicit_source_and_empty_is_not_connectivity(synth):
    s=synth;action=da.DnsRestoreDhcpAction();started(s,action)
    s.automatic.assert_called_once_with("EXAMPLE")
    for lang in ("en","zh"):
        for servers,mode,expected in (([],True,True),([A,B],True,True),([],False,False),
                                     ([A],False,False),([A,A],True,False)):
            s.runner.return_value=text(servers,mode,lang)
            assert action.verify(s.ctx)[0] is expected
    for response in ('',text([A]).replace('Statically Configured DNS Servers','DNS Servers'),
                     text([A]).replace('EXAMPLE','WRONG'),
                     text([A])+'    192.0.2\n'):
        s.runner.return_value=response
        assert not action.verify(s.ctx)[0]
    s.runner.side_effect=RuntimeError("private sentinel")
    ok,message=action.verify(s.ctx)
    assert not ok and "private sentinel" not in message
    s.static.assert_not_called()


def test_no_backup_no_command_and_ambiguous_target_prevent_setter(synth):
    s=synth;action=da.DnsSetPublicAction([A,B])
    assert not action.verify(s.ctx)[0]
    s.inventory.assert_not_called()
    with pytest.raises(RuntimeError):
        action.apply(s.ctx)
    s.static.assert_not_called()
    session=s.store.begin(kind="synthetic")
    action.backup(s.store,session,s.ctx)
    # A later failed capture must invalidate previously prepared target state.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(s.store,"capture_state",Mock(side_effect=RuntimeError("backup failed")))
        with pytest.raises(RuntimeError):
            action.backup(s.store,session,s.ctx)
        with pytest.raises(RuntimeError):
            action.apply(s.ctx)
        assert not action.verify(s.ctx)[0]
        s.static.assert_not_called()
    session=s.store.begin(kind="synthetic")
    action.backup(s.store,session,s.ctx)
    assert not action.verify(s.ctx)[0]
    for invalid in ([], [replace(AD,interface_guid="replacement")], [replace(AD,if_index=18)],
                    [replace(AD,name="RENAMED")], [replace(AD,is_virtual=True)],
                    [AD,replace(AD,interface_guid="other",if_index=19)],
                    [AD,replace(AD,name="EXAMPLE2",interface_guid="other")]):
        s.inventory.return_value=invalid
        with pytest.raises(RuntimeError):
            action.apply(s.ctx)
        s.static.assert_not_called()
        assert not action.verify(s.ctx)[0]
    s.inventory.return_value=[AD]
    s.static.side_effect=RuntimeError("synthetic failed setter")
    with pytest.raises(RuntimeError):
        action.apply(s.ctx)
    assert not action.verify(s.ctx)[0]


def test_target_disappears_after_apply_does_not_read_other_adapter(synth):
    s=synth;action=da.DnsSetPublicAction([A,B]);started(s,action)
    before=s.runner.call_count
    s.inventory.return_value=[replace(AD,interface_guid="replacement")]
    assert not action.verify(s.ctx)[0] and s.runner.call_count==before
    s.inventory.return_value=[AD];s.runner.return_value=text([A,B])
    assert action.verify(s.ctx)[0]
    s.static.assert_called_once()
    # Identity can change while the local read is in flight; do not confirm it.
    s.inventory.side_effect=[[AD],[replace(AD,interface_guid="replacement")]]
    assert not action.verify(s.ctx)[0]


def test_engine_failed_readback_retains_backup_and_no_automatic_rollback(synth):
    s=synth
    s.runner.side_effect=[text([A,B]), text([B,A]),text([B,A])]
    engine=RepairEngine(store=s.store)
    report=engine.execute(RepairPlan(action_ids=["dns.set_public"],params={"dns.set_public":{"servers":[A,B]}}),s.ctx)
    assert not report.aborted and report.partial and len(report.results)==1
    result=report.results[0]
    assert result.state is ActionState.FAILED and result.verified is False
    session=s.store.load(report.session_id)
    assert session.items[0].kind=="dns" and session.items[0].payload["servers"]==[A,B]
    s.static.assert_called_once_with("EXAMPLE",[A,B])
    s.automatic.assert_not_called()
