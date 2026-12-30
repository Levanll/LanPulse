"""Synthetic power-configuration observations; never query a real provider."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, adapter_power_config as power


def payload(total=0, invalid=0, parent=(0,0,0,0), selective=(0,0,0,0,0),
            disconnect=(0,0,0,0,0,0)):
    return dict(state="observed", total=total, invalid=invalid,
                parent=dict(zip(power._PARENT,parent)), selective=dict(zip(power._SELECTIVE,selective)),
                disconnect=dict(zip(power._DISCONNECT,disconnect)))


def complete_payload():
    return payload(4, parent=(1,1,2,0), selective=(1,0,1,0,2), disconnect=(0,1,0,1,0,2))


def test_closed_power_counts_and_parent_undefined_invariants():
    cases=((payload(),"empty"),(complete_payload(),"result"),
           (payload(2,invalid=2),"unknown"),
           (payload(1,parent=(0,0,0,1),selective=(0,0,0,0,1),disconnect=(0,0,0,0,0,1)),"unknown"),
           (payload(1,parent=(0,1,0,0),selective=(0,0,0,0,1),disconnect=(0,0,0,0,0,1)),"result"),
           (payload(1,parent=(0,0,1,0),selective=(0,0,0,1,0),disconnect=(0,0,0,1,0,0)),"partial"),
           ({"state":"capped"},"capped"))
    for raw,key in cases:
        val=power.validate_result(raw)
        assert power.valid_result(val) and power.status_key(val)==key
    malformed=power.PowerSnapshot("malformed")
    for raw in (None,[],True,{}, {"state":"capped","total":256}, {"state":"unavailable"},
                payload(257,invalid=257),payload(2,invalid=3),payload(1),
                payload(1,parent=(0,1,0,0),selective=(0,0,1,0,0),disconnect=(0,0,0,0,0,1)),
                payload(1,parent=(0,0,1,0),selective=(0,0,0,0,1),disconnect=(0,0,0,1,0,0)),
                {**complete_payload(),"Name":"PRIVATE"}):
        assert power.validate_result(raw)==malformed
    for field in ("total","invalid"):
        for bad in (False,1.0,"1",None,-1,257):
            assert power.validate_result({**payload(),field:bad})==malformed
    for field in ("parent","selective","disconnect"):
        for key in complete_payload()[field]:
            for bad in (True,0.0,"0",None,-1,257):
                raw=complete_payload();raw[field][key]=bad
                assert power.validate_result(raw)==malformed
        raw=complete_payload();raw[field]["PRIVATE"]=0
        assert power.validate_result(raw)==malformed
    assert not power.valid_result(power.PowerSnapshot("capped",total=256))


def test_fixed_projection_and_strict_process_output(monkeypatch):
    expected=complete_payload();run=Mock(return_value=(0,json.dumps(expected)))
    monkeypatch.setattr(pw,"run_ps",run);monkeypatch.setattr(pw,"IS_WINDOWS",True);owner=object()
    assert power.read_owned_power_config(owner=owner)==power.PowerReadResult(owner,power.validate_result(expected))
    run.assert_called_once_with(power._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetAdapterPowerManagementSettingData' -Property AllowComputerToTurnOffDevice,SelectiveSuspend,DeviceSleepOnDisconnect -ErrorAction Stop | Select-Object -First 257")==1
    for forbidden in ("Set-NetAdapter","Enable-NetAdapter","Disable-NetAdapter","Invoke-CimMethod","Set-CimInstance",
                      "Get-NetAdapterPowerManagement","InterfaceAlias","InterfaceIndex","InstanceID","MacAddress",
                      "CimSession","ComputerName","Credential","RunAs","Start-Process","Test-NetConnection"):
        assert forbidden not in script
    for rc in (-1,-2,1,False):
        run.return_value=(rc,"PRIVATE");assert power.read_power_config()==power.PowerSnapshot()
    run.return_value=(0,'{"state":"capped"}')
    assert power.read_power_config()==power.PowerSnapshot("capped")
    duplicate=json.dumps(expected).replace('"enabled": 2','"enabled": 2, "enabled": 2')
    for data in (None,"","PRIVATE",duplicate,"x"*4097,json.dumps({**expected,"name":"PRIVATE"})):
        run.return_value=(0,data);assert power.read_power_config()==power.PowerSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert power.read_power_config()==power.PowerSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_synthetic_power_rows_and_shadow_wrapper():
    payload64=base64.b64encode((pw._PS_PREFIX+power._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-CimInstance {throw 'live provider forbidden'}
function New-PowerRow {
    param($Class='MSFT_NetAdapterPowerManagementSettingData',$Namespace='root/StandardCimv2',
          $Parent=2,$Selective=2,$Disconnect=3,$BadParent=$false,$BadSelective=$false,
          $BadDisconnect=$false,$MissingParent=$false,$MissingSelective=$false,$MissingDisconnect=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadParent){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowComputerToTurnOffDevice','2','String',$f))}
    elseif(-not $MissingParent){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowComputerToTurnOffDevice',[uint32]$Parent,'UInt32',$f))}
    if($BadSelective){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('SelectiveSuspend',[uint16]2,'UInt16',$f))}
    elseif(-not $MissingSelective){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('SelectiveSuspend',[uint32]$Selective,'UInt32',$f))}
    if($BadDisconnect){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('DeviceSleepOnDisconnect',$true,'Boolean',$f))}
    elseif(-not $MissingDisconnect){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('DeviceSleepOnDisconnect',[uint32]$Disconnect,'UInt32',$f))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','PRIVATE','String',$f))
    $o
}
$a=New-PowerRow
$b=New-PowerRow -Parent 0
$c=New-PowerRow -Parent 1
$d=New-PowerRow -Selective 0 -Disconnect 1
$r=Project-PowerConfig @($a,$b,$c,$d)
if($r.parent.enabled -ne 2 -or $r.selective.enabled -ne 1 -or $r.selective.undefined -ne 2 -or $r.disconnect.inactive -ne 1 -or $r.disconnect.undefined -ne 2){throw 'Known enum mismatch'}
foreach($record in @((New-PowerRow -Parent 3),(New-PowerRow -Parent 99),(New-PowerRow -BadParent $true),(New-PowerRow -MissingParent $true))){
    $p=Project-PowerConfig @($record)
    if($p.parent.unknown -ne 1 -or $p.selective.undefined -ne 1 -or $p.disconnect.undefined -ne 1 -or $p.selective.enabled -ne 0 -or $p.disconnect.inactive -ne 0){throw 'Undefined child accepted'}
}
foreach($record in @((New-PowerRow -Selective 3 -Disconnect 99),(New-PowerRow -BadSelective $true -BadDisconnect $true),(New-PowerRow -MissingSelective $true -MissingDisconnect $true))){
    $p=Project-PowerConfig @($record)
    if($p.parent.enabled -ne 1 -or $p.selective.unknown -ne 1 -or $p.disconnect.unknown -ne 1 -or $p.selective.undefined -ne 0 -or $p.disconnect.undefined -ne 0){throw 'Unknown child accepted'}
}
foreach($record in @((New-PowerRow -Class 'MSFT_Other'),(New-PowerRow -Namespace 'root/Other'),[pscustomobject]@{AllowComputerToTurnOffDevice=2})){
    $p=Project-PowerConfig @($record);if($p.invalid -ne 1 -or $p.parent.enabled -ne 0){throw 'Invalid record accepted'}
}
$p=Project-PowerConfig @();if($p.total -ne 0){throw 'Empty mismatch'}
$p=Project-PowerConfig @(1..257 | ForEach-Object {$a})
if($p.state -cne 'capped' -or @($p.PSObject.Properties).Count -ne 1){throw 'Cap mismatch'}
$r | ConvertTo-Json -Depth 4 -Compress
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",power._PROJECT_PS+fixture],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and "PRIVATE" not in result.stdout
    assert power.validate_result(json.loads(result.stdout))==power.validate_result(complete_payload())
    stub=fixture[:fixture.index('$a=New-PowerRow')] + r"""
