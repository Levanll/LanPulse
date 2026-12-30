"""Synthetic protocol-binding counts only; never query a native adapter."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, protocol_bindings as binding


def payload(total=0, invalid=0, v4_on=0, v4_off=0, v6_on=0, v6_off=0, capped=False):
    return dict(total=total, invalid=invalid, v4_on=v4_on, v4_off=v4_off,
                v6_on=v6_on, v6_off=v6_off, capped=capped)


def test_strict_counts_closed_coverage_and_distinct_states():
    cases = [
        (payload(), "empty"),
        (payload(4, 0, 1, 1, 1, 1), "result"),
        (payload(4, 1, 1, 0, 1, 1), "partial"),
        (payload(4, 4), "invalid"),
        (payload(256, 0, 128, 0, 128, 0), "result"),
        (payload(256, 1, 127, 0, 128, 0, True), "capped"),
    ]
    for raw, key in cases:
        result = binding.validate_result(raw)
        assert binding.valid_result(result)
        assert binding.status_key(result) == key
        assert result.total == sum(raw[k] for k in binding._COUNT_KEYS[1:])
    assert binding.status_key(binding.BindingSnapshot()) == "unavailable"
    assert binding.status_key(binding.BindingSnapshot("malformed")) == "malformed"
    for raw in (None, [], {}, True, payload(257, 257), payload(2, 1), payload(0, capped=True),
                payload(255, 255, capped=True), {**payload(), "Name": "PRIVATE"}):
        assert binding.validate_result(raw) == binding.BindingSnapshot("malformed")
    for key in binding._COUNT_KEYS:
        for bad in (True, False, -1, 257, 0.0, "0", None, [], {}):
            assert binding.validate_result({**payload(), key: bad}) == binding.BindingSnapshot("malformed")
    for bad in (0, 1, "true", None, [], {}):
        assert binding.validate_result({**payload(), "capped": bad}) == binding.BindingSnapshot("malformed")
    assert not binding.valid_result(binding.BindingSnapshot("unavailable", total=1))
    assert not binding.valid_result(binding.BindingSnapshot("malformed", capped=True))
    assert not binding.valid_result(binding.BindingSnapshot("result", total=True))
    assert not binding.valid_result(SimpleNamespace(state="result"))


def test_read_fixed_query_and_timeout_malformed_without_raw_output(monkeypatch):
    expected = payload(2, 0, 1, 0, 0, 1)
    run = Mock(return_value=(0, json.dumps(expected)))
    monkeypatch.setattr(pw, "run_ps", run)
    owner = object()
    assert binding.read_owned_bindings(owner=owner) == binding.BindingReadResult(owner, binding.validate_result(expected))
    run.assert_called_once_with(binding._READ_PS, timeout=5.0, merge_stderr=False)
    script = run.call_args.args[0]
    assert script.count("Get-NetAdapterBinding -Name '*' -ComponentID ms_tcpip,ms_tcpip6 -ErrorAction Stop | Select-Object -First 257") == 1
    for forbidden in ("-IncludeHidden", "-AllBindings", "Set-NetAdapterBinding", "Disable-NetAdapterBinding",
                      "Enable-NetAdapterBinding", "Get-NetIPAddress", "InterfaceAlias", "InstanceID", "SystemName",
                      "CimSession", "Credential", "ComputerName", "Get-WinEvent", "Test-NetConnection"):
        assert forbidden not in script
    for code in (-1, -2, -3, 1):
        run.return_value = (code, "PRIVATE")
        assert binding.read_bindings() == binding.BindingSnapshot()
    run.return_value = (0, json.dumps(payload()))
    assert binding.status_key(binding.read_bindings()) == "empty"
    duplicate = json.dumps(payload())[:-1] + ',"total":0}'
    for output in ("", "PRIVATE", "{}", duplicate, "x"*1025,
                   json.dumps({**payload(), "private": "PRIVATE"}), None):
        run.return_value = (0, output)
        assert binding.read_bindings() == binding.BindingSnapshot("malformed")
    run.side_effect = RuntimeError("PRIVATE")
    assert binding.read_bindings() == binding.BindingSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows synthetic CIM and parser only")
def test_windows_synthetic_genuine_cim_projection_no_provider():
    script = pw._PS_PREFIX + binding._READ_PS
    payload64 = base64.b64encode(script.encode()).decode()
    parser = ("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload64 + "'));"
              "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
              "if($errors.Count -ne 0){exit 1};exit 0")
    exe = pw._powershell_exe()
    assert exe
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", parser],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0
    fixture = r"""
