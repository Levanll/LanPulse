"""Synthetic local DHCP Admin log evidence; never open any live log."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import dhcp_history as dh, i18n, platform_win as pw


def row(a=0,b=0,c=0):
    return {"id1001":a,"id1002":b,"other":c}


def raw(rows=None,limited=False):
    return {"state":"observed","buckets":rows if rows is not None else [row() for _ in range(3)],"limited":limited}


def mixed():
    return dh.DhcpHistory("observed",((1,1,0),(0,1,1),(1,0,1)),False)


def test_strict_envelope_coverage():
    assert dh.validate_result(raw([row(1,1),row(0,1,1),row(1,0,1)])) == mixed()
    for state in ("unavailable","disabled","missing"):
        assert dh.validate_result({"state":state}) == dh.DhcpHistory(state)
        assert dh.validate_result({"state":state,"extra":"private"}) == dh.DhcpHistory()
    for bad in (None,[],{}, {"state":[]}, {"state":"bogus"}, raw([row(),row()]),
                raw([row(),row(),{"other":1}]), raw([row(-1),row(),row()]),
                raw([row(True),row(),row()]), raw([row("1"),row(),row()]),
                raw([row(1.0),row(),row()]), raw([row(201),row(),row()]),
                raw([row(100),row(101),row()]), raw([row(199),row(),row()],True),
                raw(limited=1), raw([row(),row(),dict(row(), PRIVATE="secret")]),
                dict(raw(),extra="secret")):
        assert dh.validate_result(bad) == dh.DhcpHistory()
    assert dh.validate_result(raw([row(200),row(),row()],True)).limited
    assert not dh.valid_result(dh.DhcpHistory("observed",((True,0,0),)*3))
    assert not dh.valid_result(dh.DhcpHistory("disabled",(),1))
    assert not dh.valid_result(dh.DhcpHistory("missing",((0,0,0),)*3))


def test_fixed_read_only_command(monkeypatch):
    fake=Mock(return_value=raw())
    monkeypatch.setattr(pw,"run_ps_json",fake)
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert dh.read_dhcp_history()==dh.DhcpHistory()
    fake.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    assert dh.read_dhcp_history()==dh.DhcpHistory("observed",((0,0,0),)*3)
    fake.assert_called_once_with(dh._READ_PS,timeout=5.0,require_output=True)
    assert "Microsoft-Windows-Dhcp-Client/Admin" in dh._READ_PS
    assert "Provider[@Name=''Microsoft-Windows-Dhcp-Client'']" in dh._READ_PS
    assert "Level=1 or Level=2 or Level=3" in dh._READ_PS
    assert "$n -le 200" in dh._READ_PS
    assert "$q.ReverseDirection=$true" in dh._READ_PS and "$q.TolerateQueryErrors=$false" in dh._READ_PS
    assert dh._READ_PS.count("$reader.BatchSize=1")==1
    assert dh._READ_PS.index("EventLogReader]::new($q)") < dh._READ_PS.index("$reader.BatchSize=1") < dh._READ_PS.index("Read-DhcpHistoryRecords $reader $now",dh._READ_PS.index("$reader.BatchSize=1"))
    for forbidden in ("FormatDescription",".Message",".ToXml",".Properties",".MachineName",".RecordId",
                      "Get-WinEvent","wevtutil","/Operational","ipconfig","SaveChanges","ClearLog","EventLogSession"):
        assert forbidden not in dh._READ_PS
    for exc in (pw.PowerShellJSONError("private"),RuntimeError("private")):
        fake.side_effect=exc
        assert dh.read_dhcp_history()==dh.DhcpHistory()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows parser and fake event records only")
def test_windows_parser_and_entire_synthetic_reader(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script)
        return 0,json.dumps(raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,"run_ps",capture)
        assert dh.read_dhcp_history().state=="observed"
    exe=pw._powershell_exe()
    assert exe and len(captured)==1
    payload=base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,"production wrapper syntax invalid"
    assert "EventLogReader" not in dh._COUNT_PS and "EventLogConfiguration" not in dh._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
$now=[DateTime]::new(2026,10,1,0,0,0,[DateTimeKind]::Utc)
# Construct a synthetic timezone object; never change or depend on the OS DST configuration.
$daylightStart=[TimeZoneInfo+TransitionTime]::CreateFixedDateRule([DateTime]::new(1,1,1,2,0,0),3,8)
$daylightEnd=[TimeZoneInfo+TransitionTime]::CreateFixedDateRule([DateTime]::new(1,1,1,2,0,0),11,1)
$rule=[TimeZoneInfo+AdjustmentRule]::CreateAdjustmentRule([DateTime]::new(2026,1,1),[DateTime]::new(2026,12,31),[TimeSpan]::FromHours(1),$daylightStart,$daylightEnd)
$zone=[TimeZoneInfo]::CreateCustomTimeZone('SYNTHETIC-ZONE',[TimeSpan]::FromHours(-5),'Synthetic','Standard','Daylight',[TimeZoneInfo+AdjustmentRule[]]@($rule))
if(Test-DhcpHistoryCivilTime ([DateTime]::new(2026,3,8,2,30,0)) $zone){throw 'DST invalid time accepted'}
if(Test-DhcpHistoryCivilTime ([DateTime]::new(2026,11,1,1,30,0)) $zone){throw 'DST ambiguous time accepted'}
if(-not (Test-DhcpHistoryCivilTime ([DateTime]::new(2026,7,1,12,0,0)) $zone)){throw 'normal synthetic time rejected'}
# A normal system-local conversion of a fixed UTC instant exercises actual local-to-UTC arithmetic.
$local=Get-DhcpHistoryBand $now ($now.AddHours(-2).ToLocalTime()) 'Microsoft-Windows-Dhcp-Client' 'Microsoft-Windows-Dhcp-Client/Admin' ([byte]2) ([int32]1001)
if($local.band -ne 1 -or $local.key -ne 'id1001'){throw 'normal Local conversion failed'}
function New-FakeEvent {
    param($Time=$now,$Provider='Microsoft-Windows-Dhcp-Client',$Channel='Microsoft-Windows-Dhcp-Client/Admin',$Level=([byte]2),$Id=([int32]1001))
    $e=[pscustomobject]@{TimeCreated=$Time;ProviderName=$Provider;LogName=$Channel;Level=$Level;Id=$Id;Disposed=0}
    $e|Add-Member -MemberType ScriptMethod -Name Dispose -Value { $this.Disposed++ }
    $e|Add-Member -MemberType ScriptProperty -Name Message -Value { throw 'Raw message forbidden' }
    $e|Add-Member -MemberType ScriptProperty -Name Properties -Value { throw 'Raw properties forbidden' }
    $e|Add-Member -MemberType ScriptMethod -Name ToXml -Value { throw 'Raw XML forbidden' }
    $e
}
function New-FakeReader($records) {
    $r=[pscustomobject]@{records=@($records);reads=0}
    $r|Add-Member -MemberType ScriptMethod -Name ReadEvent -Value {
        $index=$this.reads
        $this.reads++
        if($index -ge $this.records.Count){return $null}
        return $this.records[$index]
    }
    $r
}
$events=@(
    (New-FakeEvent -Time $now -Level ([byte]1)),
    (New-FakeEvent -Time ($now.AddHours(-1).AddTicks(1)) -Id ([int32]1002)),
    (New-FakeEvent -Time ($now.AddHours(-1)) -Id ([int32]1002)),
    (New-FakeEvent -Time ($now.AddHours(-6).AddTicks(1)) -Id ([int32]999) -Level ([byte]3)),
    (New-FakeEvent -Time ($now.AddHours(-6))),
    (New-FakeEvent -Time ($now.AddHours(-24)) -Id ([int32]999))
)
$r=New-FakeReader $events
$good=Read-DhcpHistoryRecords $r $now
if($r.reads -ne 7 -or $good.limited -or $good.state -ne 'observed'){throw 'six events failed'}
foreach($ev in $events){if($ev.Disposed -ne 1){throw 'record not disposed'}}
$many=@(1..202|ForEach-Object { New-FakeEvent })
$r=New-FakeReader $many
$cap=Read-DhcpHistoryRecords $r $now
if($r.reads -ne 201 -or -not $cap.limited -or $cap.buckets[0].id1001 -ne 200 -or $many[200].Disposed -ne 1 -or $many[201].Disposed -ne 0){throw 'cap boundary failed'}
$r=New-FakeReader @($many[0..199])
$boundary=Read-DhcpHistoryRecords $r $now
if($r.reads -ne 201 -or $boundary.limited -or $boundary.buckets[0].id1001 -ne 200){throw '200 exact failed'}
$r=New-FakeReader @()
$empty=Read-DhcpHistoryRecords $r $now
if($empty.state -ne 'observed' -or $empty.limited -or $r.reads -ne 1){throw 'empty failed'}
$bad=@(
    (New-FakeEvent -Time ($now.AddTicks(1))),
    (New-FakeEvent -Time ($now.AddHours(-24).AddTicks(-1))),
    (New-FakeEvent -Time ([DateTime]::SpecifyKind($now,[DateTimeKind]::Unspecified))),
    (New-FakeEvent -Time $null),
    (New-FakeEvent -Time 'PRIVATE'),
    (New-FakeEvent -Provider 'PRIVATE'),
    (New-FakeEvent -Channel 'PRIVATE'),
    (New-FakeEvent -Level ([byte]4)),
    (New-FakeEvent -Level ([byte]0)),
    (New-FakeEvent -Level ([int32]2)),
    (New-FakeEvent -Id '1001'),
    (New-FakeEvent -Id ([int32]-1)),
    (New-FakeEvent -Id ([int32]65536))
)
foreach($ev in $bad){
    $r=New-FakeReader @($ev)
    $rejected=$false
    try{Read-DhcpHistoryRecords $r $now|Out-Null}catch{$rejected=$true}
    if(-not $rejected -or $ev.Disposed -ne 1){throw 'malformed metadata accepted'}
}
$many=@(1..200|ForEach-Object { New-FakeEvent })+@((New-FakeEvent -Id 'bad'))
$r=New-FakeReader $many
$rejected=$false
try{Read-DhcpHistoryRecords $r $now|Out-Null}catch{$rejected=$true}
if(-not $rejected -or $r.reads -ne 201 -or $many[200].Disposed -ne 1){throw 'bad sentinel accepted'}
$good
'''
    actual=pw.run_ps_json(dh._COUNT_PS+fixture,timeout=15,require_output=True)
    assert dh.validate_result(actual)==mixed()
    assert set(actual)=={"state","buckets","limited"}
    assert "PRIVATE" not in json.dumps(actual)


def test_bilingual_result_and_explicit_button():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app=QApplication.instance() or QApplication(["dhcp-history","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS)
        page.resize(810,640);page.show();app.processEvents()
        spy=QSignalSpy(page.dhcp_history_requested);wlan=QSignalSpy(page.wlan_history_requested)
        assert spy.count()==0 and page.dhcp_history_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_dhcp_history)
        page.btn_dhcp_history.setFocus();app.processEvents()
        QTest.keyClick(page.btn_dhcp_history,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_dhcp_history();assert not page.btn_dhcp_history.isEnabled()
        page.btn_dhcp_history.click();assert spy.count()==1
        page.finish_dhcp_history(mixed())
        for lang in ("en","zh"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            lines=dh.display_lines(mixed())
            assert lines[0]==i18n.t("dhcp_history.total",n=6) and lines[-1]==i18n.t("dhcp_history.caution")
            assert page.dhcp_history_result.text()=="\n".join(lines)
            scroll.ensureWidgetVisible(page.dhcp_history_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.dhcp_history_result.isVisible()
            assert i18n.t("dhcp_history.empty") in dh.display_lines(dh.validate_result(raw()))
            assert i18n.t("dhcp_history.limited") in dh.display_lines(dh.validate_result(raw([row(200),row(),row()],True)))
            assert dh.display_lines(dh.DhcpHistory("PRIVATE"))==[i18n.t("dhcp_history.unavailable")]
            assert all("⟦" not in x and "PRIVATE" not in x for x in lines)
        page.begin_dhcp_history();page.finish_dhcp_history(None)
        assert page.btn_dhcp_history.isEnabled() and page.dhcp_history_result.isHidden()
        assert page.state.report is sentinel and wlan.count()==0
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(previous);app.processEvents()

def test_shared_runner_ownership_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['dhcp-history-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=mixed()
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_dhcp_history',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_dhcp_history.isEnabled();page.btn_dhcp_history.click()
        assert entered.wait(5) and window._runner.busy
        window._on_dhcp_history_requested();assert window._pending_kind=='dhcp_history' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.dhcp_history_result.text()=='\n'.join(dh.display_lines(value))
        with monkeypatch.context() as patch:
            patch.setattr(window._runner, "run", Mock(return_value=False))
            page.btn_dhcp_history.click()
            assert window._pending_kind == "" and page.btn_dhcp_history.isEnabled()
            assert page.dhcp_history_result.text() == i18n.t("dhcp_history.unavailable")
        entered.clear();release.clear();page.btn_dhcp_history.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.dhcp_history_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
