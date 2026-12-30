"""Synthetic MTU store observation; production provider delegates never execute."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, mtu_store_observation as mtu


def snap(state="observed", active=None, persistent=None):
    return mtu.MtuStoreSnapshot(state, active, persistent)


def payload(active=1500, persistent=1492):
    return {"state":"observed","active":active,"persistent":persistent}


def test_closed_mtu_store_fields():
    for a,b in ((68,68),(1500,1492),(1492,1500),(0xfffffffe,68)):
        value=mtu.validate_result(payload(a,b))
        assert value==snap("observed",a,b) and mtu.valid_result(value)
        assert mtu.status_key(value)==("same" if a==b else "different")
    assert mtu._WIRE_STATES=={"unavailable","none","multiple","capped","ambiguous"}
    assert "malformed" not in mtu._WIRE_STATES
    for key in mtu._STATES:
        assert mtu.validate_result({"state":key})==snap(key)
        assert mtu.validate_result({"state":key,"active":1500})==snap("malformed")
    for raw in (None,[],True,{},{"state":"observed"}, {**payload(),"alias":"PRIVATE"},
                {"state":"observed","active":1500}, {**payload(),"state":True}):
        assert mtu.validate_result(raw)==snap("malformed")
    for field in ("active","persistent"):
        for bad in (False,True,0,67,-1,0xffffffff,0x100000000,1500.0,float("nan"),float("inf"),None,[],{},"1500"):
            assert mtu.validate_result({**payload(),field:bad})==snap("malformed")
    for value in (None,snap("unavailable",1500,None),snap("observed",1500,False),
                  SimpleNamespace(state="observed",active=1500,persistent=1492)):
        assert not mtu.valid_result(value) and mtu.status_key(value)=="malformed"


def test_bounded_production_wrapper_and_closed_json(monkeypatch):
    run=Mock(return_value=(0,json.dumps(payload())))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    assert mtu.read_owned_mtu_store(owner=owner)==mtu.MtuStoreReadResult(owner,snap("observed",1500,1492))
    run.assert_called_once_with(mtu._READ_PS,timeout=10.0,merge_stderr=False)
    assert mtu._PROVIDER_PS.count(r"NetAdapter\Get-NetAdapter -IncludeHidden -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |")==1
    assert mtu._PROVIDER_PS.count(r"NetTCPIP\Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex $index -PolicyStore $store -ErrorAction Stop 2>$null 3>$null 4>$null 5>$null 6>$null |")==1
    assert "Select-Object -First 257" in mtu._PROVIDER_PS and "Select-Object -First 2" in mtu._PROVIDER_PS
    assert mtu._READ_PS.count("Observe-MtuStores $readAdapters $readStore")==1
    for forbidden in ("Set-NetIPInterface","netsh","Invoke-CimMethod","Set-CimInstance","Get-NetRoute",
                      "Get-NetIPAddress","IncludeAllCompartments","-CompartmentId","CimSession","ComputerName",
                      "Credential","RunAs","Start-Process","Test-NetConnection","ping.exe","MtuSize"):
        assert forbidden not in mtu._READ_PS
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE");assert mtu.read_mtu_store()==snap("unavailable")
    for data in (None,"","PRIVATE","x"*257,'{"state":"observed","active":1500,"active":1492,"persistent":1492}',
                 '{"state":"unavailable","state":"none"}',json.dumps({**payload(),"alias":"PRIVATE"}),
                 '{"state":"observed","active":1500,"persistent":1492} {"state":"none"}'):
        run.return_value=(0,data);assert mtu.read_mtu_store()==snap("malformed")
    run.return_value=(0,json.dumps({"state":"unavailable"}))
    assert mtu.read_mtu_store()==snap("unavailable")
    run.side_effect=RuntimeError("PRIVATE")
    assert mtu.read_mtu_store()==snap("unavailable")
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert mtu.read_mtu_store()==snap("unavailable");run.assert_not_called()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_injected_mtu_reads_no_provider():
    payload64=base64.b64encode((pw._PS_PREFIX+mtu._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and not result.stderr.strip()
    # Only the pure projector/orchestrator is evaluated. The production
    # module-qualified delegates are not included in this process.
    fixture=r"""