$ErrorActionPreference='Stop'
function Get-NetAdapterBinding { throw 'live provider forbidden' }
function New-Row {
    param($Id='ms_tcpip',$Enabled=$true,$Class='MSFT_NetAdapterBindingSettingData',
          $Namespace='root/StandardCimv2',$MissingId=$false,$MissingEnabled=$false,
          $WrongId=$false,$WrongEnabled=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if(-not $MissingId){
        if($WrongId){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ComponentID',([uint32]1),'UInt32',$f))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ComponentID',$Id,'String',$f))}
    }
    if(-not $MissingEnabled){
        if($WrongEnabled){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Enabled','PRIVATE','String',$f))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Enabled',$Enabled,'Boolean',$f))}
    }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','PRIVATE','String',$f))
    $o
}
function Check($rows,$total,$invalid,$v4on,$v4off,$v6on,$v6off,$cap){
    $r=Project-ProtocolBindings $rows
    if(@($r.PSObject.Properties).Count -ne 7 -or
       $r.total -ne $total -or $r.invalid -ne $invalid -or
       $r.v4_on -ne $v4on -or $r.v4_off -ne $v4off -or
       $r.v6_on -ne $v6on -or $r.v6_off -ne $v6off -or
       $r.capped -isnot [bool] -or $r.capped -ne $cap) {
        throw 'Unexpected projected counts'
    }
    if (($r | ConvertTo-Json -Compress) -match 'PRIVATE') {throw 'Raw value leaked'}
}
$a=New-Row
$b=New-Row -Enabled $false
$c=New-Row -Id 'ms_tcpip6'
$d=New-Row -Id 'ms_tcpip6' -Enabled $false
Check @() 0 0 0 0 0 0 $false
Check @($a,$b,$c,$d) 4 0 1 1 1 1 $false
$bad=@(
    (New-Row -Class 'MSFT_Other'),
    (New-Row -Namespace 'root/Other'),
    (New-Row -Id 'PRIVATE'),
    (New-Row -Id 'ms_tcpip6 '),
    (New-Row -MissingId $true),
    (New-Row -MissingEnabled $true),
    (New-Row -WrongId $true),
    (New-Row -WrongEnabled $true),
    [pscustomobject]@{ComponentID='ms_tcpip';Enabled=$true}
)
Check $bad 9 9 0 0 0 0 $false
Check (@($a,$b,$c,$d)+$bad) 13 9 1 1 1 1 $false
Check (@($a)*256) 256 0 256 0 0 0 $false
Check ((@($a)*256)+@($bad[0])) 256 0 256 0 0 0 $true
$rejected=$false
try{$null=Project-ProtocolBindings (@($a)*258)}catch{$rejected=$true}
if(-not $rejected){throw 'Oversized fixture accepted'}
'OK'
"""
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", binding._PROJECT_PS + fixture],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_bilingual_display_only_row_counts_no_connectivity_or_downgrade_claim():
    old = i18n.get_language()
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            value = binding.validate_result(payload(4, 1, 1, 1, 0, 1))
            lines = binding.display_lines(value)
            assert lines == [
                i18n.t("protocol_bindings.partial"),
                i18n.t("protocol_bindings.counts", total=4, invalid=1),
                i18n.t("protocol_bindings.v4", enabled=1, disabled=1),
                i18n.t("protocol_bindings.v6", enabled=0, disabled=1),
                i18n.t("protocol_bindings.caution"),
            ]
            assert ("不要为排障禁用 IPv6" if lang == "zh" else "Do not disable IPv6 to troubleshoot") in lines[-1]
            for key in ("unavailable", "malformed"):
                assert binding.display_lines(binding.BindingSnapshot(key)) == [
                    i18n.t("protocol_bindings." + key), i18n.t("protocol_bindings.caution")]
            assert binding.display_lines(binding.BindingSnapshot("result", total=1)) == binding.display_lines(binding.BindingSnapshot("malformed"))
    finally:
        i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_binding_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._binding_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("protocol_bindings.details")
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_protocol_bindings()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_binding_details.click()
    assert seen==[True] and page._binding_dialog is None and not errors,errors


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["bindings","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.protocol_bindings_requested);stops=QSignalSpy(page.protocol_bindings_stop_requested)
        assert reads.count()==0 and not page.btn_binding_details.isEnabled()
        page.btn_protocol_bindings.click();assert reads.count()==1
        owner=object();assert page.begin_protocol_bindings(owner)
        assert not page.btn_protocol_bindings.isEnabled() and page.btn_binding_stop.isEnabled()
        page.finish_protocol_bindings(object(),binding.validate_result(payload(2,0,1,0,1,0)))
        assert page._bindings is None
        page.finish_protocol_bindings(owner,binding.validate_result(payload(2,1,1)))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.protocol_bindings_status.text()==i18n.t("protocol_bindings.partial")
            _inspect_dialog(page,"\n".join(binding.display_lines(binding.validate_result(payload(2,1,1)))))
            assert reads.count()==1
        owner=object();assert page.begin_protocol_bindings(owner)
        assert page._bindings is None and not page.btn_binding_details.isEnabled()
        page.btn_binding_stop.click();assert stops.count()==1
        page.stop_protocol_bindings(owner);page.finish_protocol_bindings(owner,binding.validate_result(payload(2,0,1,0,0,1)))
        assert page._bindings is None and page.protocol_bindings_status.text()==i18n.t("protocol_bindings.cancelled")
        for lang in ("zh", "en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in (
                (binding.validate_result(payload()),"empty"),
                (binding.validate_result(payload(256,1,127,0,128,0,True)),"capped"),
                (binding.validate_result(payload(2,2)),"invalid"),
                (binding.BindingSnapshot("malformed"),"malformed"),
                (binding.BindingSnapshot(),"unavailable"),
            ):
                owner=object();assert page.begin_protocol_bindings(owner)
                page.finish_protocol_bindings(owner,value)
                assert page.protocol_bindings_status.text()==i18n.t("protocol_bindings."+key)
                _inspect_dialog(page,"\n".join(binding.display_lines(value)),clear=True)
                assert not page.btn_binding_details.isEnabled() and page._bindings is None
                assert reads.count()==1
        page.finish_protocol_bindings(owner,binding.validate_result(payload(2,0,1,0,0,1)))
        assert page._bindings is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_protocol_bindings.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_binding_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_protocol_bindings=lambda *a,**k:mw.MainWindow._finish_protocol_bindings(w,*a,**k)
    mw.MainWindow._on_protocol_bindings_requested(w)
    page.begin_protocol_bindings.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_protocol_bindings_requested(w)
    owner=w._binding_owner
    runner.run.assert_called_once_with(mw.read_owned_bindings,owner=owner)
    mw.MainWindow._on_protocol_bindings_stop_requested(w)
    page.stop_protocol_bindings.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,binding.BindingReadResult(object(),binding.validate_result(payload(2,0,1,0,0,1))))
    page.finish_protocol_bindings.assert_called_once_with(owner,binding.BindingSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_protocol_bindings_requested(w)
    assert w._binding_owner is None and w._pending_kind==""
    assert page.finish_protocol_bindings.call_args.args[1]==binding.BindingSnapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["bindings-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=binding.validate_result(payload(2,0,1,0,0,1))
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return binding.BindingReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_bindings",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_protocol_bindings.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._bindings==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.protocol_bindings_hint,page.btn_protocol_bindings,page.btn_binding_stop,
                            page.btn_binding_details,page.btn_binding_clear,page.protocol_bindings_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(binding.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_protocol_bindings.click();assert entered.wait(5)
        page.btn_binding_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._bindings is None
        entered.clear();release.clear();page.btn_protocol_bindings.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._bindings is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
