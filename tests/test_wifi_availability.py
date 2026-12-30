"""Synthetic local Wi-Fi availability tests: never query real services or adapters."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, wifi_availability as wa


def _raw(service='Running', required=None, adapters=None):
    return {'service': service,
            'required': dict(running=2, stopped=1, paused=0, pending=0, unknown=0)
                        if required is None else required,
            'adapters': dict(total=4, medium_unknown=1, wifi_admin_up=1, wifi_admin_down=1,
                             wifi_admin_testing=0, wifi_admin_unknown=0)
                        if adapters is None else adapters}


def test_fixed_local_script_only_and_sanitized_error(monkeypatch):
    calls=[]
    def read(script, *, timeout, require_output):
        calls.append(script)
        assert timeout==5.0 and require_output is True
        assert script.count("Get-Service -Name 'WlanSvc'")==2
        assert "Get-Service -Name 'WlanSvc' -RequiredServices -ErrorAction Stop" in script
        assert 'Get-NetAdapter -Physical -ErrorAction Stop' in script
        assert "CimInstanceProperties['NdisPhysicalMedium'].Value" in script
        assert "CimInstanceProperties['InterfaceAdminStatus'].Value" in script
        assert '$medium -isnot [uint32]' in script and '$medium -notin @(1,9)' in script
        assert '$medium -eq 0 -or $medium -ge 19' in script
        for forbidden in ('Start-Service','Restart-Service','Stop-Service','Set-Service',
                          'Set-NetAdapter','Enable-NetAdapter','Disable-NetAdapter',
                          '-ComputerName','-CimSession','Get-NetIPAddress','Get-WinEvent',
                          'Test-NetConnection','Invoke-WebRequest','SSID','BSSID','MacAddress',
                          'InterfaceGuid','DriverName','.Name','.Description'):
            assert forbidden not in script
        return _raw()
    monkeypatch.setattr(pw,'run_ps_json',read)
    assert wa.read_wifi_availability()==wa.WifiAvailability('Running',(2,1,0,0,0),(4,1,1,1,0,0))
    assert len(calls)==1
    for exc in (pw.PowerShellJSONError('private sentinel'), RuntimeError('private sentinel')):
        monkeypatch.setattr(pw,'run_ps_json',Mock(side_effect=exc))
        assert wa.read_wifi_availability()==wa.WifiAvailability()


def test_strict_independent_arms_and_empty_distinction():
    for raw in (None,[],{},dict(_raw(),SSID='private')):
        assert wa.validate_result(raw)==wa.WifiAvailability()
    raw=_raw('Stopped')
    raw['required']=None
    assert wa.validate_result(raw)==wa.WifiAvailability('Stopped',None,(4,1,1,1,0,0))
    raw=_raw('private sentinel')
    raw['adapters']=None
    assert wa.validate_result(raw)==wa.WifiAvailability('unavailable',(2,1,0,0,0),None)
    raw=_raw('StartPending')
    raw['required']=dict.fromkeys(wa._DEPS,0)
    raw['adapters']=dict.fromkeys(wa._ADAPTERS,0)
    assert wa.validate_result(raw)==wa.WifiAvailability('StartPending',(0,)*5,(0,)*6)
    for bad in (True,-1,65,1.5,'1',None):
        raw=_raw(); raw['required']['running']=bad
        assert wa.validate_result(raw).required is None
        assert wa.validate_result(raw).adapters is not None
    for bad in (True,-1,257,1.5,'1',None):
        raw=_raw(); raw['adapters']['wifi_admin_up']=bad
        assert wa.validate_result(raw).adapters is None
        assert wa.validate_result(raw).required is not None
    raw=_raw(); raw['required']['running']=64
    assert wa.validate_result(raw).required is None
    raw=_raw(); raw['adapters']['medium_unknown']=4
    assert wa.validate_result(raw).adapters is None
    for group in ('required','adapters'):
        raw=_raw(); raw[group]['name']='private'
        assert getattr(wa.validate_result(raw),group) is None
    for service in wa._STATES:
        assert wa.validate_result(_raw(service)).service==service
    for bad in (wa.WifiAvailability('private'),wa.WifiAvailability('Running',(1,)*4),
                wa.WifiAvailability('Running',(65,0,0,0,0)),
                wa.WifiAvailability('Running',None,(1,1,1,0,0,0)),
                wa.WifiAvailability('Running',None,(True,0,0,0,0,0))):
        assert not wa.valid_result(bad)
    assert wa.valid_result(wa.WifiAvailability())


def test_bilingual_actionable_but_bounded_guidance():
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG})
    original=i18n.get_language()
    try:
        for lang in ('en','zh'):
            i18n.set_language(lang)
            lines=wa.display_lines(wa.validate_result(_raw('Stopped')))
            assert i18n.t('wifi_availability.service_help') in lines
            assert i18n.t('wifi_availability.required_help') in lines
            assert i18n.t('wifi_availability.admin_down_help') in lines
            assert i18n.t('wifi_availability.caution') in lines
            assert i18n.t('wifi_availability.no_identified_help') not in lines
            lines=wa.display_lines(wa.WifiAvailability('StartPending',(0,)*5,(1,1,0,0,0,0)))
            assert i18n.t('wifi_availability.pending_help') in lines
            assert i18n.t('wifi_availability.no_identified_help') in lines
            assert i18n.t('wifi_availability.service_help') not in lines
            lines=wa.display_lines(wa.WifiAvailability('Running',(2,0,0,0,0),(2,0,2,0,0,0)))
            assert i18n.t('wifi_availability.admin_down_help') not in lines
            assert i18n.t('wifi_availability.no_identified_help') not in lines
            assert i18n.t('wifi_availability.caution') in lines
            lines=wa.display_lines(wa.WifiAvailability())
            assert i18n.t('wifi_availability.service_help') in lines
            assert i18n.t('wifi_availability.required_unavailable') in lines
            assert i18n.t('wifi_availability.adapters_unavailable') in lines
            assert i18n.t('wifi_availability.no_identified_help') not in lines
            assert wa.display_lines(wa.WifiAvailability('private sentinel'))==lines
            assert all('⟦' not in line and 'private sentinel' not in line for line in lines)
    finally:
        i18n.set_language(original)


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PowerShell syntax and synthetic counts only')
def test_windows_powershell_parses_and_counts_synthetic_rows(monkeypatch):
    captured=[]
    def capture(script, *, timeout, merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script)
        return 0,json.dumps(_raw())
    monkeypatch.setattr(pw,'run_ps',capture)
    assert wa.read_wifi_availability().service=='Running'
    assert len(captured)==1
    payload=base64.b64encode(captured[0].encode('utf-8')).decode('ascii')
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;"
            "[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',parser],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'PowerShell parser rejected production wrapper'
    # Only the isolated pure helpers execute; the real collector is parsed above
    # and never executed. All objects are constructed literals, not providers.
    assert 'Get-Service' not in wa._COUNT_PS and 'Get-NetAdapter' not in wa._COUNT_PS
    fixtures = r'''
$ErrorActionPreference='Stop'
function Fixture-Adapter($m,$a) {
    [pscustomobject]@{CimInstanceProperties=@{
      NdisPhysicalMedium=[pscustomobject]@{Value=$m}
      InterfaceAdminStatus=[pscustomobject]@{Value=$a}}}
}
$adapters=@(
    (Fixture-Adapter ([uint32]1) ([uint32]1)),
    (Fixture-Adapter ([uint32]9) ([uint32]2)),
    (Fixture-Adapter ([uint32]9) ([uint32]3)),
    (Fixture-Adapter ([uint32]1) '1'),
    (Fixture-Adapter ([uint32]0) ([uint32]1)),
    (Fixture-Adapter ([uint32]19) ([uint32]1)),
    (Fixture-Adapter ([uint32]20) ([uint32]1)),
    (Fixture-Adapter $null ([uint32]1)),
    (Fixture-Adapter '9' ([uint32]1)),
    (Fixture-Adapter ([uint32]8) ([uint32]1)),
    (Fixture-Adapter ([uint32]14) ([uint32]1)),
    (Fixture-Adapter ([uint32]17) ([uint32]1)),
    (Fixture-Adapter $true ([uint32]1))
)
$deps=@('Running','Stopped','Paused','StartPending','StopPending','bogus','running' | ForEach-Object { [pscustomobject]@{Status=$_} })
[pscustomobject]@{service='Running'; required=(Count-DirectRequired $deps); adapters=(Count-VisibleAdapters $adapters)} | ConvertTo-Json -Depth 6 -Compress
'''
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',wa._COUNT_PS+fixtures],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'Synthetic count helper failed'
    assert wa.validate_result(json.loads(result.stdout.strip()))==wa.WifiAvailability('Running',(1,1,1,2,2),(13,6,1,1,1,1))
    empty=r"[pscustomobject]@{service='Running';required=(Count-DirectRequired @());adapters=(Count-VisibleAdapters @())}|ConvertTo-Json -Depth 6 -Compress"
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',wa._COUNT_PS+empty],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and wa.validate_result(json.loads(result.stdout.strip()))==wa.WifiAvailability('Running',(0,)*5,(0,)*6)
    caps=r"""
