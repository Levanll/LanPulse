"""Synthetic local TCP listener tests, never query provider or network."""
import base64
import json
import subprocess
from threading import Event
from unittest.mock import Mock
from dataclasses import replace
import pytest
from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, local_tcp_listener as ls


def payload(**counts):
    return {"state":"observed","total":0,**dict.fromkeys(ls._KEYS,0),**counts}


def test_port_and_closed_payload(monkeypatch):
    run=Mock(side_effect=AssertionError("no provider"))
    monkeypatch.setattr(pw,"IS_WINDOWS",True); monkeypatch.setattr(pw,"run_ps",run)
    for n in range(1,65536):
        assert ls.normalize_port(str(n))==n
    owner=object()
    for bad in (None,1,True,b"80","","0","65536","01","+80","-80","80 "," 80","80\n","8\r0",
                "8\u20280","٨٠","８０","1e2","1.0","80,81","80-81","http://localhost:80","80;exit","1234567890","80\x00"):
        assert ls.normalize_port(bad) is None
        assert ls.read_owned_listener(owner=owner,port=bad).snapshot==ls.ListenerSnapshot()
    run.assert_not_called()
    good=payload(total=7,**dict.fromkeys(ls._KEYS,1))
    assert ls.status_key(ls.validate_result(good))=="partial"
    assert ls.status_key(ls.validate_result(payload()))=="empty"
    assert ls.status_key(ls.validate_result(payload(total=128,v4_any=128)))=="result"
    for kind in ("unavailable","capped","malformed"):
        assert ls.validate_result({"state":kind})==ls.ListenerSnapshot(kind)
        assert ls.validate_result({"state":kind,"total":0})==ls.ListenerSnapshot("malformed")
    for bad in (None,{},[],True,{**good,"total":6},{**good,"unknown":-1},{**good,"total":129},
                {**good,"private":"PRIVATE"},{**good,"state":"unknown"},{**good,"state":True}):
        assert ls.validate_result(bad)==ls.ListenerSnapshot("malformed")
    for k in ("total",*ls._KEYS):
        for bad in (True,1.0,"1",None,[],{},-1,129):
            assert ls.validate_result({**good,k:bad})==ls.ListenerSnapshot("malformed")
    assert not ls.valid_result(replace(ls.ListenerSnapshot("capped"),total=1,v4_any=1))


def test_fixed_read_privacy_and_strict_json(monkeypatch):
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    expected=payload(total=1,v4_loopback=1)
    run=Mock(return_value=(0,json.dumps(expected)));monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert ls.read_owned_listener(owner=owner,port="8080")==ls.ListenerReadResult(owner,ls.validate_result(expected))
    script=ls._READ_PS.replace("__PORT__","8080")
    run.assert_called_once_with(script,timeout=5.0,merge_stderr=False)
    assert script.count("Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetTCPConnection'")==1
    assert "-Filter $filter -Property LocalAddress,LocalPort,State -ErrorAction Stop | Select-Object -First 129" in script
    assert "'LocalPort = '+$port.ToString([Globalization.CultureInfo]::InvariantCulture)+' AND State = 2'" in script
    for forbidden in ("OwningProcess","RemoteAddress","RemotePort","Get-NetTCPConnection","Get-Process","Get-NetFirewall",
                      "CimSession","ComputerName","Invoke-CimMethod","Set-CimInstance","Test-NetConnection","netstat","wsl.exe"):
        assert forbidden not in script
    for rc in (-1,1,False):
        run.return_value=(rc,"PRIVATE");assert ls.read_owned_listener(owner=owner,port="8080").snapshot==ls.ListenerSnapshot()
    duplicate=json.dumps(expected).replace('"total": 1','"total": 1, "total": 1')
    for output in ("","PRIVATE","x"*4097,duplicate,'{"state":NaN}',json.dumps({**expected,"private":"PRIVATE"})):
        run.return_value=(0,output)
        assert ls.read_owned_listener(owner=owner,port="8080").snapshot==ls.ListenerSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert ls.read_owned_listener(owner=owner,port="8080").snapshot==ls.ListenerSnapshot()
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert ls.read_owned_listener(owner=owner,port="8080").snapshot==ls.ListenerSnapshot()
    run.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_projection_and_shadow_wrapper():
    script=ls._READ_PS.replace("__PORT__","8080")
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert r.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-CimInstance {throw 'live provider forbidden'}
function New-Row {
    param($Address='127.0.0.1',$Port=8080,$State=2,$Class='MSFT_NetTCPConnection',$Namespace='root/StandardCimv2',
          $BadPort=$false,$BadState=$false,$BadAddress=$false,$MissingAddress=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadPort){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalPort',[uint32]$Port,'UInt32',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalPort',[uint16]$Port,'UInt16',$f))}
    if($BadState){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('State',[uint16]$State,'UInt16',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('State',[byte]$State,'UInt8',$f))}
    if($BadAddress){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalAddress',[uint32]1,'UInt32',$f))}
    elseif(-not $MissingAddress){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalAddress',$Address,'String',$f))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','PRIVATE','String',$f))
    $o
}
"""
    cases=r"""
