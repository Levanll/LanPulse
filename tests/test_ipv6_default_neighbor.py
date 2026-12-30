"""Synthetic local IPv6 next-hop cache tests; no live route or neighbor reads."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, ipv6_default_neighbor as ndp


def snap(state):
    return ndp.NeighborSnapshot(state)


def payload(state):
    return {"state": state}


def test_closed_neighbor_state_only():
    for key in ndp._STATES - {"unavailable"}:
        value=ndp.validate_result(payload(key))
        assert value==snap(key) and ndp.valid_result(value) and ndp.status_key(value)==key
    for raw in (None,[],True,{},payload("unavailable"),payload("candidate"),payload("7"),
                payload(7),payload(False),payload(None),payload(["reachable"]),payload("Reachable"),
                {**payload("reachable"),"index":12},{**payload("reachable"),"IPAddress":"PRIVATE"},
                {**payload("reachable"),"LinkLayerAddress":"PRIVATE"}):
        assert ndp.validate_result(raw)==snap("malformed")
    for invalid in (None, snap(True), snap(5), snap("candidate"), SimpleNamespace(state="reachable")):
        assert not ndp.valid_result(invalid) and ndp.status_key(invalid)=="malformed"


def test_bounded_process_fixed_output_and_no_raw_leak(monkeypatch):
    run=Mock(return_value=(0,json.dumps(payload("reachable"))))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert ndp.read_owned_default_neighbor(owner=owner)==ndp.NeighborReadResult(owner,snap("reachable"))
    run.assert_called_once_with(ndp._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-NetRoute -AddressFamily IPv6 -DestinationPrefix '::/0' -PolicyStore ActiveStore -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2")==1
    assert script.count("Get-NetNeighbor -AddressFamily IPv6 -PolicyStore ActiveStore -InterfaceIndex $candidate.index -IPAddress ($candidate.address.ToString()) -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null | Select-Object -First 2")==1
    for forbidden in ("Set-NetRoute","New-NetRoute","Remove-NetRoute","Set-NetNeighbor","New-NetNeighbor",
                      "Remove-NetNeighbor","Find-NetRoute","Test-NetConnection","Test-Connection",
                      "Get-CimInstance","Invoke-CimMethod","CimSession","ComputerName","IncludeAllCompartments",
                      "LinkLayerAddress","InterfaceAlias","MACAddress","Write-Error","Write-Host",
                      "Resolve-DnsName","RunAs","Credential","Start-Process"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE");assert ndp.read_default_neighbor()==snap("unavailable")
    for text in (None,"","PRIVATE","x"*129,'{"state":"stale","state":"reachable"}',
                 '{"state":"reachable","extra":"PRIVATE"}','{"state":NaN}',
                 '{"state":"reachable"} trailing','["reachable"]'):
        run.return_value=(0,text);assert ndp.read_default_neighbor()==snap("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert ndp.read_default_neighbor()==snap("unavailable")
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert ndp.read_default_neighbor()==snap("unavailable");run.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_synthetic_neighbor_projection_and_shadow_wrapper():
    payload64=base64.b64encode((pw._PS_PREFIX+ndp._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    stub=r"""
