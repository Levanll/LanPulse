"""Synthetic DNS Client service observations; never query a real service."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, dns_client_service as svc


def snap(state="observed", service_state=None, start_mode=None):
    return svc.DnsClientServiceSnapshot(state,service_state,start_mode)


def payload(service_state="running",start_mode="auto"):
    return {"state":"observed","service_state":service_state,"start_mode":start_mode}


def test_closed_service_fields_are_independent():
    for status in svc._SERVICE_STATES:
        for mode in svc._START_MODES:
            value=svc.validate_result(payload(status,mode))
            assert value==snap("observed",status,mode) and svc.valid_result(value)
            expected="unknown" if status==mode=="unknown" else "partial" if "unknown" in (status,mode) else "result"
            assert svc.status_key(value)==expected
    for key in ("unavailable","malformed"):
        assert svc.validate_result({"state":key})==snap(key)
    for raw in (None,[],True,{},{"state":"observed"}, {"state":"unavailable","service_state":"running"},
                {"state":"malformed","start_mode":"auto"},{**payload(),"Name":"PRIVATE"},
                {**payload(),"ProcessId":22},{**payload(),"PathName":"PRIVATE"}):
        assert svc.validate_result(raw)==snap("malformed")
    for field in ("service_state","start_mode"):
        for bad in (False,1,1.0,None,[],{}, "Running","Auto","Boot","PRIVATE"):
            assert svc.validate_result({**payload(),field:bad})==snap("malformed")
    for value in (None,snap("unavailable","running",None),snap("malformed",None,"auto"),snap("observed",True,"auto"),
                  snap("observed","running",False),SimpleNamespace(state="observed",service_state="running",start_mode="auto")):
        assert not svc.valid_result(value) and svc.status_key(value)=="malformed"


def test_fixed_bounded_service_process_and_closed_output(monkeypatch):
    run=Mock(return_value=(0,json.dumps(payload())))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert svc.read_owned_dns_client_service(owner=owner)==svc.DnsClientServiceReadResult(owner,snap("observed","running","auto"))
    run.assert_called_once_with(svc._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-CimInstance -Namespace 'root/cimv2' -ClassName 'Win32_Service' -Filter \"Name='Dnscache'\" -Property Name,State,StartMode -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2")==1
    for forbidden in ("Get-Service","Start-Service","Stop-Service","Restart-Service","Set-Service",
                      "Invoke-CimMethod","Set-CimInstance","Get-DnsClientCache","Clear-DnsClientCache",
                      "Resolve-DnsName","nslookup","ipconfig","ProcessId","PathName","StartName","DisplayName",
                      "CimSession","ComputerName","Credential","RunAs","Start-Process","Test-NetConnection"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE");assert svc.read_dns_client_service()==snap("unavailable")
    for data in (None,"","PRIVATE","x"*257,'{"state":"observed","service_state":"running","service_state":"paused","start_mode":"auto"}',
                 '{"state":"unavailable","state":"malformed"}',json.dumps({**payload(),"Name":"PRIVATE"}), '{"state":"observed"} trailing'):
        run.return_value=(0,data);assert svc.read_dns_client_service()==snap("malformed")
    run.return_value=(0,json.dumps({"state":"unavailable"}))
    assert svc.read_dns_client_service()==snap("unavailable")
    run.side_effect=RuntimeError("PRIVATE")
    assert svc.read_dns_client_service()==snap("unavailable")
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert svc.read_dns_client_service()==snap("unavailable");run.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_synthetic_dns_client_rows_and_shadow_wrapper():
    payload64=base64.b64encode((pw._PS_PREFIX+svc._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    stub=r"""