$ErrorActionPreference='Stop'
function New-MtuCim($class,$fields,$bad='',$missing='',$namespace='root/StandardCimv2') {
    $row=[Microsoft.Management.Infrastructure.CimInstance]::new($class,$namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    foreach($field in $fields){
        if($field[0] -ceq $missing){continue}
        $type=$field[1];$value=$field[2]
        if($field[0] -ceq $bad){$type='String';$value='PRIVATE'}
        [void]$row.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$value,$type,$f))
        $p=$row.CimInstanceProperties[$field[0]]
        if($p.CimType.ToString() -cne $type -or $p.Value.GetType() -ne $value.GetType()){throw 'Invalid synthetic type'}
    }
    $row
}
function New-MtuAdapter {
    param($guid='12345678-1234-1234-1234-1234567890ab',[uint32]$idx=7,$name='PRIVATE LAN',
          [bool]$hidden=$false,[bool]$hardware=$true,[bool]$virtual=$false,
          [uint32]$oper=1,[uint32]$media=1,$bad='',$missing='',$class='MSFT_NetAdapter',$namespace='root/StandardCimv2')
    New-MtuCim $class @(@('InterfaceGuid','String',$guid),@('InterfaceIndex','UInt32',$idx),@('Name','String',$name),
        @('Hidden','Boolean',$hidden),@('HardwareInterface','Boolean',$hardware),@('Virtual','Boolean',$virtual),
        @('InterfaceOperationalStatus','UInt32',$oper),@('MediaConnectState','UInt32',$media)) $bad $missing $namespace
}
function New-MtuIp {
    param([uint32]$idx=7,$alias='PRIVATE LAN',[uint16]$family=2,[byte]$store=1,[uint32]$compartment=1,
        [uint32]$mtu=1500,$bad='',$missing='',$class='MSFT_NetIPInterface',$namespace='root/StandardCimv2')
    New-MtuCim $class @(@('InterfaceIndex','UInt32',$idx),@('InterfaceAlias','String',$alias),@('AddressFamily','UInt16',$family),
        @('Store','UInt8',$store),@('CompartmentId','UInt32',$compartment),@('NlMtu','UInt32',$mtu)) $bad $missing $namespace
}
""" + mtu._PROJECT_PS + r"""
$good=New-MtuAdapter
$peer=New-MtuAdapter -guid '22345678-1234-1234-1234-1234567890ab' -idx 8 -name 'PRIVATE PEER'
$virtual=New-MtuAdapter -guid '32345678-1234-1234-1234-1234567890ab' -idx 9 -name 'PRIVATE VIRTUAL' -virtual $true
$active=New-MtuIp
$saved=New-MtuIp -store 0 -mtu 1492
function Assert-Shape($value,$state) {
    if($value.state -cne $state){throw 'Unexpected fixed state'}
    $expected=if($state -ceq 'observed'){3}else{1}
    if(@($value.PSObject.Properties).Count -ne $expected){throw 'Unexpected output shape'}
}
function Run-Fake($before,$after,$a,$b,$expect,$callsExpected) {
    $script:sequence=[Collections.Generic.List[string]]::new()
    $script:before=$before;$script:after=$after;$script:a=$a;$script:b=$b
    $readAdapters={
        $script:sequence.Add('adapter')
        if($script:sequence.Count -eq 1){$script:before;return}
        if($script:sequence.Count -ne 4){throw 'Unexpected census'}
        $script:after
    }
    $readStore={
        param($index,$store)
        if($index.GetType() -ne [uint32] -or $index -ne 7){throw 'Unexpected typed index'}
        $script:sequence.Add($store)
        if($store -ceq 'ActiveStore' -and $script:sequence.Count -eq 2){$script:a;return}
        if($store -ceq 'PersistentStore' -and $script:sequence.Count -eq 3){$script:b;return}
        throw 'Unexpected store call'
    }
    $values=@(Observe-MtuStores $readAdapters $readStore)
    if($values.Count -ne 1 -or ($script:sequence -join ',') -cne $callsExpected){throw 'Unexpected read sequence'}
    Assert-Shape $values[0] $expect
    return $values[0]
}
$all='adapter,ActiveStore,PersistentStore,adapter'
$p=Run-Fake @($good,$virtual) @($virtual,$good) @($active) @($saved) 'observed' $all
if($p.active -ne 1500 -or $p.persistent -ne 1492){throw 'MTU pair mismatch'}
foreach($pair in @(@(68,68),@(1500,1500),@(1492,1500),@(4294967294,68))){
    $p=Run-Fake @($good) @($good) @((New-MtuIp -mtu $pair[0])) @((New-MtuIp -store 0 -mtu $pair[1])) 'observed' $all
    if($p.active -ne $pair[0] -or $p.persistent -ne $pair[1]){throw 'Bound/value mismatch'}
}
foreach($row in @((New-MtuAdapter -hidden $true),(New-MtuAdapter -hardware $false),
                 (New-MtuAdapter -virtual $true),(New-MtuAdapter -oper 2 -media 2))){
    [void](Run-Fake @($row) @() @() @() 'none' 'adapter')
}
[void](Run-Fake @() @() @() @() 'none' 'adapter')
[void](Run-Fake @($good,$peer) @() @() @() 'multiple' 'adapter')
foreach($row in @((New-MtuAdapter -idx 0),(New-MtuAdapter -idx ([uint32]::MaxValue)),
  (New-MtuAdapter -guid '00000000-0000-0000-0000-000000000000'),(New-MtuAdapter -guid ('12345678-1234-1234-1234-1234567890ab'+[char]10)),
  (New-MtuAdapter -name ' PRIVATE'),(New-MtuAdapter -name 'PRIVATE*'),(New-MtuAdapter -name ('X'+[char]10)),
  (New-MtuAdapter -oper 4),(New-MtuAdapter -media 0),(New-MtuAdapter -media 3),
  (New-MtuAdapter -bad 'InterfaceIndex'),(New-MtuAdapter -missing 'HardwareInterface'),
  (New-MtuAdapter -hidden $true -missing 'Name'),(New-MtuAdapter -class 'MSFT_Other'),(New-MtuAdapter -namespace 'root/Other'),
  [pscustomobject]@{Name='PRIVATE'})){
    [void](Run-Fake @($row) @() @() @() 'ambiguous' 'adapter')
}
foreach($row in @((New-MtuAdapter -idx 8 -name 'OTHER'),(New-MtuAdapter -guid '22345678-1234-1234-1234-1234567890ab' -name 'OTHER'),
  (New-MtuAdapter -guid '22345678-1234-1234-1234-1234567890ab' -idx 8 -name 'private lan'))){
    [void](Run-Fake @($good,$row) @() @() @() 'ambiguous' 'adapter')
}
[void](Run-Fake @($good,$good) @() @() @() 'ambiguous' 'adapter')
[void](Run-Fake @(1..257 | ForEach-Object {$good}) @() @() @() 'capped' 'adapter')
$max=@($good)+@(1..255|ForEach-Object {New-MtuAdapter -idx ([uint32](100+$_)) -guid ('a2345678-1234-1234-1234-'+$_.ToString('D12')) -name ('V'+$_) -virtual $true})
[void](Run-Fake $max $max @($active) @($saved) 'observed' $all)
foreach($row in @((New-MtuIp -idx 8),(New-MtuIp -alias 'private lan'),(New-MtuIp -alias 'OTHER'),
  (New-MtuIp -family 23),(New-MtuIp -store 0),(New-MtuIp -compartment 0),(New-MtuIp -mtu 0),(New-MtuIp -mtu 67),
  (New-MtuIp -mtu ([uint32]::MaxValue)),(New-MtuIp -missing 'Store'),(New-MtuIp -bad 'NlMtu'),
  (New-MtuIp -class 'MSFT_Other'),(New-MtuIp -namespace 'root/other'),[pscustomobject]@{NlMtu=1500})){
    [void](Run-Fake @($good) @($good) @($row) @($saved) 'ambiguous' 'adapter,ActiveStore')
}
foreach($a in @(@{rows=@()},@{rows=@($active,$active)},@{rows=@($active,'PRIVATE')})){
    [void](Run-Fake @($good) @($good) $a.rows @($saved) 'ambiguous' 'adapter,ActiveStore')
}
foreach($b in @(@{rows=@()},@{rows=@($active)},@{rows=@((New-MtuIp -store 0 -compartment 2))},@{rows=@($saved,$saved)})){
    [void](Run-Fake @($good) @($good) @($active) $b.rows 'ambiguous' 'adapter,ActiveStore,PersistentStore')
}
foreach($after in @(@{rows=@()},@{rows=@($good,$peer)},@{rows=@((New-MtuAdapter -oper 2))},
  @{rows=@((New-MtuAdapter -idx 8))},@{rows=@((New-MtuAdapter -name 'PRIVATE RENAMED'))},@{rows=@((New-MtuAdapter -guid '22345678-1234-1234-1234-1234567890ab'))})){
    [void](Run-Fake @($good) $after.rows @($active) @($saved) 'ambiguous' $all)
}
$p=Observe-MtuStores {throw 'PRIVATE'} {throw 'PRIVATE'}
Assert-Shape $p 'unavailable'
$p=Observe-MtuStores {$good} {throw 'PRIVATE'}
Assert-Shape $p 'unavailable'
$p=Run-Fake @($good) @($good) @($active) @($saved) 'observed' $all
$p|ConvertTo-Json -Compress
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",fixture],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and not result.stderr.strip() and "PRIVATE" not in result.stdout
    assert json.loads(result.stdout)==payload()


