"""Synthetic local status observation tests, without actual interface/profile reads."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import connection_observation as co, i18n, platform_win as pw


def _raw(profile="internet", wifi_state="unknown", wifi_bars=None):
    result = {"interfaces": {group: {"up": 0, "not_up": 0, "unknown": 0}
                             for group in co._GROUPS}, "profile": profile,
              "wifi_signal": {"state": wifi_state, "bars": wifi_bars}}
    result["interfaces"]["ethernet"]["up"] = 1
    result["interfaces"]["wifi"]["not_up"] = 2
    result["interfaces"]["tunnel"]["unknown"] = 1
    return result


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.stopped = False
        self.waits = []
        self.extra_delay = 0.0

    def clock(self):
        return self.now

    def is_set(self):
        return self.stopped

    def set(self):
        self.stopped = True

    def wait(self, delay):
        self.waits.append(delay)
        self.now += delay + self.extra_delay
        self.extra_delay = 0.0
        return self.stopped


def test_read_only_sample_and_private_output_failure(monkeypatch):
    calls = []

    def read(script, *, timeout, require_output):
        calls.append(script)
        assert timeout == 5.0 and require_output
        assert "[System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()" in script
        assert "Get-NetConnectionProfile -ErrorAction Stop" in script
        for forbidden in (".Name", ".Id", ".Description", ".GetIPProperties",
                          ".GetPhysicalAddress", "SSID", "MACAddress", "Test-Connection",
                          "Invoke-WebRequest", "ping.exe", "Get-WinEvent"):
            assert forbidden not in script
        assert script.count("::GetInternetConnectionProfile()") == 1
        assert script.count(".GetSignalBars()") == 1
        for forbidden in ("GetConnectionProfiles", "GetLanIdentifiers", "WlanQueryInterface",
                          "Windows.Devices.WiFi", "Geolocator", "RequestAccessAsync", "WlanScan",
                          "WlanConnectionProfileDetails", "NetworkAdapter", "ProfileName"):
            assert forbidden not in script
        return _raw(wifi_state="bars", wifi_bars=0)

    monkeypatch.setattr(pw, "run_ps_json", read)
    assert co.read_sample() == co.Sample(((1, 0, 0), (0, 2, 0), (0, 0, 1), (0, 0, 0)), "internet", "bars", 0)
    assert len(calls) == 1

    def denied(*args, **kwargs):
        raise pw.PowerShellJSONError("private sentinel")
    monkeypatch.setattr(pw, "run_ps_json", denied)
    assert co.read_sample() == co.Sample()
    monkeypatch.setattr(pw, "run_ps_json", Mock(side_effect=RuntimeError("private sentinel")))
    assert co.read_sample() == co.Sample()
    # If the shared process times out, earlier fields cannot be recovered.
    # The whole read fails closed; do not claim just the signal was unavailable.
    timeout=Mock(return_value=(-1,json.dumps(_raw(wifi_state="bars",wifi_bars=0))))
    # read_sample has no partial result path on the real JSON wrapper timeout.
    monkeypatch.undo()
    monkeypatch.setattr(pw,"run_ps",timeout)
    assert co.read_sample()==co.Sample()
    timeout.assert_called_once()
    args,kwargs=timeout.call_args
    assert kwargs=={"timeout":5.0,"merge_stderr":False}
    assert len(args)==1 and "GetInternetConnectionProfile()" in args[0]
    assert "ConvertTo-Json" in args[0]


def test_validation_independent_and_unknown():
    for invalid in (None, {}, [], {"interfaces": {}, "profile": "internet", "SSID": "private"}):
        assert co.validate_sample(invalid) == co.Sample()
    for value in (True, -1, 257, "1", 1.5, None):
        raw = _raw()
        raw["interfaces"]["wifi"]["up"] = value
        assert co.validate_sample(raw) == co.Sample(None, "internet")
    raw = _raw()
    raw["interfaces"]["wifi"]["SSID"] = "private"
    assert co.validate_sample(raw) == co.Sample(None, "internet")
    raw = _raw()
    raw["interfaces"]["ethernet"]["up"] = 256
    assert co.validate_sample(raw) == co.Sample(None, "internet")
    assert co.validate_sample({"interfaces": None, "profile": "not_reported"}) == co.Sample(None, "not_reported")
    raw = _raw(None)
    assert co.validate_sample(raw).profile == "unknown"
    assert co.validate_sample(raw).interfaces is not None
    zero = {"interfaces": {group: dict(up=0, not_up=0, unknown=0) for group in co._GROUPS}, "profile": "unknown"}
    assert co.validate_sample(zero).interfaces == ((0, 0, 0),) * 4



def test_wifi_signal_strict_values_independent_of_interface_and_profile_evidence():
    original=co.validate_sample(_raw())
    for state in ("unknown", "no_profile", "not_wlan", "no_bars"):
        sample=co.validate_sample(_raw(wifi_state=state))
        assert (sample.wifi_state,sample.wifi_bars)==(state,None)
        assert co.valid_observation(co.Observation(((0,sample),)))
    for bars in range(6):
        sample=co.validate_sample(_raw(wifi_state="bars",wifi_bars=bars))
        assert (sample.wifi_state,sample.wifi_bars)==("bars",bars)
        assert co.valid_observation(co.Observation(((0,sample),)))
    for wifi in (None,[],0,{}, {"state":"bars"}, {"state":"bars","bars":True},
                 {"state":"bars","bars":"0"}, {"state":"bars","bars":-1},
                 {"state":"bars","bars":6}, {"state":"bars","bars":0.0},
                 {"state":"bars","bars":None}, {"state":"no_bars","bars":0},
                 {"state":"not_wlan","bars":0}, {"state":"unknown","bars":0},
                 {"state":"no_profile","bars":0}, {"state":[],"bars":None},
                 {"state":"other","bars":None}, {"state":"bars","bars":2,"SSID":"private"}):
        raw=_raw()
        raw["wifi_signal"]=wifi
        assert co.validate_sample(raw)==original
    raw=_raw()
    del raw["wifi_signal"]
    assert co.validate_sample(raw)==original
    # A new signal result may be available while existing Windows state isn't.
    raw=_raw(profile=None,wifi_state="bars",wifi_bars=5)
    raw["interfaces"]=None
    assert co.validate_sample(raw)==co.Sample(None,"unknown","bars",5)
    for state,bars in (("bars",True),("bars",6),("bars",None),("unknown",0),
                       ("no_bars",5),("no_profile",0),("not_wlan",0),("private",None)):
        assert not co.valid_observation(co.Observation(((0,co.Sample(None,"unknown",state,bars)),)))

def test_six_monotonic_slots_no_reuse_or_network():
    fake = FakeClock()
    called = []
    def read():
        called.append(fake.now)
        fake.now += 2
        raw = _raw("internet" if len(called) % 2 else "not_reported", "bars", len(called)-1)
        raw["interfaces"]["wifi"]["up"] = len(called)
        return co.validate_sample(raw)
    result = co.observe(stop=fake, reader=read, clock=fake.clock)
    assert called == [0, 10, 20, 30, 40, 50]
    assert result.stopped is False
    assert [n for n, _ in result.samples] == called
    assert result.samples[0][1].interfaces[1][0] == 1
    assert result.samples[1][1].profile == "not_reported"
    assert [sample.wifi_bars for _,sample in result.samples]==list(range(6))


def test_stop_before_or_during_read_returns_only_completed_samples():
    fake = FakeClock()
    read = Mock()
    fake.set()
    assert co.observe(stop=fake, reader=read, clock=fake.clock) == co.Observation((), True)
    read.assert_not_called()
    fake = FakeClock()
    def read_once():
        fake.set()
        return co.Sample()
    assert co.observe(stop=fake, reader=read_once, clock=fake.clock) == co.Observation(((0, co.Sample()),), True)


def test_stop_while_waiting_and_late_wakeup_no_catchup():
    fake = FakeClock()
    calls = []
    original_wait = fake.wait
    def wait(delay):
        if delay > 0:
            fake.set()
        return original_wait(delay)
    fake.wait = wait
    def read():
        calls.append(fake.now)
        return co.Sample()
    result = co.observe(stop=fake, reader=read, clock=fake.clock)
    assert calls == [0] and result.stopped
    fake = FakeClock()
    calls.clear()
    def read_with_delay():
        calls.append(fake.now)
        if len(calls) == 1:
            fake.extra_delay = 23
        return co.Sample()
    result = co.observe(stop=fake, reader=read_with_delay, clock=fake.clock)
    assert calls == [0, 40, 50]
    assert [n for n, _ in result.samples] == calls
    fake = FakeClock()
    calls.clear()
    def read_over_budget():
        calls.append(fake.now)
        fake.now += 70
        return co.Sample()
    assert len(co.observe(stop=fake, reader=read_over_budget, clock=fake.clock).samples) == 1
    assert calls == [0]


def test_summary_separates_available_counts_and_os_report():
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    initial = co.validate_sample(_raw())
    raw = _raw("not_reported")
    raw["interfaces"]["wifi"]["up"] = 1
    raw["interfaces"]["ethernet"]["up"] = 0
    changed = co.validate_sample(raw)
    for language in ("en", "zh"):
        original = i18n.get_language()
        try:
            i18n.set_language(language)
            summary = co.display_lines(co.Observation(((0, initial), (10, co.Sample()), (20, changed))))
            assert i18n.t("observation.interfaces_changed", groups=" · ".join([
                i18n.t("observation.ethernet"), i18n.t("observation.wifi")])) in summary
            assert i18n.t("observation.profiles_changed") in summary
            summary = co.display_lines(co.Observation(((0, initial), (10, co.Sample()), (20, initial))))
            assert i18n.t("observation.interfaces_unchanged") in summary
            assert i18n.t("observation.profiles_unchanged") in summary
            summary = co.display_lines(co.Observation(((0, initial), (10, co.Sample()))))
            assert i18n.t("observation.interfaces_insufficient") in summary
            assert i18n.t("observation.profiles_insufficient") in summary
            summary = co.display_lines(co.Observation(((0, co.Sample(None, "internet")),
                                                       (10, co.Sample(None, "not_reported")))))
            assert i18n.t("observation.interfaces_insufficient") in summary
            assert i18n.t("observation.profiles_changed") in summary
            for invalid in (co.Observation(((0, co.Sample(None, "private sentinel")),)),
                            co.Observation(((True, initial),)),
                            co.Observation(((20, initial), (10, initial))),
                            co.Observation(((0, co.Sample(((1,2,3),), "internet")),))):
                assert co.display_lines(invalid) == [i18n.t("observation.failed")]
        finally:
            i18n.set_language(original)


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows PowerShell syntax validation only")
def test_windows_powershell_source_parses_without_execution(monkeypatch):
    captured = []
    def capture(script, *, timeout, merge_stderr):
        captured.append(pw._PS_PREFIX + script)
        return 0, json.dumps(_raw())
    monkeypatch.setattr(pw, "run_ps", capture)
    assert co.read_sample().profile == "internet"
    assert len(captured) == 1
    payload = base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser = (
        "$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload + "'));"
        "$tokens=$null;$errors=$null;"
        "[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
        "if($errors.Count -ne 0){exit 1};exit 0"
    )
    exe = pw._powershell_exe()
    assert exe
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", parser],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, "PowerShell parser rejected the production wrapper"



@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Synthetic Windows PowerShell projection only")
def test_windows_fake_wifi_profile_projection_no_native_activation():
    script = co._WIFI_PS + r"""
