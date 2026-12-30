"""Synthetic firewall class metadata and genuine synthetic rows; never query a native provider."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, firewall_profile_hint as firewall


def row(rows=0, inbound=None, local=None, outbound=None):
    return dict(rows=rows, inbound=inbound, local=local, outbound=outbound)


def payload(total=0, invalid=0, domain=None, private=None, public=None, maps=None):
    return dict(state="observed", total=total, invalid=invalid,
                maps=maps if maps is not None else dict(inbound=True, local=True, outbound=True),
                profiles=dict(domain=domain if domain is not None else row(),
                              private=private if private is not None else row(),
                              public=public if public is not None else row()))


def complete_payload():
    return payload(3, domain=row(1,"true","false","not_configured"),
                   private=row(1,"not_configured","true","block"),
                   public=row(1,"false","not_configured","allow"))


def test_strict_closed_profile_coverage_metadata_and_enum_domains():
    cases = [
        (payload(), "empty"),
        (complete_payload(), "result"),
        (payload(2, domain=row(1,"true","false","allow"), private=row(1)), "partial"),
        (payload(2, domain=row(2)), "unknown"),
        (payload(3, invalid=1, domain=row(1,"true","false","allow"), private=row(1)), "partial"),
        (payload(3, invalid=3), "unknown"),
        (payload(1, domain=row(1,"true"), maps=dict(inbound=True,local=False,outbound=False)), "partial"),
        ({"state":"metadata"}, "metadata"),
        ({"state":"capped"}, "capped"),
    ]
    for raw,key in cases:
        value=firewall.validate_result(raw)
        assert firewall.valid_result(value)
        assert firewall.status_key(value)==key
        if value.state=="observed":
            assert value.total==value.invalid+sum(p.rows for p in value.profiles)
    assert firewall.status_key(firewall.FirewallPolicySnapshot())=="unavailable"
    for bad in (None, [], {}, True, {"state":"unavailable"}, {"state":"capped","total":4},
                payload(4), payload(1), payload(1,domain=row(2)), payload(1,domain=row(1,"allow")),
                payload(2,domain=row(2,"true")), payload(1,domain=row(0,"true")),
                payload(1,domain=row(1,"true"),maps=dict(inbound=False,local=True,outbound=True)),
                payload(maps=dict(inbound=False,local=False,outbound=False))):
        assert firewall.validate_result(bad)==firewall.FirewallPolicySnapshot("malformed")
    for bad in (False,True,0.0,"1",None,[],{},-1,4):
        assert firewall.validate_result(payload(bad))==firewall.FirewallPolicySnapshot("malformed")
        assert firewall.validate_result(payload(1,domain=row(bad)))==firewall.FirewallPolicySnapshot("malformed")
    for bad in (True,False,"unknown","PRIVATE",1,[],{}):
        for field in firewall._FIELDS:
            p=row(1);p[field]=bad
            assert firewall.validate_result(payload(1,domain=p))==firewall.FirewallPolicySnapshot("malformed")
    badmap=dict(inbound=True,local=True,outbound=1)
    assert firewall.validate_result(payload(maps=badmap))==firewall.FirewallPolicySnapshot("malformed")
    assert firewall.validate_result({**payload(),"name":"PRIVATE"})==firewall.FirewallPolicySnapshot("malformed")
    assert not firewall.valid_result(firewall.FirewallPolicySnapshot("metadata",total=1))


def test_fixed_local_query_metadata_guard_timeout_malformed_no_raw_output(monkeypatch):
    expected=complete_payload()
    run=Mock(return_value=(0,json.dumps(expected)))
    monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert firewall.read_owned_firewall_policy(owner=owner)==firewall.FirewallPolicyReadResult(owner,firewall.validate_result(expected))
    run.assert_called_once_with(firewall._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-CimClass -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetFirewallProfile' -ErrorAction Stop | Select-Object -First 2")==1
    assert script.count("Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop | Select-Object -First 4")==1
    guard=script[script.index("$maps=Read-FirewallMaps $classes"):script.index("$rows=@(Get-NetFirewallProfile")]
    assert "$null -eq $maps.inbound -and $null -eq $maps.local -and $null -eq $maps.outbound" in guard
    assert "state='metadata'" in guard and "return" in guard
    for forbidden in ("Set-NetFirewallProfile","Get-NetFirewallRule","Disable-NetFirewall","Enable-NetFirewall",
                      "Get-Command","Get-WmiObject","CimSession","ComputerName","Credential","New-Object -ComObject",
                      "InstanceID","LogFileName","DisabledInterfaceAliases","Get-NetConnectionProfile","Test-NetConnection"):
        assert forbidden not in script
    for code in (-1,-2,-3,1):
        run.return_value=(code,"PRIVATE")
        assert firewall.read_firewall_policy()==firewall.FirewallPolicySnapshot()
    for raw in ({"state":"metadata"},{"state":"capped"},payload()):
        run.return_value=(0,json.dumps(raw))
        assert firewall.read_firewall_policy()==firewall.validate_result(raw)
    duplicate=json.dumps(expected)[:-1]+',"total":3}'
    for output in ("", "PRIVATE", duplicate, "x"*2049,None, json.dumps({**expected,"private_name":"PRIVATE"})):
        run.return_value=(0,output)
        assert firewall.read_firewall_policy()==firewall.FirewallPolicySnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert firewall.read_firewall_policy()==firewall.FirewallPolicySnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic maps/CIM rows and parser only")
def test_windows_synthetic_arbitrary_metadata_codes_and_genuine_cim_rows():
    payload64=base64.b64encode((pw._PS_PREFIX+firewall._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-CimClass {throw 'live class provider forbidden'}
function Get-NetFirewallProfile {throw 'live profile provider forbidden'}
$u=[Microsoft.Management.Infrastructure.CimType]::UInt16
$sa=[Microsoft.Management.Infrastructure.CimType]::StringArray
$st=[Microsoft.Management.Infrastructure.CimType]::String
$labels=@('True','False','NotConfigured');$tokens=@('true','false','not_configured')
$vs=[string[]]@('NotConfigured','True','False');$cs=[string[]]@('901','17','42')
$inbound=Build-PolicyMap $u $sa $vs $sa $cs $labels $tokens
$local=Build-PolicyMap $u $sa ([string[]]@('True','False','NotConfigured')) $sa ([string[]]@('71','82','65535')) $labels $tokens
$outbound=Build-PolicyMap $u $sa ([string[]]@('Block','NotConfigured','Allow')) $sa ([string[]]@('144','6','500')) @('Allow','Block','NotConfigured') @('allow','block','not_configured')
if ($inbound.Count -ne 3 -or $inbound[[uint16]17] -cne 'true' -or $inbound[[uint16]42] -cne 'false' -or $inbound[[uint16]901] -cne 'not_configured' -or
    $local[[uint16]65535] -cne 'not_configured' -or $outbound[[uint16]500] -cne 'allow' -or $outbound[[uint16]144] -cne 'block') {
    throw 'Metadata pairs were not respected'
}
$badCodes=@(
    @{codes=[string[]]@('17','17','42')},
    @{codes=[string[]]@('01','17','42')},
    @{codes=[string[]]@(' 1','17','42')},
    @{codes=[string[]]@('0x1','17','42')},
    @{codes=[string[]]@('65536','17','42')},
    @{codes=[string[]]@('17','42')},
    @{codes=[string[]]@('0','17','42','91')},
    @{codes=[object[]]@('901','17','42')},
    @{codes=[uint16[]]@(901,17,42)}
)
foreach($case in $badCodes){
    if($null -ne (Build-PolicyMap $u $sa $vs $sa $case.codes $labels $tokens)){throw 'Invalid codes accepted'}
}
$badValues=@(
    @{values=[string[]]@('True','True','False')},
    @{values=[string[]]@('true','False','NotConfigured')},
    @{values=[string[]]@('True','False','PRIVATE')},
    @{values=[string[]]@('True','False')},
    @{values=[object[]]@('True','False','NotConfigured')}
)
foreach($case in $badValues){
    if($null -ne (Build-PolicyMap $u $sa $case.values $sa $cs $labels $tokens)){throw 'Invalid labels accepted'}
}
if($null -ne (Build-PolicyMap $st $sa $vs $sa $cs $labels $tokens) -or
   $null -ne (Build-PolicyMap $u $st $vs $sa $cs $labels $tokens) -or
   $null -ne (Build-PolicyMap $u $sa $vs $st $cs $labels $tokens)){throw 'Wrong declaration type accepted'}
$fake=Read-FirewallMaps @([pscustomobject]@{CimSystemProperties=@{ClassName='MSFT_NetFirewallProfile';Namespace='root/StandardCimv2'}})
if($null -ne $fake.inbound -or $null -ne $fake.local -or $null -ne $fake.outbound){throw 'Fake class accepted'}
$maps=@{inbound=$inbound;local=$local;outbound=$outbound}
function New-Row {
    param($Name='Domain',$Inbound=17,$Local=82,$Outbound=500,
          $Class='MSFT_NetFirewallProfile',$Namespace='root/StandardCimv2',
          $BadName=$false,$BadInbound=$false,$MissingLocal=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadName){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name',([uint16]1),'UInt16',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name',$Name,'String',$f))}
    if($BadInbound){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowInboundRules',([uint32]17),'UInt32',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowInboundRules',([uint16]$Inbound),'UInt16',$f))}
    if(-not $MissingLocal){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowLocalFirewallRules',([uint16]$Local),'UInt16',$f))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('DefaultOutboundAction',([uint16]$Outbound),'UInt16',$f))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('OtherField','PRIVATE','String',$f))
    $o
}
$a=New-Row
$b=New-Row -Name Private -Inbound 901 -Local 71 -Outbound 144
$c=New-Row -Name Public -Inbound 42 -Local 65535 -Outbound 6
$r=Project-FirewallProfiles @($a,$b,$c) $maps
if($r.state -ne 'observed' -or $r.total -ne 3 -or $r.invalid -ne 0 -or
   $r.profiles.domain.inbound -cne 'true' -or $r.profiles.domain.local -cne 'false' -or $r.profiles.domain.outbound -cne 'allow' -or
   $r.profiles.private.inbound -cne 'not_configured' -or $r.profiles.private.local -cne 'true' -or $r.profiles.private.outbound -cne 'block' -or
   $r.profiles.public.inbound -cne 'false' -or $r.profiles.public.local -cne 'not_configured' -or $r.profiles.public.outbound -cne 'not_configured'){
    throw 'Wrong projection'
}
if (($r | ConvertTo-Json -Depth 5 -Compress) -cmatch '"PRIVATE"|"OtherField"|901|65535'){throw 'Raw value leaked'}
$r=Project-FirewallProfiles @($a,$a,$b) $maps
if($r.profiles.domain.rows -ne 2 -or $null -ne $r.profiles.domain.inbound -or $null -ne $r.profiles.domain.local -or
   $null -ne $r.profiles.domain.outbound -or $r.profiles.public.rows -ne 0){throw 'Duplicate or missing row accepted'}
$r=Project-FirewallProfiles @((New-Row -BadInbound $true -MissingLocal $true -Outbound 999)) $maps
if($r.profiles.domain.rows -ne 1 -or $null -ne $r.profiles.domain.inbound -or $null -ne $r.profiles.domain.local -or
   $null -ne $r.profiles.domain.outbound){throw 'Unmapped type/value accepted'}
foreach($bad in @((New-Row -Class 'MSFT_Other'),(New-Row -Namespace 'root/Other'),(New-Row -Name 'PRIVATE_RAW'),(New-Row -BadName $true),
                 [pscustomobject]@{Name='Domain'})){
    $r=Project-FirewallProfiles @($bad,$a) $maps
    if($r.invalid -ne 1 -or $r.total -ne 2 -or $r.profiles.domain.rows -ne 1){throw 'Invalid row accepted'}
}
$r=Project-FirewallProfiles @($a) @{inbound=$inbound;local=$null;outbound=$null}
if($r.maps.local -or $r.profiles.domain.inbound -ne 'true' -or $null -ne $r.profiles.domain.local -or $null -ne $r.profiles.domain.outbound){throw 'Unmapped field accepted'}
$r=Project-FirewallProfiles @() $maps
if($r.total -ne 0 -or $r.invalid -ne 0){throw 'Empty mismatch'}
if((Project-FirewallProfiles @($a,$a,$b,$c) $maps).state -ne 'capped'){throw 'Cap ignored'}
if((Project-FirewallProfiles @($a) @{inbound=$null;local=$null;outbound=$null}).state -ne 'metadata'){throw 'No-map accepted'}
'OK'
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",firewall._PROJECT_PS+fixture],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK"
    # Exercise the complete production wrapper with exact unqualified command
    # names shadowed by advanced functions in this disposable PS process. The
    # counters live in the outer script so the wrapper cannot swallow an
    # unexpected call as a mere metadata/read failure.
    wrapper = r"""
