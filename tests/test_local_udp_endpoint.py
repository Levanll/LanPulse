"""Synthetic local UDP endpoint tests, never query provider or network."""
import base64
import json
import subprocess
from threading import Event
from unittest.mock import Mock
from dataclasses import replace
import pytest
from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, local_udp_endpoint as ls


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
        assert ls.read_owned_udp_endpoint(owner=owner,port=bad).snapshot==ls.UdpEndpointSnapshot()
    run.assert_not_called()
    good=payload(total=7,**dict.fromkeys(ls._KEYS,1))
    assert ls.status_key(ls.validate_result(good))=="partial"
    assert ls.status_key(ls.validate_result(payload()))=="empty"
    assert ls.status_key(ls.validate_result(payload(total=128,v4_any=128)))=="result"
    for kind in ("unavailable","capped","malformed"):
        assert ls.validate_result({"state":kind})==ls.UdpEndpointSnapshot(kind)
        assert ls.validate_result({"state":kind,"total":0})==ls.UdpEndpointSnapshot("malformed")
    for bad in (None,{},[],True,{**good,"total":6},{**good,"unknown":-1},{**good,"total":129},
                {**good,"private":"PRIVATE"},{**good,"state":"unknown"},{**good,"state":True}):
        assert ls.validate_result(bad)==ls.UdpEndpointSnapshot("malformed")
    for k in ("total",*ls._KEYS):
        for bad in (True,1.0,"1",None,[],{},-1,129):
            assert ls.validate_result({**good,k:bad})==ls.UdpEndpointSnapshot("malformed")
    assert not ls.valid_result(replace(ls.UdpEndpointSnapshot("capped"),total=1,v4_any=1))


def test_fixed_read_privacy_and_strict_json(monkeypatch):
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    expected=payload(total=1,v4_loopback=1)
    run=Mock(return_value=(0,json.dumps(expected)));monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert ls.read_owned_udp_endpoint(owner=owner,port="8080")==ls.UdpEndpointReadResult(owner,ls.validate_result(expected))
    script=ls._READ_PS.replace("__PORT__","8080")
    run.assert_called_once_with(script,timeout=5.0,merge_stderr=False)
    assert script.count("Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetUDPEndpoint'")==1
    assert r"CimCmdlets\Get-CimInstance -Namespace" in script
    assert "-Filter $filter -Property LocalAddress,LocalPort -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |" in script
    assert "Select-Object -First 129" in script
    assert "Get-CimInstance" not in ls._PROJECT_PS
    assert script.count("CimInstanceProperties[")==2
    assert "CimInstanceProperties['LocalPort']" in script and "CimInstanceProperties['LocalAddress']" in script
    assert "'LocalPort = '+$port.ToString([Globalization.CultureInfo]::InvariantCulture)" in script
    for forbidden in ("OwningProcess","RemoteAddress","RemotePort","Get-NetTCPConnection","Get-Process","Get-NetFirewall","State = 2","LocalPort,State","CimInstanceProperties['State']",
                      "CimSession","ComputerName","Invoke-CimMethod","Set-CimInstance","Test-NetConnection","netstat","wsl.exe"):
        assert forbidden not in script
    for rc in (-1,1,False):
        run.return_value=(rc,"PRIVATE");assert ls.read_owned_udp_endpoint(owner=owner,port="8080").snapshot==ls.UdpEndpointSnapshot()
    duplicate=json.dumps(expected).replace('"total": 1','"total": 1, "total": 1')
    for output in ("","PRIVATE","x"*4097,duplicate,'{"state":NaN}',json.dumps({**expected,"private":"PRIVATE"})):
        run.return_value=(0,output)
        assert ls.read_owned_udp_endpoint(owner=owner,port="8080").snapshot==ls.UdpEndpointSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert ls.read_owned_udp_endpoint(owner=owner,port="8080").snapshot==ls.UdpEndpointSnapshot()
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert ls.read_owned_udp_endpoint(owner=owner,port="8080").snapshot==ls.UdpEndpointSnapshot()
    run.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_projection_and_injected_delegate():
    script=ls._READ_PS.replace("__PORT__","8080")
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-CimInstance'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'CimCmdlets\\Get-CimInstance'){exit 2};"
            "$elements=@($calls[0].CommandElements | ForEach-Object {$_.Extent.Text});"
            "if(($elements -join '|') -cne 'CimCmdlets\\Get-CimInstance|-Namespace|''root/StandardCimv2''|-ClassName|''MSFT_NetUDPEndpoint''|-Filter|$filter|-Property|LocalAddress,LocalPort|-ErrorAction|Stop'){exit 3};exit 0")
    exe=pw._powershell_exe();assert exe
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert r.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'

