"""Synthetic adapter counter comparisons only: no actual NIC, network or repair."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import adapter_counter_hint as ac, i18n, platform_win as pw


def raw():
    return {"state": "observed", "before": 4, "after": 4, "matched": 3, "decreased": 1,
            "counts": {k: {"increased": 1, "unchanged": 1, "unknown": 1} for k in ac._KEYS}}


def mixed():
    return ac.AdapterCounterHint("observed", 4, 4, 3, 1, ((1, 1, 1),) * 4)


def test_strict_payload_and_coverage():
    assert ac.validate_result(raw()) == mixed()
    for state in ("unavailable", "capped", "ambiguous"):
        assert ac.validate_result({"state": state}) == ac.AdapterCounterHint(state)
        assert ac.validate_result({"state": state, "secret": "private"}) == ac.AdapterCounterHint()
    assert ac.validate_result({"state": "observed", "before": 0, "after": 8, "matched": 0,
                               "decreased": 0, "counts": {k: dict(increased=0, unchanged=0, unknown=0)
                                                          for k in ac._KEYS}}).state == "observed"
    for field, value in (("state", []), ("before", -1), ("after", 257), ("matched", 5),
                         ("before", True), ("after", 4.0), ("decreased", 4), ("decreased", "1"),
                         ("decreased", 2), ("matched", 2), ("counts", []), ("secret", "private")):
        assert ac.validate_result(dict(raw(), **{field: value})) == ac.AdapterCounterHint()
    for field, value in (("increased", True), ("unchanged", -1), ("unknown", 2), ("raw", "private")):
        bad = deepcopy(raw()); bad["counts"]["rx_error"][field] = value
        assert ac.validate_result(bad) == ac.AdapterCounterHint()
    assert not ac.valid_result(ac.AdapterCounterHint("observed", 4, 4, 3, 1, ((1, 1, True),) * 4))
    assert not ac.valid_result(ac.AdapterCounterHint("unavailable", True))
    assert not ac.valid_result(ac.AdapterCounterHint("ambiguous", 1))


def test_fixed_local_command_and_failure(monkeypatch):
    fake = Mock(return_value=raw())
    monkeypatch.setattr(pw, "run_ps_json", fake)
    monkeypatch.setattr(pw, "IS_WINDOWS", False)
    assert ac.read_adapter_counter_hint() == ac.AdapterCounterHint()
    fake.assert_not_called()
    monkeypatch.setattr(pw, "IS_WINDOWS", True)
    assert ac.read_adapter_counter_hint() == mixed()
    fake.assert_called_once_with(ac._READ_PS, timeout=15.0, require_output=True)
    assert ac._READ_PS.count("Get-NetAdapterStatistics -ErrorAction Stop | Select-Object -First 257") == 2
    assert "Start-Sleep -Seconds 5" in ac._READ_PS
    for forbidden in ("-CimSession", "-ComputerName", "Get-CimInstance", "Invoke-CimMethod", "Set-Net", "Reset-Net",
                      "Test-NetConnection", "WlanScan", "netsh", "pktmon", "Write-Host", "Write-Error", "SystemName",
                      "InterfaceDescription", "ReceivedBytes", "SentBytes"):
        assert forbidden not in ac._READ_PS
    for exc in (pw.PowerShellJSONError("private"), RuntimeError("private")):
        fake.side_effect = exc
        assert ac.read_adapter_counter_hint() == ac.AdapterCounterHint()


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows parser and synthetic CIM only")
def test_ps_syntax_and_synthetic_cim(monkeypatch):
    captured = []
    def capture(script, *, timeout, merge_stderr):
        assert timeout == 15.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX + script)
        return 0, json.dumps(raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw, "run_ps", capture)
        assert ac.read_adapter_counter_hint() == mixed()
    exe = pw._powershell_exe()
    assert exe and len(captured) == 1
    payload = base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser = ("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload + "'));"
              "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);if($errors.Count -ne 0){exit 1};exit 0")
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", parser],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, "production wrapper syntax invalid"
    assert "Get-NetAdapterStatistics" not in ac._COUNT_PS
    fixture = r'''
$ErrorActionPreference='Stop'
function Get-NetAdapterStatistics { throw 'real provider forbidden' }
function New-Fixture {
    param([string]$Id='SECRET-A',[uint64]$N=10,[switch]$BadField,[switch]$MissingField,[switch]$MissingId,[string]$Class='MSFT_NetAdapterStatisticsSettingData',[string]$NS='root/StandardCimv2')
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    $flags=[Microsoft.Management.Infrastructure.CimFlags]::None
    if(-not $MissingId){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InstanceID',$Id,'String',$flags))}
    foreach($key in @('ReceivedDiscardedPackets','ReceivedPacketErrors','OutboundDiscardedPackets','OutboundPacketErrors')){
        if($key -eq 'ReceivedDiscardedPackets' -and $MissingField){continue}
        if($key -eq 'ReceivedDiscardedPackets' -and $BadField){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($key,'SECRET-BAD','String',$flags))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($key,$N,'UInt64',$flags))}
    }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Caption','SECRET-CAPTION','String',$flags))
    $o
}
$a=@((New-Fixture -Id 'SECRET-A' -N 10),(New-Fixture -Id 'SECRET-B' -N 20),(New-Fixture -Id 'SECRET-C' -N ([uint64]::MaxValue)),(New-Fixture -Id 'SECRET-REMOVED'))
$b=@((New-Fixture -Id 'SECRET-B' -N 20),(New-Fixture -Id 'SECRET-A' -N 11),(New-Fixture -Id 'SECRET-C' -N 1),(New-Fixture -Id 'SECRET-ADDED'))
$good=Compare-AdapterCounterRows $a $b
if($good.state -ne 'observed' -or $good.matched -ne 3 -or $good.decreased -ne 1 -or $good.before -ne 4 -or $good.after -ne 4){throw 'coverage failed'}
foreach($key in $good.counts.Keys){
    if($good.counts[$key].increased -ne 1 -or $good.counts[$key].unchanged -ne 1 -or $good.counts[$key].unknown -ne 1){throw 'pair comparison failed'}
}
$missing=Compare-AdapterCounterRows @((New-Fixture -MissingField)) @((New-Fixture))
$bad=Compare-AdapterCounterRows @((New-Fixture)) @((New-Fixture -BadField))
foreach($v in @($missing,$bad)){
    if($v.counts.rx_discard.unknown -ne 1 -or $v.counts.rx_error.unchanged -ne 1 -or $v.decreased -ne 0){throw 'independent invalid field failed'}
}
$dup=Compare-AdapterCounterRows @((New-Fixture -Id 'Secret'),(New-Fixture -Id 'SECRET')) @()
$case=Compare-AdapterCounterRows @((New-Fixture -Id 'Secret')) @((New-Fixture -Id 'SECRET'))
$missingId=Compare-AdapterCounterRows @((New-Fixture -MissingId)) @()
$emptyId=Compare-AdapterCounterRows @((New-Fixture -Id ' ')) @()
foreach($v in @($dup,$case,$missingId,$emptyId)){if($v.state -ne 'ambiguous'){throw 'ambiguous identity accepted'}}
$wrongClass=Compare-AdapterCounterRows @((New-Fixture -Class 'Other')) @()
$wrongNS=Compare-AdapterCounterRows @() @((New-Fixture -NS 'root/Other'))
if($wrongClass.state -ne 'unavailable' -or $wrongNS.state -ne 'unavailable'){throw 'bad scope accepted'}
$rows=@(1..257|ForEach-Object { New-Fixture -Id ('SECRET-'+$_) })
$atLimit=Compare-AdapterCounterRows @($rows[0..255]) @()
$cap=Compare-AdapterCounterRows @() $rows
$empty=Compare-AdapterCounterRows @() @()
if($atLimit.state -ne 'observed' -or $atLimit.before -ne 256 -or $atLimit.matched -ne 0 -or $cap.state -ne 'capped' -or $empty.state -ne 'observed' -or $empty.matched -ne 0){throw 'bounds failed'}
$good
'''
    actual = pw.run_ps_json(ac._COUNT_PS + fixture, timeout=20, require_output=True)
    assert ac.validate_result(actual) == mixed()
    assert "SECRET" not in json.dumps(actual)
    assert actual == raw()


def test_bilingual_display_no_zero_loss_claim():
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            lines = ac.display_lines(mixed())
            assert len(lines) == 6 and lines[-1] == i18n.t("adapter_counter.caution")
            assert lines[0] == i18n.t("adapter_counter.coverage", before=4, after=4, matched=3,
                                       added=1, removed=1, decreased=1)
            assert i18n.t("adapter_counter.no_pairs") in ac.display_lines(
                ac.AdapterCounterHint("observed", counts=((0, 0, 0),) * 4))
            assert ac.display_lines(ac.AdapterCounterHint("ambiguous")) == [i18n.t("adapter_counter.ambiguous")]
            assert ac.display_lines(ac.AdapterCounterHint("SECRET")) == [i18n.t("adapter_counter.unavailable")]
            assert all("⟦" not in line and "SECRET" not in line for line in lines)
    finally:
        i18n.set_language(previous)


def test_qt_explicit_button_stop_and_result(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden = Mock(side_effect=AssertionError("unexpected live read"))
    monkeypatch.setattr(pw, "run_ps_json", forbidden)
    app = QApplication.instance() or QApplication(["adapter-counter", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language(); page = None
    try:
        page = ScenarioPage(SimpleNamespace(report=None)); page.setStyleSheet(QSS); page.resize(810,640)
        page.show(); app.processEvents()
        spy = QSignalSpy(page.adapter_counter_requested); stop = QSignalSpy(page.adapter_counter_stop_requested)
        obs = QSignalSpy(page.observation_requested)
        assert spy.count() == 0 and page.adapter_counter_result.isHidden() and not page.btn_adapter_counter_stop.isEnabled()
        scroll = page.findChild(QScrollArea); scroll.ensureWidgetVisible(page.btn_adapter_counter)
        page.btn_adapter_counter.setFocus(); app.processEvents()
        QTest.keyClick(page.btn_adapter_counter, Qt.Key.Key_Space); assert spy.count() == 1
        page.begin_adapter_counter(); assert not page.btn_adapter_counter.isEnabled() and page.btn_adapter_counter_stop.isEnabled()
        page.btn_adapter_counter_stop.click(); assert stop.count() == 1
        page.stop_adapter_counter(); assert not page.btn_adapter_counter_stop.isEnabled()
        page.finish_adapter_counter(None); assert page.adapter_counter_result.isHidden() and page.btn_adapter_counter.isEnabled()
        page.finish_adapter_counter(mixed())
        for lang in ("en","zh"):
            i18n.set_language(lang); page.retranslate(); app.processEvents()
            assert page.adapter_counter_result.text() == "\n".join(ac.display_lines(mixed()))
            assert ("首次读取完成后等待约 5 秒再开始第二次读取" if lang == "zh" else
                    "waiting about 5 seconds after the first read completes before starting the second") in page.adapter_counter_hint.text()
            page.begin_adapter_counter(); page.stop_adapter_counter()
            assert ("仍可能完成两次快照" if lang == "zh" else
                    "may finish both snapshots") in page.adapter_counter_result.text()
            page.finish_adapter_counter(mixed())
            scroll.ensureWidgetVisible(page.adapter_counter_result)
            assert scroll.horizontalScrollBar().maximum() == 0 and page.adapter_counter_result.isVisible()
        assert obs.count() == 0
        forbidden.assert_not_called()
    finally:
        if page is not None: page.close(); page.deleteLater()
        i18n.set_language(previous); app.processEvents()


def test_shared_runner_ownership_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['adapter-counter-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=mixed()
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_adapter_counter_hint',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_adapter_counter.isEnabled();page.btn_adapter_counter.click()
        assert entered.wait(5) and window._runner.busy
        window._on_adapter_counter_requested();assert window._pending_kind=='adapter_counter' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.adapter_counter_result.text()=='\n'.join(ac.display_lines(value))
        entered.clear();release.clear();page.btn_adapter_counter.click()
        assert entered.wait(5) and window._runner.busy
        page.btn_adapter_counter_stop.click()
        assert page._adapter_counter_state == "stopping"
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.adapter_counter_result.isHidden() and window.isVisible()
        with monkeypatch.context() as patch:
            patch.setattr(window._runner, "run", Mock(return_value=False))
            page.btn_adapter_counter.click()
            assert window._pending_kind == "" and page.btn_adapter_counter.isEnabled()
            assert page.adapter_counter_result.text() == i18n.t("adapter_counter.unavailable")
        entered.clear();release.clear();page.btn_adapter_counter.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==2
        assert page.adapter_counter_result.isHidden() and not window.isVisible()
        assert fake.call_count==3 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