def test_bilingual_pair_and_caution():
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for a,b in ((1500,1492),(68,68)):
                val=snap("observed",a,b)
                lines=mtu.display_lines(val)
                assert lines==[i18n.t("mtu_store."+mtu.status_key(val)),i18n.t("mtu_store.active",n=a),
                               i18n.t("mtu_store.persistent",n=b),i18n.t("mtu_store.caution")]
                assert all("⟦" not in line and "PRIVATE" not in line for line in lines)
            for key in mtu._STATES:
                assert mtu.display_lines(snap(key))==[i18n.t("mtu_store."+key),i18n.t("mtu_store.caution")]
            caution=mtu.display_lines(snap("none"))[-1]
            fragments=("并非原子快照","不一定是流量使用","VPN/WSL","不证明故障","显式覆盖","回滚基线","不改变设置","回滚仍不可用") if lang=="zh" else (
                "not an atomic snapshot","Not necessarily the adapter or path","VPN/WSL","or a fault","explicit override","rollback baseline","No probes or settings changes","rollback remain unavailable")
            assert all(fragment in caution for fragment in fragments)
    finally:i18n.set_language(old)

def test_qt_mtu_explicit_owner_bilingual_details_and_clear(monkeypatch):
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtGui import QTextCursor, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("no native provider"));monkeypatch.setattr(pw,"run_ps",forbidden)
    from app import report as report_module
    from core.models import DiagnosticReport, CheckResult, Severity
    import time
    # Stable render timestamp; the same report must serialize and render byte
    # for byte identically before and after this ephemeral observation.
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    app=QApplication.instance() or QApplication(["mtu-store","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language()
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    encoded=sentinel.to_json(indent=2)
    original_renders={}
    for language in ("zh","en"):
        i18n.set_language(language)
        original_renders[language]=(report_module._build_html(sentinel),report_module._build_text(sentinel),encoded)
    i18n.set_language(old)
    page=ScenarioPage(SimpleNamespace(report=sentinel))
    page.setStyleSheet(QSS);page.resize(813,700);page.show();app.processEvents()
    reads=QSignalSpy(page.mtu_store_requested);stops=QSignalSpy(page.mtu_store_stop_requested)
    other=QSignalSpy(page.proxy_env_requested)
    try:
        assert reads.count()==0 and not page.btn_mtu_store_details.isEnabled()
        page._scenario_scroll.ensureWidgetVisible(page.btn_mtu_store);page.btn_mtu_store.setFocus();app.processEvents()
        QTest.keyClick(page.btn_mtu_store,Qt.Key.Key_Space);assert reads.count()==1 and other.count()==0
        owner=object();assert page.begin_mtu_store(owner)
        assert not page.begin_mtu_store(object()) and page.btn_mtu_store_stop.isEnabled()
        page.finish_mtu_store(object(),snap("observed",1500,1492));assert page._mtu_store is None
        page.finish_mtu_store(owner,snap("observed",1500,1492))
        assert page._mtu_store==snap("observed",1500,1492)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            baseline=original_renders[lang]
            assert baseline==(report_module._build_html(sentinel),report_module._build_text(sentinel),sentinel.to_json(indent=2))
            assert baseline[2]==encoded and page.state.report is sentinel
            for value in [snap("observed",1500,1492),snap("observed",68,68),*(snap(key) for key in sorted(mtu._STATES))]:
                owner=object();assert page.begin_mtu_store(owner);page.finish_mtu_store(owner,value)
                assert page._mtu_store==value and page.mtu_store_status.text()==i18n.t("mtu_store."+mtu.status_key(value))
                lines=mtu.display_lines(value)
                expected_lines=[i18n.t("mtu_store."+mtu.status_key(value))]
                if value.state == "observed":
                    expected_lines.extend((i18n.t("mtu_store.active",n=value.active),i18n.t("mtu_store.persistent",n=value.persistent)))
                expected_lines.append(i18n.t("mtu_store.caution"))
                assert lines==expected_lines
                expected="\n".join(lines);errors=[];seen=[]
                def inspect():
                    seen.append(True);dialog=app.activeModalWidget()
                    try:
                        assert dialog is page._mtu_store_dialog
                        dialog.resize(420,300);app.processEvents()
                        view=dialog.findChild(QPlainTextEdit)
                        old_height=QFontMetrics(view.font()).height()
                        view.setStyleSheet(f"font-size:{max(16, (old_height*5+3)//4)}px;")
                        app.processEvents()
                        assert QFontMetrics(view.font()).height()>old_height
                        assert view.isVisible() and view.isReadOnly() and view.tabChangesFocus()
                        assert view.toPlainText()==expected and view.accessibleName()==i18n.t("mtu_store.details")
                        assert "PRIVATE" not in expected and "IPv4 MTU" in page.mtu_store_hint.text()
                        assert view.horizontalScrollBar().maximum()==0 and view.viewport().height()>0
                        assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
                        assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
                        close,=dialog.findChildren(QPushButton)
                        assert close.isVisible() and close.text()==i18n.t("btn.close")
                        assert dialog.rect().contains(close.mapTo(dialog,QPoint(0,0)))
                        assert dialog.rect().contains(close.mapTo(dialog,QPoint(close.width()-1,close.height()-1)))
                        view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents()
                        assert view.viewport().rect().intersects(view.cursorRect())
                    except BaseException as exc:errors.append(exc)
                    finally:
                        if dialog is not None:dialog.reject()
                QTimer.singleShot(0,inspect);page.btn_mtu_store_details.click()
                assert seen==[True] and not errors and page._mtu_store_dialog is None,errors
            assert page.state.report is sentinel
            assert baseline==(report_module._build_html(sentinel),report_module._build_text(sentinel),sentinel.to_json(indent=2))
        # A new owned request invalidates an already open modal, with no
        # stale payload or second dialog even on synchronous re-entry.
        prior=object();assert page.begin_mtu_store(prior);page.finish_mtu_store(prior,snap("observed",1500,1492))
        next_owner=object();errors=[];seen=[]
        def invalidate_open():
            dialog=app.activeModalWidget()
            try:
                assert dialog is page._mtu_store_dialog and dialog.isVisible()
                page._view_mtu_store()
                assert dialog is page._mtu_store_dialog and dialog.isVisible()
                assert page.begin_mtu_store(next_owner)
                assert not dialog.isVisible() and page._mtu_store is None
                assert not page.btn_mtu_store_details.isEnabled()
                page.finish_mtu_store(prior,snap("observed",1500,1492))
                assert page._mtu_store is None and page._mtu_store_owner is next_owner
                seen.append(True)
            except BaseException as exc:errors.append(exc)
            finally:
                if dialog is not None:dialog.reject()
        QTimer.singleShot(0,invalidate_open);page.btn_mtu_store_details.click()
        assert seen==[True] and not errors and page._mtu_store_dialog is None,errors
        page.finish_mtu_store(next_owner,snap("observed",1500,1492))
        owner=object();assert page.begin_mtu_store(owner)
        page.btn_mtu_store_stop.click();assert stops.count()==1
        page.stop_mtu_store(owner);page.finish_mtu_store(owner,snap("observed",1500,1492))
        assert page._mtu_store is None and page.mtu_store_status.text()==i18n.t("mtu_store.cancelled")
        for state in (mtu.MtuStoreSnapshot(),snap("observed",68,68),
                      mtu.MtuStoreSnapshot("malformed"),snap("observed",1500,1492)):
            owner=object();assert page.begin_mtu_store(owner);page.finish_mtu_store(owner,state)
            assert page.mtu_store_status.text()==i18n.t("mtu_store."+mtu.status_key(state))
            page.clear_mtu_store();assert page._mtu_store is None
            page.finish_mtu_store(owner,snap("observed",1500,1492));assert page._mtu_store is None
        assert reads.count()==1 and other.count()==0 and page.state.report is sentinel
        assert sentinel.to_json(indent=2)==encoded
        forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_mtu_main_window_owner_wrapper_busy_stop_and_failure():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock(_mtu_store_owner=None)
    def begin(owner):
        page._mtu_store_owner=owner
        return True
    def finish(owner, value):
        if page._mtu_store_owner is owner:
            page._mtu_store_owner=None
    page.begin_mtu_store.side_effect=begin
    page.finish_mtu_store.side_effect=finish
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_mtu_store_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_mtu_store=lambda *a,**k:mw.MainWindow._finish_mtu_store(w,*a,**k)
    mw.MainWindow._on_mtu_store_requested(w)
    page.begin_mtu_store.assert_not_called();runner.run.assert_not_called()
    runner.busy=False;w._pending_kind=""
    mw.MainWindow._on_mtu_store_requested(w)
    owner=w._mtu_store_owner;runner.run.assert_called_once_with(mw.read_owned_mtu_store,owner=owner)
    mw.MainWindow._on_mtu_store_stop_requested(w);page.stop_mtu_store.assert_called_once_with(owner)
    mw.MainWindow._dispatch_task_done(w,mtu.MtuStoreReadResult(object(),snap("observed",1500,1492)))
    page.finish_mtu_store.assert_called_once_with(owner,mtu.MtuStoreSnapshot("malformed"))
    runner.run.return_value=False;mw.MainWindow._on_mtu_store_requested(w)
    assert w._mtu_store_owner is None and w._pending_kind==""
    assert page.finish_mtu_store.call_args.args[1]==mtu.MtuStoreSnapshot()

    # Synchronous modal rejection in begin may reenter an unrelated lane
    # or close, or replace the page owner. Only the abandoned request's
    # exact page owner can be cleared; no runner call or pending overwrite.
    for mode in ("other_lane","pending_only","close","owner","page_owner"):
        runner.reset_mock();page.reset_mock();runner.busy=False
        w._pending_kind="";w._closing=False;w._mtu_store_owner=None
        page._mtu_store_owner=None
        new_owner=object();captured=[]
        def begin_reentrant(owner):
            captured.append(owner)
            page._mtu_store_owner=owner
            if mode=="other_lane":
                runner.busy=True;w._pending_kind="repair"
            elif mode=="pending_only":
                w._pending_kind="update"
            elif mode=="close":
                w._closing=True
            elif mode=="owner":
                w._mtu_store_owner=new_owner;w._pending_kind="mtu_store"
            elif mode=="page_owner":
                page._mtu_store_owner=new_owner
            return True
        page.begin_mtu_store.side_effect=begin_reentrant
        mw.MainWindow._on_mtu_store_requested(w)
        assert len(captured)==1
        runner.run.assert_not_called();runner.cancel.assert_not_called()
        assert w._pending_kind=={"other_lane":"repair","pending_only":"update","owner":"mtu_store"}.get(mode,"")
        assert w._mtu_store_owner is (new_owner if mode=="owner" else None)
        assert w._closing is (mode=="close")
        assert runner.busy is (mode=="other_lane")
        if mode=="page_owner":
            assert page._mtu_store_owner is new_owner
            page.finish_mtu_store.assert_not_called()
        else:
            page.finish_mtu_store.assert_called_once_with(captured[0],None)
            assert page._mtu_store_owner is None
        # A late abandoned page delivery does not overwrite a newer owner.
        from app.ui.pages.scenario import ScenarioPage
        dummy=SimpleNamespace(_mtu_store_owner=new_owner)
        ScenarioPage.finish_mtu_store(dummy,captured[0],snap("observed",1500,1492))
        assert dummy._mtu_store_owner is new_owner


def test_actual_mtu_main_narrow_lifecycle_no_probes(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QFontMetrics, QFont
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication,QMessageBox,QLabel
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["mtu-store-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[];expected=snap("observed",1500,1492)
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set();assert release.wait(5)
        return mtu.MtuStoreReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_mtu_store",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_mtu_store.click();assert window._runner.wait(1000);app.processEvents()
        assert page._mtu_store==expected and finished.count()==1
        scroll=page._scenario_scroll
        controls=(page.mtu_store_hint,page.btn_mtu_store,page.btn_mtu_store_stop,
                  page.btn_mtu_store_details,page.btn_mtu_store_clear,page.mtu_store_status)
        labels=(page.mtu_store_hint,page.mtu_store_status)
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
                raise AssertionError(("MTU store panel geometry",lang,large,mode,index,sample))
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
                        assert page.mtu_store_hint.text()==i18n.t("mtu_store.hint")
                        assert page.mtu_store_status.text()==i18n.t("mtu_store.different")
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
                        for value in (snap("unavailable"),snap("malformed"),snap("multiple"),snap("ambiguous")):
                            token=object();assert page.begin_mtu_store(token)
                            page.finish_mtu_store(token,value)
                            assert page.mtu_store_status.text()==i18n.t("mtu_store."+value.state)
                            fit_and_reach(page.mtu_store_status,lang,large,mode,"status:"+value.state)
                        token=object();assert page.begin_mtu_store(token)
                        page.finish_mtu_store(token,expected)
                        assert page._mtu_store==expected
                        fit_and_reach(page.mtu_store_status,lang,large,mode,"status:restored")
                        page.clear_mtu_store();app.processEvents()
                        assert page._mtu_store is None and not page.mtu_store_status.isVisible()
                        token=object();assert page.begin_mtu_store(token)
                        page.finish_mtu_store(token,expected)
                        assert page._mtu_store==expected and page.mtu_store_status.isVisible()
                        fit_and_reach(page.mtu_store_status,lang,large,mode,"status:reshown")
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
        page.btn_mtu_store.click();assert entered.wait(5)
        page.btn_mtu_store_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._mtu_store is None
        entered.clear();release.clear();page.btn_mtu_store.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._mtu_store is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
