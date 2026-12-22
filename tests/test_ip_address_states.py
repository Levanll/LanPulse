"""Synthetic address-state tests. Never query real IP configuration."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64,json,subprocess
import pytest
from core import ip_address_states as ip,platform_win as pw
from app import i18n_en,i18n_zh
from core import i18n


def _family(counts,ids=None,n=0):
    return {'counts':dict(zip(ip._KEYS,counts)), 'duplicate_interface_count':n,'duplicate_indices':[] if ids is None else ids}

def _raw(v4=None,v6=None):
    return {'state':'ok','ipv4':v4 if v4 is not None else _family((0,)*7),'ipv6':v6 if v6 is not None else _family((0,)*7)}

def _mixed():
    return ip.AddressStates('ok',ip.FamilyStates((10,1,1,3,1,1,3),2,(10,0xffffffff)),
                            ip.FamilyStates((18,0,0,17,0,1,0),17,tuple(range(1,17))))

def test_strict_counts_and_indices():
    zero=ip.FamilyStates((0,)*7,0,())
    assert ip.validate_result(_raw())==ip.AddressStates('ok',zero,zero)
    assert ip.validate_result({'state':'capped'})==ip.AddressStates('capped')
    assert ip.validate_result({'state':'unavailable'})==ip.AddressStates()
    v4=_family((10,1,1,3,1,1,3),[10,0xffffffff],2)
    v6=_family((18,0,0,17,0,1,0),list(range(1,17)),17)
    assert ip.validate_result(_raw(v4,v6))==_mixed()
    for raw in (None,{},[],{'state':'capped','private':'secret'},dict(_raw(),ip='secret'),
                _raw(_family((257,0,0,0,0,257,0))),_raw(_family((200,0,0,0,0,200,0)),_family((100,0,0,0,0,100,0))),
                _raw(_family((1,0,0,0,0,0,0))),_raw(_family((1,0,0,1,0,0,0))),
                _raw(_family((2,0,0,2,0,0,0),[1,1],2)),_raw(_family((2,0,0,2,0,0,0),[2,1],2)),
                _raw(_family((1,0,0,1,0,0,0),[True],1)),_raw(_family((1,0,0,1,0,0,0),[0],1)),
                _raw(_family((1,0,0,1,0,0,0),[0x100000000],1)),
                _raw(_family((1,0,0,1,0,0,0),[1],True)),_raw(_family((1,0,0,0,0,True,0))),
                _raw(_family((18,0,0,18,0,0,0),list(range(1,18)),18))):
        assert ip.validate_result(raw)==ip.AddressStates()


def test_fixed_query_mock_no_probe(monkeypatch):
    calls=[]
    def fake(script,*,timeout,require_output):
        calls.append(script);assert timeout==5.0 and require_output is True
        assert script.count('Get-NetIPAddress ')==1 and 'Get-NetIPAddress -PolicyStore ActiveStore -Type Unicast -ErrorAction Stop' in script
        assert 'Select-Object -First 257' in script and 'Select-Object -First 16' in script
        for forbidden in ('-CimSession','-ComputerName','-IncludeAllCompartments','Set-NetIPAddress','New-NetIPAddress','Remove-NetIPAddress',
                          'Set-NetIPInterface','DadTransmits','Invoke-CimMethod','Test-NetConnection',"CimInstanceProperties['IPAddress']",
                          'InterfaceAlias','MACAddress'):
            assert forbidden not in script
        return _raw()
    monkeypatch.setattr(pw,'run_ps_json',fake);monkeypatch.setattr(pw,'IS_WINDOWS',False)
    assert ip.read_address_states()==ip.AddressStates() and not calls
    monkeypatch.setattr(pw,'IS_WINDOWS',True);assert ip.read_address_states()==ip.validate_result(_raw()) and len(calls)==1
    for exc in (pw.PowerShellJSONError('private sentinel'),RuntimeError('private sentinel')):
        monkeypatch.setattr(pw,'run_ps_json',Mock(side_effect=exc));assert ip.read_address_states()==ip.AddressStates()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PS parser and synthetic CIM only')
def test_ps_syntax_and_synthetic_cim(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script);return 0,json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,'run_ps',capture);assert ip.read_address_states()==ip.validate_result(_raw())
    exe=pw._powershell_exe();assert exe and len(captured)==1
    payload=base64.b64encode(captured[0].encode('utf-8')).decode('ascii')
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'production wrapper syntax invalid'
    assert 'Get-NetIPAddress' not in ip._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
function Get-NetIPAddress { throw 'real provider forbidden' }
function New-Fixture {
    param([string]$Class='MSFT_NetIPAddress',[string]$NS='root/StandardCimv2',
          $Fam=([uint16]2),$Index=([uint32]1),$Store=([byte]1),$Type=([byte]1),
          [Microsoft.Management.Infrastructure.CimType]$FamType='UInt16',
          [Microsoft.Management.Infrastructure.CimType]$IndexType='UInt32',
          [Microsoft.Management.Infrastructure.CimType]$StoreType='UInt8',
          [Microsoft.Management.Infrastructure.CimType]$TypeType='UInt8',
          $State=([uint16]4),[Microsoft.Management.Infrastructure.CimType]$StateType='UInt16',[switch]$MissingState)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AddressFamily',$Fam,$FamType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceIndex',$Index,$IndexType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Store',$Store,$StoreType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Type',$Type,$TypeType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    if (-not $MissingState) { [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AddressState',$State,$StateType,[Microsoft.Management.Infrastructure.CimFlags]::None)) }
    $o
}
$rows=@((New-Fixture -State ([uint16]0)),(New-Fixture -Index ([uint32]2) -State ([uint16]1)),
        (New-Fixture -Index ([uint32]10) -State ([uint16]2)),(New-Fixture -Index ([uint32]10) -State ([uint16]2)),
        (New-Fixture -Index ([uint32]4294967295) -State ([uint16]2)),(New-Fixture -State ([uint16]3)),(New-Fixture),
        (New-Fixture -State ([uint16]99)),(New-Fixture -State ([int]2) -StateType SInt32),(New-Fixture -MissingState))
$rows+=@(1..17|ForEach-Object {New-Fixture -Fam ([uint16]23) -Index ([uint32]$_) -State ([uint16]2)})
$rows+=@(New-Fixture -Fam ([uint16]23))
$good=Project-AddressStates -rows $rows
$empty=Project-AddressStates -rows @()
if($empty.state -ne 'ok' -or $empty.ipv4.counts.total -ne 0 -or $empty.ipv6.counts.total -ne 0){throw 'empty failed'}
$capped=Project-AddressStates -rows @(1..257|ForEach-Object{$rows[0]})
if($capped.state -ne 'capped'){throw 'cap failed'}
$bad=@((New-Fixture -Class 'WrongClass'),(New-Fixture -NS 'root/Other'),(New-Fixture -Fam ([uint16]99)),
       (New-Fixture -Index ([uint32]0)),(New-Fixture -Store ([byte]0)),(New-Fixture -Type ([byte]2)),
       (New-Fixture -Fam ([uint32]2) -FamType UInt32),
       (New-Fixture -Index ([uint16]1) -IndexType UInt16),
       (New-Fixture -Store ([uint16]1) -StoreType UInt16),
       (New-Fixture -Type ([uint16]1) -TypeType UInt16))
$rejected=0
foreach($row in $bad){try{Project-AddressStates -rows @($row)|Out-Null}catch{$rejected++}}
if($rejected -ne $bad.Count){throw 'scope accepted'}
$good
'''
    actual=pw.run_ps_json(ip._COUNT_PS+fixture,timeout=15,require_output=True)
    assert ip.validate_result(actual)==_mixed()


def test_display_zero_unknown_capped_and_duplicate_guidance():
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language()
    try:
        for lang in ('en','zh'):
            i18n.set_language(lang)
            lines=ip.display_lines(_mixed())
            assert i18n.t('ip_states.duplicate_help') in lines
            assert i18n.t('ip_states.omitted',n=1) in lines
            assert i18n.t('ip_states.indices',family='IPv4',indices='10, 4294967295',n=2) in lines
            assert i18n.t('ip_states.meanings') in lines
            assert i18n.t('ip_states.caution') in lines
            zero=ip.display_lines(ip.validate_result(_raw()))
            assert i18n.t('ip_states.empty') in zero and i18n.t('ip_states.duplicate_help') not in zero
            assert ip.display_lines(ip.AddressStates('capped'))[0]==i18n.t('ip_states.capped')
            assert ip.display_lines(ip.AddressStates())[0]==i18n.t('ip_states.unavailable')
            assert ip.display_lines(ip.AddressStates('private sentinel'))==ip.display_lines(ip.AddressStates())
            assert all('⟦' not in x and 'private sentinel' not in x for x in lines)
    finally:i18n.set_language(previous)


def test_qt_explicit_button_and_status_lifecycle(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError('unexpected actual read'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    app=QApplication.instance() or QApplication(['ip-states','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS);page.resize(810,640);page.show();app.processEvents()
        spy=QSignalSpy(page.ip_states_requested)
        assert spy.count()==0 and page.ip_states_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_ip_states);page.btn_ip_states.setFocus();app.processEvents()
        QTest.keyClick(page.btn_ip_states,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_ip_states();assert not page.btn_ip_states.isEnabled()
        page.btn_ip_states.click();assert spy.count()==1
        page.finish_ip_states(_mixed())
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.ip_states_result.text()=='\n'.join(ip.display_lines(_mixed()))
            scroll.ensureWidgetVisible(page.ip_states_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.ip_states_result.isVisible()
        page.begin_ip_states();page.finish_ip_states(None)
        assert page.ip_states_result.isHidden() and page.btn_ip_states.isEnabled()
        assert page.state.report is sentinel;forbidden.assert_not_called()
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
    app=QApplication.instance() or QApplication(['ip-states-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=_mixed()
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_address_states',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_ip_states.isEnabled();page.btn_ip_states.click()
        assert entered.wait(5) and window._runner.busy
        window._on_ip_states_requested();assert window._pending_kind=='ip_states' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.ip_states_result.text()=='\n'.join(ip.display_lines(value))
        entered.clear();release.clear();page.btn_ip_states.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.ip_states_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