$ErrorActionPreference='Stop'
function New-NeighborRow {
    param($Class='MSFT_NetNeighbor',$Namespace='root/StandardCimv2',$Family=23,$Store=1,$Index=12,
          $Address='fe80::1234',$Prefix='::/0',$State=5,$BadField='',$MissingField='')
    $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $fields=@(
        @('AddressFamily',[uint16]$Family,'UInt16'),
        @('Store',[byte]$Store,'UInt8'),
        @('InterfaceIndex',[uint32]$Index,'UInt32')
    )
    if($Class -ceq 'MSFT_NetRoute'){
        $fields+=@(@('DestinationPrefix',[string]$Prefix,'String'),@('NextHop',[string]$Address,'String'))
    }else{
        $fields+=@(@('IPAddress',[string]$Address,'String'),@('State',[byte]$State,'UInt8'))
    }
    foreach($field in $fields){
        if($field[0] -ceq $MissingField){continue}
        $f=[Microsoft.Management.Infrastructure.CimFlags]::None
        if($field[0] -ceq $BadField){
            if($field[2] -ceq 'String'){
                [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint16]23,'UInt16',$f))
            }else{
                [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1].ToString(),'String',$f))
            }
        }else{
            [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],$field[2],$f))
        }
    }
    [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceAlias','PRIVATE','String',[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LinkLayerAddress','PRIVATE','String',[Microsoft.Management.Infrastructure.CimFlags]::None))
    $row
}
function Get-NetRoute {
    [CmdletBinding()]param([string]$AddressFamily,[string]$DestinationPrefix,[string]$PolicyStore)
    $script:routeCalls++
    if($AddressFamily -cne 'IPv6' -or $DestinationPrefix -cne '::/0' -or $PolicyStore -cne 'ActiveStore' -or
       $PSBoundParameters['ErrorAction'] -ne 'Stop'){throw 'Wrong wrapper arguments'}
    if($script:mode -eq 'route_throw'){throw 'PRIVATE'}
    if($script:mode -eq 'route_empty'){return}
    if($script:mode -eq 'route_multiple'){1..3|ForEach-Object {New-NeighborRow -Class 'MSFT_NetRoute'};return}
    if($script:mode -eq 'on_link'){return (New-NeighborRow -Class 'MSFT_NetRoute' -Address '::')}
    if($script:mode -eq 'outside_scope'){return (New-NeighborRow -Class 'MSFT_NetRoute' -Address '2001:db8::1')}
    if($script:mode -eq 'bad_route'){return (New-NeighborRow -Class 'MSFT_NetRoute' -Index 0)}
    New-NeighborRow -Class 'MSFT_NetRoute' -Address 'FE80:0:0:0:0:0:0:1234'
}
function Get-NetNeighbor {
    [CmdletBinding()]param([string]$AddressFamily,[string]$PolicyStore,[uint32]$InterfaceIndex,[string]$IPAddress)
    $script:neighborCalls++
    if($AddressFamily -cne 'IPv6' -or $PolicyStore -cne 'ActiveStore' -or $InterfaceIndex -ne 12 -or
       $IPAddress -cne 'fe80::1234' -or $PSBoundParameters['ErrorAction'] -ne 'Stop'){throw 'Wrong wrapper arguments'}
    if($script:mode -eq 'neighbor_throw'){throw 'PRIVATE'}
    if($script:mode -eq 'neighbor_empty'){return}
    if($script:mode -eq 'neighbor_multiple'){1..3|ForEach-Object {New-NeighborRow};return}
    if($script:mode -eq 'bad_neighbor'){return (New-NeighborRow -Address 'fe80::4321')}
    New-NeighborRow -State 4
}
foreach($name in @('Get-NetRoute','Get-NetNeighbor')){
    if((Get-Command -Name $name).CommandType -ne 'Function'){throw 'Missing test stub'}
}
$script:routeCalls=0;$script:neighborCalls=0
"""
    fixture=stub+ndp._PROJECT_PS+r"""
function Assert-BadRoute($row){
    $bad=$false
    try {$null=Select-DefaultNeighbor @($row)}catch{$bad=$true}
    if(-not $bad){throw 'Malformed route accepted'}
}
function Assert-BadNeighbor($row,$candidate){
    $bad=$false
    try {$null=Project-DefaultNeighbor @($row) $candidate}catch{$bad=$true}
    if(-not $bad){throw 'Malformed neighbor accepted'}
}
$r=New-NeighborRow -Class 'MSFT_NetRoute' -Address 'FE80:0:0:0:0:0:0:1234'
$c=Select-DefaultNeighbor @($r)
if($c.state -cne 'candidate' -or $c.index -ne 12 -or $c.address.ToString() -cne 'fe80::1234'){throw 'Route identity mismatch'}
if((Select-DefaultNeighbor @()).state -cne 'route_empty' -or
   (Select-DefaultNeighbor @($r,$r)).state -cne 'route_multiple' -or
   (Select-DefaultNeighbor @((New-NeighborRow -Class 'MSFT_NetRoute' -Address '::'))).state -cne 'on_link' -or
   (Select-DefaultNeighbor @((New-NeighborRow -Class 'MSFT_NetRoute' -Address '2001:db8::1'))).state -cne 'outside_scope'){throw 'Route state mismatch'}
foreach($field in @('AddressFamily','Store','InterfaceIndex','DestinationPrefix','NextHop')){
    Assert-BadRoute (New-NeighborRow -Class 'MSFT_NetRoute' -BadField $field)
    Assert-BadRoute (New-NeighborRow -Class 'MSFT_NetRoute' -MissingField $field)
}
foreach($row in @((New-NeighborRow -Class 'MSFT_NetRoute' -Namespace 'root/Other'),
                 (New-NeighborRow),(New-NeighborRow -Class 'MSFT_NetRoute' -Family 2),
                 (New-NeighborRow -Class 'MSFT_NetRoute' -Store 0),
                 (New-NeighborRow -Class 'MSFT_NetRoute' -Index 0),
                 (New-NeighborRow -Class 'MSFT_NetRoute' -Prefix 'fe80::/64'),
                 [pscustomobject]@{DestinationPrefix='::/0'})){Assert-BadRoute $row}
