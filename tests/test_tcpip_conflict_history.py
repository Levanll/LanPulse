"""Synthetic-only checks: never query a real Windows event log or network."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, tcpip_conflict_history as ch


def raw(counts=None, limited=False):
    return dict(state="observed", counts=[0, 0, 0] if counts is None else counts, limited=limited)


def sample():
    return ch.ConflictSnapshot("observed", (2, 2, 2), False)


def test_exact_envelope_and_status():
    assert ch.validate_result(raw([2, 2, 2])) == sample()
    assert ch.status_key(sample()) == "result"
    assert ch.status_key(ch.validate_result(raw())) == "empty"
    assert ch.status_key(ch.validate_result(raw([200, 0, 0], True))) == "capped"
    for state in ("disabled", "missing", "unavailable"):
        assert ch.validate_result({"state": state}) == ch.ConflictSnapshot(state)
        assert ch.status_key(ch.ConflictSnapshot(state)) == state
        assert ch.validate_result({"state": state, "secret": "PRIVATE"}) == ch.ConflictSnapshot("malformed")
    for bad in (None, [], {}, {"state": "bogus"}, {"state": []}, {"state": "malformed"},
                raw([0, 0]), raw([0, 0, 0, 0]), raw([True, 0, 0]), raw([1.0, 0, 0]),
                raw(["1", 0, 0]), raw([-1, 0, 0]), raw([201, 0, 0]), raw([101, 100, 0]),
                raw([199, 0, 0], True), raw(limited=1), raw(limited="true"),
                raw([{"address": "PRIVATE"}, 0, 0]), dict(raw(), address="PRIVATE")):
        assert ch.validate_result(bad) == ch.ConflictSnapshot("malformed")
    for bad in (ch.ConflictSnapshot("observed", (True, 0, 0)), ch.ConflictSnapshot("observed", [1, 0, 0]),
                ch.ConflictSnapshot("disabled", (0, 0, 0)), ch.ConflictSnapshot("unavailable", (), 1)):
        assert not ch.valid_result(bad)
        assert ch.status_key(bad) == "malformed"


def test_fixed_local_metadata_only_wrapper_fail_closed(monkeypatch):
    run=Mock(return_value=(0,json.dumps(raw([2,2,2]))))
    monkeypatch.setattr(pw,"run_ps",run)
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert ch.read_conflict_history()==ch.ConflictSnapshot();run.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    owner=object();assert ch.read_owned_conflict_history(owner=owner)==ch.ConflictReadResult(owner,sample())
    run.assert_called_once_with(ch._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    for expected in ("$log='System'","Provider[@Name=''Tcpip''] and EventID=4199",
                     "[DateTime]::UtcNow","$now.AddHours(-24)","$n -le 200",
                     "$q.ReverseDirection=$true","$q.TolerateQueryErrors=$false","$reader.BatchSize=1",
                     "$evt.TimeCreated $evt.ProviderName $evt.LogName $evt.Id"):
        assert script.count(expected)==1
    for forbidden in ("FormatDescription",".Message",".ToXml",".Properties",".MachineName",".RecordId",
                      "Get-WinEvent","wevtutil","EventLogSession","ClearLog","SaveChanges","Get-NetIPAddress",
                      "Set-NetIPInterface","ipconfig","Test-NetConnection","Resolve-DnsName","Microsoft-Windows-TCPIP"):
        assert forbidden not in script
    for rc in (-1,-2,1,False):
        run.return_value=(rc,"PRIVATE");assert ch.read_conflict_history()==ch.ConflictSnapshot()
    for output in (None,"","PRIVATE","x"*1025,json.dumps(raw())[:-1]+',"state":"observed"}',
                   json.dumps(dict(raw(),private="PRIVATE"))):
        run.return_value=(0,output);assert ch.read_conflict_history()==ch.ConflictSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE");assert ch.read_conflict_history()==ch.ConflictSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows PowerShell parser and synthetic reader only")
def test_windows_parser_and_synthetic_metadata_boundaries():
    exe=pw._powershell_exe();assert exe
    payload=base64.b64encode((pw._PS_PREFIX+ch._READ_PS).encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,"production wrapper syntax invalid"
    assert "EventLogReader" not in ch._COUNT_PS and "EventLogConfiguration" not in ch._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
$now=[DateTime]::new(2026,10,1,0,0,0,[DateTimeKind]::Utc)
$daylightStart=[TimeZoneInfo+TransitionTime]::CreateFixedDateRule([DateTime]::new(1,1,1,2,0,0),3,8)
$daylightEnd=[TimeZoneInfo+TransitionTime]::CreateFixedDateRule([DateTime]::new(1,1,1,2,0,0),11,1)
$rule=[TimeZoneInfo+AdjustmentRule]::CreateAdjustmentRule([DateTime]::new(2026,1,1),[DateTime]::new(2026,12,31),[TimeSpan]::FromHours(1),$daylightStart,$daylightEnd)
$zone=[TimeZoneInfo]::CreateCustomTimeZone('SYNTHETIC-ZONE',[TimeSpan]::FromHours(-5),'Synthetic','Standard','Daylight',[TimeZoneInfo+AdjustmentRule[]]@($rule))
if(Test-ConflictCivilTime ([DateTime]::new(2026,3,8,2,30,0)) $zone){throw 'DST invalid time accepted'}
if(Test-ConflictCivilTime ([DateTime]::new(2026,11,1,1,30,0)) $zone){throw 'DST ambiguous time accepted'}
if(-not (Test-ConflictCivilTime ([DateTime]::new(2026,7,1,12,0,0)) $zone)){throw 'normal synthetic time rejected'}
if((Get-ConflictBand $now ($now.AddHours(-2).ToLocalTime()) 'Tcpip' 'System' ([int32]4199)) -ne 1){throw 'local time failed'}
function New-FakeEvent {
    param($Time=$now,$Provider='Tcpip',$Channel='System',$Id=([int32]4199))
    $e=[pscustomobject]@{TimeCreated=$Time;ProviderName=$Provider;LogName=$Channel;Id=$Id;Disposed=0}
    $e|Add-Member -MemberType ScriptMethod -Name Dispose -Value { $this.Disposed++ }
    $e|Add-Member -MemberType ScriptProperty -Name Message -Value { throw 'Forbidden' }
    $e|Add-Member -MemberType ScriptProperty -Name Properties -Value { throw 'Forbidden' }
    $e|Add-Member -MemberType ScriptProperty -Name MachineName -Value { throw 'Forbidden' }
    $e|Add-Member -MemberType ScriptProperty -Name RecordId -Value { throw 'Forbidden' }
    $e|Add-Member -MemberType ScriptMethod -Name ToXml -Value { throw 'Forbidden' }
    $e
}
function New-FakeReader($events) {
    $r=[pscustomobject]@{records=@($events);reads=0}
    $r|Add-Member -MemberType ScriptMethod -Name ReadEvent -Value {
        $n=$this.reads; $this.reads++
        if($n -ge $this.records.Count){return $null}
        $this.records[$n]
    }
    $r
}
$events=@((New-FakeEvent -Time $now), (New-FakeEvent -Time ($now.AddHours(-1).AddTicks(1))),
          (New-FakeEvent -Time ($now.AddHours(-1))), (New-FakeEvent -Time ($now.AddHours(-6).AddTicks(1))),
          (New-FakeEvent -Time ($now.AddHours(-6))), (New-FakeEvent -Time ($now.AddHours(-24))))
$r=New-FakeReader $events
$good=Read-ConflictRecords $r $now
if($r.reads -ne 7 -or $good.limited -or ($good.counts -join ',') -ne '2,2,2'){throw 'time bins failed'}
foreach($ev in $events){if($ev.Disposed -ne 1){throw 'event not disposed'}}
foreach($n in @(0,1,199,200,201,202)){
    $many=@(for($i=0;$i -lt $n;$i++){New-FakeEvent})
    $r=New-FakeReader $many
    $cap=Read-ConflictRecords $r $now
    if($r.reads -ne [Math]::Min($n+1,201) -or $cap.limited -ne ($n -gt 200) -or $cap.counts[0] -ne [Math]::Min($n,200)){throw 'cap failed'}
    for($i=0;$i -lt $n;$i++){
        $expected=if($i -le 200){1}else{0}
        if($many[$i].Disposed -ne $expected){throw 'unexpected event disposal'}
    }
}
$bad=@((New-FakeEvent -Time ($now.AddTicks(1))), (New-FakeEvent -Time ($now.AddHours(-24).AddTicks(-1))),
       (New-FakeEvent -Time ([DateTime]::SpecifyKind($now,[DateTimeKind]::Unspecified))),
       (New-FakeEvent -Time $null),(New-FakeEvent -Time 'PRIVATE'),
       (New-FakeEvent -Provider 'tcpip'),(New-FakeEvent -Provider 'Microsoft-Windows-TCPIP'),
       (New-FakeEvent -Provider $null),(New-FakeEvent -Channel 'system'),(New-FakeEvent -Channel 'PRIVATE'),
       (New-FakeEvent -Id '4199'),(New-FakeEvent -Id ([int64]4199)),(New-FakeEvent -Id ([int32]4198)))
foreach($ev in $bad){
    $r=New-FakeReader @($ev);$rejected=$false
    try{Read-ConflictRecords $r $now|Out-Null}catch{$rejected=$true}
    if(-not $rejected -or $ev.Disposed -ne 1){throw 'malformed metadata accepted'}
}
$many=@(1..200|ForEach-Object {New-FakeEvent})+@((New-FakeEvent -Id 'bad'))
$r=New-FakeReader $many;$rejected=$false
try{Read-ConflictRecords $r $now|Out-Null}catch{$rejected=$true}
if(-not $rejected -or $r.reads -ne 201 -or $many[200].Disposed -ne 1){throw 'bad sentinel accepted'}
# Invalid metadata after a prior valid record must not yield partial counts.
$valid=New-FakeEvent;$invalid=New-FakeEvent -Provider 'PRIVATE';$r=New-FakeReader @($valid,$invalid)
$rejected=$false
try{Read-ConflictRecords $r $now|Out-Null}catch{$rejected=$true}
if(-not $rejected -or $valid.Disposed -ne 1 -or $invalid.Disposed -ne 1){throw 'partial data accepted'}
$good
'''
    actual=pw.run_ps_json(ch._COUNT_PS+fixture,timeout=15,require_output=True)
    assert ch.validate_result(actual)==sample()
    assert set(actual)=={"state","counts","limited"}
    assert "PRIVATE" not in json.dumps(actual)


def test_qt_explicit_owner_bilingual_details_and_clear():
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app=QApplication.instance() or QApplication(["conflict-history","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    page.setStyleSheet(QSS);page.resize(813,700);page.show();app.processEvents()
    reads=QSignalSpy(page.conflict_history_requested);stops=QSignalSpy(page.conflict_history_stop_requested)
    other=QSignalSpy(page.dhcp_history_requested)
    try:
        assert reads.count()==0 and not page.btn_conflict_details.isEnabled()
        page._scenario_scroll.ensureWidgetVisible(page.btn_conflict_history);page.btn_conflict_history.setFocus();app.processEvents()
        QTest.keyClick(page.btn_conflict_history,Qt.Key.Key_Space);assert reads.count()==1 and other.count()==0
        owner=object();assert page.begin_conflict_history(owner)
        assert not page.begin_conflict_history(object()) and page.btn_conflict_stop.isEnabled()
        page.finish_conflict_history(object(),sample());assert page._conflict_history is None
        page.finish_conflict_history(owner,sample())
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.conflict_history_status.text()==i18n.t("conflict_history.result")
            expected="\n".join(ch.display_lines(sample()));errors=[];seen=[]
            def inspect():
                seen.append(True);dialog=app.activeModalWidget()
                try:
                    assert dialog is page._conflict_dialog
                    dialog.resize(420,300);app.processEvents()
                    view=dialog.findChild(QPlainTextEdit)
                    assert view.isVisible() and view.isReadOnly() and view.tabChangesFocus()
                    assert view.toPlainText()==expected and view.accessibleName()==i18n.t("conflict_history.details")
                    assert "PRIVATE" not in expected and "4199" in page.conflict_history_hint.text()
                    assert view.horizontalScrollBar().maximum()==0 and view.viewport().height()>0
                    assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
                    view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents()
                    assert view.viewport().rect().intersects(view.cursorRect())
                except BaseException as exc:errors.append(exc)
                finally:
                    if dialog is not None:dialog.reject()
            QTimer.singleShot(0,inspect);page.btn_conflict_details.click()
            assert seen==[True] and not errors and page._conflict_dialog is None,errors
        owner=object();assert page.begin_conflict_history(owner)
        page.btn_conflict_stop.click();assert stops.count()==1
        page.stop_conflict_history(owner);page.finish_conflict_history(owner,sample())
        assert page._conflict_history is None and page.conflict_history_status.text()==i18n.t("conflict_history.cancelled")
        for state in (ch.ConflictSnapshot(),ch.ConflictSnapshot("disabled"),ch.ConflictSnapshot("missing"),
                      ch.ConflictSnapshot("malformed"),ch.validate_result(raw()),ch.validate_result(raw([200,0,0],True))):
            owner=object();assert page.begin_conflict_history(owner);page.finish_conflict_history(owner,state)
            assert page.conflict_history_status.text()==i18n.t("conflict_history."+ch.status_key(state))
            page.clear_conflict_history();assert page._conflict_history is None
            page.finish_conflict_history(owner,sample());assert page._conflict_history is None
        assert reads.count()==1 and other.count()==0 and page.state.report is sentinel
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_main_window_owner_wrapper_busy_stop_and_failure():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_conflict_history.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_conflict_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_conflict_history=lambda *a,**k:mw.MainWindow._finish_conflict_history(w,*a,**k)
    mw.MainWindow._on_conflict_history_requested(w)
    page.begin_conflict_history.assert_not_called();runner.run.assert_not_called()
    runner.busy=False;mw.MainWindow._on_conflict_history_requested(w)
    owner=w._conflict_owner;runner.run.assert_called_once_with(mw.read_owned_conflict_history,owner=owner)
    mw.MainWindow._on_conflict_history_stop_requested(w);page.stop_conflict_history.assert_called_once_with(owner)
    mw.MainWindow._dispatch_task_done(w,ch.ConflictReadResult(object(),sample()))
    page.finish_conflict_history.assert_called_once_with(owner,ch.ConflictSnapshot("malformed"))
    runner.run.return_value=False;mw.MainWindow._on_conflict_history_requested(w)
    assert w._conflict_owner is None and w._pending_kind==""
    assert page.finish_conflict_history.call_args.args[1]==ch.ConflictSnapshot()


def test_actual_main_narrow_lifecycle_no_probes(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["conflict-history-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[];expected=ch.validate_result(raw([100,99,1],True))
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set();assert release.wait(5)
        return ch.ConflictReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_conflict_history",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_conflict_history.click();assert window._runner.wait(1000);app.processEvents()
        assert page._conflict_history==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.conflict_history_hint,page.btn_conflict_history,page.btn_conflict_stop,
                            page.btn_conflict_details,page.btn_conflict_clear,page.conflict_history_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_conflict_history.click();assert entered.wait(5)
        page.btn_conflict_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._conflict_history is None
        entered.clear();release.clear();page.btn_conflict_history.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._conflict_history is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