$ErrorActionPreference='Stop'
function Make-Fake($wlan,$bars,$throwBars) {
    $p=[pscustomobject]@{IsWlanConnectionProfile=$wlan;FakeBars=$bars;ThrowBars=$throwBars}
    $p | Add-Member ScriptMethod GetSignalBars {
        if ($this.ThrowBars) { throw 'Must not access bars' }
        return $this.FakeBars
    }
    $p | Add-Member ScriptProperty ProfileName { throw 'Must not access name' }
    $p | Add-Member ScriptProperty NetworkAdapter { throw 'Must not access adapter' }
    $p
}
function Check-Signal($p,$state,$bars) {
    $r=Get-PreferredWifiSignal $p
    if ($r.state -cne $state -or $r.bars -ne $bars -or
        @($r.PSObject.Properties).Count -ne 2) { throw 'Projection mismatch' }
}
Check-Signal $null 'no_profile' $null
Check-Signal (Make-Fake $false 5 $true) 'not_wlan' $null
Check-Signal (Make-Fake $true $null $false) 'no_bars' $null
foreach ($n in (0..5)) {
    Check-Signal (Make-Fake $true ([byte]$n) $false) 'bars' ([byte]$n)
}
foreach ($bad in @(
    (Make-Fake $null $null $true),
    (Make-Fake 'false' $null $true),
    (Make-Fake 0 $null $true),
    (Make-Fake $true 0 $false),
    (Make-Fake $true '0' $false),
    (Make-Fake $true $true $false),
    (Make-Fake $true ([byte]6) $false),
    (Make-Fake $true $null $true)
)) {
    $rejected=$false
    try { $null=Get-PreferredWifiSignal $bad } catch { $rejected=$true }
    if (-not $rejected) { throw 'Invalid projection accepted' }
}
'OK'
"""
    exe=pw._powershell_exe()
    assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",script],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK", "Synthetic profile projection failed"


def test_actual_qt_start_stop_and_bilingual_coverage(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    # Any accidental collector use from UI is a failure.
    forbidden = Mock(side_effect=AssertionError("live read attempted"))
    monkeypatch.setattr(pw, "run_ps_json", forbidden)
    app = QApplication.instance() or QApplication(["observation", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        sentinel = object()
        page = ScenarioPage(SimpleNamespace(report=sentinel))
        page.resize(1100, 760)
        page.show()
        app.processEvents()
        start = QSignalSpy(page.observation_requested)
        stop = QSignalSpy(page.observation_stop_requested)
        assert start.count() == stop.count() == 0
        assert page.observation_result.isHidden()
        assert not page.btn_observation_stop.isEnabled()
        scroll = page.findChild(QScrollArea)
        scroll.ensureWidgetVisible(page.btn_observation)
        QTest.mouseClick(page.btn_observation, Qt.MouseButton.LeftButton)
        assert start.count() == 1
        page.begin_observation()
        assert not page.btn_observation.isEnabled() and page.btn_observation_stop.isEnabled()
        QTest.mouseClick(page.btn_observation_stop, Qt.MouseButton.LeftButton)
        assert stop.count() == 1
        page.stop_observation()
        assert not page.btn_observation.isEnabled() and not page.btn_observation_stop.isEnabled()
        result = co.Observation(((0, co.validate_sample(_raw(wifi_state="bars",wifi_bars=0))),
                                 (10, co.Sample(None,"unknown","no_profile")),
                                 (20, co.Sample(None,"unknown","not_wlan")),
                                 (30, co.Sample(None,"unknown","no_bars")),
                                 (40, co.Sample())), True)
        page.finish_observation(result)
        for language in ("zh", "en"):
            i18n.set_language(language)
            page.retranslate()
            text = page.observation_result.text()
            assert text == "\n".join(co.display_lines(result))
            assert i18n.t("observation.coverage", n=5, total=6, interfaces=1, profiles=1) in text
            assert i18n.t("observation.caution") in text
            assert i18n.t("observation.wifi.bars",bars=0) in text
            for state in ("no_profile","not_wlan","no_bars","unknown"):
                assert i18n.t("observation.wifi."+state) in text
            assert i18n.t("observation.wifi.caution") in text
            if language=="zh":
                assert "共享同一 PowerShell 进程的 5 秒时限" in text
                assert "超时可能使整个样本无法读取" in text
            else:
                assert "share one five-second PowerShell process timeout" in text
                assert "a timeout may make the entire sample unavailable" in text
        assert page.btn_observation.isEnabled() and not page.btn_observation_stop.isEnabled()
        page.begin_observation()
        page.finish_observation(None, failed=True)
        assert page.observation_result.text() == i18n.t("observation.failed")
        page.begin_observation()
        page.finish_observation(None)
        assert page.observation_result.isHidden()
        assert page.state.report is sentinel
        forbidden.assert_not_called()
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def test_shared_runner_cooperative_stop_and_dispatch_ownership():
    from app.ui import main_window as mw
    page = Mock()
    runner = Mock(busy=True)
    runner.run.return_value = True
    sentinel = object()
    window = SimpleNamespace(_closing=False, _runner=runner, _pending_kind="repair",
                             _observation_stop=None, scenario_page=page, toast=Mock(),
                             state=SimpleNamespace(report=sentinel), pt=Mock(),
                             _flush_pending_update_check=Mock())
    mw.MainWindow._on_observation_requested(window)
    assert window._pending_kind == "repair" and runner.run.call_count == 0
    runner.busy = False
    window._pending_kind = ""
    mw.MainWindow._on_observation_requested(window)
    assert window._pending_kind == "observation"
    stop = window._observation_stop
    runner.run.assert_called_once_with(mw.observe, stop=stop)
    page.begin_observation.assert_called_once_with()
    runner.busy = True
    mw.MainWindow._on_observation_requested(window)
    assert runner.run.call_count == 1
    mw.MainWindow._on_observation_stop_requested(window)
    assert stop.is_set()
    runner.cancel.assert_not_called()
    page.stop_observation.assert_called_once_with()
    result = co.Observation((), True)
    mw.MainWindow._dispatch_task_done(window, result)
    page.finish_observation.assert_called_once_with(result, failed=False)
    assert window._pending_kind == "" and window._observation_stop is None
    window._pending_kind = "update"
    window._on_update_found = Mock()
    mw.MainWindow._dispatch_task_done(window, result)
    page.finish_observation.assert_called_once_with(result, failed=False)
    window._on_update_found.assert_called_once_with(result)
    runner.busy = False
    runner.run.return_value = False
    mw.MainWindow._on_observation_requested(window)
    page.finish_observation.assert_called_with(None, failed=True)
    assert window._pending_kind == "" and window._observation_stop is None
    window._pending_kind = "observation"
    mw.MainWindow._dispatch_task_failed(window, "private sentinel")
    page.finish_observation.assert_called_with(None, failed=True)
    window._pending_kind = "observation"
    mw.MainWindow._on_task_cancelled(window)
    page.finish_observation.assert_called_with(None)
    window._closing = True
    window._pending_kind = "observation"
    mw.MainWindow._dispatch_task_done(window, result)
    page.finish_observation.assert_called_with(None)
    assert window.state.report is sentinel


def test_real_main_window_stop_and_close_with_probes_disabled(tmp_path, monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from core.settings import Settings

    app = QApplication.instance() or QApplication(["observation-main", "-platform", "offscreen"])
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    for owner, attr in ((pw, "run_ps_json"), (socket, "socket"), (socket, "getaddrinfo")):
        monkeypatch.setattr(owner, attr, Mock(side_effect=AssertionError("live system read or probe prohibited")))
    entered = Event()
    read_calls = []
    def fake_observe(*, stop):
        def read():
            read_calls.append(1)
            entered.set()
            assert stop.wait(5)
            return co.validate_sample(_raw())
        return co.observe(stop=stop, reader=read)

    monkeypatch.setattr(mw, "observe", fake_observe)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False,
    })
    state = state_mod.AppState(settings=prefs)
    window = mw.MainWindow(state, settings=prefs)
    page = window.scenario_page
    window.show()
    window.switch_page(window.PAGE_SCENARIO)
    finished = QSignalSpy(window._runner.finished)
    cancelled = QSignalSpy(window._runner.cancelled)
    try:
        assert page.btn_observation.isEnabled()
        page.btn_observation.click()
        assert entered.wait(5) and window._runner.busy
        # Passive observation is deliberately independent of permission for active probes.
        token = window._observation_stop
        for allow in (True, False):
            prefs.set("allow_network_probe", allow, save=False)
            window._on_setting_changed("allow_network_probe")
            assert token is not None and not token.is_set() and window._runner.busy
        page.btn_observation_stop.click()
        assert window._runner.wait(1000)
        app.processEvents()
        assert finished.count() == 1 and cancelled.count() == 0
        assert read_calls == [1]
        assert i18n.t("observation.stopped") in page.observation_result.text()
        assert page.btn_observation.isEnabled()
        entered.clear()
        page.btn_observation.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close()
        assert window._runner.wait(1000)
        app.processEvents()
        assert cancelled.count() == 1 and finished.count() == 1
        assert page.observation_result.isHidden() and not window.isVisible()
        assert read_calls == [1, 1]
        assert state.report is None and not prefs.get_bool("allow_network_probe")
        assert not any(call.kwargs.get("target") == "observation" for call in audit.call_args_list)
        pw.run_ps_json.assert_not_called()
        socket.socket.assert_not_called()
        socket.getaddrinfo.assert_not_called()
    finally:
        if window._observation_stop is not None:
            window._observation_stop.set()
        window._runner.wait()
        app.processEvents()
        window.close()
        window.deleteLater()
        app.processEvents()