function New-Row {
    param($Address='127.0.0.1',$Port=8080,$Class='MSFT_NetUDPEndpoint',$Namespace='root/StandardCimv2',
          $BadPort=$false,$MissingPort=$false,$BadAddress=$false,$MissingAddress=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadPort){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalPort',[uint32]$Port,'UInt32',$f))}
    elseif(-not $MissingPort){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalPort',[uint16]$Port,'UInt16',$f))}
    if($BadAddress){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalAddress',[uint32]1,'UInt32',$f))}
    elseif(-not $MissingAddress){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('LocalAddress',$Address,'String',$f))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','PRIVATE','String',$f))
    $o
}
"""
    cases=r"""
foreach($text in @('0','65536','01','80 ',' 80','+80',('80'+[char]10),'8e1','80;exit','123456')){
    $bad=$false;try{$null=Get-UdpEndpointPort $text}catch{$bad=$true}
    if(-not $bad){throw 'Invalid port accepted'}
}
if((Get-UdpEndpointPort '1') -ne 1 -or (Get-UdpEndpointPort '65535') -ne 65535){throw 'Port boundary'}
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
  if((Get-UdpEndpointAddressKind $a) -cne $k){throw 'Address class mismatch'}
  $rows+=(New-Row -Address $a)
 }
}
$r=Project-LocalUdpEndpoints $rows '8080'
if($r.state -ne 'observed' -or $r.total -ne $rows.Count){throw 'Observed mismatch'}
foreach($k in $groups.Keys){
 $n=$groups[$k].Count
 if($r[$k] -ne $n){throw 'Count mismatch'}
}
foreach($bad in @((New-Row -Port 8081),(New-Row -BadPort $true),(New-Row -MissingPort $true),(New-Row -BadAddress $true),(New-Row -MissingAddress $true),
(New-Row -Class 'wrong'),(New-Row -Namespace 'root/Other'),[pscustomobject]@{LocalPort=8080;LocalAddress='127.0.0.1'})){
 $z=Project-LocalUdpEndpoints @($rows[0],$bad) '8080'
 if($z.state -ne 'unavailable' -or $z.Count -ne 1){throw 'Wrong scope accepted'}
}
$z=Project-LocalUdpEndpoints @() '8080'
if($z.state -ne 'observed' -or $z.total -ne 0){throw 'Empty mismatch'}
$a=New-Row;$many=@(1..128|ForEach-Object {$a});$z=Project-LocalUdpEndpoints $many '8080'
if($z.total -ne 128 -or $z.v4_loopback -ne 128){throw '128 mismatch'}
$many+=($a);$z=Project-LocalUdpEndpoints $many '8080'
if($z.state -ne 'capped' -or $z.Count -ne 1){throw 'Cap must return state only'}
$r | ConvertTo-Json -Depth 3 -Compress
"""
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",ls._PROJECT_PS+fixture+cases],capture_output=True,text=True,timeout=15)
    assert r.returncode==0 and "PRIVATE" not in r.stdout
    result=ls.validate_result(json.loads(r.stdout));assert result.state=="observed" and result.v4_loopback==2 and result.v6_any==2 and result.unknown>0
    delegate=fixture+r"""
$read={
 param([uint16]$port)
 $script:calls++
 if($port -ne 8080){throw 'Wrong port'}
 switch -CaseSensitive ($script:mode) {
  'success' {Write-Warning 'PRIVATE'; New-Row}
  'empty' {return}
  'throws' {throw 'PRIVATE'}
  'capped' {1..129 | ForEach-Object {New-Row}}
  'wrong-type' {New-Row -BadAddress $true}
  'wrong-port' {New-Row -Port 8081}
  'extra' {New-Row; 'PRIVATE'}
  default {throw 'Unknown fixture mode'}
 }
}
foreach($mode in @('success','empty','throws','capped','wrong-type','wrong-port','extra')){
 $script:mode=$mode;$script:calls=0
 try { $r=@(Observe-LocalUdpEndpoints $read '8080' 2>$null 3>$null 4>$null 5>$null 6>$null) }
 catch { $r=@(@{state='unavailable'}) }
 if($script:calls -ne 1 -or $r.Count -ne 1){throw 'Wrong call count'}
 $r[0] | ConvertTo-Json -Depth 3 -Compress
}
"""
    # Never execute _READ_PS or _PROVIDER_PS. Only syntax parse above;
    # this test calls the pure projector and orchestrator plus fake rows.
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",ls._PROJECT_PS+delegate],capture_output=True,text=True,timeout=15)
    assert r.returncode==0 and "PRIVATE" not in r.stdout+r.stderr
    raw=[json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    assert raw==[payload(total=1,v4_loopback=1),payload(),{"state":"unavailable"},
                 {"state":"capped"},{"state":"unavailable"},{"state":"unavailable"},{"state":"unavailable"}]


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
            assert view.isReadOnly() and view.tabChangesFocus() and view.isVisible() and view.toPlainText()==expected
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
    from app.ui.pages.local_udp_endpoint import LocalUdpEndpointPanel
    app=QApplication.instance() or QApplication(["listener","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    forbidden=Mock(side_effect=AssertionError("native read forbidden"));monkeypatch.setattr(pw,"run_ps",forbidden)
    old=i18n.get_language();panel=LocalUdpEndpointPanel();clipboard=app.clipboard();old_text=clipboard.text()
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
            assert panel.status.text()==i18n.t("local_udp.result")
            lines=ls.display_lines(result);assert "8080" not in "\n".join(lines)
            assert ("IPv6 通配地址不能证明支持 IPv4" if lang=="zh" else "IPv6 wildcard does not establish IPv4 support") in lines[-1]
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
        return ls.UdpEndpointReadResult(owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_udp_endpoint",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;panel=page.local_udp;scroll=page._scenario_scroll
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
        assert window._runner.busy and window._pending_kind=="local_udp"
        panel.port_input.setPlainText("8081");panel.port_input.setPlainText("8080")
        window._on_udp_requested("8080")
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
               ls.UdpEndpointSnapshot("unavailable"),ls.UdpEndpointSnapshot("malformed"),ls.UdpEndpointSnapshot("capped"))
        for value in cases:
            supplied[0]=value;entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
            release.set();assert window._runner.wait(1000);app.processEvents()
            assert panel._snapshot==value
            for lang in ("zh","en"):
                i18n.set_language(lang);page.retranslate();app.processEvents()
                assert panel.status.text()==i18n.t("local_udp."+ls.status_key(value))
                lines=ls.display_lines(value)
                if value.state=="observed" and value.total==0:
                    assert ("不能证明端口可用" if lang=="zh" else "does not establish port availability") in panel.status.text()
                    assert lines[1]==i18n.t("local_udp.count",total=0)
                    assert len(lines)==10
                elif value.state=="observed":
                    assert value.total==1 and value.unknown==1
                    assert panel.status.text()==i18n.t("local_udp.partial")
                    assert ("部分地址形式未确认" if lang=="zh" else "some address forms are unconfirmed") in panel.status.text()
                    assert lines[1]==i18n.t("local_udp.count",total=1)
                    assert lines[-2]==i18n.t("local_udp.unknown",n=1)
                    assert len(lines)==10
                else:
                    assert lines==[panel.status.text(),i18n.t("local_udp.caution")]
                    assert i18n.t("local_udp.count",total=0) not in lines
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


def test_actual_udp_full_geometry_narrow_lifecycle_no_probes(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QFontMetrics, QFont
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication,QMessageBox,QLabel
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["udp-geometry-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[];expected=ls.validate_result(payload(total=1,unknown=1))
    def fake_read(*,owner,port):
        assert port=="8080"
        calls.append(owner)
        if len(calls)>1:
            entered.set();assert release.wait(5)
        return ls.UdpEndpointReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_udp_endpoint",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;panel=page.local_udp;panel.port_input.setPlainText("8080");finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        panel.btn_read.click();assert window._runner.wait(1000);app.processEvents()
        assert panel._snapshot==expected and finished.count()==1
        scroll=page._scenario_scroll
        controls=(panel.hint,panel.port_input,panel.btn_read,panel.btn_stop,
                  panel.btn_details,panel.btn_clear,panel.status)
        labels=(panel.hint,panel.status)
        app.processEvents()
        assert window.size()==QSize(1080,700)
        original_styles=[control.styleSheet() for control in controls]
        normal_heights=[QFontMetrics(control.font()).height() for control in controls]
        shrink_langs=set()

        def natural_height(label):
            # Separate ordinary QLabel, outside the live layout and without
            # its minimum constraints. Match its current effective renderer.
            ref=QLabel(label.parentWidget())
            try:
                ref.setObjectName(label.objectName())
                ref.setStyleSheet(label.styleSheet())
                ref.setFont(label.font())
                ref.setTextFormat(label.textFormat())
                ref.setWordWrap(label.wordWrap())
                ref.setAlignment(label.alignment())
                ref.setMargin(label.margin())
                ref.setIndent(label.indent())
                ref.setFrameStyle(label.frameStyle())
                ref.setContentsMargins(label.contentsMargins())
                ref.setTextInteractionFlags(label.textInteractionFlags())
                ref.setText(label.text())
                ref.ensurePolished()
                assert ref.minimumHeight()==ref.minimumWidth()==0
                assert ref.font()==label.font()
                assert ref.fontMetrics().lineSpacing()==label.fontMetrics().lineSpacing()
                assert ref.contentsMargins()==label.contentsMargins()
                assert ref.frameWidth()==label.frameWidth()
                assert ref.margin()==label.margin() and ref.indent()==label.indent()
                assert ref.alignment()==label.alignment() and ref.objectName()==label.objectName()
                assert ref.wordWrap()==label.wordWrap() and ref.textFormat()==label.textFormat()
                assert ref.textInteractionFlags()==label.textInteractionFlags() and ref.text()==label.text()
                return ref.heightForWidth(label.width())
            finally:
                ref.deleteLater()

        def fit_and_reach(control,lang,large,mode,index):
            # Stop after at most ten ordinary event turns; do not force a live
            # label's geometry. Require consecutive stable *valid* samples,
            # then scroll the full control into the actual viewport.
            previous=None
            for _ in range(10):
                app.processEvents();QTest.qWait(2)
                viewport=scroll.viewport()
                assert control.width()>0 and control.height()>0
                assert control.width()<=viewport.width() and control.height()<=viewport.height()
                center=control.mapTo(scroll.widget(),QPoint(control.width()//2,control.height()//2))
                scroll.ensureVisible(center.x(),center.y(),(control.width()+1)//2,(control.height()+1)//2)
                app.processEvents();QTest.qWait(2)
                natural=natural_height(control) if control in labels else 0
                measured=control.heightForWidth(control.width()) if control in labels else 0
                top=control.mapTo(viewport,QPoint(0,0))
                bottom=control.mapTo(viewport,QPoint(control.width()-1,control.height()-1))
                sample=(control.width(),control.height(),natural,measured,
                        viewport.width(),viewport.height(),top.x(),top.y(),bottom.x(),bottom.y(),control.minimumHeight())
                valid=(control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                       and (control not in labels or control.height()>=measured==natural==control.minimumHeight()>0))
                if valid and sample==previous:
                    break
                previous=sample if valid else None
            else:
                raise AssertionError(("UDP panel geometry",lang,large,mode,index,sample))
            assert control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
            if control in labels:
                assert control.wordWrap() and control.textFormat()==Qt.TextFormat.PlainText
                assert control.height()>=measured==natural==control.minimumHeight()>0
            # Original x-only reach or clipping oracle remains enforced, now
            # together with strict vertical corners and the natural HFW.
            assert top.x()>=0 and bottom.x()<viewport.width()
            return sample

        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            for large in (False,True):
                try:
                    if large:
                        for control,style,height in zip(controls,original_styles,normal_heights):
                            size=max(16,(height*5+3)//4)
                            control.setStyleSheet(style+f"\nfont-size:{size}px;")
                        app.processEvents()
                        assert all(QFontMetrics(control.font()).height()>height
                                   for control,height in zip(controls,normal_heights))
                    window.resize(1440,900);app.processEvents()
                    assert window.size()==QSize(1440,900)
                    for index,control in enumerate(controls):
                        fit_and_reach(control,lang,large,"wide",index)
                    window.resize(1080,700);app.processEvents()
                    prior=scroll.widget().minimumWidth()

                    def check_geometry(mode):
                        assert window.size()==QSize(1080,700)
                        assert panel.hint.text()==i18n.t("local_udp.hint")
                        assert panel.status.text()==i18n.t("local_udp.partial")
                        for index,control in enumerate(controls):
                            fit_and_reach(control,lang,large,mode,index)
                        # Measure a shorter text and the restored exact text
                        # without resizing the label or retaining its old min.
                        for label in labels:
                            original_text=label.text();original_font=QFont(label.font())
                            label.setText("Short")
                            short=fit_and_reach(label,lang,large,mode,"short")
                            assert label.font()==original_font
                            label.setText(original_text)
                            restored=fit_and_reach(label,lang,large,mode,"restored text")
                            assert label.text()==original_text and label.font()==original_font
                            if short[2]<restored[2]:
                                assert short[-1]<restored[-1] and short[1]<restored[1]
                                shrink_langs.add(lang)
                        # Check both changed non-success status labels at the
                        # authentic host width and again under overflow stress.
                        for value in (ls.UdpEndpointSnapshot("unavailable"),ls.UdpEndpointSnapshot("malformed"),ls.UdpEndpointSnapshot("capped"),ls.validate_result(payload())):
                            token=object();assert panel.begin(token,"8080")
                            panel.finish(token,value)
                            assert panel.status.text()==i18n.t("local_udp."+ls.status_key(value))
                            fit_and_reach(panel.status,lang,large,mode,"status:"+value.state)
                        token=object();assert panel.begin(token,"8080")
                        panel.finish(token,expected)
                        assert panel._snapshot==expected
                        fit_and_reach(panel.status,lang,large,mode,"status:restored")
                        panel.clear();panel.port_input.setPlainText("8080");app.processEvents()
                        assert panel._snapshot is None and not panel.status.isVisible()
                        token=object();assert panel.begin(token,"8080")
                        panel.finish(token,expected)
                        assert panel._snapshot==expected and panel.status.isVisible()
                        fit_and_reach(panel.status,lang,large,mode,"status:reshown")
                        assert len(calls)==1

                    # The natural minimum host must pass without the former
                    # artificial minimum content width masking wrapping.
                    scroll.horizontalScrollBar().setValue(0);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior
                    check_geometry("natural")
                    assert scroll.widget().minimumWidth()==prior
                    # Separately retain the previous forced overflow stress.
                    try:
                        scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                        assert scroll.widget().width()>scroll.viewport().width()
                        scroll.horizontalScrollBar().setValue(0)
                        check_geometry("overflow")
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior
                    assert window.size()==QSize(1080,700)
                finally:
                    for control,style in zip(controls,original_styles):
                        control.setStyleSheet(style)
                    app.processEvents()
                assert all(QFontMetrics(control.font()).height()==height
                           for control,height in zip(controls,normal_heights))
                if large:
                    for label in labels:
                        fit_and_reach(label,lang,False,"font restored","label")
        assert shrink_langs=={"zh","en"}
        panel.btn_read.click();assert entered.wait(5)
        panel.btn_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and panel._snapshot is None
        entered.clear();release.clear();panel.btn_read.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_report_and_tcp_independent(monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app import report as report_module
    from core.models import DiagnosticReport, CheckResult, Severity
    from core import local_tcp_listener as tcp
    import time
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    forbidden=Mock(side_effect=AssertionError("native provider forbidden"))
    monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["udp-report","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language()
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    page=ScenarioPage(SimpleNamespace(report=sentinel))
    udp,listener=page.local_udp,page.local_listener
    try:
        listener.port_input.setPlainText("443")
        owner=object();assert listener.begin(owner,"443")
        tcp_value=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
        listener.finish(owner,tcp_value)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
            udp.port_input.setPlainText("8080")
            for value in (ls.validate_result(payload()),ls.validate_result(payload(total=1,unknown=1)),ls.UdpEndpointSnapshot("unavailable"),ls.UdpEndpointSnapshot("capped"),ls.UdpEndpointSnapshot("malformed")):
                token=object();assert udp.begin(token,"8080");udp.finish(token,value)
                assert udp._snapshot==value and listener._snapshot==tcp_value and listener.port_input.toPlainText()=="443"
                udp.clear();assert udp._snapshot is None and listener._snapshot==tcp_value
                assert listener.port_input.toPlainText()=="443"
                udp.port_input.setPlainText("8080")
            assert page.state.report is sentinel
            assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_main_modal_reentry_other_lane_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    from core import local_tcp_listener as tcp
    app=QApplication.instance() or QApplication(["udp-reentry","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("UDP/native call forbidden"))
    monkeypatch.setattr(pw,"run_ps",forbidden)
    monkeypatch.setattr(mw,"read_owned_udp_endpoint",forbidden)
    entered=Event();release=Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,tcp.ListenerSnapshot("observed",0))
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    window=mw.MainWindow(st.AppState(settings=prefs),settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    udp,tcp_panel=window.scenario_page.local_udp,window.scenario_page.local_listener
    udp.port_input.setPlainText("8080");tcp_panel.port_input.setPlainText("443")
    def prime():
        token=object();assert udp.begin(token,"8080");udp.finish(token,ls.validate_result(payload()))
    errors=[];seen=[]
    def inspect_other_lane():
        try:
            dialog=udp._dialog;assert dialog.isVisible()
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            window._on_udp_requested("8080")
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is tcp_panel._owner
            assert window._udp_owner is None and udp._owner is None and udp._snapshot is None
            window._on_udp_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
            seen.append(True)
        except BaseException as exc:errors.append(exc)
        finally:
            if udp._dialog is not None and udp._dialog.isVisible():udp._dialog.reject()
    try:
        prime();QTimer.singleShot(0,inspect_other_lane);udp.btn_details.click()
        assert seen==[True] and not errors,errors
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert tcp_panel._snapshot==tcp.ListenerSnapshot("observed",0)
        assert udp._snapshot is None and not window._runner.busy
        # When a new admission loses ownership because the port was edited
        # A -> B -> A inside the modal rejection, do not launch it.
        def change_port():
            udp.port_input.setPlainText("8081");udp.port_input.setPlainText("8080")
        def inspect_sticky():
            try:
                udp._dialog.rejected.connect(change_port)
                window._on_udp_requested("8080")
                assert window._udp_owner is None and not window._pending_kind and not window._runner.busy
                assert udp._owner is None and udp._snapshot is None
                seen.append(True)
            except BaseException as exc:errors.append(exc)
            finally:
                if udp._dialog is not None and udp._dialog.isVisible():udp._dialog.reject()
        prime();QTimer.singleShot(0,inspect_sticky);udp.btn_details.click()
        assert seen==[True,True] and not errors,errors
        assert tcp_panel._snapshot==tcp.ListenerSnapshot("observed",0)
        def inspect_close():
            try:
                udp._dialog.rejected.connect(window.close)
                window._on_udp_requested("8080")
                assert window._closing and window._udp_owner is None and not window._runner.busy
                assert udp._owner is None and udp._snapshot is None
                seen.append(True)
            except BaseException as exc:errors.append(exc)
            finally:
                if udp._dialog is not None and udp._dialog.isVisible():udp._dialog.reject()
        prime();QTimer.singleShot(0,inspect_close);udp.btn_details.click()
        assert seen==[True,True,True] and not errors,errors
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
