"""Synthetic connection-profile observations; never query real network profiles."""
import base64
from dataclasses import replace
from unittest.mock import Mock
import pytest
from core import network_profile_hint as hint, platform_win as pw

S, C = hint.ProfileStatus, hint.ProfileCategory


def payload(rows=(), *, invalid=0, omitted=0, unknown=0):
    return {'Total':len(rows)+invalid+omitted,'Invalid':invalid,'Omitted':omitted,'Unknown':unknown,'Rows':list(rows)}


def test_profiles_numeric_multiple_and_distinct_states():
    rows = [{'Index':4,'Category':0},{'Index':4,'Category':1},{'Index':5,'Category':2},{'Index':6,'Category':None}]
    result = hint.parse_profile_payload(payload(rows,invalid=1,unknown=1))
    assert result == hint.ProfileSnapshot(S.PARTIAL,(hint.ProfileRow(4,C.PUBLIC),hint.ProfileRow(4,C.PRIVATE),hint.ProfileRow(5,C.DOMAIN),hint.ProfileRow(6,C.UNKNOWN)),1,0,1)
    assert hint.validate_profile_snapshot(result) == result
    assert hint.parse_profile_payload(payload()).status is S.EMPTY
    assert hint.parse_profile_payload(payload(invalid=2)) == hint.ProfileSnapshot(S.UNAVAILABLE,invalid=2)
    assert hint.parse_profile_payload(None).status is S.UNAVAILABLE
    assert hint.parse_profile_payload(payload(rows[:3])).status is S.OK
    assert hint.validate_profile_snapshot(replace(result, unknown=0)).status is S.UNAVAILABLE


def test_invalid_index():
    for idx in (0,-1,2**32,True,False,1.0,'1',None):
        assert hint.parse_profile_payload(payload([{'Index':idx,'Category':0}])).status is S.UNAVAILABLE


def test_invalid_projected_category():
    for cat in (True,False,0.0,'0','Public',-1,3,2**32,[]):
        assert hint.parse_profile_payload(payload([{'Index':1,'Category':cat}])).status is S.UNAVAILABLE


def test_aggregate_exact_cap_and_validation():
    rows = [{'Index':i,'Category':0} for i in range(1,21)]
    valid = payload(rows,invalid=3,omitted=7,unknown=2)
    result = hint.parse_profile_payload(valid)
    assert result.status is S.PARTIAL and len(result.rows) == 20
    assert (result.invalid,result.omitted,result.unknown)==(3,7,2)
    for key,value in [('Total',True),('Total',31),('Invalid',-1),('Unknown',8),('Rows',rows+rows[:1]),('Omitted',0),('Rows',None)]:
        assert hint.parse_profile_payload({**valid,key:value}).status is S.UNAVAILABLE
    assert hint.parse_profile_payload({**valid,'Name':'private sentinel'}).status is S.UNAVAILABLE
    assert hint.parse_profile_payload(payload([{'Index':1,'Category':None}],unknown=0)).status is S.UNAVAILABLE
    assert hint.validate_profile_snapshot(hint.ProfileSnapshot(S.OK, (hint.ProfileRow(True,C.PUBLIC),))).status is S.UNAVAILABLE
    assert hint.validate_profile_snapshot(hint.ProfileSnapshot(S.UNSUPPORTED)) == hint.ProfileSnapshot(S.UNSUPPORTED)
    assert hint.validate_profile_snapshot(hint.ProfileSnapshot(S.UNSUPPORTED, invalid=1)).status is S.UNAVAILABLE