$ErrorActionPreference='Stop'
function New-DnsClientRow {
    param($Class='Win32_Service',$Namespace='root/cimv2',$Name='Dnscache',$State='Running',$StartMode='Auto',
          $BadField='',$MissingField='')
    $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $fields=@(@('Name',$Name),@('State',$State),@('StartMode',$StartMode))
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    foreach($field in $fields){
        if($field[0] -ceq $MissingField){continue}
        if($field[0] -ceq $BadField){
            [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint32]4,'UInt32',$f))
        }else{
            [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],'String',$f))
        }
    }
    [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('StartName','PRIVATE','String',$f))
    [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('PathName','PRIVATE','String',$f))
    $row
}
function Get-CimInstance {
    [CmdletBinding()]param([string]$Namespace,[string]$ClassName,[string]$Filter,[string[]]$Property)
    $script:calls++
    if($Namespace -cne 'root/cimv2' -or $ClassName -cne 'Win32_Service' -or $Filter -cne "Name='Dnscache'" -or
       ($Property -join ',') -cne 'Name,State,StartMode' -or $PSBoundParameters['ErrorAction'] -ne 'Stop'){
        throw 'Wrong wrapper arguments'
    }
    if($script:mode -eq 'throw'){throw 'PRIVATE'}
    if($script:mode -eq 'zero'){return}
    if($script:mode -eq 'multiple'){1..3|ForEach-Object {New-DnsClientRow};return}
    if($script:mode -eq 'identity'){return (New-DnsClientRow -Name 'Other')}
    if($script:mode -eq 'partial'){return (New-DnsClientRow -BadField 'StartMode')}
    if($script:mode -eq 'disabled'){return (New-DnsClientRow -State 'Stopped' -StartMode 'Disabled')}
    New-DnsClientRow -Name 'DNSCACHE'
}
if((Get-Command -Name 'Get-CimInstance').CommandType -ne 'Function'){throw 'Missing test stub'}
$script:calls=0
"""
    fixture=stub+svc._PROJECT_PS+r"""
$known=@{'Stopped'='stopped';'Start Pending'='start_pending';'Stop Pending'='stop_pending';'Running'='running';
         'Continue Pending'='continue_pending';'Pause Pending'='pause_pending';'Paused'='paused';'Unknown'='unknown'}
$modes=@{'Auto'='auto';'Manual'='manual';'Disabled'='disabled'}
foreach($state in $known.Keys){
    foreach($mode in $modes.Keys){
        $p=Project-DnsClientService @((New-DnsClientRow -State $state -StartMode $mode))
        if($p.state -cne 'observed' -or $p.service_state -cne $known[$state] -or $p.start_mode -cne $modes[$mode]){throw 'Enum mismatch'}
    }
}
foreach($row in @((New-DnsClientRow -BadField 'State'),(New-DnsClientRow -MissingField 'State'),
                 (New-DnsClientRow -State 'PRIVATE'),(New-DnsClientRow -State 'running'),(New-DnsClientRow -State ('Running'+[char]10)))){
    $p=Project-DnsClientService @($row)
    if($p.service_state -cne 'unknown' -or $p.start_mode -cne 'auto'){throw 'State contaminated mode'}
}
foreach($row in @((New-DnsClientRow -BadField 'StartMode'),(New-DnsClientRow -MissingField 'StartMode'),
                 (New-DnsClientRow -StartMode 'Boot'),(New-DnsClientRow -StartMode 'System'),
                 (New-DnsClientRow -StartMode 'auto'),(New-DnsClientRow -StartMode 'PRIVATE'))){
    $p=Project-DnsClientService @($row)
    if($p.service_state -cne 'running' -or $p.start_mode -cne 'unknown'){throw 'Mode contaminated state'}
}
$p=Project-DnsClientService @((New-DnsClientRow -State 'Unknown' -StartMode 'PRIVATE'))
if($p.state -cne 'observed' -or $p.service_state -cne 'unknown' -or $p.start_mode -cne 'unknown'){throw 'Both unknown mismatch'}
foreach($row in @((New-DnsClientRow -Class 'Win32_Other'),(New-DnsClientRow -Namespace 'root/Other'),
                 (New-DnsClientRow -Name 'Dnscache '),(New-DnsClientRow -Name 'Other'),(New-DnsClientRow -BadField 'Name'),
                 (New-DnsClientRow -MissingField 'Name'),[pscustomobject]@{Name='Dnscache';State='Running'})){
    $p=Project-DnsClientService @($row)
    if($p.state -cne 'malformed' -or @($p.PSObject.Properties).Count -ne 1){throw 'Malformed identity accepted'}
}
$p=Project-DnsClientService @()
if($p.state -cne 'unavailable' -or @($p.PSObject.Properties).Count -ne 1){throw 'Empty service accepted'}
$p=Project-DnsClientService @((New-DnsClientRow),(New-DnsClientRow))
if($p.state -cne 'unavailable' -or @($p.PSObject.Properties).Count -ne 1){throw 'Ambiguous service accepted'}
$p=Project-DnsClientService @((New-DnsClientRow -Name 'DNSCACHE'))
if($script:calls -ne 0){throw 'Pure projection queried the provider'}
$p|ConvertTo-Json -Compress
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",fixture],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and not result.stderr.strip() and "PRIVATE" not in result.stdout
    assert json.loads(result.stdout)==payload()
    for mode,expected in (("one",payload()),("zero",{"state":"unavailable"}),("multiple",{"state":"unavailable"}),
                          ("identity",{"state":"malformed"}),("partial",payload("running","unknown")),
                          ("disabled",payload("stopped","disabled"))):
        wrapper=stub+"$script:mode='"+mode+"'\n$result=@(\n"+svc._READ_PS+r"""
)
if($script:calls -ne 1 -or $result.Count -ne 1){throw 'Wrapper call mismatch'}
$result[0]
"""
        result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=15)
        assert result.returncode==0 and not result.stderr.strip() and "PRIVATE" not in result.stdout
        assert json.loads(result.stdout)==expected
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",stub+"$script:mode='throw'\n"+svc._READ_PS],capture_output=True,text=True,timeout=15)
    assert result.returncode==1 and not result.stdout.strip() and not result.stderr.strip()