foreach($address in @('fe80::1234%12','fe80::1234 ','fe80::g','::ffff:c000:0201','::ffff:192.0.2.1','192.0.2.1',('fe80::1234'+[char]10),'[fe80::1234]')){
    Assert-BadRoute (New-NeighborRow -Class 'MSFT_NetRoute' -Address $address)
}
$states=@('unreachable','incomplete','probe','delay','stale','reachable','permanent')
for($i=0;$i -lt $states.Count;$i++){
    $v=Project-DefaultNeighbor @((New-NeighborRow -State $i)) $c
    if($v -cne $states[$i]){throw 'State enum mismatch'}
}
if((Project-DefaultNeighbor @() $c) -cne 'neighbor_empty' -or
   (Project-DefaultNeighbor @((New-NeighborRow),(New-NeighborRow)) $c) -cne 'neighbor_multiple'){throw 'Neighbor uniqueness mismatch'}
foreach($field in @('AddressFamily','Store','InterfaceIndex','IPAddress','State')){
    Assert-BadNeighbor (New-NeighborRow -BadField $field) $c
    Assert-BadNeighbor (New-NeighborRow -MissingField $field) $c
}
foreach($row in @((New-NeighborRow -Namespace 'root/Other'),$r,(New-NeighborRow -Family 2),
                 (New-NeighborRow -Store 0),(New-NeighborRow -Index 13),
                 (New-NeighborRow -Address 'fe80::4321'),(New-NeighborRow -Address 'fe80::1234%12'),
                 (New-NeighborRow -State 7),(New-NeighborRow -State 255),[pscustomobject]@{State=5})){
    Assert-BadNeighbor $row $c
}
if($script:routeCalls -ne 0 -or $script:neighborCalls -ne 0){throw 'Pure projector queried provider'}
[pscustomobject]@{state='reachable'}|ConvertTo-Json -Compress
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",fixture],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and not result.stderr.strip() and "PRIVATE" not in result.stdout
    assert ndp.validate_result(json.loads(result.stdout))==snap("reachable")
    for mode,key,calls in (("one","stale",1),("route_empty","route_empty",0),
                           ("route_multiple","route_multiple",0),("on_link","on_link",0),
                           ("outside_scope","outside_scope",0),("bad_route","malformed",0),
                           ("neighbor_empty","neighbor_empty",1),("neighbor_multiple","neighbor_multiple",1),
                           ("bad_neighbor","malformed",1)):
        wrapper=stub+"$script:mode='"+mode+"'\n$result=@(\n"+ndp._READ_PS+f"""
)
if($script:routeCalls -ne 1 -or $script:neighborCalls -ne {calls} -or $result.Count -ne 1){{throw 'Wrapper call mismatch'}}
$result[0]
"""
        result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=15)
        assert result.returncode==0 and not result.stderr.strip() and "PRIVATE" not in result.stdout
        assert json.loads(result.stdout)==payload(key)
    for mode in ("route_throw","neighbor_throw"):
        result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",stub+"$script:mode='"+mode+"'\n"+ndp._READ_PS],capture_output=True,text=True,timeout=15)
        assert result.returncode==1 and not result.stdout.strip() and not result.stderr.strip()


def test_bilingual_neighbor_state_caution():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for key in ndp._STATES:
                lines=ndp.display_lines(snap(key))
                assert lines==[i18n.t("default_neighbor."+key),i18n.t("default_neighbor.caution")]
                assert all("⟦" not in line and "PRIVATE" not in line for line in lines)
            assert len({ndp.display_lines(snap(k))[0] for k in ndp._STATES})==len(ndp._STATES)
            warning=ndp.display_lines(snap("reachable"))[1]
            fragments=("不是原子快照","未返回记录并不代表断网","Stale 可为正常","近期记录","静态配置","不主动探测","不清空缓存") if lang=="zh" else (
                "not an atomic snapshot","does not establish an outage","Stale may be normal","recent record","static configuration","No active probe","cache clearing")
            assert all(fragment in warning for fragment in fragments)
    finally:i18n.set_language(old)

