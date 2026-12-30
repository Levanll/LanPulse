"""Synthetic connection-cost observations. No actual WinRT getter or network."""
import base64
from itertools import product
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, connection_cost as cc


def raw(kind="fixed", flags=(True, False, None, False)):
    return {"state":"observed","cost":kind,"flags":dict(zip(cc._FLAGS,flags))}


def sample():
    return cc.CostSnapshot("observed","fixed",(True, False, None, False))


def test_closed_state_exact_flags_and_envelope():
    assert cc.validate_result(raw())==sample()
    for kind in ("unknown","unrestricted","fixed","variable"):
        for flags in product((True,False,None),repeat=4):
            value=cc.validate_result(raw(kind,flags))
            assert value==cc.CostSnapshot("observed",kind,flags)
            assert cc.valid_result(value) and cc.status_key(value)=="result"
    for state in ("no_profile","unavailable"):
        value=cc.validate_result({"state":state})
        assert value==cc.CostSnapshot(state) and cc.valid_result(value)
        assert cc.status_key(value)==state
    for bad in (None, [], {}, {"state":True}, {"state":"observed"},
                {"state":"no_profile","cost":"unknown"}, {"state":"malformed"},
                raw(True),raw(2),raw("metered"),raw(None),raw([]),
                raw(flags=(True,False,0,None)),raw(flags=("false",True,None,None)),
                raw(flags=([],True,None,None)),raw(flags=(True,)),
                dict(raw(),flags={"background":True,"approaching":False,"over":None,"roaming":False,"profile":"PRIVATE"}),
                dict(raw(),flags=[]),dict(raw(),profile="PRIVATE")):
        assert cc.validate_result(bad)==cc.CostSnapshot("malformed")
    for bad in (None, cc.CostSnapshot(True),cc.CostSnapshot("unavailable","unknown"),
                cc.CostSnapshot("observed","fixed",(True,False,1,None)),
                cc.CostSnapshot("observed","fixed",[True,False,None,None]),
                cc.CostSnapshot("observed","fixed",(True,)),
                cc.CostSnapshot("observed",None,(True,False,None,None))):
        assert not cc.valid_result(bad) and cc.status_key(bad)=="malformed"