$ErrorActionPreference='Stop'
function Get-CimClass {
    [CmdletBinding()] param([string]$Namespace,[string]$ClassName)
    $script:classCalls++
    $script:classCorrect=($Namespace -ceq 'root/StandardCimv2' -and
                          $ClassName -ceq 'MSFT_NetFirewallProfile' -and
                          $PSBoundParameters['ErrorAction'] -eq 'Stop')
    if ($script:mode -eq 'throws') {throw 'synthetic class failure'}
}
function Get-NetFirewallProfile {
    [CmdletBinding()] param([string]$PolicyStore)
    $script:profileCalls++
    throw 'unexpected profile read: synthetic stub only'
}
foreach ($name in @('Get-CimClass','Get-NetFirewallProfile')) {
    if ((Get-Command -Name $name).CommandType -ne 'Function') {
        throw 'Synthetic command shadow missing; do not run wrapper'
    }
}
foreach ($case in @('throws','empty')) {
    $script:classCalls=0; $script:profileCalls=0; $script:classCorrect=$false; $script:mode=$case
    $result=@(
""" + firewall._READ_PS + r"""
    )
    if ($script:classCalls -ne 1 -or -not $script:classCorrect -or $script:profileCalls -ne 0 -or
        $result.Count -ne 1 -or $result[0] -cne '{"state":"metadata"}') {
        throw 'Metadata guard did not stop before profile read'
    }
}
'OK'
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK"


