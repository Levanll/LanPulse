"""Synthetic route metadata tests. No target queries or real routing-table access."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import re
import subprocess

import pytest

from app import i18n_en,i18n_zh
from core import i18n,platform_win as pw,lan_route_hint as lr


def _raw(index=17,length=24,next_hop='on_link'):
    return {'state':'ok','interface_index':index,'prefix_length':length,'next_hop':next_hop}


def test_strict_private_ipv4_literals_only():
    allowed=('10.0.0.0','10.255.255.255','172.16.0.1','172.31.255.255','192.168.1.10')
    for value in allowed:
        assert lr.normalize_private_ipv4(value)==value
    for value in (None,1,True,'','10.0.0.01','010.0.0.1','10.1','167772161','0x0a000001',
                  '10.0.0.1.',' 10.0.0.1','10.0.0.1 ','10.0.0.1/24','10.0.0.1:80',
                  'https://10.0.0.1','10.0.0.1\n','10.0.0.1;anything',"10.0.0.1'",'１０.0.0.1',
                  '172.15.0.1','172.32.0.1','192.169.1.1','100.64.0.1','169.254.1.1','127.0.0.1',
                  '0.0.0.0','192.0.2.1','1.1.1.1','224.0.0.1','::1','::ffff:10.0.0.1','example.com'):
        assert lr.normalize_private_ipv4(value) is None,value


def test_one_fixed_local_route_query_and_sanitized_error(monkeypatch):
    calls=[]
    def read(script,*,timeout,require_output):
        calls.append(script)
        assert timeout==5.0 and require_output is True
        assert "$target='10.0.0.1'" in script and '__TARGET__' not in script
        assert script.count('Find-NetRoute -RemoteIPAddress $target -ErrorAction Stop')==1
        assert 'MSFT_NetIPAddress' in script and 'MSFT_NetRoute' in script
        assert '$rows.Count -ne 2' in script and '$si.Value -ne $ri.Value' in script
        assert '$sf.Value -isnot [uint16]' in script and '$ri.Value -isnot [uint32]' in script
        assert 'Find-NetRoute' not in lr._ROUTE_PROJECTOR
        for forbidden in ('Test-NetConnection','Get-NetAdapter','Get-NetRoute','Get-WinEvent',
                          'Invoke-WebRequest','Resolve-DnsName','ping.exe','-CimSession','-ComputerName',
                          '.InterfaceAlias','.MacAddress','Set-NetRoute'):
            assert forbidden not in script
        assert re.search(r"\.Name\b", script) is None
        return _raw()
    monkeypatch.setattr(pw,'run_ps_json',read)
    monkeypatch.setattr(pw,'IS_WINDOWS',False)
    assert lr.read_lan_route('10.0.0.1')==lr.RouteHint() and not calls
    monkeypatch.setattr(pw,'IS_WINDOWS',True)
    for invalid in ('1.1.1.1','10.0.0.1;bad','10.0.0.1/24','10.0.0.1:80','example.com'):
        assert lr.read_lan_route(invalid)==lr.RouteHint()
    assert calls==[]
    assert lr.read_lan_route('10.0.0.1')==lr.RouteHint(17,24,'on_link')
    assert len(calls)==1
    for exc in (pw.PowerShellJSONError('private sentinel'), RuntimeError('private sentinel')):
        monkeypatch.setattr(pw,'run_ps_json',Mock(side_effect=exc))
        assert lr.read_lan_route('10.0.0.1')==lr.RouteHint()


def test_strict_projection_and_bilingual_rendering():
    for raw in (None,[],{}, {'state':'unavailable'},dict(_raw(),source_address='private'),
                _raw(True),_raw(0),_raw(-1),_raw(4294967296),_raw('17'),
                _raw(length=True),_raw(length=-1),_raw(length=33),_raw(length='24'),
                _raw(next_hop='private sentinel'),_raw(None,None,None)):
        assert lr.validate_result(raw)==lr.RouteHint()
    for result in (lr.RouteHint(17,24,'on_link'),lr.RouteHint(4294967295,0,'via_next_hop'),lr.RouteHint(1,32,'on_link')):
        assert lr.validate_result(_raw(result.interface_index,result.prefix_length,result.next_hop))==result
        assert lr.valid_hint(result)
    assert not lr.valid_hint(lr.RouteHint(True,24,'on_link'))
    assert not lr.valid_hint(lr.RouteHint(1,24,'private sentinel'))
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG})
    original=i18n.get_language()
    try:
        for lang in ('en','zh'):
            i18n.set_language(lang)
            lines=lr.display_lines(lr.RouteHint(17,24,'on_link'))
            assert i18n.t('lan_route.interface',index=17) in lines
            assert i18n.t('lan_route.prefix',n=24,scope=i18n.t('lan_route.specific')) in lines
            assert i18n.t('lan_route.on_link') in lines
            assert i18n.t('lan_route.caution') in lines
            lines=lr.display_lines(lr.RouteHint(17,0,'via_next_hop'))
            assert i18n.t('lan_route.prefix',n=0,scope=i18n.t('lan_route.default')) in lines
            assert i18n.t('lan_route.via_next_hop') in lines
            lines=lr.display_lines(lr.RouteHint(17,24,'private sentinel'))
            assert lines==[i18n.t('lan_route.unavailable'),i18n.t('lan_route.caution')]
            assert all('⟦' not in line and 'private sentinel' not in line for line in lines)
    finally:
        i18n.set_language(original)


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PowerShell syntax and synthetic client-side CIM only')
def test_windows_powershell_syntax_and_synthetic_projector_only(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script)
        return 0,json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,'run_ps',capture)
        assert lr.read_lan_route('10.0.0.1')==lr.RouteHint(17,24,'on_link')
    assert len(captured)==1
    encoded=base64.b64encode(captured[0].encode('utf-8')).decode('ascii')
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;"
            "[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'PowerShell parser rejected production wrapper'
    # Execute only the pure projector against client-side synthetic records.
    for forbidden in ('Find-NetRoute','Get-NetRoute','Get-NetAdapter','Invoke-WebRequest','Test-NetConnection','Resolve-DnsName'):
        assert forbidden not in lr._ROUTE_PROJECTOR
    fixture=r'''
$ErrorActionPreference='Stop'
function Find-NetRoute { throw 'real route provider forbidden' }
function New-Fixture {
    param([string]$Class, [string]$NS='root/StandardCimv2', $Family=([uint16]2), [Microsoft.Management.Infrastructure.CimType]$FamilyType='UInt16', $Index=([uint32]17), [Microsoft.Management.Infrastructure.CimType]$IndexType='UInt32', [string]$Address='192.168.1.2', [string]$Prefix='192.168.1.0/24', [string]$Hop='0.0.0.0')
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AddressFamily',$Family,$FamilyType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceIndex',$Index,$IndexType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    if ($Class -ceq 'MSFT_NetIPAddress') {
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('IPAddress',$Address,[Microsoft.Management.Infrastructure.CimType]::String,[Microsoft.Management.Infrastructure.CimFlags]::None))
    } else {
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('DestinationPrefix',$Prefix,[Microsoft.Management.Infrastructure.CimType]::String,[Microsoft.Management.Infrastructure.CimFlags]::None))
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('NextHop',$Hop,[Microsoft.Management.Infrastructure.CimType]::String,[Microsoft.Management.Infrastructure.CimFlags]::None))
    }
    $o
}
$source=New-Fixture -Class 'MSFT_NetIPAddress'
$route=New-Fixture -Class 'MSFT_NetRoute'
$good=ConvertTo-LanPulseRouteHint @($route,$source) '192.168.1.10'
if ($good.interface_index -ne 17 -or $good.prefix_length -ne 24 -or $good.next_hop -cne 'on_link') { throw 'wrong good projection' }
$default=ConvertTo-LanPulseRouteHint @($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '0.0.0.0/0' -Hop '10.0.0.1')) '192.168.1.10'
if ($default.prefix_length -ne 0 -or $default.next_hop -cne 'via_next_hop') { throw 'wrong default projection' }
$hostRoute=ConvertTo-LanPulseRouteHint @($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '192.168.1.10/32')) '192.168.1.10'
if ($hostRoute.prefix_length -ne 32) { throw 'wrong host projection' }
$nonOctet=ConvertTo-LanPulseRouteHint @($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '172.16.0.0/15')) '172.17.1.2'
if ($nonOctet.prefix_length -ne 15) { throw 'wrong non-octet projection' }
$pointToPoint=ConvertTo-LanPulseRouteHint @($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '10.0.0.0/31')) '10.0.0.1'
if ($pointToPoint.prefix_length -ne 31) { throw 'wrong /31 projection' }
$bad=@(
    @{rows=@($route);target='192.168.1.10'},
    @{rows=@($source,$source);target='192.168.1.10'},
    @{rows=@($route,$route);target='192.168.1.10'},
    @{rows=@($source,$route,$route);target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'WrongClass'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -NS 'root/OtherFixture'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Family ([uint16]23)));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Family ([uint32]2) -FamilyType UInt32));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Index ([uint32]18)));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Index '17' -IndexType String));target='192.168.1.10'},
    @{rows=@((New-Fixture -Class 'MSFT_NetIPAddress' -Address '127.0.0.1'),$route);target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '192.168.1.1/24'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '192.168.2.0/24'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '0.0.0.1/0'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Prefix '192.168.1.10/33'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Hop '224.0.0.1'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Hop '0.0.0.1'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Hop '127.0.0.1'));target='192.168.1.10'},
    @{rows=@($source,(New-Fixture -Class 'MSFT_NetRoute' -Hop '240.0.0.1'));target='192.168.1.10'},
    @{rows=@($source,$route);target='1.1.1.1'},
    @{rows=@($source,$route);target='192.168.01.10'},
    @{rows=@($source,$route);target='192.168.1.10/24'}
)
$rejected=0
foreach ($case in $bad) {
    try { ConvertTo-LanPulseRouteHint ($case.rows) ($case.target) | Out-Null }
    catch { $rejected++ }
}
if ($rejected -ne $bad.Count) { throw 'invalid synthetic evidence accepted' }
$good
'''
    actual=pw.run_ps_json(lr._ROUTE_PROJECTOR+fixture,timeout=15,require_output=True)
    assert actual==_raw()
    assert '192.168.1' not in repr(actual)


def test_actual_qt_route_input_button_owner_clear_cancel(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError('unexpected system query'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    app=QApplication.instance() or QApplication(['lan-route','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG})
    original=i18n.get_language();page=None
    try:
        i18n.set_language('en');sentinel=object()
        page=ScenarioPage(SimpleNamespace(report=sentinel));page.resize(1100,760);page.show();app.processEvents()
        requested=QSignalSpy(page.lan_route_requested);cancelled=QSignalSpy(page.lan_route_cancel_requested)
        assert requested.count()==cancelled.count()==0 and page.lan_route_result.isHidden()
        page.lan_route_input.setText('192.168.1.10')
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_lan_route);app.processEvents()
        QTest.mouseClick(page.btn_lan_route,Qt.MouseButton.LeftButton)
        assert requested.count()==1 and list(requested.at(0))==['192.168.1.10']
        page.begin_lan_route('192.168.1.10')
        assert not page.btn_lan_route.isEnabled() and not page.lan_route_input.isEnabled()
        result=lr.RouteHint(17,24,'on_link')
        page.finish_lan_route(result)
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate()
            assert page.lan_route_result.text()=='\n'.join(lr.display_lines(result))
        page.lan_route_input.setText('192.168.1.11')
        assert page.lan_route_result.isHidden()
        page.begin_lan_route('192.168.1.11')
        page.lan_route_input.setText('192.168.1.12')
        page.finish_lan_route(result)
        assert page.lan_route_result.isHidden()
        page.begin_lan_route('192.168.1.12')
        QTest.mouseClick(page.btn_lan_route_cancel,Qt.MouseButton.LeftButton)
        assert cancelled.count()==1
        page.stop_lan_route();assert not page.btn_lan_route_cancel.isEnabled()
        page.finish_lan_route(None)
        assert page.lan_route_result.isHidden() and page.btn_lan_route.isEnabled()
        assert page.state.report is sentinel
        forbidden.assert_not_called()
    finally:
        if page is not None:
            page.close();page.deleteLater()
        i18n.set_language(original);app.processEvents()


def test_main_window_input_busy_cancel_and_dispatch_ownership():
    from app.ui import main_window as mw
    page=Mock();runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    sentinel=object();window=SimpleNamespace(_closing=False,_runner=runner,_pending_kind='repair',
        scenario_page=page,toast=Mock(),state=SimpleNamespace(report=sentinel),pt=Mock(),_flush_pending_update_check=Mock())
    mw.MainWindow._on_lan_route_requested(window,'10.0.0.1')
    mw.MainWindow._on_lan_route_cancel_requested(window)
    assert window._pending_kind=='repair' and runner.run.call_count==0 and runner.cancel.call_count==0
    runner.busy=False;window._pending_kind=''
    mw.MainWindow._on_lan_route_requested(window,'1.1.1.1')
    assert window._pending_kind=='' and runner.run.call_count==0
    mw.MainWindow._on_lan_route_requested(window,'10.0.0.1')
    assert window._pending_kind=='lan_route';runner.run.assert_called_once_with(mw.read_lan_route,target='10.0.0.1')
    runner.busy=True
    mw.MainWindow._on_lan_route_requested(window,'10.0.0.2')
    assert runner.run.call_count==1
    mw.MainWindow._on_lan_route_cancel_requested(window)
    runner.cancel.assert_called_once_with();page.stop_lan_route.assert_called_once_with()
    assert window._pending_kind=='lan_route'
    mw.MainWindow._on_task_cancelled(window)
    page.finish_lan_route.assert_called_with(None);assert window._pending_kind==''
    result=lr.RouteHint(17,24,'on_link')
    window._pending_kind='lan_route';mw.MainWindow._dispatch_task_done(window,result)
    page.finish_lan_route.assert_called_with(result)
    window._pending_kind='update';window._on_update_found=Mock();before=page.finish_lan_route.call_count
    mw.MainWindow._dispatch_task_done(window,result)
    assert page.finish_lan_route.call_count==before;window._on_update_found.assert_called_once_with(result)
    runner.busy=False;runner.run.return_value=False
    mw.MainWindow._on_lan_route_requested(window,'10.0.0.1')
    page.finish_lan_route.assert_called_with(lr.RouteHint());assert window._pending_kind==''
    window._pending_kind='lan_route';mw.MainWindow._dispatch_task_failed(window,'private sentinel')
    page.finish_lan_route.assert_called_with(lr.RouteHint())
    window._closing=True;window._pending_kind='lan_route';mw.MainWindow._dispatch_task_done(window,result)
    page.finish_lan_route.assert_called_with(None);assert window.state.report is sentinel


def test_real_main_window_cancel_then_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['lan-route-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();result=lr.RouteHint(17,24,'on_link')
    def fake_read(*,target):
        assert target=='192.168.1.10';entered.set();assert release.wait(5);return result
    read=Mock(side_effect=fake_read);monkeypatch.setattr(mw,'read_lan_route',read)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_lan_route.isEnabled()
        page.lan_route_input.setText('192.168.1.10');page.btn_lan_route.click()
        assert entered.wait(5) and window._runner.busy
        page.btn_lan_route_cancel.click();release.set();assert window._runner.wait(2000);app.processEvents()
        assert cancelled.count()==1 and finished.count()==0 and page.lan_route_result.isHidden()
        entered.clear();release.clear();page.btn_lan_route.click()
        assert entered.wait(5) and window._runner.busy
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.lan_route_result.text()=='\n'.join(lr.display_lines(result))
        assert '192.168.1.10' not in page.lan_route_result.text() and audit.call_count==baseline
        entered.clear();release.clear();page.btn_lan_route.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert cancelled.count()==2 and finished.count()==1
        assert page.lan_route_result.isHidden() and not window.isVisible()
        assert read.call_count==3 and state.report is None and not prefs.get_bool('allow_network_probe')
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
