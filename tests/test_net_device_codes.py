"""Synthetic Device Manager metadata tests; no actual WMI or device queries."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en,i18n_zh
from core import i18n,platform_win as pw,net_device_codes as nd


def _raw(total=7,code0=1,code10=1,code22=1,code28=1,code43=1,other=1,unknown=1):
    return {'state':'ok','counts':dict(total=total,code0=code0,code10=code10,code22=code22,
                                      code28=code28,code43=code43,other=other,unknown=unknown)}


def test_fixed_local_scoped_query_and_sanitized_failures(monkeypatch):
    calls=[]
    def fake(script,*,timeout,require_output):
        calls.append(script)
        assert timeout==5.0 and require_output is True
        assert script.count('Get-CimInstance ')==1
        assert "-Namespace 'root/cimv2' -ClassName Win32_PnPEntity" in script
        assert "ClassGuid = '{4d36e972-e325-11ce-bfc1-08002be10318}' AND Present = TRUE" in script
        assert '-Property ClassGuid,Present,ConfigManagerErrorCode' in script
        assert '$present.Value -isnot [bool]' in script and '$code.Value -isnot [uint32]' in script
        for forbidden in ('PNPClass','PNPDeviceID','HardwareID','DeviceID','Manufacturer',
                          '-ComputerName','-CimSession','Get-PnpDevice','Enable-PnpDevice',
                          'Disable-PnpDevice','Invoke-CimMethod','Set-CimInstance','Test-NetConnection',
                          'Get-NetAdapter','Invoke-WebRequest'):
            assert forbidden not in script
        return _raw()
    monkeypatch.setattr(pw,'run_ps_json',fake)
    monkeypatch.setattr(pw,'IS_WINDOWS',False)
    assert nd.read_net_device_codes()==nd.NetDeviceCodes() and not calls
    monkeypatch.setattr(pw,'IS_WINDOWS',True)
    assert nd.read_net_device_codes()==nd.NetDeviceCodes((7,1,1,1,1,1,1,1))
    assert len(calls)==1
    for exc in (pw.PowerShellJSONError('private sentinel'),RuntimeError('private sentinel')):
        monkeypatch.setattr(pw,'run_ps_json',Mock(side_effect=exc))
        assert nd.read_net_device_codes()==nd.NetDeviceCodes()


def test_strict_counts_zero_unknown_and_cap():
    assert nd.validate_result(_raw(0,0,0,0,0,0,0,0))==nd.NetDeviceCodes((0,)*8)
    assert nd.validate_result({'state':'unavailable'})==nd.NetDeviceCodes()
    assert nd.validate_result(_raw(256,0,0,0,0,0,255,1))==nd.NetDeviceCodes((256,0,0,0,0,0,255,1))
    for raw in (None,{},[],dict(_raw(),name='private'),_raw(257,0,0,0,0,0,257,0),
                _raw(total=8),_raw(total=True),_raw(code0=True),_raw(code10=-1),
                _raw(code22=1.0),_raw(code28='1'),_raw(unknown=None)):
        assert nd.validate_result(raw)==nd.NetDeviceCodes()
    raw=_raw();raw['counts']['deviceid']='private'
    assert nd.validate_result(raw)==nd.NetDeviceCodes()
    assert not nd.valid_result(nd.NetDeviceCodes((7,1,1,1,1,1,1,True)))
    assert not nd.valid_result(nd.NetDeviceCodes((7,1,1,1,1,1,1,0)))
    assert nd.valid_result(nd.NetDeviceCodes())


def test_bilingual_guidance_never_claims_wifi_health():
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG}); previous=i18n.get_language()
    try:
        for lang in ('en','zh'):
            i18n.set_language(lang)
            lines=nd.display_lines(nd.validate_result(_raw()))
            for key in ('start_failure_help','disabled_help','driver_help','other_help','caution'):
                assert i18n.t('net_device_codes.'+key) in lines
            lines=nd.display_lines(nd.NetDeviceCodes((0,)*8))
            assert i18n.t('net_device_codes.empty_help') in lines
            lines=nd.display_lines(nd.NetDeviceCodes())
            assert i18n.t('net_device_codes.unavailable') in lines
            assert i18n.t('net_device_codes.empty_help') not in lines
            assert nd.display_lines(nd.NetDeviceCodes(('private sentinel',)))==lines
            assert all('⟦' not in x and 'private sentinel' not in x for x in lines)
            lines=nd.display_lines(nd.NetDeviceCodes((2,2,0,0,0,0,0,0)))
            assert i18n.t('net_device_codes.caution') in lines
            assert i18n.t('net_device_codes.start_failure_help') not in lines
    finally:
        i18n.set_language(previous)


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PowerShell syntax and pure synthetic CIM')
def test_windows_syntax_and_synthetic_codes_only(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script)
        return 0,json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,'run_ps',capture)
        assert nd.read_net_device_codes()==nd.NetDeviceCodes((7,1,1,1,1,1,1,1))
    assert len(captured)==1
    exe=pw._powershell_exe();assert exe
    payload=base64.b64encode(captured[0].encode('utf-8')).decode('ascii')
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;"
            "[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'PowerShell parser rejected production wrapper'
    assert 'Get-CimInstance' not in nd._COUNT_PS and 'Invoke-CimMethod' not in nd._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
function Get-CimInstance { throw 'real provider forbidden' }
function New-Fixture {
    param([string]$Class='Win32_PnPEntity',[string]$NS='root/cimv2',
          $Guid='{4d36e972-e325-11ce-bfc1-08002be10318}', $Present=$true,
          [Microsoft.Management.Infrastructure.CimType]$PresentType='Boolean',
          $Code=([uint32]0), [Microsoft.Management.Infrastructure.CimType]$CodeType='UInt32',
          [switch]$MissingCode)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ClassGuid',$Guid,[Microsoft.Management.Infrastructure.CimType]::String,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Present',$Present,$PresentType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    if (-not $MissingCode) {
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ConfigManagerErrorCode',$Code,$CodeType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    }
    $o
}
$rows=@(
    (New-Fixture),(New-Fixture -Code ([uint32]10)),(New-Fixture -Code ([uint32]22)),
    (New-Fixture -Code ([uint32]28)),(New-Fixture -Code ([uint32]43)),
    (New-Fixture -Code ([uint32]31)),(New-Fixture -Code ([uint32]4294967295)),
    (New-Fixture -Code ([int]0) -CodeType SInt32),(New-Fixture -Code '0' -CodeType String),
    (New-Fixture -Code $false -CodeType Boolean),(New-Fixture -MissingCode)
)
$good=Count-PresentNetDevices -rows $rows
$empty=Count-PresentNetDevices -rows @()
if ($empty.total -ne 0 -or $empty.unknown -ne 0) { throw 'expected successful empty' }
$bad=@(
    (New-Fixture -Class 'WrongClass'), (New-Fixture -NS 'root/OtherFixture'),
    (New-Fixture -Guid 'wrong'), (New-Fixture -Present $false),
    (New-Fixture -Present 'True' -PresentType String)
)
$rejected=0
foreach ($row in $bad) {
    try { Count-PresentNetDevices -rows @($row)|Out-Null } catch { $rejected++ }
}
if ($rejected -ne $bad.Count) { throw 'invalid scope accepted' }
$tooMany=@(1..257|ForEach-Object{$rows[0]})
$rejected=$false
try {Count-PresentNetDevices -rows $tooMany|Out-Null} catch {$rejected=$true}
if (-not $rejected) { throw 'too many accepted' }
[pscustomobject]@{state='ok';counts=$good}
'''
    actual=pw.run_ps_json(nd._COUNT_PS+fixture,timeout=15,require_output=True)
    assert nd.validate_result(actual)==nd.NetDeviceCodes((11,1,1,1,1,1,2,4))


def test_qt_explicit_button_and_cancelled_or_unavailable_result(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError('unexpected device read'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    app=QApplication.instance() or QApplication(['net-device-codes','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG}); previous=i18n.get_language(); page=None
    try:
        i18n.set_language('en');sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
        page.resize(1100,760);page.show();app.processEvents()
        spy=QSignalSpy(page.net_device_codes_requested);other=QSignalSpy(page.wifi_availability_requested)
        assert spy.count()==other.count()==0 and page.net_device_codes_result.isHidden()
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_net_device_codes);app.processEvents()
        QTest.mouseClick(page.btn_net_device_codes,Qt.MouseButton.LeftButton)
        assert spy.count()==1 and other.count()==0
        page.begin_net_device_codes();assert not page.btn_net_device_codes.isEnabled()
        QTest.mouseClick(page.btn_net_device_codes,Qt.MouseButton.LeftButton);assert spy.count()==1
        value=nd.validate_result(_raw());page.finish_net_device_codes(value)
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate()
            assert page.net_device_codes_result.text()=='\n'.join(nd.display_lines(value))
        page.begin_net_device_codes();page.finish_net_device_codes(nd.NetDeviceCodes(('private',)))
        assert page.net_device_codes_result.text()=='\n'.join(nd.display_lines(nd.NetDeviceCodes()))
        page.begin_net_device_codes();page.finish_net_device_codes(None)
        assert page.btn_net_device_codes.isEnabled() and page.net_device_codes_result.isHidden()
        assert page.state.report is sentinel;forbidden.assert_not_called()
    finally:
        if page is not None: page.close();page.deleteLater()
        i18n.set_language(previous);app.processEvents()


def test_shared_runner_ownership_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['net-device-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=nd.validate_result(_raw())
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_net_device_codes',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_net_device_codes.isEnabled();page.btn_net_device_codes.click()
        assert entered.wait(5) and window._runner.busy
        window._on_net_device_codes_requested();assert window._pending_kind=='net_device_codes' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.net_device_codes_result.text()=='\n'.join(nd.display_lines(value))
        entered.clear();release.clear();page.btn_net_device_codes.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.net_device_codes_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