def test_bilingual_dns_client_independent_fields_and_caution():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for status in svc._SERVICE_STATES:
                for mode in svc._START_MODES:
                    value=snap("observed",status,mode)
                    lines=svc.display_lines(value)
                    assert lines==[i18n.t("dns_client_service."+svc.status_key(value)),
                                   i18n.t("dns_client_service.status_row",state=i18n.t("dns_client_service.status."+status)),
                                   i18n.t("dns_client_service.mode_row",mode=i18n.t("dns_client_service.mode."+mode)),
                                   i18n.t("dns_client_service.caution")]
                    assert all("⟦" not in line and "PRIVATE" not in line for line in lines)
            for key in ("unavailable","malformed"):
                assert svc.display_lines(snap(key))==[i18n.t("dns_client_service."+key),i18n.t("dns_client_service.caution")]
            warning=svc.display_lines(snap("observed","stopped","disabled"))[-1]
            fragments=("并不证明 DNS 解析正常","不一定代表所有 DNS 解析失败","禁用可能影响依赖","不检查延迟启动","没有域名查询、缓存读取或清理") if lang=="zh" else (
                "does not establish working DNS resolution","does not necessarily mean all name resolution fails","disabling can affect dependent","Delayed start, trigger start","No DNS query, cache read or flush")
            assert all(fragment in warning for fragment in fragments)
    finally:i18n.set_language(old)

def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_dns_client_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._dns_client_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("dns_client_service.details")
            guidance = (("并不证明 DNS 解析正常","不一定代表所有 DNS 解析失败","不检查延迟启动","没有域名查询")
                        if i18n.get_language()=="zh" else
                        ("does not establish working DNS resolution","does not necessarily mean all name resolution fails","Delayed start, trigger start","No DNS query"))
            assert all(fragment in view.toPlainText() for fragment in guidance)
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:
                page.clear_dns_client_service()
                assert not dialog.isVisible()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_dns_client_details.click()
    assert seen==[True] and page._dns_client_dialog is None and not errors,errors