def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_neighbor_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._neighbor_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("default_neighbor.details")
            guidance = (("不是原子快照","未返回记录并不代表断网","不主动探测","不清空缓存")
                        if i18n.get_language()=="zh" else
                        ("not an atomic snapshot","does not establish an outage","No active probe","cache clearing"))
            assert all(fragment in view.toPlainText() for fragment in guidance)
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:
                page.clear_default_neighbor()
                assert not dialog.isVisible()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_neighbor_details.click()
    assert seen==[True] and page._neighbor_dialog is None and not errors,errors


def test_qt_neighbor_explicit_read_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["neighbor-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.default_neighbor_requested);stops=QSignalSpy(page.default_neighbor_stop_requested)
        assert reads.count()==0 and not page.btn_neighbor_details.isEnabled()
        page.btn_default_neighbor.click();assert reads.count()==1
        owner=object();assert page.begin_default_neighbor(owner)
        assert not page.btn_default_neighbor.isEnabled() and page.btn_neighbor_stop.isEnabled()
        page.finish_default_neighbor(object(),snap("reachable"))
        assert page._default_neighbor is None
        page.finish_default_neighbor(owner,snap("stale"))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.default_neighbor_status.text()==i18n.t("default_neighbor.stale")
            _inspect_dialog(page,"\n".join(ndp.display_lines(snap("stale"))))
            assert reads.count()==1
        owner=object();assert page.begin_default_neighbor(owner)
        assert page._default_neighbor is None and not page.btn_neighbor_details.isEnabled()
        page.btn_neighbor_stop.click();assert stops.count()==1
        page.stop_default_neighbor(owner);page.finish_default_neighbor(owner,snap("reachable"))
        assert page._default_neighbor is None and page.default_neighbor_status.text()==i18n.t("default_neighbor.cancelled")
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate()
            for key in sorted(ndp._STATES):
                value=snap(key)
                owner=object();assert page.begin_default_neighbor(owner)
                page.finish_default_neighbor(owner,value)
                assert page.default_neighbor_status.text()==i18n.t("default_neighbor."+key)
                _inspect_dialog(page,"\n".join(ndp.display_lines(value)),clear=True)
                assert not page.btn_neighbor_details.isEnabled() and page._default_neighbor is None
                assert reads.count()==1
        page.finish_default_neighbor(owner,snap("reachable"))
        assert page._default_neighbor is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_neighbor_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_default_neighbor.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_neighbor_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_default_neighbor=lambda *a,**k:mw.MainWindow._finish_default_neighbor(w,*a,**k)
    mw.MainWindow._on_default_neighbor_requested(w)
    page.begin_default_neighbor.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_default_neighbor_requested(w)
    owner=w._neighbor_owner
    runner.run.assert_called_once_with(mw.read_owned_default_neighbor,owner=owner)
    mw.MainWindow._on_default_neighbor_stop_requested(w)
    page.stop_default_neighbor.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,ndp.NeighborReadResult(object(),snap("stale")))
    page.finish_default_neighbor.assert_called_once_with(owner,ndp.NeighborSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_default_neighbor_requested(w)
    assert w._neighbor_owner is None and w._pending_kind==""
    assert page.finish_default_neighbor.call_args.args[1]==ndp.NeighborSnapshot()


def test_actual_neighbor_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["neighbor-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=snap("outside_scope")
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return ndp.NeighborReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_default_neighbor",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_default_neighbor.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._default_neighbor==expected and finished.count()==1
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
            for control in (page.default_neighbor_hint,page.btn_default_neighbor,page.btn_neighbor_stop,
                            page.btn_neighbor_details,page.btn_neighbor_clear,page.default_neighbor_status):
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
                if control in (page.default_neighbor_hint,page.default_neighbor_status):
                    assert control.wordWrap()
                    assert control.textFormat()==Qt.TextFormat.PlainText
                    required=control.heightForWidth(control.width())
                    assert required>0
                    assert control.height()>=required, (lang, "hint" if control is page.default_neighbor_hint else "status",
                                                        control.width(),control.height(),required,control.font().pointSizeF())
            _inspect_dialog(page,"\n".join(ndp.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);page.setFont(base_font);app.processEvents()
        page.btn_default_neighbor.click();assert entered.wait(5)
        page.btn_neighbor_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._default_neighbor is None
        entered.clear();release.clear();page.btn_default_neighbor.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._default_neighbor is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