$ErrorActionPreference='Stop'; $rejected=0
try { Count-DirectRequired @(1..65) | Out-Null } catch { $rejected++ }
try { Count-VisibleAdapters @(1..257) | Out-Null } catch { $rejected++ }
if ($rejected -ne 2) { exit 1 }; exit 0
"""
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',wa._COUNT_PS+caps],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'Oversized synthetic groups must be refused'


def test_explicit_qt_button_loading_and_language(monkeypatch):
    import os
    import socket
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QDesktopServices, QFontMetrics
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QLabel,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError('unexpected system read or probe'))
    for owner, name in ((wa, "read_wifi_availability"), (pw, "run_ps"),
                        (pw, "run_ps_json"), (pw, "run_cmd"), (pw, "collect_adapters"),
                        (socket, "socket"), (socket, "getaddrinfo"),
                        (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(owner, name, forbidden)
    monkeypatch.setattr(os, "startfile", forbidden, raising=False)
    monkeypatch.setattr(QDesktopServices, "openUrl", forbidden)
    app=QApplication.instance() or QApplication(['wifi-availability','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG})
    original=i18n.get_language()
    page=None
    try:
        i18n.set_language('en')
        sentinel=object()
        page=ScenarioPage(SimpleNamespace(report=sentinel))
        page.resize(1100,760); page.show(); app.processEvents()
        spy=QSignalSpy(page.wifi_availability_requested)
        other=QSignalSpy(page.wlan_history_requested)
        assert spy.count()==other.count()==0
        assert page.wifi_availability_result.isHidden()
        assert page.hotspot_host_hint.isVisible()
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_wifi_availability)
        app.processEvents()
        QTest.mouseClick(page.btn_wifi_availability,Qt.MouseButton.LeftButton)
        assert spy.count()==1 and other.count()==0
        page.begin_wifi_availability()
        assert not page.btn_wifi_availability.isEnabled()
        assert page.wifi_availability_result.text()==i18n.t('wifi_availability.reading')
        QTest.mouseClick(page.btn_wifi_availability,Qt.MouseButton.LeftButton)
        assert spy.count()==1
        result=wa.validate_result(_raw())
        page.finish_wifi_availability(result)
        for lang in ('zh','en'):
            i18n.set_language(lang); page.retranslate()
            assert page.wifi_availability_result.text()=='\n'.join(wa.display_lines(result))
            assert page.btn_wifi_availability.text()==i18n.t('wifi_availability.button')
        # The sharing-host cue is always visible, independent of the existing
        # synthetic WLAN client result and of every diagnostic/navigation signal.
        page.setStyleSheet(QSS)
        label=page.hotspot_host_hint
        body=page.wifi_availability_result.parentWidget().layout()
        assert page.findChildren(QLabel,"hotspot_host_hint")==[label]
        assert body.indexOf(label)==body.indexOf(page.wifi_availability_result)+1
        assert body.indexOf(page.wifi_manual_guide)==body.indexOf(label)+1
        assert label.textFormat()==Qt.TextFormat.PlainText and label.wordWrap()
        assert label.focusPolicy()==Qt.FocusPolicy.NoFocus
        assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
        assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
        assert not label.openExternalLinks()
        # Track all page requests, plus the adjacent existing guide entry points.
        passive=[]
        for name in dir(page):
            if name.endswith("_requested") or name=="scenario_chosen":
                signal=getattr(page,name)
                if hasattr(signal,"connect"):
                    passive.append(QSignalSpy(signal))
        passive.extend(QSignalSpy(signal) for signal in
                       (label.linkActivated,page.wifi_manual_guide.clicked,
                        page.wifi_saved_networks.clicked,page.btn_wifi_availability.clicked))
        index=tuple(page._diagnostic_index_targets())
        assert len(index)==24 and "hotspot_host_hint" not in index
        scroll=page._scenario_scroll
        viewport=scroll.viewport()
        style=label.styleSheet()

        def settle():
            for _ in range(6):
                app.processEvents()
                QTest.qWait(12)

        def independent_height():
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
                ref.setSizePolicy(label.sizePolicy())
                ref.setText(label.text())
                ref.ensurePolished()
                assert ref.minimumHeight()==0 and ref.font()==label.font()
                return ref.heightForWidth(label.width())
            finally:
                ref.deleteLater()

        settle()
        normal=QFontMetrics(label.font()).height()
        for lang, required in (
            ("en",("Windows PC sharing","cannot join","usable IP address",
                   "connects without Internet","PC joining a phone hotspot",
                   "Network & internet → Mobile hotspot","Legacy Hosted Network",
                   "does not establish a modern Mobile hotspot failure",
                   "client association, addressing, forwarding, DNS or Internet reachability",
                   "reads no hotspot settings or client data","changes nothing",
                   "Do not share hotspot names, passwords or QR codes",
                   "reset adapters or disable VPN/firewall protection","ask IT")),
            ("zh",("移动热点主机","无法连接热点","可用 IP 地址","已连接却不能上网",
                   "电脑连接手机热点则是另一种情况","网络和 Internet → 移动热点",
                   "旧版 Hosted Network","不代表现代移动热点故障",
                   "客户端关联、地址分配、转发、DNS 或互联网可达",
                   "不读取热点设置或客户端数据","不修改设置",
                   "勿分享热点名称、密码或二维码","重置网卡或关闭 VPN／防火墙保护","咨询 IT")),
        ):
            i18n.set_language(lang);page.retranslate()
            assert label.text()==i18n.t("wifi_availability.hotspot_host_hint")
            assert all(term in label.text() for term in required)
            for width,height,large in ((1080,700,False),(810,540,True),(1080,700,False)):
                label.setStyleSheet(style+(f"\nfont-size:{max(16,(normal*8+4)//5)}px;" if large else ""))
                page.resize(width,height);settle()
                assert page.width()==width and page.height()==height
                assert (QFontMetrics(label.font()).height()>normal if large
                        else QFontMetrics(label.font()).height()==normal)
                assert label.isVisible() and label.width()>0
                assert label.height()>=independent_height()==label.minimumHeight()>0
                for point in (label.rect().topLeft(),label.rect().bottomRight(),label.rect().center()):
                    mapped=label.mapTo(scroll.widget(),point)
                    scroll.ensureVisible(mapped.x(),mapped.y(),1,1);settle()
                    assert viewport.rect().contains(label.mapTo(viewport,point))
                QTest.mouseClick(label,Qt.MouseButton.LeftButton,pos=label.rect().center())
                settle()
                assert not label.hasFocus()
                assert all(s.count()==0 for s in passive)
                assert spy.count()==1 and other.count()==0
                assert page.state.report is sentinel
                assert page._wifi_availability is result and not page._wifi_availability_loading
                assert page.wifi_availability_result.text()=='\n'.join(wa.display_lines(result))
                assert tuple(page._diagnostic_index_targets())==index
                assert page._diagnostic_index_dialog is None and app.activeModalWidget() is None
                forbidden.assert_not_called()
        # Clearing the existing read must not hide or repurpose the static cue.
        page.begin_wifi_availability()
        page.finish_wifi_availability(wa.WifiAvailability('private sentinel'))
        assert page.wifi_availability_result.text()=='\n'.join(wa.display_lines(wa.WifiAvailability()))
        page.begin_wifi_availability()
        page.finish_wifi_availability(None)
        assert page.wifi_availability_result.isHidden() and page.btn_wifi_availability.isEnabled()
        assert label.isVisible() and label.text()==i18n.t("wifi_availability.hotspot_host_hint")
        assert all(s.count()==0 for s in passive)
        assert page.state.report is sentinel
        forbidden.assert_not_called()
    finally:
        if page is not None:
            page.close();page.deleteLater()
        i18n.set_language(original);app.processEvents()


def test_main_window_busy_and_dispatched_ownership():
    from app.ui import main_window as mw
    page=Mock();runner=Mock(busy=True);runner.run.return_value=True
    sentinel=object()
    window=SimpleNamespace(_closing=False,_runner=runner,_pending_kind='repair',scenario_page=page,
                           toast=Mock(),state=SimpleNamespace(report=sentinel),pt=Mock(),
                           _flush_pending_update_check=Mock())
    mw.MainWindow._on_wifi_availability_requested(window)
    assert window._pending_kind=='repair' and runner.run.call_count==0
    page.begin_wifi_availability.assert_not_called()
    runner.busy=False;window._pending_kind=''
    mw.MainWindow._on_wifi_availability_requested(window)
    assert window._pending_kind=='wifi_availability'
    runner.run.assert_called_once_with(mw.read_wifi_availability)
    runner.busy=True
    mw.MainWindow._on_wifi_availability_requested(window)
    assert runner.run.call_count==1
    result=wa.validate_result(_raw())
    mw.MainWindow._dispatch_task_done(window,result)
    page.finish_wifi_availability.assert_called_once_with(result)
    assert window._pending_kind==''
    window._pending_kind='update';window._on_update_found=Mock()
    mw.MainWindow._dispatch_task_done(window,result)
    page.finish_wifi_availability.assert_called_once_with(result)
    window._on_update_found.assert_called_once_with(result)
    runner.busy=False;runner.run.return_value=False
    mw.MainWindow._on_wifi_availability_requested(window)
    page.finish_wifi_availability.assert_called_with(wa.WifiAvailability())
    assert window._pending_kind==''
    window._pending_kind='wifi_availability'
    mw.MainWindow._dispatch_task_failed(window,'private sentinel')
    page.finish_wifi_availability.assert_called_with(wa.WifiAvailability())
    window._pending_kind='wifi_availability'
    mw.MainWindow._on_task_cancelled(window)
    page.finish_wifi_availability.assert_called_with(None)
    window._closing=True;window._pending_kind='wifi_availability'
    mw.MainWindow._dispatch_task_done(window,result)
    page.finish_wifi_availability.assert_called_with(None)
    assert window.state.report is sentinel


def test_real_qt_main_window_local_read_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['wifi-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path))
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC')
    monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live read or probe')))
    entered,release=Event(),Event()
    result=wa.validate_result(_raw())
    def fake_read():
        entered.set()
        assert release.wait(5)
        return result
    read=Mock(side_effect=fake_read)
    monkeypatch.setattr(mw,'read_wifi_availability',read)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs)
    window=mw.MainWindow(state,settings=prefs,elevated=False)
    page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    before_audit=audit.call_count
    try:
        assert page.btn_wifi_availability.isEnabled()
        page.btn_wifi_availability.click()
        assert entered.wait(5) and window._runner.busy
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==0
        assert page.wifi_availability_result.text()=='\n'.join(wa.display_lines(result))
        assert audit.call_count==before_audit and state.report is None
        entered.clear();release.clear()
        page.btn_wifi_availability.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close()
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.wifi_availability_result.isHidden() and not window.isVisible()
        assert read.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert not any(call.kwargs.get('target')=='wifi_availability' for call in audit.call_args_list)
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