foreach($text in @('0','65536','01','80 ',' 80','+80',('80'+[char]10),'8e1','80;exit','123456')){
    $bad=$false;try{$null=Get-ListenerPort $text}catch{$bad=$true}
    if(-not $bad){throw 'Invalid port accepted'}
}
if((Get-ListenerPort '1') -ne 1 -or (Get-ListenerPort '65535') -ne 65535){throw 'Port boundary'}
$groups=@{
 v4_any=@('0.0.0.0')
 v4_loopback=@('127.0.0.1','127.255.255.255')
 v4_specific=@('192.0.2.12','169.254.1.2')
 v6_any=@('::','0:0:0:0:0:0:0:0')
 v6_loopback=@('::1','0:0:0:0:0:0:0:1')
 v6_specific=@('2001:DB8::1','fe80::1')
 unknown=@('','0.1.0.0','224.0.0.1','255.255.255.255','127.1','0177.0.0.1','0x7f.0.0.1',
 ('127.0.0.1'+[char]10),' 127.0.0.1','::ffff:127.0.0.1','::ffff:7f00:1','::7f00:1','0:0:0:0:0:0:1:1',
 'fe80::1%3','[::1]','ff02::1','::1%2','bad','::ffff:0:0')
}
$rows=@()
foreach($k in $groups.Keys){
 foreach($a in $groups[$k]){
  if((Get-ListenerAddressKind $a) -cne $k){throw 'Address class mismatch'}
  $rows+=(New-Row -Address $a)
 }
}
$rows+=(New-Row -BadAddress $true);$rows+=(New-Row -MissingAddress $true)
$r=Project-LocalListeners $rows '8080'
if($r.state -ne 'observed' -or $r.total -ne $rows.Count){throw 'Observed mismatch'}
foreach($k in $groups.Keys){
 $n=$groups[$k].Count;if($k -eq 'unknown'){$n+=2}
 if($r[$k] -ne $n){throw 'Count mismatch'}
}
foreach($bad in @((New-Row -Port 8081),(New-Row -State 5),(New-Row -BadPort $true),(New-Row -BadState $true),
(New-Row -Class 'wrong'),(New-Row -Namespace 'root/Other'),[pscustomobject]@{LocalPort=8080;State=2})){
 $z=Project-LocalListeners @($rows[0],$bad) '8080'
 if($z.state -ne 'malformed' -or $z.Count -ne 1){throw 'Wrong scope accepted'}
}
$z=Project-LocalListeners @() '8080'
if($z.state -ne 'observed' -or $z.total -ne 0){throw 'Empty mismatch'}
$a=New-Row;$many=@(1..128|ForEach-Object {$a});$z=Project-LocalListeners $many '8080'
if($z.total -ne 128 -or $z.v4_loopback -ne 128){throw '128 mismatch'}
$many+=($a);$z=Project-LocalListeners $many '8080'
if($z.state -ne 'capped' -or $z.Count -ne 1){throw 'Cap must return state only'}
$r | ConvertTo-Json -Depth 3 -Compress
"""
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",ls._PROJECT_PS+fixture+cases],capture_output=True,text=True,timeout=15)
    assert r.returncode==0 and "PRIVATE" not in r.stdout
    result=ls.validate_result(json.loads(r.stdout));assert result.state=="observed" and result.v4_loopback==2 and result.v6_any==2 and result.unknown>0
    wrapper=fixture+r"""
