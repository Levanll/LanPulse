"""Synthetic/local Function Discovery status only; never query real services."""
from itertools import product
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en,i18n_zh
from core import i18n,platform_win as pw,network_discovery_services as discovery


def test_strict_service_states_and_closed_envelope():
    states=(None,"stopped","start_pending","stop_pending","running",
            "continue_pending","pause_pending","paused")
    for host,publication in product(states,repeat=2):
        snapshot=discovery.DiscoveryServiceSnapshot(host,publication)
        assert discovery.valid_result(snapshot)
        assert discovery.validate_result({"host":host,"publication":publication})==snapshot
    for bad in (True,False,0,[],{},None,{"host":"running"},
                {"host":"running","publication":"paused","name":"PRIVATE"}):
        assert discovery.validate_result(bad)==discovery.DiscoveryServiceSnapshot()
    for bad in (True,1,1.0,"Running","1","PRIVATE",[],{}):
        assert discovery.validate_result({"host":bad,"publication":"running"})==discovery.DiscoveryServiceSnapshot(None,"running")
        assert discovery.validate_result({"host":"running","publication":bad})==discovery.DiscoveryServiceSnapshot("running",None)
        assert not discovery.valid_result(discovery.DiscoveryServiceSnapshot(bad,"running"))
    assert not discovery.valid_result(SimpleNamespace(host="running",publication="stopped"))


def test_fixed_shared_process_and_strict_output(monkeypatch):
    proc=Mock(return_value=(0,'{"host":"running","publication":"stopped"}'))
    monkeypatch.setattr(pw,"run_ps",proc)
    owner=object()
    assert discovery.read_owned_discovery_services(owner=owner)==discovery.DiscoveryReadResult(owner,discovery.DiscoveryServiceSnapshot("running","stopped"))
    proc.assert_called_once_with(discovery._READ_PS,timeout=5.0,merge_stderr=False)
    script=proc.call_args.args[0]
    for name in ("fdPHost","FDResPub"):
        assert script.count("Microsoft.PowerShell.Management\\Get-Service -Name '"+name+"' -ErrorAction Stop | Select-Object -First 2")==1
    for forbidden in ("Start-Service","Stop-Service","Set-Service","Restart-Service",
                      "Get-NetNeighbor","Get-SmbConnection","Get-SmbShare","ComputerName",
                      "DependentServices","ServicesDependedOn","DisplayName","StartType",
                      "Test-NetConnection","Invoke-WebRequest","Get-WinEvent","Get-DnsClient"):
        assert forbidden not in script
    for output in ("", "x"*513,'{"host":"running","host":"paused","publication":"stopped"}',
                   '{"host":"running","publication":"stopped","extra":"PRIVATE"}','[]',
                   '{"host":"running"}',"PRIVATE",None):
        proc.return_value=(0,output)
        assert discovery.read_services()==discovery.DiscoveryServiceSnapshot()
    for constant in ("NaN","Infinity","-Infinity"):
        for output in ('{"host":'+constant+',"publication":"running"}',
                       '{"host":"running","publication":'+constant+'}'):
            proc.return_value=(0,output)
            assert discovery.read_services()==discovery.DiscoveryServiceSnapshot()
    for rc in (-1,-2,-3,1,False):
        proc.return_value=(rc,'{"host":"running","publication":"stopped"}')
        assert discovery.read_services()==discovery.DiscoveryServiceSnapshot()
    proc.side_effect=RuntimeError("PRIVATE")
    assert discovery.read_services()==discovery.DiscoveryServiceSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic enum and parser only")
def test_windows_synthetic_enum_projection_and_parser_no_service_query(monkeypatch):
    proc=Mock(return_value=(0,'{"host":"running","publication":"stopped"}'))
    with monkeypatch.context() as patch:
        patch.setattr(pw,"run_ps",proc)
        assert discovery.read_services()==discovery.DiscoveryServiceSnapshot("running","stopped")
    proc.assert_called_once()
    script,=proc.call_args.args
    payload=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],
                          capture_output=True,text=True,timeout=15)
    assert parsed.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.ServiceProcess
function Get-Service { throw 'service provider forbidden' }
$labels=@('stopped','start_pending','stop_pending','running','continue_pending','pause_pending','paused')
foreach($i in 1..7) {
    $status=[Enum]::ToObject([System.ServiceProcess.ServiceControllerStatus],[int]$i)
    if((Convert-DiscoveryStatus 'fdphost' $status 'fdPHost') -cne $labels[$i-1]) { throw 'Bad enum mapping' }
    if((Convert-DiscoveryStatus 'FDResPub' $status 'FDResPub') -cne $labels[$i-1]) { throw 'Bad publication mapping' }
}
foreach($status in @($null,$true,[int]4,[uint32]4,'Running',[DayOfWeek]::Thursday,
    [Enum]::ToObject([System.ServiceProcess.ServiceControllerStatus],[int]0),
    [Enum]::ToObject([System.ServiceProcess.ServiceControllerStatus],[int]8))) {
    if($null -ne (Convert-DiscoveryStatus 'fdPHost' $status 'fdPHost')) { throw 'Invalid enum accepted' }
}
$running=[System.ServiceProcess.ServiceControllerStatus]::Running
foreach($name in @($null,'','PRIVATE','FDResPub',[int]1)) {
    if($null -ne (Convert-DiscoveryStatus $name $running 'fdPHost')) { throw 'Invalid name accepted' }
}
$fake=[pscustomobject]@{ServiceName='fdPHost';Status=$running}
# Fake row, missing and duplicates are rejected before any real ServiceController property read.
foreach($case in @(@{rows=@()},@{rows=@($null)},@{rows=@($fake)},@{rows=@($fake,$fake)})) {
    if($null -ne (Project-DiscoveryRows $case.rows 'fdPHost')) { throw 'Invalid row accepted' }
}
'OK'
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",discovery._PROJECT_PS+fixture],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK"


