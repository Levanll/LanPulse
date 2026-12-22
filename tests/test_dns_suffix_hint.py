"""Synthetic global DNS suffix settings; never query the actual provider."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess
import pytest
from core import dns_suffix_hint as ip, platform_win as pw, i18n
from app import i18n_en, i18n_zh


def _raw(use="on", append="off", state="counted", count=3):
    return {"state": "reported", "use_list": use, "append_primary": append, "list_state": state, "count": count}


def _mixed():
    return ip.DnsSuffixHint("reported", "on", "off", "counted", 3)


def test_typed_flags_counts_and_no_extra_keys():
    assert ip.validate_result(_raw()) == _mixed()
    assert ip.validate_result(_raw("off", "on", "counted", 0)) == ip.DnsSuffixHint("reported", "off", "on", "counted", 0)
    assert ip.validate_result(_raw("unknown", "off", "unknown", None)) == ip.DnsSuffixHint("reported", "unknown", "off", "unknown", None)
    assert ip.validate_result(_raw("unknown", "unknown", "counted", 3)) == ip.DnsSuffixHint("reported", "unknown", "unknown", "counted", 3)
    assert ip.validate_result(_raw("on", "unknown", "capped", None)) == ip.DnsSuffixHint("reported", "on", "unknown", "capped", None)
    assert ip.valid_result(ip.DnsSuffixHint())
    for raw in (None, {}, [], {"state": "unavailable", "raw": "secret.test"},
                dict(_raw(), extra="secret.test"), _raw(True), _raw(append=0),
                _raw("ON"), _raw(append="yes"), _raw(count=True), _raw(count=-1),
                _raw(count=257), _raw(count=1.0), _raw(count="3"),
                _raw(state="unknown", count=0), _raw(state="capped", count=256),
                _raw(state="counted", count=None), _raw(state="raw", count=None)):
        assert ip.validate_result(raw) == ip.DnsSuffixHint()
    assert not ip.valid_result(ip.DnsSuffixHint("unavailable", "on"))
    assert not ip.valid_result(ip.DnsSuffixHint("reported", "on", "off", "counted", True))


def test_fixed_query_mock_no_probe(monkeypatch):
    calls=[]
    def fake(script, *, timeout, require_output):
        calls.append(script)
        assert timeout == 5.0 and require_output is True
        assert script.count("Get-DnsClientGlobalSetting ") == 1
        assert "Get-DnsClientGlobalSetting -ErrorAction Stop | Select-Object -First 2" in script
        for forbidden in ("-CimSession", "-ComputerName", "Get-DnsClientNrptPolicy", "Set-Dns",
                          "Remove-Dns", "Add-Dns", "Resolve-DnsName", "DNSSuffixesToAppend", "UseDevolution",
                          "Write-Host", "Write-Error", "Invoke-CimMethod"):
            assert forbidden not in script
        for field in ("UseSuffixSearchList", "AppendPrimarySuffixes", "SuffixSearchList"):
            assert script.count("CimInstanceProperties['"+field+"']") == 1
        return _raw()
    monkeypatch.setattr(pw,"run_ps_json",fake)
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert ip.read_dns_suffix_hint()==ip.DnsSuffixHint() and not calls
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    assert ip.read_dns_suffix_hint()==_mixed() and len(calls)==1
    for exc in (pw.PowerShellJSONError("secret.test"),RuntimeError("secret.test")):
        monkeypatch.setattr(pw,"run_ps_json",Mock(side_effect=exc))
        assert ip.read_dns_suffix_hint()==ip.DnsSuffixHint()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows PS parser and synthetic CIM only")
def test_ps_syntax_and_synthetic_cim(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script)
        return 0,json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,"run_ps",capture)
        assert ip.read_dns_suffix_hint()==_mixed()
    exe=pw._powershell_exe()
    assert exe and len(captured)==1
    payload=base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,"production wrapper syntax invalid"
    assert "Get-DnsClientGlobalSetting" not in ip._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
function Get-DnsClientGlobalSetting { throw 'real provider forbidden' }
function New-Fixture {
    param($Use=$true,$Append=$false,$Suffix=([string[]]@('secret.test','secret.test','other.test')),
          [Microsoft.Management.Infrastructure.CimType]$UseType='Boolean',
          [Microsoft.Management.Infrastructure.CimType]$AppendType='Boolean',
          [Microsoft.Management.Infrastructure.CimType]$SuffixType='StringArray',
          [string]$Class='MSFT_DNSClientGlobalSetting',[string]$NS='root/StandardCimv2',
          [switch]$MissingUse,[switch]$MissingAppend,[switch]$MissingSuffix)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    if(-not $MissingUse){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('UseSuffixSearchList',$Use,$UseType,[Microsoft.Management.Infrastructure.CimFlags]::None))}
    if(-not $MissingAppend){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AppendPrimarySuffixes',$Append,$AppendType,[Microsoft.Management.Infrastructure.CimFlags]::None))}
    if(-not $MissingSuffix){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('SuffixSearchList',$Suffix,$SuffixType,[Microsoft.Management.Infrastructure.CimFlags]::None))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Caption','secret-caption','String',[Microsoft.Management.Infrastructure.CimFlags]::None))
    $o
}
$good=Project-GlobalSuffix -rows @((New-Fixture))
$empty=Project-GlobalSuffix -rows @((New-Fixture -Use $false -Append $true -Suffix ([string[]]@())))
if($empty.state -ne 'reported' -or $empty.use_list -ne 'off' -or $empty.append_primary -ne 'on' -or $empty.list_state -ne 'counted' -or $empty.count -ne 0){throw 'explicit empty failed'}
$missing=Project-GlobalSuffix -rows @((New-Fixture -MissingUse -MissingSuffix))
if($missing.use_list -ne 'unknown' -or $missing.append_primary -ne 'off' -or $missing.list_state -ne 'unknown' -or $null -ne $missing.count){throw 'missing failed'}
$unknownFlags=Project-GlobalSuffix -rows @((New-Fixture -MissingUse -MissingAppend))
if($unknownFlags.use_list -ne 'unknown' -or $unknownFlags.append_primary -ne 'unknown' -or $unknownFlags.list_state -ne 'counted' -or $unknownFlags.count -ne 3){throw 'independent fields failed'}
$bad=Project-GlobalSuffix -rows @((New-Fixture -Use 'true' -UseType String -MissingAppend -Suffix 'secret.test' -SuffixType String))
if($bad.use_list -ne 'unknown' -or $bad.append_primary -ne 'unknown' -or $bad.list_state -ne 'unknown'){throw 'wrong type failed'}
$whitespace=Project-GlobalSuffix -rows @((New-Fixture -Suffix ([string[]]@('secret.test',' '))))
if($whitespace.list_state -ne 'unknown' -or $null -ne $whitespace.count){throw 'whitespace failed'}
$boundary=Project-GlobalSuffix -rows @((New-Fixture -Suffix ([string[]]@(1..256|ForEach-Object{'secret.test'}))))
if($boundary.list_state -ne 'counted' -or $boundary.count -ne 256){throw 'boundary failed'}
$cap=Project-GlobalSuffix -rows @((New-Fixture -Suffix ([string[]]@(1..257|ForEach-Object{'secret.test'}))))
if($cap.list_state -ne 'capped' -or $null -ne $cap.count){throw 'cap failed'}
$noRows=Project-GlobalSuffix -rows @()
$multiRows=Project-GlobalSuffix -rows @((New-Fixture),(New-Fixture))
$wrongClass=Project-GlobalSuffix -rows @((New-Fixture -Class 'WrongClass'))
$wrongNS=Project-GlobalSuffix -rows @((New-Fixture -NS 'root/Other'))
if($noRows.state -ne 'unavailable' -or $multiRows.state -ne 'unavailable' -or
   $wrongClass.state -ne 'unavailable' -or $wrongNS.state -ne 'unavailable'){throw 'scope accepted'}
$good
'''
    actual=pw.run_ps_json(ip._COUNT_PS+fixture,timeout=15,require_output=True)
    assert ip.validate_result(actual)==_mixed()
    assert set(actual)=={"state","use_list","append_primary","list_state","count"}
    assert "secret" not in json.dumps(actual)


def test_display_flags_counts_unknown_capped():
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            lines=ip.display_lines(_mixed())
            assert lines[0]==i18n.t("dns_suffix.flags",use=i18n.t("dns_suffix.on"),append=i18n.t("dns_suffix.off"))
            assert i18n.t("dns_suffix.count",count=3) in lines
            assert i18n.t("dns_suffix.count",count=0) in ip.display_lines(ip.validate_result(_raw(count=0)))
            assert i18n.t("dns_suffix.list_unknown") in ip.display_lines(ip.validate_result(_raw(state="unknown",count=None)))
            assert i18n.t("dns_suffix.capped") in ip.display_lines(ip.validate_result(_raw(state="capped",count=None)))
            assert ip.display_lines(ip.DnsSuffixHint())[0]==i18n.t("dns_suffix.unavailable")
            assert ip.display_lines(ip.DnsSuffixHint("secret.test"))==ip.display_lines(ip.DnsSuffixHint())
            assert i18n.t("dns_suffix.caution") in lines
            assert all("⟦" not in x and "secret.test" not in x for x in lines)
    finally:
        i18n.set_language(previous)


def test_qt_explicit_button_and_status_lifecycle(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError('unexpected actual read'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    app=QApplication.instance() or QApplication(['dns-suffix','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS);page.resize(810,640);page.show();app.processEvents()
        from core.dns_policy_hint import DnsPolicyHint
        policy= DnsPolicyHint("partial",(6,2,2,2))
        page.finish_dns_policy(policy)
        policy_spy=QSignalSpy(page.dns_policy_requested)
        spy=QSignalSpy(page.dns_suffix_requested)
        assert spy.count()==0 and page.dns_suffix_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_dns_suffix);page.btn_dns_suffix.setFocus();app.processEvents()
        QTest.keyClick(page.btn_dns_suffix,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_dns_suffix();assert not page.btn_dns_suffix.isEnabled()
        page.btn_dns_suffix.click();assert spy.count()==1
        page.finish_dns_suffix(_mixed())
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.dns_suffix_result.text()=='\n'.join(ip.display_lines(_mixed()))
            scroll.ensureWidgetVisible(page.dns_suffix_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.dns_suffix_result.isVisible()
        page.begin_dns_suffix();page.finish_dns_suffix(None)
        assert page.dns_suffix_result.isHidden() and page.btn_dns_suffix.isEnabled()
        assert page.state.report is sentinel and page._dns_policy==policy and policy_spy.count()==0
        page.btn_dns_policy.click()
        assert policy_spy.count()==1 and spy.count()==1
        assert page._dns_suffix is None
        forbidden.assert_not_called()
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
    app=QApplication.instance() or QApplication(['dns-suffix-main','-platform','offscreen'])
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
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_dns_suffix_hint',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_dns_suffix.isEnabled();page.btn_dns_suffix.click()
        assert entered.wait(5) and window._runner.busy
        window._on_dns_suffix_requested();assert window._pending_kind=='dns_suffix' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.dns_suffix_result.text()=='\n'.join(ip.display_lines(value))
        entered.clear();release.clear();page.btn_dns_suffix.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.dns_suffix_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