function Get-CimInstance {
 [CmdletBinding()] param([string]$Namespace,[string]$ClassName,[string]$Filter,[string[]]$Property)
 $script:calls++
 if($Namespace -cne 'root/StandardCimv2' -or $ClassName -cne 'MSFT_NetTCPConnection' -or
    $Filter -cne 'LocalPort = 8080 AND State = 2' -or ($Property -join ',') -cne 'LocalAddress,LocalPort,State' -or
    $PSBoundParameters['ErrorAction'] -ne 'Stop'){throw 'Wrong query'}
 switch -CaseSensitive ($script:mode) {
  'success' {New-Row}
  'empty' {return}
  'throws' {throw 'PRIVATE'}
  'capped' {1..129 | ForEach-Object {New-Row}}
  'wrong-state' {New-Row -State 5}
  'wrong-port' {New-Row -Port 8081}
  default {throw 'Unknown fixture mode'}
 }
}
if((Get-Command Get-CimInstance).CommandType -ne 'Function'){throw 'Missing shadow'}
foreach($mode in @('success','empty','throws','capped','wrong-state','wrong-port')){
 $script:mode=$mode;$script:calls=0;$result=@(
"""+script+r"""
 )
 if($script:calls -ne 1 -or $result.Count -ne 1){throw 'Wrong call count'}
 $result[0]
}
"""
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=15)
    assert r.returncode==0 and "PRIVATE" not in r.stdout
    raw=[json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    assert raw==[payload(total=1,v4_loopback=1),payload(),{"state":"unavailable"},
                 {"state":"capped"},{"state":"malformed"},{"state":"malformed"}]


def _inspect_details(panel,expected,*,invalidate=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();seen=[];errors=[]
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is panel._dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible() and view.toPlainText()==expected
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if invalidate:
                panel.port_input.setPlainText("8081")
                assert not dialog.isVisible()
                assert panel._snapshot is None and not panel.btn_details.isEnabled()
        except BaseException as exc:errors.append(exc)
        finally:
            if app.activeModalWidget() is not None:app.activeModalWidget().reject()
    QTimer.singleShot(0,inspect);panel.btn_details.click()
    assert seen==[True] and not errors and panel._dialog is None,errors


def test_qt_paste_sticky_invalidation_and_details(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.local_tcp_listener import LocalListenerPanel
    app=QApplication.instance() or QApplication(["listener","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    forbidden=Mock(side_effect=AssertionError("native read forbidden"));monkeypatch.setattr(pw,"run_ps",forbidden)
    old=i18n.get_language();panel=LocalListenerPanel();clipboard=app.clipboard();old_text=clipboard.text()
    try:
        panel.resize(520,600);panel.show();app.processEvents()
        reads=QSignalSpy(panel.requested);stops=QSignalSpy(panel.stop_requested)
        assert not panel.btn_read.isEnabled() and not panel.btn_details.isEnabled()
        for bad in ("8080\n","80\n80","1234567890"," 8080","80\r\n","８０"):
            panel.port_input.setPlainText("8080");panel.port_input.setFocus()
            clipboard.setText(bad)
            QTest.keyClick(panel.port_input,Qt.Key.Key_V,Qt.KeyboardModifier.ControlModifier);app.processEvents()
            assert not panel.btn_read.isEnabled() and reads.count()==0
            assert panel.port_input.toPlainText()==""
        # Real key events retain invalid content rather than accepting its prefix.
        panel.port_input.clear();panel.port_input.setFocus()
        QTest.keyClicks(panel.port_input,"80");QTest.keyClick(panel.port_input,Qt.Key.Key_Return)
        QTest.keyClicks(panel.port_input,"80");app.processEvents()
        assert "\n" in panel.port_input.toPlainText() and not panel.btn_read.isEnabled()
        panel.port_input.clear();QTest.keyClicks(panel.port_input,"123456")
        assert panel.port_input.toPlainText()=="123456" and not panel.btn_read.isEnabled()
        for bad in ("+80","80-81","80,81","080","80\t"):
            panel.port_input.setPlainText("8080");clipboard.setText(bad)
            QTest.keyClick(panel.port_input,Qt.Key.Key_V,Qt.KeyboardModifier.ControlModifier);app.processEvents()
            assert not panel.btn_read.isEnabled() and not panel.port_input.toPlainText()
        clipboard.setText("8080");QTest.keyClick(panel.port_input,Qt.Key.Key_V,Qt.KeyboardModifier.ControlModifier)
        assert panel.port_input.toPlainText()=="8080" and panel.btn_read.isEnabled()
        panel.btn_read.click();assert reads.count()==1 and reads.at(0)==["8080"]
        owner=object();assert panel.begin(owner,"8080")
        assert not panel.btn_read.isEnabled() and not panel.port_input.isEnabled()
        panel.port_input.setPlainText("8081");panel.port_input.setPlainText("8080")
        assert panel._owner is owner and not panel.begin(object(),"8080")
        result=ls.validate_result(payload(total=1,v4_loopback=1))
        panel.finish(object(),result);assert panel._owner is owner and panel._snapshot is None
        panel.finish(owner,result);assert panel._snapshot is None
        owner=object();assert panel.begin(owner,"8080");panel.finish(owner,result)
        for lang in ("zh","en"):
            i18n.set_language(lang);panel.retranslate();app.processEvents()
            assert panel.status.text()==i18n.t("local_listener.result")
            lines=ls.display_lines(result);assert "8080" not in "\n".join(lines)
            assert ("IPv6 通配地址不证明支持 IPv4" if lang=="zh" else "An IPv6 wildcard does not establish IPv4 support") in lines[-1]
            _inspect_details(panel,"\n".join(lines))
        _inspect_details(panel,"\n".join(ls.display_lines(result)),invalidate=True)
        assert panel._snapshot is None and panel._dialog is None and panel.port_input.toPlainText()=="8081"
        panel.port_input.setPlainText("8080")
        owner=object();assert panel.begin(owner,"8080")
        panel.btn_stop.click();assert stops.count()==1
        panel.stop(owner);assert panel._owner is owner
        panel.finish(owner,result);assert panel._snapshot is None
        owner=object();assert panel.begin(owner,"8080");panel.clear()
        assert panel._owner is owner and not panel.btn_read.isEnabled()
        panel.finish(owner,result);assert panel._snapshot is None and not panel.port_input.toPlainText()
        forbidden.assert_not_called()
    finally:
        clipboard.setText(old_text);panel.close();panel.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_main_geometry_runner_cancel_close(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["listener-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    result=ls.validate_result(payload(total=2,v4_loopback=1,v6_any=1))
    supplied=[result]
    def fake_read(*,owner,port):
        calls.append((owner,port));entered.set();assert release.wait(5)
        return ls.ListenerReadResult(owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_listener",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;panel=page.local_listener;scroll=page._scenario_scroll
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    def assert_whole_widget_reachable(control):
        # QScrollArea.ensureWidgetVisible() can use an input widget's
        # ImCursorRectangle instead of the whole widget (Qt 6.12.1).
        # Scroll explicitly to its full rectangle in content coordinates.
        QTest.qWait(30);app.processEvents()
        viewport=scroll.viewport()
        width,height=control.width(),control.height()
        assert control.isVisible() and 0<width<=viewport.width() and 0<height<=viewport.height()
        top=control.mapTo(scroll.widget(),QPoint(0,0))
        center=top+QPoint(width//2,height//2)
        scroll.ensureVisible(center.x(),center.y(),(width+1)//2,(height+1)//2)
        app.processEvents()
        assert control.isVisible()
        assert 0<control.width()<=viewport.width() and 0<control.height()<=viewport.height()
        assert viewport.rect().contains(control.mapTo(viewport,QPoint(0,0)))
        assert viewport.rect().contains(control.mapTo(viewport,QPoint(control.width()-1,control.height()-1)))
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();QTest.qWait(30);app.processEvents()
            prior=scroll.widget().minimumWidth()
            for overflow in (False,True):
                if overflow:
                    scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                    assert scroll.widget().width()>scroll.viewport().width()
                scroll.horizontalScrollBar().setValue(0)
                for control in (panel.hint,panel.port_input,panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear):
                    assert_whole_widget_reachable(control)
                assert panel.hint.wordWrap() and panel.hint.height()>=panel.hint.heightForWidth(panel.hint.width())>0
            scroll.widget().setMinimumWidth(prior);app.processEvents()
            assert not calls
        panel.port_input.setPlainText("8080");panel.btn_read.click();assert entered.wait(5)
        assert window._runner.busy and window._pending_kind=="local_listener"
        panel.port_input.setPlainText("8081");panel.port_input.setPlainText("8080")
        window._on_listener_requested("8080")
        assert len(calls)==1 and window._runner.busy
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert finished.count()==1 and panel._snapshot is None and not window._runner.busy
        entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
        panel.btn_stop.click();assert window._runner.busy and not panel.btn_read.isEnabled()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and panel._snapshot is None
        entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert finished.count()==2 and panel._snapshot==result
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();QTest.qWait(30);app.processEvents()
            _inspect_details(panel,"\n".join(ls.display_lines(result)))
        def assert_actual_wrapped(label):
            assert_whole_widget_reachable(label)
            assert label.wordWrap() and label.textFormat()==Qt.TextFormat.PlainText
            height=label.heightForWidth(label.width())
            assert height>0 and label.minimumHeight()==height and label.height()>=height
        # Every completion travels through the actual runner and dispatched
        # UI. Zero is a successful empty observation, never a port-free verdict.
        cases=(ls.validate_result(payload()),ls.validate_result(payload(total=1,unknown=1)),
               ls.ListenerSnapshot("unavailable"),ls.ListenerSnapshot("malformed"),ls.ListenerSnapshot("capped"))
        for value in cases:
            supplied[0]=value;entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
            release.set();assert window._runner.wait(1000);app.processEvents()
            assert panel._snapshot==value
            for lang in ("zh","en"):
                i18n.set_language(lang);page.retranslate();app.processEvents()
                assert panel.status.text()==i18n.t("local_listener."+ls.status_key(value))
                lines=ls.display_lines(value)
                if value.state=="observed" and value.total==0:
                    assert ("不证明端口空闲" if lang=="zh" else "Does not establish that the port is free") in panel.status.text()
                    assert lines[1]==i18n.t("local_listener.count",total=0)
                    assert len(lines)==10
                elif value.state=="observed":
                    assert value.total==1 and value.unknown==1
                    assert panel.status.text()==i18n.t("local_listener.partial")
                    assert ("部分地址形式未确认" if lang=="zh" else "some address forms are unconfirmed") in panel.status.text()
                    assert lines[1]==i18n.t("local_listener.count",total=1)
                    assert lines[-2]==i18n.t("local_listener.unknown",n=1)
                    assert len(lines)==10
                else:
                    assert lines==[panel.status.text(),i18n.t("local_listener.caution")]
                    assert i18n.t("local_listener.count",total=0) not in lines
                assert "8080" not in panel.status.text() and "8080" not in "\n".join(lines)
                window.resize(1440,700);app.processEvents()
                assert_actual_wrapped(panel.hint);assert_actual_wrapped(panel.status)
                window.resize(1080,700);app.processEvents()
                assert_actual_wrapped(panel.hint);assert_actual_wrapped(panel.status)
                for label in (panel.hint,panel.status):
                    original=QFont(label.font());larger=QFont(original)
                    if larger.pointSizeF()>0:larger.setPointSizeF(larger.pointSizeF()+1)
                    else:larger.setPixelSize(larger.pixelSize()+2)
                    label.setFont(larger);app.processEvents();assert_actual_wrapped(label)
                    label.setFont(original);app.processEvents();assert_actual_wrapped(label)
                _inspect_details(panel,"\n".join(lines))
        assert finished.count()==7 and cancelled.count()==1
        panel.btn_clear.click();assert panel._snapshot is None and not panel.port_input.toPlainText()
        panel.port_input.setPlainText("8080");entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==9 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