def test_read_only_fake_provider(monkeypatch, caplog):
    fake = Mock(return_value=payload([{'Index':4,'Category':0}]))
    monkeypatch.setattr(pw,'IS_WINDOWS',False)
    assert hint.read_profiles(reader=fake).status is S.UNSUPPORTED
    fake.assert_not_called()
    monkeypatch.setattr(pw,'IS_WINDOWS',True)
    assert hint.read_profiles(reader=fake).rows == (hint.ProfileRow(4,C.PUBLIC),)
    fake.assert_called_once_with(hint._READ_SCRIPT,timeout=5.0,require_output=True)
    fake.side_effect=RuntimeError('private sentinel')
    assert hint.read_profiles(reader=fake).status is S.UNAVAILABLE
    assert 'private sentinel' not in caplog.text
    assert 'Get-NetConnectionProfile' not in hint._PROJECTOR
    assert hint._READ_SCRIPT.count('Get-NetConnectionProfile -ErrorAction Stop') == 1
    for forbidden in ('Set-NetConnectionProfile','Get-NetIPAddress','Get-NetAdapter','InterfaceAlias','SSID','BSSID','Test-NetConnection','Invoke-WebRequest','-CimSession','-ComputerName','Set-NetFirewallProfile'):
        assert forbidden not in hint._READ_SCRIPT


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PowerShell client-side CIM fixture')
def test_windows_projector_and_production_wrapper_parse_only():
    # PowerShell parses the exact production command structure but does not evaluate it.
    wrapped = pw._PS_PREFIX + f"$r = @({hint._READ_SCRIPT}); if ($r.Count -eq 0) {{ '[]' }} else {{ $r | ConvertTo-Json -Depth 6 -Compress }}"
    encoded = base64.b64encode(wrapped.encode()).decode('ascii')
    parser = f"$ErrorActionPreference='Stop'; $src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')); $tokens=$null; $errors=$null; [void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors); [pscustomobject]@{{ErrorCount=@($errors).Count}}"
    assert pw.run_ps_json(parser,timeout=15,require_output=True) == {'ErrorCount':0}
    # No Get-NetConnectionProfile invocation, even if projector accidentally changes:
    # the local fixture shadow deliberately fails and cannot access Windows networking.
    fixture_head = r'''
$ErrorActionPreference='Stop'
function Get-NetConnectionProfile { throw 'real provider forbidden' }
function New-ProfileFixture {
    param($Index, [Microsoft.Management.Infrastructure.CimType]$IndexType, $Category, [Microsoft.Management.Infrastructure.CimType]$CategoryType, [switch]$NoIndex, [switch]$NoCategory, [string]$ClassName='MSFT_NetConnectionProfile')
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($ClassName)
    if (-not $NoIndex) { [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceIndex',$Index,$IndexType,[Microsoft.Management.Infrastructure.CimFlags]::None)) }
    if (-not $NoCategory) { [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('NetworkCategory',$Category,$CategoryType,[Microsoft.Management.Infrastructure.CimFlags]::None)) }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','private fixture sentinel',[Microsoft.Management.Infrastructure.CimType]::String,[Microsoft.Management.Infrastructure.CimFlags]::None))
    $o
}
'''
    empty = pw.run_ps_json(fixture_head+hint._PROJECTOR+'\n@() | ConvertTo-LanPulseProfileSnapshot',timeout=15,require_output=True)
    assert empty == payload()
    one = pw.run_ps_json(fixture_head+hint._PROJECTOR+"\nNew-ProfileFixture ([uint32]4) UInt32 ([uint32]0) UInt32 | ConvertTo-LanPulseProfileSnapshot",timeout=15,require_output=True)
    assert one == payload([{'Index':4,'Category':0}])
    fixture = r'''
& {
    New-ProfileFixture ([uint32]4) UInt32 ([uint32]0) UInt32
    New-ProfileFixture ([uint32]4) UInt32 ([uint32]1) UInt32
    New-ProfileFixture ([uint32]5) UInt32 ([int32]2) SInt32
    New-ProfileFixture ([uint32]6) UInt32 -NoCategory
    New-ProfileFixture ([uint32]7) UInt32 $true Boolean
    New-ProfileFixture ([uint32]8) UInt32 '0' String
    New-ProfileFixture ([uint32]9) UInt32 ([uint32]3) UInt32
    New-ProfileFixture '4' String ([uint32]0) UInt32
    New-ProfileFixture $true Boolean ([uint32]0) UInt32
    New-ProfileFixture ([uint32]0) UInt32 ([uint32]0) UInt32
    New-ProfileFixture ([int32]4) SInt32 ([uint32]0) UInt32
    New-ProfileFixture ([uint32]4) UInt32 ([uint32]0) UInt32 -ClassName WrongClass
    New-ProfileFixture -NoIndex -Category ([uint32]0) -CategoryType UInt32
    [pscustomobject]@{Index=4;Category=0}
    for ($n=1;$n -le 18;$n++) { New-ProfileFixture ([uint32](100+$n)) UInt32 ([uint32]0) UInt32 }
    New-ProfileFixture ([uint32]99) UInt32 -NoCategory
} | ConvertTo-LanPulseProfileSnapshot
'''
    raw = pw.run_ps_json(fixture_head+hint._PROJECTOR+fixture,timeout=15,require_output=True)
    assert (raw['Total'],raw['Invalid'],raw['Omitted'],raw['Unknown']) == (33,7,6,5)
    result = hint.parse_profile_payload(raw)
    assert result.status is S.PARTIAL and len(result.rows)==20
    assert result.rows[:7]==(hint.ProfileRow(4,C.PUBLIC),hint.ProfileRow(4,C.PRIVATE),hint.ProfileRow(5,C.DOMAIN),hint.ProfileRow(6,C.UNKNOWN),hint.ProfileRow(7,C.UNKNOWN),hint.ProfileRow(8,C.UNKNOWN),hint.ProfileRow(9,C.UNKNOWN))
    assert 'private fixture sentinel' not in repr(raw)


