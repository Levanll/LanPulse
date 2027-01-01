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


def _natural_height(label):
    from PySide6.QtWidgets import QLabel
    ref = QLabel(label.parentWidget())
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
        ref.setSizePolicy(label.sizePolicy())
        ref.setText(label.text()); ref.ensurePolished()
        assert ref.minimumHeight() == ref.minimumWidth() == 0
        assert ref.font() == label.font()
        assert ref.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
        assert ref.contentsMargins() == label.contentsMargins()
        assert ref.frameWidth() == label.frameWidth()
        assert ref.margin() == label.margin() and ref.indent() == label.indent()
        assert ref.alignment() == label.alignment() and ref.wordWrap() == label.wordWrap()
        assert ref.textFormat() == label.textFormat() and ref.text() == label.text()
        return ref.heightForWidth(label.width())
    finally:
        ref.deleteLater()


def _fit_reach(app, scroll, control, label=False, semantic=()):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    previous = None
    for _ in range(10):
        app.processEvents(); QTest.qWait(3)
        viewport = scroll.viewport()
        w, h = control.width(), control.height()
        try:
            natural = _natural_height(control) if label and w > 0 else 0
            measured = control.heightForWidth(w) if label and w > 0 else 0
        except AssertionError as exc:
            raise AssertionError(("LAN printer HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"LAN printer control size semantic={semantic} actual={w}x{h} "
                     f"viewport={viewport.width()}x{viewport.height()} naturalHFW={natural} "
                     f"ownHFW={measured} minimum={control.minimumHeight()}")
            print(message,flush=True)
            raise AssertionError(message)
        center = control.mapTo(scroll.widget(), QPoint(w//2, h//2))
        scroll.ensureVisible(center.x(), center.y(), (w+1)//2, (h+1)//2)
        app.processEvents(); QTest.qWait(3)
        top = control.mapTo(viewport, QPoint(0, 0))
        bottom = control.mapTo(viewport, QPoint(control.width()-1, control.height()-1))
        try:
            natural = _natural_height(control) if label else 0
            measured = control.heightForWidth(control.width()) if label else 0
        except AssertionError as exc:
            raise AssertionError(("LAN printer HFW measurement after scroll", semantic,
                                  "actual", (control.width(),control.height()), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        sample = (w, h, natural, measured, control.minimumHeight(),
                  top.x(), top.y(), bottom.x(), bottom.y(), viewport.width(), viewport.height())
        valid = (control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                 and (not label or control.height() >= measured == natural == control.minimumHeight() > 0))
        if valid and sample == previous:
            if label:
                assert control.wordWrap() and control.textFormat() == Qt.TextFormat.PlainText
            return sample
        previous = sample if valid else None
    message=f"LAN printer geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
    print(message,flush=True)
    raise AssertionError(message)



def test_actual_lan_printer_manual_guidance_scaled_and_no_actions(monkeypatch):
    import os
    import socket
    from PySide6.QtCore import QSize, Qt, QTimer
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPushButton, QLineEdit, QPlainTextEdit, QComboBox
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS

    forbidden=Mock(side_effect=AssertionError("unexpected provider/network/process"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (lr,"read_lan_route"),(socket,"socket"),(socket,"getaddrinfo"),
                     (subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(os,"startfile",forbidden,raising=False)
    app=QApplication.instance() or QApplication(["lan-printer-manual","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object()
    keys=tuple("lan_route.printer_"+k for k in ("symptoms","owner","path","queue","boundary","safety"))
    expected={
        "en": (("not found","offline","stuck print jobs","different symptoms"),
               ("owner","awake","approved network","paper/ink/jam","proves no reachability"),
               ("shared printer","host PC","direct printer","IPP","WSD"),
               ("Printers & scanners","Open print queue","Inspect only","do not cancel jobs"),
               ("private IPv4 route selection","not discovery","spooler","authentication","print testing","reads no print jobs"),
               ("Do not weaken firewall","print protection","restart the spooler","change drivers/ports","reset networking","test page","Ask IT")),
        "zh": (("找不到","脱机","卡在队列","不同现象"),
               ("所有者","唤醒","获准使用","缺纸、缺墨或卡纸","不证明可达"),
               ("共享打印机","共享主机","直连网络打印机","IPP","WSD"),
               ("打印机和扫描仪","打开打印队列","只查看","不取消任务"),
               ("私有 IPv4 路由选择","不是发现","打印服务","身份验证","实际打印测试","不读取打印任务"),
               ("不要仅据此降低防火墙","打印保护","重启打印服务","更改驱动或端口","重置网络","测试页","IT")),
    }
    try:
        for language in ("en","zh"):
            i18n.set_language(language)
            page=ScenarioPage(SimpleNamespace(report=sentinel))
            button=page.lan_printer_guide;scroll=page._scenario_scroll
            spies=[QSignalSpy(signal) for signal in (page.lan_route_requested,page.lan_route_cancel_requested,
                    page.lan_route_input.textChanged,page.btn_lan_route.clicked,page.btn_lan_route_cancel.clicked,
                    page.scenario_chosen,page.diagnostics_requested)]
            clicks=QSignalSpy(button.clicked)
            try:
                layout=page.lan_route_hint.parentWidget().layout()
                assert layout.itemAt(6).layout() is not None
                assert layout.itemAt(6).layout().itemAt(0).widget() is page.btn_lan_route
                assert layout.itemAt(6).layout().itemAt(1).widget() is page.btn_lan_route_cancel
                assert layout.indexOf(button)==layout.indexOf(page.lan_route_result)+1
                assert button.text()==button.accessibleName()==i18n.t("lan_route.printer_open")
                assert button.accessibleDescription()==i18n.t("lan_route.printer_description")
                assert button.focusPolicy()==Qt.FocusPolicy.StrongFocus
                seen=[];errors=[]
                for width in (1080,813):
                    baseline=None
                    for scale in (1.0,2.0):
                        page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                            lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
                        page.resize(width,700);page.show();app.processEvents()
                        assert page.size()==QSize(width,700)
                        # Check the full unelided native text and size hints before the
                        # strict viewport gate, preserving actionable geometry evidence.
                        from PySide6.QtWidgets import QSizePolicy
                        assert button.sizePolicy().horizontalPolicy()==QSizePolicy.Policy.Fixed
                        assert button.sizePolicy().verticalPolicy()==QSizePolicy.Policy.Fixed
                        natural=QFontMetrics(button.font()).horizontalAdvance(button.text())
                        preferred=button.sizeHint().width();minimum=button.minimumSizeHint().width()
                        assert 0<max(natural,preferred,minimum)<=scroll.viewport().width(), (
                            "LAN printer guide entry intrinsic width",language,width,scale,
                            "actual",button.width(),"natural",natural,"preferred",preferred,
                            "minimum",minimum,"viewport",scroll.viewport().width())
                        _fit_reach(app,scroll,button,False,(language,width,scale,"guide entry"))
                        assert button.width()>=max(button.sizeHint().width(),button.minimumSizeHint().width(),
                            QFontMetrics(button.font()).horizontalAdvance(button.text()))>0
                        page.activateWindow();app.setActiveWindow(page);button.setFocus(Qt.FocusReason.TabFocusReason)
                        for _ in range(50):
                            app.processEvents();QTest.qWait(10)
                            if button.hasFocus():break
                        assert button.hasFocus()
                        def inspect():
                            nonlocal baseline
                            dialog=button._dialog
                            try:
                                assert dialog is app.activeModalWidget() and dialog.isVisible()
                                assert dialog.windowTitle()==dialog.scroll.accessibleName()==i18n.t("lan_route.printer_title")
                                assert tuple(dialog.labels)==keys
                                assert dialog.findChildren(QPushButton)==[dialog.close_button]
                                assert not dialog.findChildren(QLineEdit) and not dialog.findChildren(QPlainTextEdit)
                                assert not dialog.findChildren(QComboBox)
                                assert dialog.scroll.focusPolicy()==Qt.FocusPolicy.StrongFocus
                                assert dialog.close_button.text()==i18n.t("btn.close")
                                button._view();assert button._dialog is dialog
                                # Exercise requested scale on the actual modal as well as its entry.
                                dialog.setStyleSheet(page.styleSheet());app.processEvents()
                                guides=tuple(dialog.labels.values())
                                heights=tuple(QFontMetrics(label.font()).height() for label in guides)
                                if baseline is None:baseline=heights
                                else:assert all(big>=1.8*small for small,big in zip(baseline,heights))
                                for dw,dh in ((570,460),(760,550)):
                                    dialog.resize(dw,dh);app.processEvents()
                                    assert dialog.size()==QSize(dw,dh)
                                    area=dialog.scroll
                                    assert area.horizontalScrollBar().maximum()==0
                                    if (scale,dw)==(2.0,570):assert area.verticalScrollBar().maximum()>0
                                    prior=None
                                    for n,(label,key,fragments) in enumerate(zip(guides,keys,expected[language])):
                                        assert label.text()==i18n.t(key) and all(x in label.text() for x in fragments)
                                        assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                                        assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
                                        assert label.focusPolicy()==Qt.FocusPolicy.NoFocus
                                        _fit_reach(app,area,label,True,(language,width,scale,dw,dh,"printer",n))
                                        if prior is not None:assert prior.geometry().bottom()<label.geometry().top()
                                        prior=label
                                    assert dialog.close_button.isVisible() and dialog.rect().contains(dialog.close_button.geometry())
                                    assert dialog.close_button.geometry().top()>area.geometry().bottom()
                                    assert dialog.close_button.width()>=max(dialog.close_button.sizeHint().width(),
                                        dialog.close_button.minimumSizeHint().width(),
                                        QFontMetrics(dialog.close_button.font()).horizontalAdvance(dialog.close_button.text()))>0
                                if scale==1.0:
                                    dialog.close_button.setFocus();QTest.keyClick(dialog.close_button,Qt.Key.Key_Space)
                                else:QTest.keyClick(dialog,Qt.Key.Key_Escape)
                                seen.append((width,scale))
                            except BaseException as exc:errors.append(exc)
                            finally:
                                if dialog is not None and dialog.isVisible():dialog.reject()
                        QTimer.singleShot(0,inspect);QTest.keyClick(button,Qt.Key.Key_Space)
                        if errors:raise errors[0]
                        app.processEvents()
                        assert button._dialog is None and app.activeModalWidget() is None
                        assert page.focusWidget() is button
                        assert seen[-1:]==[(width,scale)] and clicks.count()==len(seen)
                        assert page.lan_route_input.text()=="" and page.lan_route_result.isHidden()
                        assert page._lan_route_owner is page._lan_route_result is None and page._lan_route_state=="idle"
                        assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                        forbidden.assert_not_called()
            finally:
                page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)


def test_route_comparison_strict_three_fields_only(monkeypatch):
    """All eight changed/same combinations, including exact invalid/unavailable cases."""
    forbidden=Mock(side_effect=AssertionError("comparison must not read Windows"))
    monkeypatch.setattr(pw,"run_ps_json",forbidden)
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    baseline=lr.RouteHint(1,0,"on_link")
    invalid=(None,lr.RouteHint(),lr.RouteHint(True,0,"on_link"),lr.RouteHint(0,24,"on_link"),
             lr.RouteHint(4294967296,24,"on_link"),lr.RouteHint(1,True,"on_link"),
             lr.RouteHint(1,33,"on_link"),lr.RouteHint(1,24,"unknown"),{"interface_index":1})
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            for bits in range(8):
                current=lr.RouteHint(4294967295 if bits&1 else 1,32 if bits&2 else 0,
                                     "via_next_hop" if bits&4 else "on_link")
                lines=lr.comparison_lines(baseline,current)
                states=[i18n.t("lan_route.compare.changed" if bits&n else "lan_route.compare.same")
                        for n in (1,2,4)]
                before_hop=i18n.t("lan_route.compare.on_link")
                after_hop=i18n.t("lan_route.compare."+current.next_hop)
                assert lr.comparable_hint(current)
                assert lines==(
                    i18n.t("lan_route.compare.interface",before=1,after=current.interface_index,state=states[0]),
                    i18n.t("lan_route.compare.prefix",before=0,after=current.prefix_length,state=states[1]),
                    i18n.t("lan_route.compare.next_hop",before=before_hop,after=after_hop,state=states[2]),
                    i18n.t("lan_route.compare.caution"),
                )
                assert all("⟦" not in x for x in lines)
            for bad in invalid:
                assert not lr.comparable_hint(bad)
                assert lr.comparison_lines(baseline,bad)==lr.comparison_lines(bad,baseline)==()
            forbidden.assert_not_called()
    finally:
        i18n.set_language(old)


def _route_compare_horizontal_receipt(page,scroll,lang,width,scale):
    """Failure-only numeric layout evidence; no text, target, events or actions."""
    inner=scroll.widget()
    destination=page.lan_route_hint.parentWidget()
    top=inner.layout()
    body=destination.layout()

    def widget_widths(w):
        # actual, explicit minimum, minimum hint, preferred hint, explicit maximum
        return (w.width(),w.minimumWidth(),w.minimumSizeHint().width(),
                w.sizeHint().width(),w.maximumWidth(),int(w.isHidden()))

    def item_widths(item):
        # actual geometry, negotiated minimum, preferred and maximum
        if item is None:return (-1,-1,-1,-1)
        return (item.geometry().width(),item.minimumSize().width(),
                item.sizeHint().width(),item.maximumSize().width())

    def layout_widths(layout):
        return (layout.geometry().width(),layout.minimumSize().width(),
                layout.sizeHint().width(),layout.maximumSize().width())

    # The finite top-level and destination layout slots identify which
    # branch contributes width without logging any user-facing text.
    top_slots=tuple((i,item_widths(top.itemAt(i))) for i in range(min(top.count(),64)))
    destination_slots=tuple((i,item_widths(body.itemAt(i))) for i in range(min(body.count(),64)))
    destination_index=tuple(i for i in range(min(top.count(),64))
                            if top.itemAt(i).widget() is destination)
    controls=(
        ("destination_hint",page.destination_hint),("destination_input",page.destination_input),
        ("destination_read",page.btn_destination),("destination_result",page.destination_result),
        ("lan_hint",page.lan_route_hint),("lan_input",page.lan_route_input),
        ("lan_read",page.btn_lan_route),("lan_cancel",page.btn_lan_route_cancel),
        ("lan_result",page.lan_route_result),("printer_guide",page.lan_printer_guide),
        ("compare_hint",page.lan_route_compare_hint),("compare_pin",page.btn_lan_route_pin),
        ("compare_clear",page.btn_lan_route_clear_baseline),
        *tuple(("compare_line_"+str(i),label) for i,label in enumerate(page.lan_route_comparison_labels)),
        ("policy_hint",page.dns_policy_hint),("policy_read",page.btn_dns_policy),
        ("policy_result",page.dns_policy_result),("suffix_hint",page.dns_suffix_hint),
        ("suffix_read",page.btn_dns_suffix),("suffix_result",page.dns_suffix_result),
    )
    row_slots=[]
    for i in range(min(body.count(),64)):
        row=body.itemAt(i).layout()
        if row is None:continue
        members=tuple(row.itemAt(j).widget() for j in range(min(row.count(),8)))
        role=("route" if members==(page.btn_lan_route,page.btn_lan_route_cancel) else
              "comparison" if members==(page.btn_lan_route_pin,page.btn_lan_route_clear_baseline) else "other")
        row_slots.append((i,role,row.count(),layout_widths(row),
                          tuple((j,item_widths(row.itemAt(j))) for j in range(min(row.count(),8)))))
    viewport=scroll.viewport()
    viewport_receipt=("viewport",viewport.width(),viewport.height(),scroll.horizontalScrollBar().maximum())
    inner_receipt=("inner",widget_widths(inner),layout_widths(top),top.count())
    destination_receipt=("destination",destination_index,widget_widths(destination),layout_widths(body),body.count())
    control_receipts=tuple((key,widget_widths(w)) for key,w in controls)
    # Pytest shortens a large assertion tuple. Preserve the same finite
    # measurements as individually bounded captured-stdout receipts, only
    # when the original strict horizontal-zero assertion has failed.
    print("ROUTE_COMPARE_HORIZONTAL_PROFILE",lang,width,scale,flush=True)
    for receipt in (viewport_receipt,inner_receipt,destination_receipt):
        print("ROUTE_COMPARE_HORIZONTAL_SUMMARY",receipt,flush=True)
    for slot in top_slots:
        print("ROUTE_COMPARE_HORIZONTAL_TOP_SLOT",slot,flush=True)
    for slot in destination_slots:
        print("ROUTE_COMPARE_HORIZONTAL_DEST_SLOT",slot,flush=True)
    for index,role,count,widths,items in row_slots:
        print("ROUTE_COMPARE_HORIZONTAL_ROW",(index,role,count,widths),flush=True)
        for item in items:
            print("ROUTE_COMPARE_HORIZONTAL_ROW_ITEM",(index,item),flush=True)
    for receipt in control_receipts:
        print("ROUTE_COMPARE_HORIZONTAL_CONTROL",receipt,flush=True)
    return ("ROUTE_COMPARE_HORIZONTAL",lang,width,scale,viewport_receipt,inner_receipt,destination_receipt)


def test_actual_route_comparison_same_input_owner_clear_and_geometry(monkeypatch):
    import os
    import socket
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QAccessible, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QLabel, QStyle
    from app.ui.pages.scenario import ScenarioPage, _AdapterCounterStartButton, _ScenarioWrappedReadButton
    from app.ui.theme import QSS

    forbidden=Mock(side_effect=AssertionError("comparison must not read or change the network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (lr,"read_lan_route"),(socket,"socket"),(socket,"getaddrinfo"),
                     (subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(os,"startfile",forbidden,raising=False)
    app=QApplication.instance() or QApplication(["route-compare","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    sentinel=object(); target="192.168.1.10"; alternate="192.168.1.11"
    before=lr.RouteHint(4294967294,32,"on_link")
    after=lr.RouteHint(4294967295,0,"via_next_hop")
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            page=ScenarioPage(SimpleNamespace(report=sentinel))
            scroll=page._scenario_scroll
            pin,clear=page.btn_lan_route_pin,page.btn_lan_route_clear_baseline
            labels=page.lan_route_comparison_labels
            hint=page.lan_route_compare_hint
            legacy=(
                (page.btn_portal_hint,"portal_hint.start"),
                (page.btn_proxy_env,"proxy_env.button"),
                (page.btn_destination,"destination.button"),
                (page.btn_lan_route,"lan_route.button"),
                (page.btn_dns_policy,"dns_policy.button"),
                (page.btn_dns_suffix,"dns_suffix.button"),
            )
            grid=page._scenario_grid
            cards=page._scenario_grid_cards
            assert tuple(page._wrapped_read_buttons)==tuple(button for button,_ in legacy)
            requested=QSignalSpy(page.lan_route_requested)
            cancelled=QSignalSpy(page.lan_route_cancel_requested)
            other=[QSignalSpy(s) for s in (page.scenario_chosen,page.diagnostics_requested)]
            def shown():
                return tuple(label.text() for label in labels if not label.isHidden())
            def blank():
                assert shown()==() and all(label.text()=="" for label in labels)
            def waiting():
                assert shown()==(i18n.t("lan_route.compare.waiting"),)
                assert all(label.text()=="" for label in labels[1:])
            def read():
                count=requested.count()
                assert page.btn_lan_route.isEnabled()
                page.btn_lan_route.click()
                assert requested.count()==count+1 and requested.at(count)==[target]
                page.begin_lan_route(target)
                blank()
                assert not pin.isEnabled()
            def keyboard(button):
                assert button.focusPolicy()==Qt.FocusPolicy.StrongFocus
                assert button.isEnabled()
                _fit_reach(app,scroll,button,False,(lang,"route comparison keyboard"))
                page.activateWindow();app.setActiveWindow(page);button.setFocus(Qt.FocusReason.TabFocusReason)
                for _ in range(50):
                    app.processEvents();QTest.qWait(10)
                    if button.hasFocus():break
                assert button.hasFocus()
                QTest.keyClick(button,Qt.Key.Key_Space)
                app.processEvents()

            try:
                page.setStyleSheet(QSS);page.resize(1080,700);page.show();app.processEvents()
                assert not pin.isEnabled() and not clear.isEnabled()
                blank()
                page.lan_route_input.setText(target)
                read();page.finish_lan_route(before)
                assert pin.isEnabled() and not clear.isEnabled()
                n=requested.count()
                keyboard(pin)
                assert requested.count()==n and cancelled.count()==0
                assert page._lan_route_baseline is before and not pin.isEnabled() and clear.isEnabled()
                waiting()
                # A genuinely subsequent valid reading may equal the first sample.
                read()
                page._pin_lan_route()
                assert page._lan_route_baseline is before
                page.finish_lan_route(before)
                assert shown()==lr.comparison_lines(before,before)
                read();page.finish_lan_route(after)
                assert shown()==lr.comparison_lines(before,after)
                assert page.lan_route_result.text()=="\n".join(lr.display_lines(after))
                assert page._lan_route_baseline is before and page._lan_route_result is after
                assert target not in "\n".join(shown())

                # Actual scaled Qt geometry, full visual labels and both reachable controls.
                n=requested.count()
                page.activateWindow();app.setActiveWindow(page);cards[0].setFocus(Qt.FocusReason.TabFocusReason)
                for _ in range(50):
                    app.processEvents();QTest.qWait(10)
                    if cards[0].hasFocus():break
                assert cards[0].hasFocus()
                for width in (1080,813):
                    normal_heights=None
                    for scale in (1.0,2.0):
                        page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                            lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
                        page.resize(width,700);app.processEvents()
                        assert page.size()==QSize(width,700)
                        assert scroll.horizontalScrollBar().maximum()==0, _route_compare_horizontal_receipt(page,scroll,lang,width,scale)
                        assert cards[0].hasFocus() and page._scenario_grid_cards is cards
                        # Measure the independent two-column minimum and verify
                        # actual card identities, order, own HFW and passive labels.
                        viewport=scroll.viewport()
                        outer=scroll.widget().layout().contentsMargins()
                        gm=grid.contentsMargins()
                        available=viewport.width()-outer.left()-outer.right()
                        minimums=[card.minimumSize().expandedTo(card.minimumSizeHint()).width() for card in cards]
                        required=max(minimums[::2])+max(minimums[1::2])+grid.horizontalSpacing()+gm.left()+gm.right()
                        columns=2 if available>=required else 1
                        assert page._scenario_grid_columns==columns
                        if width==1080 and scale==1.0:assert columns==2
                        if lang=="en" and width==813 and scale==2.0:assert columns==1
                        assert grid.count()==len(cards)
                        for i,card in enumerate(cards):
                            assert grid.itemAtPosition(i//columns,i%columns).widget() is card
                            assert card.isVisible()
                            minimum=card.minimumSize().expandedTo(card.minimumSizeHint())
                            assert minimum.width()<=card.width()<=viewport.width()
                            assert card.height()>=max(minimum.height(),card.heightForWidth(card.width()))
                            for child in card.findChildren(QLabel,options=Qt.FindChildOption.FindDirectChildrenOnly):
                                assert child.isVisible()
                                assert card.rect().contains(child.mapTo(card,child.rect().topLeft()))
                                assert card.rect().contains(child.mapTo(card,child.rect().bottomRight()))
                                if child in (card.title,card.desc):
                                    assert child.height()>=child.heightForWidth(child.width())>0
                                else:
                                    assert child.width()>=child.fontMetrics().horizontalAdvance(child.text())
                                    assert child.height()>=child.fontMetrics().height()
                            # Large text can make a card taller than the scroll
                            # viewport; require independent top/bottom reach.
                            for y in (0,card.height()-1):
                                center=card.mapTo(scroll.widget(),QPoint(card.width()//2,y))
                                scroll.ensureVisible(center.x(),center.y(),(card.width()+1)//2,4)
                                app.processEvents();QTest.qWait(3)
                                assert viewport.rect().contains(card.mapTo(viewport,QPoint(0,y)))
                                assert viewport.rect().contains(card.mapTo(viewport,QPoint(card.width()-1,y)))
                            assert scroll.horizontalScrollBar().maximum()==0
                        # Native style contents must hold every actual display
                        # line of the six legacy reads, not the canonical text
                        # in a clipped or elided one-line option.
                        for button,key in legacy:
                            assert isinstance(button,_ScenarioWrappedReadButton)
                            assert button.text()==i18n.t(key)
                            option=button._display_option()
                            assert option.text.replace("\n"," ")==button.text()
                            panel=button.parentWidget()
                            body_margins=panel.body.contentsMargins()
                            budget=available-body_margins.left()-body_margins.right()-2*panel.frameWidth()
                            assert button._available_width()==budget
                            native=super(_AdapterCounterStartButton, button).sizeHint().width()
                            if lang=="en" and native>budget:
                                assert option.text.count("\n")==1
                            else:
                                assert option.text==button.text()
                            if lang=="en" and width==813 and scale==2.0 and key in (
                                    "destination.button","lan_route.button","dns_policy.button","dns_suffix.button"):
                                assert option.text.count("\n")==1
                            assert QAccessible.queryAccessibleInterface(button).text(QAccessible.Text.Name)==button.text()
                            assert button.focusPolicy()==Qt.FocusPolicy.StrongFocus
                            _fit_reach(app,scroll,button,False,(lang,width,scale,key))
                            preferred=button.minimumSizeHint().expandedTo(button.sizeHint())
                            assert button.width()>=preferred.width() and button.height()>=preferred.height()
                            option=button._display_option()
                            text_size=button.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value,option.text)
                            contents=button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,option,button)
                            assert contents.width()>=text_size.width() and contents.height()>=text_size.height()
                        heights=tuple(QFontMetrics(w.font()).height() for w in (pin,clear,*labels))
                        if normal_heights is None:normal_heights=heights
                        else:assert all(big>=1.8*small for small,big in zip(normal_heights,heights))
                        assert shown()==lr.comparison_lines(before,after)
                        for button,key in ((pin,"pin"),(clear,"clear")):
                            assert button.text()==button.accessibleName()==i18n.t("lan_route.compare."+key)
                            _fit_reach(app,scroll,button,False,(lang,width,scale,key))
                            assert button.width()>=max(button.minimumSizeHint().width(),
                                                       button.sizeHint().width(),
                                                       QFontMetrics(button.font()).horizontalAdvance(button.text()))
                        assert hint.text()==i18n.t("lan_route.compare.hint")
                        assert hint.focusPolicy()==Qt.FocusPolicy.NoFocus
                        _fit_reach(app,scroll,hint,True,(lang,width,scale,"hint"))
                        for j,label in enumerate(labels):
                            assert label.textFormat()==Qt.TextFormat.PlainText
                            assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                            assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
                            assert label.focusPolicy()==Qt.FocusPolicy.NoFocus
                            _fit_reach(app,scroll,label,True,(lang,width,scale,"compare",j))
                            if j:assert labels[j-1].geometry().bottom()<label.geometry().top()
                assert requested.count()==n and cancelled.count()==0
                # A standalone page has no global locale listener. The
                # actual MainWindow language route invokes this same explicit
                # hook; keep the mounted page (no simulated settings navigation).
                i18n.set_language("en" if lang=="zh" else "zh")
                page.retranslate();app.processEvents()
                assert shown()==lr.comparison_lines(before,after)
                assert page._lan_route_baseline is before and page._lan_route_result is after
                assert pin.text()==i18n.t("lan_route.compare.pin")
                assert clear.text()==i18n.t("lan_route.compare.clear")
                i18n.set_language(lang);page.retranslate();app.processEvents()
                assert shown()==lr.comparison_lines(before,after)
                assert page._lan_route_baseline is before and page._lan_route_result is after
                assert pin.text()==i18n.t("lan_route.compare.pin")
                assert clear.text()==i18n.t("lan_route.compare.clear")
                assert requested.count()==n and cancelled.count()==0

                # No stale comparison during a read, cancellation or unavailable result.
                read();page.btn_lan_route_cancel.click();assert cancelled.count()==1
                page.stop_lan_route();blank();page.finish_lan_route(after);waiting()
                assert page._lan_route_result is None and page._lan_route_baseline is before
                read();page.finish_lan_route(lr.RouteHint());waiting()
                assert not pin.isEnabled()
                read();page.finish_lan_route(lr.RouteHint(True,0,"on_link"));waiting()
                read();page.finish_lan_route(after)
                assert shown()==lr.comparison_lines(before,after)
                n=requested.count();keyboard(clear);blank()
                assert requested.count()==n and page._lan_route_baseline is None
                assert pin.isEnabled() and not clear.isEnabled() and page._lan_route_result is after

                # Explicit clear during a read cannot admit a comparison from its later completion.
                keyboard(pin);read();clear.click();blank()
                page.finish_lan_route(after);blank()
                assert page._lan_route_baseline is None
                keyboard(pin);read()
                page.lan_route_input.setText(alternate)
                page.lan_route_input.setText(target)
                page.finish_lan_route(after);blank()
                assert page._lan_route_baseline is None and page._lan_route_result is None
                assert not pin.isEnabled()
                read();page.finish_lan_route(before);keyboard(pin);waiting()
                page.hide();app.processEvents();blank()
                assert page._lan_route_baseline is None
                page.show();app.processEvents();blank()
                keyboard(pin);waiting();page.close();app.processEvents();blank()
                assert page._lan_route_baseline is None
                assert page.state.report is sentinel and all(s.count()==0 for s in other)
                forbidden.assert_not_called()
            finally:
                page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)


def test_main_window_language_route_retranslates_distinct_scenario_once(monkeypatch):
    """Exercise real MainWindow routing with bounded stand-in sibling controls."""
    from unittest.mock import call
    from app.ui import main_window as mw

    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    audit=Mock()
    monkeypatch.setattr(mw,"write_audit",audit)
    seen=[]
    scenario=SimpleNamespace(retranslate=Mock(side_effect=lambda:seen.append(i18n.get_language())))
    siblings=tuple(SimpleNamespace(retranslate=Mock()) for _ in range(8))
    window=SimpleNamespace(
        scenario_page=scenario,dashboard=siblings[0],dns_page=siblings[1],
        hosts_page=siblings[2],repair_page=siblings[3],backup_page=siblings[4],
        diagnose_page=siblings[5],report_page=siblings[6],settings_page=siblings[7],
        _nav_specs=(),_nav_buttons=(),btn_settings=Mock(),btn_update_dismiss=Mock(),
        page_title=Mock(),TITLE_KEYS=mw.MainWindow.TITLE_KEYS,
        stack=SimpleNamespace(currentIndex=lambda:0),env_badge=Mock(),elevated=False,
        btn_env=Mock(),_update_info=None,state=SimpleNamespace(report=None),
        _render_scan_status=Mock(),
    )
    window.retranslate=lambda:mw.MainWindow.retranslate(window)
    try:
        i18n.set_language("en")
        mw.MainWindow._on_language_changed(window,"zh")
        assert seen==["zh"] and scenario.retranslate.call_count==1
        mw.MainWindow._on_language_changed(window,"en")
        assert seen==["zh","en"] and scenario.retranslate.call_count==2
        assert all(page.retranslate.call_count==2 for page in siblings)
        assert audit.call_args_list==[
            call(event="settings",target="language",detail="zh",ok=True),
            call(event="settings",target="language",detail="en",ok=True),
        ]
        assert window.scenario_page is scenario and window.state.report is None
        window._render_scan_status.assert_not_called()
    finally:
        i18n.set_language(previous)