def test_bilingual_output_preserves_not_configured_and_read_only_limits():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            value=firewall.validate_result(complete_payload())
            lines=firewall.display_lines(value)
            assert lines[0]==i18n.t("firewall_profile.result")
            assert lines[1]==i18n.t("firewall_profile.counts",total=3,invalid=0)
            assert lines[2]==i18n.t("firewall_profile.row",profile=i18n.t("firewall_profile.domain"),count=1,
                                   inbound=i18n.t("firewall_profile.value_true"),local=i18n.t("firewall_profile.value_false"),
                                   outbound=i18n.t("firewall_profile.value_not_configured"))
            assert i18n.t("firewall_profile.value_not_configured")!=i18n.t("firewall_profile.value_false")
            assert lines[-2]==i18n.t("firewall_profile.explain")
            assert ("不要为排障关闭防火墙" if lang=="zh" else "do not disable the firewall to troubleshoot") in lines[-1]
            for key in ("metadata","unavailable","malformed","capped"):
                assert firewall.display_lines(firewall.FirewallPolicySnapshot(key))==[i18n.t("firewall_profile."+key),i18n.t("firewall_profile.caution")]
    finally:
        i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_firewall_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._firewall_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("firewall_profile.details")
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_firewall_policy()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_firewall_details.click()
    assert seen==[True] and page._firewall_dialog is None and not errors,errors


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["firewall-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.firewall_policy_requested);stops=QSignalSpy(page.firewall_policy_stop_requested)
        assert reads.count()==0 and not page.btn_firewall_details.isEnabled()
        page.btn_firewall_policy.click();assert reads.count()==1
        owner=object();assert page.begin_firewall_policy(owner)
        assert not page.btn_firewall_policy.isEnabled() and page.btn_firewall_stop.isEnabled()
        page.finish_firewall_policy(object(),firewall.validate_result(complete_payload()))
        assert page._firewall_policy is None
        page.finish_firewall_policy(owner,firewall.validate_result(payload(1,domain=row(1,"true"))))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.firewall_policy_status.text()==i18n.t("firewall_profile.partial")
            _inspect_dialog(page,"\n".join(firewall.display_lines(firewall.validate_result(payload(1,domain=row(1,"true"))))))
            assert reads.count()==1
        owner=object();assert page.begin_firewall_policy(owner)
        assert page._firewall_policy is None and not page.btn_firewall_details.isEnabled()
        page.btn_firewall_stop.click();assert stops.count()==1
        page.stop_firewall_policy(owner);page.finish_firewall_policy(owner,firewall.validate_result(complete_payload()))
        assert page._firewall_policy is None and page.firewall_policy_status.text()==i18n.t("firewall_profile.cancelled")
        for lang in ("zh", "en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in (
                (firewall.validate_result(payload()),"empty"),
                (firewall.FirewallPolicySnapshot("capped"),"capped"),
                (firewall.validate_result(payload(2,invalid=2)),"unknown"),
                (firewall.FirewallPolicySnapshot("metadata"),"metadata"),
                (firewall.FirewallPolicySnapshot("malformed"),"malformed"),
                (firewall.FirewallPolicySnapshot(),"unavailable"),
            ):
                owner=object();assert page.begin_firewall_policy(owner)
                page.finish_firewall_policy(owner,value)
                assert page.firewall_policy_status.text()==i18n.t("firewall_profile."+key)
                _inspect_dialog(page,"\n".join(firewall.display_lines(value)),clear=True)
                assert not page.btn_firewall_details.isEnabled() and page._firewall_policy is None
                assert reads.count()==1
        page.finish_firewall_policy(owner,firewall.validate_result(complete_payload()))
        assert page._firewall_policy is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_firewall_policy.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_firewall_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_firewall_policy=lambda *a,**k:mw.MainWindow._finish_firewall_policy(w,*a,**k)
    mw.MainWindow._on_firewall_policy_requested(w)
    page.begin_firewall_policy.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_firewall_policy_requested(w)
    owner=w._firewall_owner
    runner.run.assert_called_once_with(mw.read_owned_firewall_policy,owner=owner)
    mw.MainWindow._on_firewall_policy_stop_requested(w)
    page.stop_firewall_policy.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,firewall.FirewallPolicyReadResult(object(),firewall.validate_result(complete_payload())))
    page.finish_firewall_policy.assert_called_once_with(owner,firewall.FirewallPolicySnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_firewall_policy_requested(w)
    assert w._firewall_owner is None and w._pending_kind==""
    assert page.finish_firewall_policy.call_args.args[1]==firewall.FirewallPolicySnapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["firewall-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=firewall.validate_result(complete_payload())
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return firewall.FirewallPolicyReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_firewall_policy",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_firewall_policy.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._firewall_policy==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.firewall_policy_hint,page.btn_firewall_policy,page.btn_firewall_stop,
                            page.btn_firewall_details,page.btn_firewall_clear,page.firewall_policy_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(firewall.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_firewall_policy.click();assert entered.wait(5)
        page.btn_firewall_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._firewall_policy is None
        entered.clear();release.clear();page.btn_firewall_policy.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._firewall_policy is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