function Get-CimInstance {
    [CmdletBinding()] param([string]$Namespace,[string]$ClassName,[string[]]$Property)
    $script:calls++
    $script:correct=($Namespace -ceq 'root/StandardCimv2' -and $ClassName -ceq 'MSFT_NetAdapterPowerManagementSettingData' -and
        ($Property -join ',') -ceq 'AllowComputerToTurnOffDevice,SelectiveSuspend,DeviceSleepOnDisconnect' -and $PSBoundParameters['ErrorAction'] -eq 'Stop')
    if($script:mode -eq 'throw'){throw 'PRIVATE'}
    if($script:mode -eq 'cap'){1..257 | ForEach-Object {New-PowerRow};return}
    if($script:mode -eq 'empty'){return}
    New-PowerRow
}
if((Get-Command -Name 'Get-CimInstance').CommandType -ne 'Function'){throw 'Stub missing'}
$script:calls=0;$script:correct=$false
"""
    for mode, expected in (("one",payload(1,parent=(0,0,1,0),selective=(0,0,1,0,0),disconnect=(0,0,0,1,0,0))),
                           ("empty",payload()),("cap",{"state":"capped"})):
        wrapper=stub+"$script:mode='"+mode+"'\n$result=@(\n"+power._READ_PS+r"""
)
if($script:calls -ne 1 -or -not $script:correct -or $result.Count -ne 1){throw 'Wrapper call mismatch'}
$result[0]
"""
        result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=15)
        assert result.returncode==0 and "PRIVATE" not in result.stdout
        assert power.validate_result(json.loads(result.stdout))==power.validate_result(expected)
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",stub+"$script:mode='throw'\n"+power._READ_PS],capture_output=True,text=True,timeout=15)
    assert result.returncode==1 and not result.stdout.strip() and "PRIVATE" not in result.stderr


def test_bilingual_power_states_and_conditional_undefined():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            val=power.validate_result(complete_payload())
            lines=power.display_lines(val)
            assert lines[0]==i18n.t("power_config.result")
            assert lines[1]==i18n.t("power_config.counts",total=4,invalid=0)
            assert lines[2]==i18n.t("power_config.parent_row",enabled=2,disabled=1,unsupported=1,unknown=0)
            assert lines[3]==i18n.t("power_config.selective_row",enabled=1,disabled=0,unsupported=1,unknown=0,undefined=2)
            assert lines[4]==i18n.t("power_config.disconnect_row",enabled=0,disabled=1,inactive=1,unsupported=0,unknown=0,undefined=2)
            assert lines[-1]==i18n.t("power_config.caution")
            assert ("未定义不等于禁用" if lang=="zh" else "undefined value is not disabled") in lines[-1]
    finally:i18n.set_language(old)

def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_power_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._power_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("power_config.details")
            guidance = (("未定义不等于禁用", "不证明设备实际电源状态", "没有该选项卡不代表故障", "不要仅凭本结果禁用电源管理")
                        if i18n.get_language()=="zh" else
                        ("undefined value is not disabled", "not actual device power state", "An absent tab does not indicate a fault", "do not disable power management"))
            assert all(fragment in view.toPlainText() for fragment in guidance)
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:
                page.clear_power_config()
                assert not dialog.isVisible()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_power_details.click()
    assert seen==[True] and page._power_dialog is None and not errors,errors


def test_qt_power_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["power-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.power_config_requested);stops=QSignalSpy(page.power_config_stop_requested)
        assert reads.count()==0 and not page.btn_power_details.isEnabled()
        page.btn_power_config.click();assert reads.count()==1
        owner=object();assert page.begin_power_config(owner)
        assert not page.btn_power_config.isEnabled() and page.btn_power_stop.isEnabled()
        page.finish_power_config(object(),power.validate_result(complete_payload()))
        assert page._power_config is None
        page.finish_power_config(owner,power.validate_result(payload(1,parent=(0,0,1,0),selective=(0,0,0,1,0),disconnect=(0,0,0,1,0,0))))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.power_config_status.text()==i18n.t("power_config.partial")
            _inspect_dialog(page,"\n".join(power.display_lines(power.validate_result(payload(1,parent=(0,0,1,0),selective=(0,0,0,1,0),disconnect=(0,0,0,1,0,0))))))
            assert reads.count()==1
        owner=object();assert page.begin_power_config(owner)
        assert page._power_config is None and not page.btn_power_details.isEnabled()
        page.btn_power_stop.click();assert stops.count()==1
        page.stop_power_config(owner);page.finish_power_config(owner,power.validate_result(complete_payload()))
        assert page._power_config is None and page.power_config_status.text()==i18n.t("power_config.cancelled")
        for lang in ("zh", "en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in (
                (power.validate_result(payload()),"empty"),
                (power.PowerSnapshot("capped"),"capped"),
                (power.validate_result(payload(2,invalid=2)),"unknown"),
                (power.validate_result(complete_payload()),"result"),
                (power.PowerSnapshot("malformed"),"malformed"),
                (power.PowerSnapshot(),"unavailable"),
            ):
                owner=object();assert page.begin_power_config(owner)
                page.finish_power_config(owner,value)
                assert page.power_config_status.text()==i18n.t("power_config."+key)
                _inspect_dialog(page,"\n".join(power.display_lines(value)),clear=True)
                assert not page.btn_power_details.isEnabled() and page._power_config is None
                assert reads.count()==1
        page.finish_power_config(owner,power.validate_result(complete_payload()))
        assert page._power_config is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_power_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_power_config.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_power_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_power_config=lambda *a,**k:mw.MainWindow._finish_power_config(w,*a,**k)
    mw.MainWindow._on_power_config_requested(w)
    page.begin_power_config.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_power_config_requested(w)
    owner=w._power_owner
    runner.run.assert_called_once_with(mw.read_owned_power_config,owner=owner)
    mw.MainWindow._on_power_config_stop_requested(w)
    page.stop_power_config.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,power.PowerReadResult(object(),power.validate_result(complete_payload())))
    page.finish_power_config.assert_called_once_with(owner,power.PowerSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_power_config_requested(w)
    assert w._power_owner is None and w._pending_kind==""
    assert page.finish_power_config.call_args.args[1]==power.PowerSnapshot()


def test_actual_power_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["power-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=power.validate_result(payload(256,parent=(64,64,128,0),selective=(32,32,64,0,128),disconnect=(32,32,32,32,0,128)))
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return power.PowerReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_power_config",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_power_config.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._power_config==expected and finished.count()==1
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
            for control in (page.power_config_hint,page.btn_power_config,page.btn_power_stop,
                            page.btn_power_details,page.btn_power_clear,page.power_config_status):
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
                if control in (page.power_config_hint,page.power_config_status):
                    assert control.wordWrap()
                    assert control.textFormat()==Qt.TextFormat.PlainText
                    required=control.heightForWidth(control.width())
                    assert required>0
                    assert control.height()>=required, (lang, "hint" if control is page.power_config_hint else "status",
                                                        control.width(),control.height(),required,control.font().pointSizeF())
            _inspect_dialog(page,"\n".join(power.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);page.setFont(base_font);app.processEvents()
        page.btn_power_config.click();assert entered.wait(5)
        page.btn_power_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._power_config is None
        entered.clear();release.clear();page.btn_power_config.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._power_config is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