def test_bilingual_neutral_status_and_guidance():
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    try:
        states=(None,"stopped","start_pending","stop_pending","running",
                "continue_pending","pause_pending","paused")
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for host,publication in product(states,repeat=2):
                lines=discovery.display_lines(discovery.DiscoveryServiceSnapshot(host,publication))
                assert lines==[i18n.t("discovery_services.host_row",state=i18n.t("discovery_services.state."+(host or "unknown"))),
                    i18n.t("discovery_services.publication_row",state=i18n.t("discovery_services.state."+(publication or "unknown"))),
                    i18n.t("discovery_services.caution")]
                assert ("停止或过渡状态不一定是故障" if lang=="zh" else "Stopped or transitional states are not necessarily faults") in lines[-1]
                assert ("不证明" if lang=="zh" else "does not establish") in lines[-1]
                assert ("不要为排障关闭防火墙" if lang=="zh" else "Do not disable the firewall") in lines[-1]
            assert discovery.display_lines(discovery.DiscoveryServiceSnapshot("PRIVATE","running"))==discovery.display_lines(discovery.DiscoveryServiceSnapshot())
    finally:
        i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_discovery_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._discovery_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("discovery_services.details")
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_discovery_services()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_discovery_details.click()
    assert seen==[True] and page._discovery_dialog is None and not errors,errors


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["discovery","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.discovery_services_requested);stops=QSignalSpy(page.discovery_services_stop_requested)
        assert reads.count()==0 and not page.btn_discovery_details.isEnabled()
        page.btn_discovery_services.click();assert reads.count()==1
        owner=object();assert page.begin_discovery_services(owner)
        assert not page.btn_discovery_services.isEnabled() and page.btn_discovery_stop.isEnabled()
        page.finish_discovery_services(object(),discovery.DiscoveryServiceSnapshot("running","running"))
        assert page._discovery_services is None
        page.finish_discovery_services(owner,discovery.DiscoveryServiceSnapshot("running",None))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.discovery_services_status.text()==i18n.t("discovery_services.partial")
            _inspect_dialog(page,"\n".join(discovery.display_lines(discovery.DiscoveryServiceSnapshot("running",None))))
            assert reads.count()==1
        owner=object();assert page.begin_discovery_services(owner)
        assert page._discovery_services is None and not page.btn_discovery_details.isEnabled()
        page.btn_discovery_stop.click();assert stops.count()==1
        page.stop_discovery_services(owner);page.finish_discovery_services(owner,discovery.DiscoveryServiceSnapshot("running","stopped"))
        assert page._discovery_services is None and page.discovery_services_status.text()==i18n.t("discovery_services.cancelled")
        owner=object();assert page.begin_discovery_services(owner)
        page.finish_discovery_services(owner,discovery.DiscoveryServiceSnapshot())
        assert page.discovery_services_status.text()==i18n.t("discovery_services.unavailable")
        _inspect_dialog(page,"\n".join(discovery.display_lines(discovery.DiscoveryServiceSnapshot())),clear=True)
        assert not page.btn_discovery_details.isEnabled() and page._discovery_services is None
        page.finish_discovery_services(owner,discovery.DiscoveryServiceSnapshot("running","stopped"))
        assert page._discovery_services is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_discovery_services.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_discovery_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_discovery_services=lambda *a,**k:mw.MainWindow._finish_discovery_services(w,*a,**k)
    mw.MainWindow._on_discovery_services_requested(w)
    page.begin_discovery_services.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_discovery_services_requested(w)
    owner=w._discovery_owner
    runner.run.assert_called_once_with(mw.read_owned_discovery_services,owner=owner)
    mw.MainWindow._on_discovery_services_stop_requested(w)
    page.stop_discovery_services.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,discovery.DiscoveryReadResult(object(),discovery.DiscoveryServiceSnapshot("running","stopped")))
    page.finish_discovery_services.assert_called_once_with(owner,discovery.DiscoveryServiceSnapshot())
    runner.run.return_value=False
    mw.MainWindow._on_discovery_services_requested(w)
    assert w._discovery_owner is None and w._pending_kind==""
    assert page.finish_discovery_services.call_args.args[1]==discovery.DiscoveryServiceSnapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["discovery-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=discovery.DiscoveryServiceSnapshot("running","stopped")
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return discovery.DiscoveryReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_discovery_services",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_discovery_services.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._discovery_services==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.discovery_services_hint,page.btn_discovery_services,page.btn_discovery_stop,
                            page.btn_discovery_details,page.btn_discovery_clear,page.discovery_services_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(discovery.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_discovery_services.click();assert entered.wait(5)
        page.btn_discovery_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._discovery_services is None
        entered.clear();release.clear();page.btn_discovery_services.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._discovery_services is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
