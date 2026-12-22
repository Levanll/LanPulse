"""Synthetic effective DNS policy tests. Never query the real provider."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess
import pytest
from core import dns_policy_hint as ip, platform_win as pw, i18n
from app import i18n_en, i18n_zh


def _raw(state="partial", counts=(6, 2, 2, 2)):
    return {"state": state, **dict(zip(ip._KEYS, counts))}


def _mixed():
    return ip.DnsPolicyHint("partial", (6, 2, 2, 2))


def test_strict_counts():
    assert ip.validate_result(_raw()) == _mixed()
    assert ip.validate_result(_raw("ok", (1, 1, 0, 0))) == ip.DnsPolicyHint("ok", (1, 1, 0, 0))
    assert ip.validate_result(_raw("ok", (256, 0, 256, 0))) == ip.DnsPolicyHint("ok", (256, 0, 256, 0))
    for state in ("empty", "capped", "unavailable"):
        assert ip.validate_result({"state": state}) == ip.DnsPolicyHint(state)
        assert not ip.valid_result(ip.DnsPolicyHint(state, (0, 0, 0, 0)))
    for raw in (None, {}, [], {"state": "empty", "raw": "secret.test"},
                dict(_raw(), raw="secret.test"), _raw("ok", (0, 0, 0, 0)),
                _raw("ok", (257, 0, 257, 0)), _raw("ok", (True, 1, 0, 0)),
                _raw("ok", (1, 0, 0, 1)), _raw("partial", (1, 1, 0, 0)),
                _raw("partial", (1, -1, 1, 1)), _raw("partial", (3, 1, 1, 0)),
                _raw("partial", (2, 1, "0", 1)), _raw("unknown", (1, 1, 0, 0)),
                _raw("empty", (1, 1, 0, 0)), _raw("partial", (2, 1, 0.0, 1))):
        assert ip.validate_result(raw) == ip.DnsPolicyHint()


def test_fixed_query_mock_no_probe(monkeypatch):
    calls = []
    def fake(script, *, timeout, require_output):
        calls.append(script)
        assert timeout == 5.0 and require_output is True
        assert script.count("Get-DnsClientNrptPolicy ") == 1
        assert "Get-DnsClientNrptPolicy -Effective -ErrorAction Stop | Select-Object -First 257" in script
        for forbidden in ("-CimSession", "-ComputerName", "Get-DnsClientNrptRule", "Set-Dns",
                          "Remove-Dns", "Add-Dns", "Resolve-DnsName", "NameServers", "DirectAccessProxyName",
                          "Write-Host", "Write-Error", "Invoke-CimMethod"):
            assert forbidden not in script
        assert script.count("CimInstanceProperties['Namespace']") == 1
        return _raw()
    monkeypatch.setattr(pw, "run_ps_json", fake)
    monkeypatch.setattr(pw, "IS_WINDOWS", False)
    assert ip.read_dns_policy_hint() == ip.DnsPolicyHint() and not calls
    monkeypatch.setattr(pw, "IS_WINDOWS", True)
    assert ip.read_dns_policy_hint() == _mixed() and len(calls) == 1
    for exc in (pw.PowerShellJSONError("secret.test"), RuntimeError("secret.test")):
        monkeypatch.setattr(pw, "run_ps_json", Mock(side_effect=exc))
        assert ip.read_dns_policy_hint() == ip.DnsPolicyHint()


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows PS parser and synthetic CIM only")
def test_ps_syntax_and_synthetic_cim(monkeypatch):
    captured = []
    def capture(script, *, timeout, merge_stderr):
        assert timeout == 5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX + script)
        return 0, json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw, "run_ps", capture)
        assert ip.read_dns_policy_hint() == _mixed()
    exe = pw._powershell_exe()
    assert exe and len(captured) == 1
    payload = base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser = ("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload + "'));"
              "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);if($errors.Count -ne 0){exit 1};exit 0")
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", parser], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, "production wrapper syntax invalid"
    assert "Get-DnsClientNrptPolicy" not in ip._COUNT_PS
    fixture = r'''
$ErrorActionPreference='Stop'
function Get-DnsClientNrptPolicy { throw 'real provider forbidden' }
function New-Fixture {
    param($Value='.', [Microsoft.Management.Infrastructure.CimType]$ValueType='String',
          [string]$Class='DnsClientPolicyConfiguration', [string]$NS='root/Microsoft/Windows/Dns', [switch]$Missing)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    if (-not $Missing) {
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Namespace',$Value,$ValueType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('NameServers',([string[]]@('secret-server.test')),'StringArray',[Microsoft.Management.Infrastructure.CimFlags]::None))
    $o
}
$rows=@((New-Fixture),(New-Fixture),(New-Fixture -Value '.secret-corp.test'),(New-Fixture -Value 'secret-host.test'),
        (New-Fixture -Missing),(New-Fixture -Class 'WrongClass'))
$good=Project-NrptRows -rows $rows
$empty=Project-NrptRows -rows @()
if($empty.state -ne 'empty'){throw 'empty failed'}
$single=Project-NrptRows -rows @((New-Fixture -Value 'secret-prefix*'))
if($single.state -ne 'ok' -or $single.other_count -ne 1){throw 'single failed'}
$unknown=Project-NrptRows -rows @((New-Fixture -Value ' '),(New-Fixture -Value ([int]1) -ValueType SInt32),
                                  (New-Fixture -Value ([string[]]@('.','secret.test')) -ValueType StringArray),
                                  (New-Fixture -NS 'root/Other'),(New-Fixture -Missing))
if($unknown.state -ne 'partial' -or $unknown.unknown_count -ne 5){throw 'unknown failed'}
$boundary=Project-NrptRows -rows @(1..256|ForEach-Object{$rows[0]})
if($boundary.state -ne 'ok' -or $boundary.dot_count -ne 256){throw 'boundary failed'}
$capped=Project-NrptRows -rows @(1..257|ForEach-Object{$rows[0]})
if($capped.state -ne 'capped'){throw 'cap failed'}
$good
'''
    actual = pw.run_ps_json(ip._COUNT_PS + fixture, timeout=15, require_output=True)
    assert ip.validate_result(actual) == _mixed()
    assert set(actual) == {"state", *ip._KEYS}
    assert "secret" not in json.dumps(actual)


def test_display_empty_partial_capped_and_unknown():
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            lines = ip.display_lines(_mixed())
            assert lines[0] == i18n.t("dns_policy.counts", total=6, dot=2, other=2, unknown=2)
            assert i18n.t("dns_policy.partial") in lines
            assert i18n.t("dns_policy.caution") in lines
            for state in ("empty", "capped", "unavailable"):
                assert ip.display_lines(ip.DnsPolicyHint(state))[0] == i18n.t("dns_policy." + state)
            assert ip.display_lines(ip.DnsPolicyHint("secret.test")) == ip.display_lines(ip.DnsPolicyHint())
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
    app=QApplication.instance() or QApplication(['dns-policy','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS);page.resize(810,640);page.show();app.processEvents()
        spy=QSignalSpy(page.dns_policy_requested)
        assert spy.count()==0 and page.dns_policy_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_dns_policy);page.btn_dns_policy.setFocus();app.processEvents()
        QTest.keyClick(page.btn_dns_policy,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_dns_policy();assert not page.btn_dns_policy.isEnabled()
        page.btn_dns_policy.click();assert spy.count()==1
        page.finish_dns_policy(_mixed())
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.dns_policy_result.text()=='\n'.join(ip.display_lines(_mixed()))
            scroll.ensureWidgetVisible(page.dns_policy_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.dns_policy_result.isVisible()
        page.begin_dns_policy();page.finish_dns_policy(None)
        assert page.dns_policy_result.isHidden() and page.btn_dns_policy.isEnabled()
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
    app=QApplication.instance() or QApplication(['dns-policy-main','-platform','offscreen'])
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
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_dns_policy_hint',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_dns_policy.isEnabled();page.btn_dns_policy.click()
        assert entered.wait(5) and window._runner.busy
        window._on_dns_policy_requested();assert window._pending_kind=='dns_policy' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.dns_policy_result.text()=='\n'.join(ip.display_lines(value))
        entered.clear();release.clear();page.btn_dns_policy.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.dns_policy_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