def test_network_profiles_real_ui_cancel_clear_close(tmp_path,monkeypatch,caplog):
    import socket
    from threading import Event
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest,QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox,QScrollArea
    from app import i18n_en,i18n_zh
    from app.ui import main_window as mw,state as state_mod
    from core import i18n
    from core.models import DiagnosticReport
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['profiles-test','-platform','offscreen'])
    i18n.register_all({'zh':i18n_zh.CATALOG,'en':i18n_en.CATALOG}); old=i18n.get_language(); i18n.set_language('en')
    monkeypatch.setattr(pw,'app_data_dir',lambda: str(tmp_path))
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC')
    monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.HostsPage,'reload',lambda self: None)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self: None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self: QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError('no real local/network provider'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    monkeypatch.setattr(pw,'run_cmd',forbidden)
    monkeypatch.setattr(pw,'collect_adapters',forbidden)
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setattr(socket,'socket',forbidden)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    entered,release=Event(),Event()
    expected=hint.parse_profile_payload(payload([{'Index':4,'Category':0},{'Index':4,'Category':1},{'Index':5,'Category':None}],unknown=1))
    def fake_read():
        entered.set()
        assert release.wait(5)
        return expected
    reader=Mock(side_effect=fake_read);monkeypatch.setattr(mw,'read_profiles',reader)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs)
    window=mw.MainWindow(state,settings=prefs,elevated=False)
    page=window.scenario_page
    report=DiagnosticReport();state.report=report
    score=report.score
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    def click_start():
        entered.clear();release.clear()
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_network_profiles)
        app.processEvents()
        QTest.mouseClick(page.btn_network_profiles,Qt.MouseButton.LeftButton)
        assert entered.wait(5)
    try:
        assert not reader.called and page._network_profiles_state=='idle'
        page.retranslate();assert not reader.called
        page.begin_network_profiles(); page.finish_network_profiles(hint.parse_profile_payload(payload()))
        assert i18n.t('network_profiles.status.empty') in page.network_profiles_result.text()
        page.clear_network_profiles(); assert page.network_profiles_result.isHidden()
        page.finish_network_profiles(expected); assert page._network_profiles is None
        page.begin_network_profiles(); page.finish_network_profiles(hint.ProfileSnapshot(S.UNAVAILABLE))
        assert i18n.t('network_profiles.status.unavailable') in page.network_profiles_result.text()
        page.clear_network_profiles()
        click_start()
        assert window._runner.busy and not page.btn_network_profiles.isEnabled() and not page.btn_network_profiles_clear.isEnabled()
        window._on_network_profiles_requested();assert reader.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page._network_profiles==expected
        for language in ('zh','en'):
            i18n.set_language(language);page.retranslate()
            shown=page.network_profiles_result.text()
            assert i18n.t('network_profiles.row',index=4,category=i18n.t('network_profiles.category.public')) in shown
            assert i18n.t('network_profiles.row',index=4,category=i18n.t('network_profiles.category.private')) in shown
            assert i18n.t('network_profiles.category.unknown') in shown
            assert i18n.t('network_profiles.public_help') in shown and i18n.t('network_profiles.private_help') in shown
            assert i18n.t('network_profiles.domain_help') not in shown
        assert reader.call_count==1
        page.btn_network_profiles_clear.click()
        assert page._network_profiles is None and page.network_profiles_result.isHidden()
        click_start();page.btn_network_profiles_stop.click()
        assert window._runner.busy and page._network_profiles_state=='stopping'
        assert not page.btn_network_profiles_clear.isEnabled()
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert cancelled.count()==1 and finished.count()==1
        assert page._network_profiles is None and page._network_profiles_state=='cancelled'
        with monkeypatch.context() as patch:
            patch.setattr(window._runner,'run',lambda *a,**k:False)
            page.btn_network_profiles.click()
            assert page._network_profiles.status is S.UNAVAILABLE and not window._runner.busy
        page.begin_network_profiles();window._pending_kind='network_profiles'
        window._dispatch_task_failed('private sentinel')
        assert page._network_profiles.status is S.UNAVAILABLE and 'private sentinel' not in caplog.text
        click_start();assert not window.close()
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert cancelled.count()==2 and finished.count()==1 and not window.isVisible()
        assert page._network_profiles is None
        assert state.report is report and report.score==score
        forbidden.assert_not_called();audit.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();i18n.set_language(old);app.processEvents()
