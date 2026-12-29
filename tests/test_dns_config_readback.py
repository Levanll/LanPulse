"""Synthetic DNS repair receipts; never execute actual native setters or probes."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import ANY, Mock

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
    def accepted_static(alias, servers, *, registration_mode, progress=None):
        if progress is not None:
            progress.attempted = progress.returned = len(servers)
        return ""
    def accepted_automatic(alias, *, registration_mode, progress=None):
        if progress is not None:
            progress.attempted = progress.returned = 1
        return ""
    static=Mock(side_effect=accepted_static)
    automatic=Mock(side_effect=accepted_automatic)
    monkeypatch.setattr(base,"run_or_raise",runner)
    monkeypatch.setattr(pw,"collect_adapters",inventory)
    monkeypatch.setattr(da,"netsh_dns_static",static)
    monkeypatch.setattr(da,"netsh_dns_dhcp",automatic)
    registration=Mock(return_value={"mode":"primary"})
    monkeypatch.setattr(pw,"run_ps_json",registration)
    monkeypatch.setattr(pw,"run_cmd",Mock(side_effect=AssertionError("unexpected native command")))
    return SimpleNamespace(store=store,ctx=ctx,runner=runner,inventory=inventory,static=static,automatic=automatic,registration=registration)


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
                                     "alias":"EXAMPLE","servers":[A,B],"was_dhcp":False,"registration_mode":"primary"}
    s.static.assert_called_once_with("EXAMPLE",[A,B],registration_mode="primary",progress=ANY)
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
    s.automatic.assert_called_once_with("EXAMPLE",registration_mode="primary",progress=ANY)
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
    s.runner.side_effect=[text([A,B]), text([A,B]),text([B,A])]
    engine=RepairEngine(store=s.store)
    report=engine.execute(RepairPlan(action_ids=["dns.set_public"],params={"dns.set_public":{"servers":[A,B]}}),s.ctx)
    assert not report.aborted and report.partial and len(report.results)==1
    result=report.results[0]
    assert result.state is ActionState.FAILED and result.verified is False
    session=s.store.load(report.session_id)
    assert session.items[0].kind=="dns" and session.items[0].payload["servers"]==[A,B]
    s.static.assert_called_once_with("EXAMPLE",[A,B],registration_mode="primary",progress=ANY)
    s.automatic.assert_not_called()


@pytest.mark.parametrize("mode", ["none", "primary", "both"])
def test_registration_modes_and_stale_backup_block_setters(synth, mode):
    s=synth
    s.registration.return_value={"mode":mode}
    action=da.DnsSetPublicAction([A,B])
    session=started(s, action)
    assert session.items[0].payload["registration_mode"]==mode
    s.static.assert_called_once_with("EXAMPLE",[A,B],registration_mode=mode,progress=ANY)
    assert action.verify(s.ctx)[0]
    s.static.reset_mock()
    # A separately configured mode, ordered list or source change blocks an already backed up operation.
    session=s.store.begin(kind="synthetic")
    action.backup(s.store,session,s.ctx)
    s.registration.return_value={"mode":"both" if mode!="both" else "primary"}
    with pytest.raises(RuntimeError):action.apply(s.ctx)
    s.registration.return_value={"mode":mode}
    for response in (text([B,A]),text([A,B],True)):
        s.runner.return_value=response
        with pytest.raises(RuntimeError):action.apply(s.ctx)
    s.static.assert_not_called()
    s.runner.return_value=text([A,B])
    auto=da.DnsRestoreDhcpAction()
    started(s,auto)
    s.automatic.assert_called_once_with("EXAMPLE",registration_mode=mode,progress=ANY)
    s.runner.return_value=text([],True)
    assert auto.verify(s.ctx)[0]
    s.registration.return_value={"mode":"invalid"}
    before=s.runner.call_count
    assert not auto.verify(s.ctx)[0] and s.runner.call_count==before+1


def test_static_mismatch_single_read_no_retry_or_new_setter(synth):
    s=synth;action=da.DnsSetPublicAction([A,B]);started(s,action)
    for response,mode in ((text([B,A]),"primary"),(text([A,B]),"none")):
        s.runner.return_value=response;s.registration.return_value={"mode":mode}
        n=s.runner.call_count
        assert not action.verify(s.ctx)[0]
        assert s.runner.call_count==n+1
    s.static.assert_called_once()


def test_registration_projection_and_command_no_real_provider(synth,monkeypatch):
    target=da._DnsTarget.from_adapter(AD)
    for mode in ("none","primary","both"):
        synth.registration.return_value={"mode":mode}
        assert da._read_registration_mode(target)==mode
    args,kwargs=synth.registration.call_args
    assert kwargs=={"timeout":5.0,"require_output":True}
    script,=args
    assert "Get-DnsClient -InterfaceIndex $index -ErrorAction Stop | Select-Object -First 2" in script
    assert "RegisterThisConnectionsAddress" in script and "UseSuffixWhenRegistering" in script
    assert "ConnectionSpecificSuffix" not in script and "Set-DnsClient" not in script
    for bad in (None,[],{},{"mode":True},{"mode":"unknown"},{"mode":"both","alias":"SECRET"}):
        synth.registration.return_value=bad
        with pytest.raises(RuntimeError):da._read_registration_mode(target)
    runner=Mock(return_value="")
    monkeypatch.setattr(base,"run_or_raise",runner)
    for mode in ("none","primary","both"):
        runner.reset_mock()
        base.netsh_dns_static("EXAMPLE",[A,B],registration_mode=mode)
        assert runner.call_count==2
        first,second=(call.args[0] for call in runner.call_args_list)
        assert first==["netsh","interface","ipv4","set","dnsservers","name=EXAMPLE","source=static",f"address={A}",f"register={mode}","validate=no"]
        assert second==["netsh","interface","ipv4","add","dnsservers","name=EXAMPLE",f"address={B}","index=2","validate=no"]
        runner.reset_mock()
        base.netsh_dns_dhcp("EXAMPLE",registration_mode=mode)
        runner.assert_called_once()
        assert runner.call_args.args[0]==["netsh","interface","ipv4","set","dnsservers","name=EXAMPLE","source=dhcp",f"register={mode}"]
    runner.reset_mock()
    for mode in (None,True,"", "primary validate=yes"):
        with pytest.raises(ValueError):base.netsh_dns_static("EXAMPLE",[A,B],registration_mode=mode)
        with pytest.raises(ValueError):base.netsh_dns_dhcp("EXAMPLE",registration_mode=mode)
    runner.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows synthetic CIM projection only")
def test_windows_synthetic_registration_projection(monkeypatch):
    import base64
    import subprocess
    captured=Mock(return_value=(0,'{"mode":"primary"}'))
    with monkeypatch.context() as patch:
        patch.setattr(pw,"run_ps",captured)
        assert da._read_registration_mode(da._DnsTarget.from_adapter(AD))=="primary"
    captured.assert_called_once()
    script,=captured.call_args.args
    assert captured.call_args.kwargs=={"timeout":5.0,"merge_stderr":False}
    # Parse the actual production wrapper only; do not execute it.
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert parsed.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-DnsClient { throw 'live provider forbidden' }
function New-Row {
    param($Registration=$true,$Suffix=$false,$Index=([uint32]17),$Alias='LAB',
          $Class='MSFT_DNSClient',$Namespace='root/StandardCimv2',$Missing=$false,
          $WrongType=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceIndex',$Index,'UInt32',$f))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceAlias',$Alias,'String',$f))
    if (-not $Missing) {
        if($WrongType){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('RegisterThisConnectionsAddress','PRIVATE','String',$f))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('RegisterThisConnectionsAddress',$Registration,'Boolean',$f))}
    }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('UseSuffixWhenRegistering',$Suffix,'Boolean',$f))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ConnectionSpecificSuffix','PRIVATE','String',$f))
    $o
}
foreach($case in @(
    @{r=$false;s=$false;m='none'},@{r=$true;s=$false;m='primary'},@{r=$true;s=$true;m='both'}
)) {
    $result=Project-DnsRegistration @((New-Row -Registration $case.r -Suffix $case.s)) ([uint32]17) 'LAB'
    if($result.mode -cne $case.m -or @($result.PSObject.Properties).Count -ne 1){throw 'mode mismatch'}
}
$cases=@(
    @{rows=@()},
    @{rows=@((New-Row),(New-Row))},
    @{rows=@((New-Row -Index ([uint32]18)))},
    @{rows=@((New-Row -Alias 'WRONG'))},
    @{rows=@((New-Row -Class 'MSFT_Other'))},
    @{rows=@((New-Row -Namespace 'root/Other'))},
    @{rows=@((New-Row -Registration $false -Suffix $true))},
    @{rows=@((New-Row -Missing $true))},
    @{rows=@((New-Row -WrongType $true))}
)
foreach($case in $cases){
    $rejected=$false
    try{$null=Project-DnsRegistration $case.rows ([uint32]17) 'LAB'}catch{$rejected=$true}
    if(-not $rejected){throw 'malformed projection accepted'}
}
'OK'
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",da._REGISTRATION_PS+fixture],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK"