def test_qt_dns_client_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["dns-client-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.dns_client_service_requested);stops=QSignalSpy(page.dns_client_service_stop_requested)
        assert reads.count()==0 and not page.btn_dns_client_details.isEnabled()
        page.btn_dns_client_service.click();assert reads.count()==1
        owner=object();assert page.begin_dns_client_service(owner)
        assert not page.btn_dns_client_service.isEnabled() and page.btn_dns_client_stop.isEnabled()
        page.finish_dns_client_service(object(),snap("observed","running","auto"))
        assert page._dns_client_service is None
        partial=snap("observed","unknown","disabled")
        page.finish_dns_client_service(owner,partial)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.dns_client_service_status.text()==i18n.t("dns_client_service.partial")
            _inspect_dialog(page,"\n".join(svc.display_lines(partial)))
            assert reads.count()==1
        owner=object();assert page.begin_dns_client_service(owner)
        assert page._dns_client_service is None and not page.btn_dns_client_details.isEnabled()
        page.btn_dns_client_stop.click();assert stops.count()==1
        page.stop_dns_client_service(owner);page.finish_dns_client_service(owner,snap("observed","running","auto"))
        assert page._dns_client_service is None and page.dns_client_service_status.text()==i18n.t("dns_client_service.cancelled")
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in ((snap("unavailable"),"unavailable"),(snap("malformed"),"malformed"),
                              (snap("observed","running","auto"),"result"),(snap("observed","stopped","disabled"),"result"),
                              (snap("observed","paused","unknown"),"partial"),(partial,"partial"),
                              (snap("observed","unknown","unknown"),"unknown")):
                owner=object();assert page.begin_dns_client_service(owner)
                page.finish_dns_client_service(owner,value)
                assert page.dns_client_service_status.text()==i18n.t("dns_client_service."+key)
                _inspect_dialog(page,"\n".join(svc.display_lines(value)),clear=True)
                assert not page.btn_dns_client_details.isEnabled() and page._dns_client_service is None
                assert reads.count()==1
        page.finish_dns_client_service(owner,snap("observed","running","auto"))
        assert page._dns_client_service is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_dns_client_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_dns_client_service.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_dns_client_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_dns_client_service=lambda *a,**k:mw.MainWindow._finish_dns_client_service(w,*a,**k)
    mw.MainWindow._on_dns_client_service_requested(w)
    page.begin_dns_client_service.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_dns_client_service_requested(w)
    owner=w._dns_client_owner
    runner.run.assert_called_once_with(mw.read_owned_dns_client_service,owner=owner)
    mw.MainWindow._on_dns_client_service_stop_requested(w)
    page.stop_dns_client_service.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,svc.DnsClientServiceReadResult(object(),snap("observed","stopped","disabled")))
    page.finish_dns_client_service.assert_called_once_with(owner,svc.DnsClientServiceSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_dns_client_service_requested(w)
    assert w._dns_client_owner is None and w._pending_kind==""
    assert page.finish_dns_client_service.call_args.args[1]==svc.DnsClientServiceSnapshot()


def test_actual_dns_client_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["dns-client-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(pw,"flush_dns_cache"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=snap("unavailable")
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return svc.DnsClientServiceReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_dns_client_service",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_dns_client_service.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._dns_client_service==expected and finished.count()==1
        scroll=page._scenario_scroll
        base_font=QFont(page.font())
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate()
            window.resize(1440,900);app.processEvents()
            font=QFont(base_font)
            if font.pointSizeF()>0: font.setPointSizeF(font.pointSizeF()+2)
            else: font.setPixelSize(max(12,font.pixelSize()+2))
            page.setFont(font)
            window.resize(1080,700);app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.dns_client_service_hint,page.btn_dns_client_service,page.btn_dns_client_stop,
                            page.btn_dns_client_details,page.btn_dns_client_clear,page.dns_client_service_status):
                assert control.isVisible()
                assert control.width()<=scroll.viewport().width() and control.height()<=scroll.viewport().height()
                # Keep horizontal alignment at the left scroll origin. For
                # vertical positioning use the actual widget center in viewport
                # coordinates, not ensureVisible's inclusive-edge rounding.
                viewport=scroll.viewport()
                top=control.mapTo(viewport,QPoint(0,0))
                bottom=control.mapTo(viewport,QPoint(control.width()-1,control.height()-1))
                assert 0<=top.x()<=bottom.x()<viewport.width()
                if top.y()<0 or bottom.y()>=viewport.height():
                    bar=scroll.verticalScrollBar()
                    before=bar.value()
                    center=control.mapTo(viewport,control.rect().center())
                    target=max(bar.minimum(),min(bar.maximum(),before+center.y()-viewport.rect().center().y()))
                    assert target!=before, (lang,control.objectName(),top,bottom,viewport.rect())
                    bar.setValue(target)
                    app.processEvents()
                    assert bar.value()!=before
                # Layout may have updated during scrolling; remeasure both
                # actual inclusive corners and retain the strict full-fit oracle.
                top=control.mapTo(viewport,QPoint(0,0))
                bottom=control.mapTo(viewport,QPoint(control.width()-1,control.height()-1))
                assert scroll.horizontalScrollBar().value()==0
                assert control.width()<=viewport.width() and control.height()<=viewport.height()
                assert viewport.rect().contains(top), (lang,control.objectName(),top,viewport.rect())
                assert viewport.rect().contains(bottom), (lang,control.objectName(),bottom,viewport.rect())
                if control in (page.dns_client_service_hint,page.dns_client_service_status):
                    assert control.wordWrap()
                    assert control.textFormat()==Qt.TextFormat.PlainText
                    required=control.heightForWidth(control.width())
                    assert required>0
                    assert control.height()>=required, (lang, "hint" if control is page.dns_client_service_hint else "status",
                                                        control.width(),control.height(),required,control.font().pointSizeF())
            _inspect_dialog(page,"\n".join(svc.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);page.setFont(base_font);app.processEvents()
        page.btn_dns_client_service.click();assert entered.wait(5)
        page.btn_dns_client_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._dns_client_service is None
        entered.clear();release.clear();page.btn_dns_client_service.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._dns_client_service is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