def test_fixed_local_wrapper_fail_closed_no_profile_enumeration(monkeypatch):
    run=Mock(return_value=(0,json.dumps(raw())))
    monkeypatch.setattr(pw,"run_ps",run);monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert cc.read_connection_cost()==cc.CostSnapshot();run.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    owner=object()
    assert cc.read_owned_connection_cost(owner=owner)==cc.CostReadResult(owner,sample())
    run.assert_called_once_with(cc._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    for expected in ("::GetInternetConnectionProfile()",".GetConnectionCost()",
                     "$kind.GetType() -ne $enumType","[Enum]::GetUnderlyingType($enumType)",
                     "BackgroundDataUsageRestricted","ApproachingDataLimit","OverDataLimit","Roaming"):
        assert script.count(expected)==1
    for forbidden in ("GetConnectionProfiles","FindConnectionProfiles","GetDataPlanStatus","GetNetworkUsageAsync",
                      "GetLocalUsage","WlanConnectionProfileDetails","WwanConnectionProfileDetails","ProfileName",
                      "NetworkAdapter","GetNetworkConnectivityLevel","GetSignalBars","NetworkCostType.ToString",
                      "Invoke-WebRequest","Resolve-DnsName","Get-NetConnectionProfile","Set-NetConnectionProfile"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE");assert cc.read_connection_cost()==cc.CostSnapshot()
    for output in (None,"","PRIVATE","x"*513,'{"state":"no_profile","state":"unavailable"}',
                   '{"state":"observed","cost":"fixed","flags":{"background":true,"background":false,"approaching":true,"over":false,"roaming":false}}',
                   json.dumps(dict(raw(),profile="PRIVATE")),'{"state":"observed","cost":2}'):
        run.return_value=(0,output);assert cc.read_connection_cost()==cc.CostSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE");assert cc.read_connection_cost()==cc.CostSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows PowerShell parser and synthetic cost object only")
def test_windows_parser_strict_enum_identity_and_independent_flags():
    exe=pw._powershell_exe();assert exe
    payload=base64.b64encode((pw._PS_PREFIX+cc._READ_PS).encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,"production wrapper syntax invalid"
    assert "GetInternetConnectionProfile" not in cc._FIELDS_PS and "GetConnectionCost" not in cc._FIELDS_PS
    fixture=r'''
$ErrorActionPreference='Stop'
# Use in-memory CLR enum types, not a C# compiler child process. The
# synthetic projector still receives real, distinct boxed enum values.
$assembly=[System.Reflection.Emit.AssemblyBuilder]::DefineDynamicAssembly(
    [System.Reflection.AssemblyName]::new('LanPulseSyntheticCostFixture'),
    [System.Reflection.Emit.AssemblyBuilderAccess]::Run)
$module=$assembly.DefineDynamicModule('SyntheticCostFixture')
function New-CostFixtureEnum([string]$name,[type]$underlying,$members) {
    $builder=$module.DefineEnum($name,[System.Reflection.TypeAttributes]::Public,$underlying)
    foreach($key in $members.Keys) {
        $value=$members[$key]
        if($value.GetType() -ne $underlying) { throw 'Wrong synthetic literal type' }
        [void]$builder.DefineLiteral([string]$key,$value)
    }
    return $builder.CreateType()
}
$synthetic=New-CostFixtureEnum 'SyntheticCost' ([int32]) ([ordered]@{
    Unknown=[int32]0;Unrestricted=[int32]1;Fixed=[int32]2;Variable=[int32]3;Other=[int32]9})
$other=New-CostFixtureEnum 'OtherCost' ([int32]) ([ordered]@{Fixed=[int32]2})
$wide=New-CostFixtureEnum 'WideCost' ([uint32]) ([ordered]@{Fixed=[uint32]2})
if(-not $synthetic.IsEnum -or -not $other.IsEnum -or -not $wide.IsEnum -or
   $synthetic -eq $other -or $synthetic -eq $wide -or $other -eq $wide -or
   [Enum]::GetUnderlyingType($synthetic) -ne [int32] -or
   [Enum]::GetUnderlyingType($other) -ne [int32] -or
   [Enum]::GetUnderlyingType($wide) -ne [uint32]) { throw 'Wrong synthetic enum identity' }
function New-CheckedCostValue([type]$enumType,$number,[string]$name) {
    if($number.GetType() -ne [Enum]::GetUnderlyingType($enumType)) { throw 'Wrong boxed numeric type' }
    $value=[Enum]::ToObject($enumType,$number)
    $roundtrip=[Convert]::ChangeType($value,[Enum]::GetUnderlyingType($enumType),[Globalization.CultureInfo]::InvariantCulture)
    if($value.GetType() -ne $enumType -or -not [Enum]::IsDefined($enumType,$value) -or
       [Enum]::GetName($enumType,$value) -cne $name -or
       $roundtrip.GetType() -ne $number.GetType() -or $roundtrip -ne $number) { throw 'Wrong synthetic enum member' }
    return $value
}
$unknown=New-CheckedCostValue $synthetic ([int32]0) 'Unknown'
$unrestricted=New-CheckedCostValue $synthetic ([int32]1) 'Unrestricted'
$fixed=New-CheckedCostValue $synthetic ([int32]2) 'Fixed'
$variable=New-CheckedCostValue $synthetic ([int32]3) 'Variable'
$otherDefined=New-CheckedCostValue $synthetic ([int32]9) 'Other'
$otherFixed=New-CheckedCostValue $other ([int32]2) 'Fixed'
$wideFixed=New-CheckedCostValue $wide ([uint32]2) 'Fixed'
$undefined=[Enum]::ToObject($synthetic,[int32]99)
if($undefined.GetType() -ne $synthetic -or [Enum]::IsDefined($synthetic,$undefined) -or
   [int32]$undefined -ne 99) { throw 'Wrong undefined synthetic enum value' }
function New-FakeCost($kind) {
    [pscustomobject]@{NetworkCostType=$kind;BackgroundDataUsageRestricted=$true;
        ApproachingDataLimit=$false;OverDataLimit=$null;Roaming=$false}
}
$valid=@(
    @($unknown,'unknown'), @($unrestricted,'unrestricted'),
    @($fixed,'fixed'), @($variable,'variable')
)
foreach($pair in $valid) {
    $x=Get-CostFields (New-FakeCost $pair[0]) $synthetic
    if($x.state -cne 'observed' -or $x.cost -cne $pair[1] -or
       $x.flags.background -isnot [bool] -or -not $x.flags.background -or
       $x.flags.approaching -isnot [bool] -or $x.flags.approaching -or
       $null -ne $x.flags.over -or $x.flags.roaming -isnot [bool] -or $x.flags.roaming) {
        throw 'Valid independent cost values lost'
    }
}
foreach($bad in @($otherDefined,$undefined,$otherFixed,[int32]2,'Fixed',$true,$null)) {
    $x=Get-CostFields (New-FakeCost $bad) $synthetic
    if($x.state -cne 'unavailable' -or @($x.PSObject.Properties).Count -ne 1) { throw 'Invalid enum accepted' }
}
$x=Get-CostFields (New-FakeCost ($wideFixed)) $wide
if($x.state -cne 'unavailable') { throw 'Wrong underlying enum type accepted' }
$x=Get-CostFields $null $synthetic
if($x.state -cne 'unavailable') { throw 'Null cost accepted' }
$fake=New-FakeCost ($unrestricted)
$fake.ApproachingDataLimit='false'
$fake.Roaming=[int32]0
$fake|Add-Member -Force -MemberType ScriptProperty -Name OverDataLimit -Value { throw 'Synthetic failure' }
$partial=Get-CostFields $fake $synthetic
if($partial.state -cne 'observed' -or -not $partial.flags.background -or
   $null -ne $partial.flags.approaching -or $null -ne $partial.flags.over -or
   $null -ne $partial.flags.roaming) { throw 'Independent unknown flags lost' }
[pscustomobject]@{ok=$true}
'''
    actual=pw.run_ps_json(cc._FIELDS_PS+fixture,timeout=15,require_output=True)
    assert actual=={"ok":True}


def test_qt_explicit_owner_bilingual_details_and_clear():
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtGui import QTextCursor, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app=QApplication.instance() or QApplication(["connection-cost","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    page.setStyleSheet(QSS);page.resize(813,700);page.show();app.processEvents()
    reads=QSignalSpy(page.connection_cost_requested);stops=QSignalSpy(page.connection_cost_stop_requested)
    other=QSignalSpy(page.observation_requested)
    try:
        assert reads.count()==0 and not page.btn_cost_details.isEnabled()
        page._scenario_scroll.ensureWidgetVisible(page.btn_connection_cost);page.btn_connection_cost.setFocus();app.processEvents()
        QTest.keyClick(page.btn_connection_cost,Qt.Key.Key_Space);assert reads.count()==1 and other.count()==0
        owner=object();assert page.begin_connection_cost(owner)
        assert not page.begin_connection_cost(object()) and page.btn_cost_stop.isEnabled()
        page.finish_connection_cost(object(),sample());assert page._connection_cost is None
        page.finish_connection_cost(owner,sample())
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.connection_cost_status.text()==i18n.t("connection_cost.result")
            expected="\n".join(cc.display_lines(sample()));errors=[];seen=[]
            def inspect():
                seen.append(True);dialog=app.activeModalWidget()
                try:
                    assert dialog is page._cost_dialog
                    dialog.resize(420,300);app.processEvents()
                    view=dialog.findChild(QPlainTextEdit)
                    old_height=QFontMetrics(view.font()).height()
                    view.setStyleSheet(f"font-size:{max(16, (old_height*5+3)//4)}px;")
                    app.processEvents()
                    assert QFontMetrics(view.font()).height()>old_height
                    assert view.isVisible() and view.isReadOnly() and view.tabChangesFocus()
                    assert view.toPlainText()==expected and view.accessibleName()==i18n.t("connection_cost.details")
                    assert "PRIVATE" not in expected and page.connection_cost_hint.text()==i18n.t("connection_cost.hint")
                    assert view.horizontalScrollBar().maximum()==0 and view.viewport().height()>0
                    assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
                    view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents()
                    assert view.viewport().rect().intersects(view.cursorRect())
                except BaseException as exc:errors.append(exc)
                finally:
                    if dialog is not None:dialog.reject()
            QTimer.singleShot(0,inspect);page.btn_cost_details.click()
            assert seen==[True] and not errors and page._cost_dialog is None,errors
        owner=object();assert page.begin_connection_cost(owner)
        page.btn_cost_stop.click();assert stops.count()==1
        page.stop_connection_cost(owner);page.finish_connection_cost(owner,sample())
        assert page._connection_cost is None and page.connection_cost_status.text()==i18n.t("connection_cost.cancelled")
        for state in (cc.CostSnapshot(),cc.CostSnapshot("no_profile"),
                      cc.CostSnapshot("malformed"),sample()):
            owner=object();assert page.begin_connection_cost(owner);page.finish_connection_cost(owner,state)
            assert page.connection_cost_status.text()==i18n.t("connection_cost."+cc.status_key(state))
            page.clear_connection_cost();assert page._connection_cost is None
            page.finish_connection_cost(owner,sample());assert page._connection_cost is None
        assert reads.count()==1 and other.count()==0 and page.state.report is sentinel
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_main_window_owner_wrapper_busy_stop_and_failure():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_connection_cost.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_cost_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_connection_cost=lambda *a,**k:mw.MainWindow._finish_connection_cost(w,*a,**k)
    mw.MainWindow._on_connection_cost_requested(w)
    page.begin_connection_cost.assert_not_called();runner.run.assert_not_called()
    runner.busy=False;mw.MainWindow._on_connection_cost_requested(w)
    owner=w._cost_owner;runner.run.assert_called_once_with(mw.read_owned_connection_cost,owner=owner)
    mw.MainWindow._on_connection_cost_stop_requested(w);page.stop_connection_cost.assert_called_once_with(owner)
    mw.MainWindow._dispatch_task_done(w,cc.CostReadResult(object(),sample()))
    page.finish_connection_cost.assert_called_once_with(owner,cc.CostSnapshot("malformed"))
    runner.run.return_value=False;mw.MainWindow._on_connection_cost_requested(w)
    assert w._cost_owner is None and w._pending_kind==""
    assert page.finish_connection_cost.call_args.args[1]==cc.CostSnapshot()


def test_actual_main_narrow_lifecycle_no_probes(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["connection-cost-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[];expected=sample()
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set();assert release.wait(5)
        return cc.CostReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_connection_cost",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_connection_cost.click();assert window._runner.wait(1000);app.processEvents()
        assert page._connection_cost==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.connection_cost_hint,page.btn_connection_cost,page.btn_cost_stop,
                            page.btn_cost_details,page.btn_cost_clear,page.connection_cost_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_connection_cost.click();assert entered.wait(5)
        page.btn_cost_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._connection_cost is None
        entered.clear();release.clear();page.btn_connection_cost.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._connection_cost is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
