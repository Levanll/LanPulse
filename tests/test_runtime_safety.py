"""后台任务、设置落盘与更新请求的隔离验证。"""
import io
import json
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from app.ui import main_window as ui_main
from app.ui import state as state_mod
from app.ui.main_window import MainWindow
from app.ui.worker import TaskRunner
from core import platform_win as pw, update
from core.models import CheckResult, Severity
from core.settings import Settings, load_settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["runtime-test", "-platform", "offscreen"])


def _assert_update_release_browser_result(monkeypatch):
    import webbrowser
    from core.i18n import get_language, set_language, t

    canonical = update.RELEASE_URL
    previous = get_language()
    warning = Mock()
    monkeypatch.setattr(ui_main.log, "warning", warning)
    try:
        for language in ("en", "zh"):
            set_language(language)
            for outcome in (True, False, OSError("synthetic browser unavailable")):
                warning.reset_mock()
                browser = Mock(side_effect=outcome) if isinstance(outcome, Exception) else Mock(return_value=outcome)
                monkeypatch.setattr(webbrowser, "open", browser)
                info = update.UpdateInfo("99.0.0", canonical)
                surface = SimpleNamespace(_update_info=info, toast=SimpleNamespace(show_message=Mock()))
                MainWindow._open_update_page(surface)
                browser.assert_called_once_with(canonical)
                assert surface._update_info is info
                if outcome is True:
                    warning.assert_not_called()
                    surface.toast.show_message.assert_not_called()
                else:
                    warning.assert_called_once()
                    surface.toast.show_message.assert_called_once_with(t("update.open_failed"))

            for info in (None, update.UpdateInfo("99.0.0", canonical + "?wrong=1")):
                browser.reset_mock()
                warning.reset_mock()
                surface = SimpleNamespace(_update_info=info, toast=SimpleNamespace(show_message=Mock()))
                MainWindow._open_update_page(surface)
                browser.assert_not_called()
                warning.assert_not_called()
                surface.toast.show_message.assert_not_called()
                assert surface._update_info is info
    finally:
        set_language(previous)


def test_exact_release_page_only(monkeypatch):
    _assert_update_release_browser_result(monkeypatch)
    for url in ("https://example.com/", update.RELEASE_URL + "?redirect=1",
                "https://github.com/another/LanPulse/releases/latest",
                "https://github.com.example.com/Levanll/LanPulse/releases/latest"):
        assert update.parse_manifest(json.dumps({"version": "2.0", "url": url})) is None
    live = Path(__file__).resolve().parents[1] / "site" / "latest.json"
    assert update.parse_manifest(live.read_text(encoding="utf-8")).url == update.RELEASE_URL


def test_manifest_fetch_never_follows_redirects(monkeypatch):
    seen = []
    response = {"code": 302, "body": b""}

    def fake_open(self, req):
        seen.append(req)
        assert req.full_url == update.UPDATER_URL
        assert req.get_method() == "GET" and req.data is None
        assert req.get_header("User-agent") == "LanPulse/1.0"
        assert req.get_header("Accept") == "application/json"
        headers = Message()
        headers["Location"] = response.get("location", "")
        fp = urllib.response.addinfourl(io.BytesIO(response["body"]), headers,
                                       req.full_url, response["code"])
        fp.msg = "test"
        return fp

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", fake_open)
    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", fake_open)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    for code, dest in [(301, "http://127.0.0.1/"), (302, "https://example.com/"),
                       (307, "/other"), (308, "https://127.0.0.1/")]:
        response.update(code=code, location=dest)
        assert update.check_for_update("1.0") is None
    assert len(seen) == 4
    data = json.dumps({"version": "1.1", "url": update.RELEASE_URL}).encode()
    response.update(code=200, body=data)
    assert update.check_for_update("1.0").version == "1.1"
    response.update(body=data.ljust(65537))
    assert update.check_for_update("1.0") is None


def _assert_update_consent_keyboard(app, monkeypatch):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox, QWidget

    from core import i18n

    previous_language = i18n.get_language()
    original_exec = QMessageBox.exec
    try:
        for language in ("en", "zh"):
            i18n.set_language(language)
            for choice in ("return", "escape", "explicit-yes"):
                host = QWidget()
                host.settings = Mock()
                host.settings_page = SimpleNamespace(chk_update=Mock())
                host._run_update_check = Mock()
                audit = Mock()
                observed = []

                def run_consent_dialog(dialog):
                    yes = next(button for button in dialog.buttons()
                               if dialog.buttonRole(button) == QMessageBox.ButtonRole.AcceptRole)
                    no = next(button for button in dialog.buttons()
                              if dialog.buttonRole(button) == QMessageBox.ButtonRole.RejectRole)

                    def press():
                        try:
                            observed.append((dialog.defaultButton() is no, dialog.escapeButton() is no,
                                             not yes.autoDefault()))
                            if choice == "explicit-yes":
                                QTest.mouseClick(yes, Qt.MouseButton.LeftButton)
                            else:
                                key = Qt.Key.Key_Return if choice == "return" else Qt.Key.Key_Escape
                                QTest.keyClick(dialog.focusWidget() or dialog, key)
                        finally:
                            if dialog.isVisible():
                                dialog.reject()  # Do not hang the suite if a key is ignored.

                    QTimer.singleShot(0, press)
                    result = original_exec(dialog)
                    observed.append(dialog.clickedButton() is (yes if choice == "explicit-yes" else no))
                    return result

                try:
                    with monkeypatch.context() as isolated:
                        isolated.setattr(QMessageBox, "exec", run_consent_dialog)
                        isolated.setattr(ui_main, "write_audit", audit)
                        MainWindow._ask_update_consent(host)
                    enabled = choice == "explicit-yes"
                    assert observed == [(True, True, True), True]
                    host.settings.update.assert_called_once_with({
                        "check_updates": enabled, "update_prompt_seen": True,
                    })
                    host.settings_page.chk_update.setChecked.assert_called_once_with(enabled)
                    audit.assert_called_once_with(event="settings", target="update_check",
                                                  detail="on" if enabled else "off", ok=True)
                    assert host._run_update_check.call_count == int(enabled)
                finally:
                    host.close()
                    host.deleteLater()
                    app.processEvents()
    finally:
        i18n.set_language(previous_language)


def test_rejected_update_not_throttled(app, tmp_path, monkeypatch):
    _assert_update_consent_keyboard(app, monkeypatch)
    window = Mock()
    window.settings = Settings(str(tmp_path / "settings.json"))
    window._runner.busy = False
    window._runner.run.return_value = False
    MainWindow._run_update_check(window)
    assert window._pending_kind == ""
    assert window.settings.get_int("last_update_check") == 0

    # A corrected clock may leave a future timestamp in Settings.
    now = 1_760_000_000
    monkeypatch.setattr(ui_main, "time", SimpleNamespace(time=lambda: now))
    interval = update.CHECK_INTERVAL
    for label, last, overrides, closing, expected in (
        ("future timestamp", now + 30 * 86400, {}, False, "check"),
        ("at the interval", now - interval, {}, False, "check"),
        ("inside the interval", now - interval + 1, {}, False, None),
        ("same second", now, {}, False, None),
        ("not checked yet", 0, {}, False, "check"),
        ("closing", now + 1, {"update_prompt_seen": False}, True, None),
        ("no network probes", now + 1, {"allow_network_probe": False, "update_prompt_seen": False}, False, None),
        ("needs consent", now + 1, {"update_prompt_seen": False, "check_updates": False}, False, "ask"),
        ("updates disabled", now + 1, {"check_updates": False}, False, None),
    ):
        flags = {"allow_network_probe": True, "update_prompt_seen": True, "check_updates": True, **overrides}
        actions = []
        entry = SimpleNamespace(
            _closing=closing,
            settings=SimpleNamespace(get_bool=flags.__getitem__, get_int=lambda key: last),
            _run_update_check=lambda: actions.append("check"),
            _ask_update_consent=lambda: actions.append("ask"),
        )
        MainWindow._maybe_check_updates(entry)
        assert actions == ([] if expected is None else [expected]), label


def test_concurrent_writes_do_not_drop_settings(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(str(path))
    barrier = threading.Barrier(6, timeout=5)

    def writer(index):
        barrier.wait()
        settings.update({f"k{index}": index, f"x{index}": str(index)})

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(writer, range(6)))
    saved = load_settings(str(path)).as_dict()
    assert saved == settings.as_dict()
    for i in range(6):
        assert saved[f"k{i}"] == i and saved[f"x{i}"] == str(i)
    assert list(tmp_path.iterdir()) == [path]


def test_replace_failure_keeps_disk_memory_and_listeners_consistent(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    settings = Settings(str(path))
    settings.set("allow_network_probe", False)
    old = path.read_bytes()
    listener = Mock()
    settings.on_change(listener)
    monkeypatch.setattr(pw.os, "replace", Mock(side_effect=PermissionError))
    with pytest.raises(PermissionError):
        settings.set("allow_network_probe", True)
    assert not settings.get_bool("allow_network_probe")
    assert path.read_bytes() == old
    assert list(tmp_path.iterdir()) == [path]
    listener.assert_not_called()


def test_runner_cancel_is_cooperative_and_serial(app):
    runner = TaskRunner()
    started, release = threading.Event(), threading.Event()
    observed = []
    runner.finished.connect(observed.append)
    runner.failed.connect(observed.append)
    runner.cancelled.connect(lambda: observed.append("cancelled"))

    def task(progress):
        started.set()
        assert release.wait(5)
        progress(1, 2)
        observed.append("ran past checkpoint")

    assert runner.run(task)
    try:
        assert started.wait(5)
        assert runner.cancel()
        assert runner.busy and not runner.run(lambda: None)
    finally:
        release.set()
        assert runner.wait()
        app.processEvents()
    assert observed == ["cancelled"] and not runner.busy
    assert runner.run(lambda: "next")
    assert runner.wait()
    app.processEvents()
    assert observed == ["cancelled", "next"]


def test_late_cancel_drops_queued_read_result_but_preserves_writes(app):
    runner = TaskRunner()
    finished = []
    runner.finished.connect(finished.append)
    runner.cancelled.connect(lambda: finished.append("cancelled"))
    for readonly in (True, False):
        assert runner.run(lambda: "completed", cancellable=readonly)
        assert runner.wait()
        assert runner.cancel() is readonly
        app.processEvents()
    assert finished == ["cancelled", "completed"]


def test_scan_publishes_only_on_gui_thread(app, tmp_path, monkeypatch):
    from app.report import _build_html, _build_text

    now = [10_000.0]
    elapsed = [135.5]

    def synthetic_run_all(_ctx, checks, *, progress):
        assert checks == []
        now[0] += elapsed[0]
        return []

    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(state_mod, "load_checks", lambda: [])
    monkeypatch.setattr(state_mod, "time", lambda: now[0], raising=False)
    monkeypatch.setattr(state_mod, "run_all", synthetic_run_all)
    state = state_mod.AppState()
    ctx = SimpleNamespace(hostname="TEST", os_name="Windows", elevated=False)
    runner = TaskRunner()
    published = []
    state.report_changed.connect(lambda report: published.append(threading.get_ident()))
    runner.finished.connect(state.set_report)
    assert runner.run(state.run_diagnosis, ctx=ctx)
    assert runner.wait()
    assert state.report is state.context is state.analysis is None
    app.processEvents()
    assert state.report.host == "TEST"
    assert published == [threading.get_ident()]

    def assert_report_times(report, started, finished, duration):
        data = json.loads(report.to_json())
        assert (data["started_at"], data["finished_at"]) == (started, finished)
        assert set(data) == {
            "report_id", "host", "os_name", "elevated", "started_at", "finished_at",
            "overall", "score", "results",
        }
        assert data["report_id"] == report.report_id
        assert (data["host"], data["os_name"], data["elevated"]) == ("TEST", "Windows", False)
        assert (data["overall"], data["score"], data["results"]) == ("skip", 0, [])
        assert f'检测耗时</dt><dd class="mono">{duration}</dd>' in _build_html(report)
        assert f" 检测耗时     : {duration}" in _build_text(report)

    assert_report_times(state.report, 10_000.0, 10_135.5, "2 分 15 秒")
    now[0], elapsed[0] = 20_000.0, -30.0
    rollback = state.run_diagnosis(ctx=ctx)
    assert_report_times(rollback, 20_000.0, 19_970.0, "—")
    assert published == [threading.get_ident()]


def test_probes_disabled_mid_scan_stops_before_next_check(app, tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    started, release = threading.Event(), threading.Event()
    calls = []

    def check(ctx):
        calls.append(ctx)
        started.set()
        assert release.wait(5)
        return CheckResult(check_id="gateway", title="t", category="c",
                           severity=Severity.OK, summary="s")

    item = SimpleNamespace(check_id="gateway", title="", run=check)
    monkeypatch.setattr(state_mod, "load_checks", lambda: [item, item])
    state = state_mod.AppState()
    ctx = SimpleNamespace(hostname="TEST", os_name="Windows", elevated=False)
    window = Mock()
    window.settings = Settings(str(tmp_path / "settings.json"))
    window._runner = TaskRunner()
    window._pending_kind = "scan"
    window._runner.finished.connect(state.set_report)
    cancelled = []
    window._runner.cancelled.connect(lambda: cancelled.append(True))
    assert window._runner.run(state.run_diagnosis, ctx=ctx)
    try:
        assert started.wait(5)
        window.settings.set("allow_network_probe", False)
        MainWindow._on_setting_changed(window, "allow_network_probe")
    finally:
        release.set()
        assert window._runner.wait()
        app.processEvents()
    assert calls == [ctx] and cancelled == [True]
    assert state.report is None


def test_region_change_does_not_publish_old_profile_result(app, tmp_path, monkeypatch, subtests):
    from app.ui import main_window
    from app.ui.pages import settings as controls
    from core.context import DiagnosticContext
    from core.i18n import t
    from core.models import DiagnosticReport

    monkeypatch.setattr(controls.region_mod, "detect_region", lambda **_: ("cn", {}))
    monkeypatch.setattr(main_window, "write_audit", Mock())
    monkeypatch.setattr(state_mod, "BackupStore", Mock())
    monkeypatch.setattr(state_mod, "suggested_repair_actions", lambda report: ["fixture-action"])
    monkeypatch.setattr(pw, "atomic_write", Mock())

    for phase in ("old-profile", "no-prior", "matching-auto", "matching-typed-config"):
        with subtests.test(phase=phase):
            old_region = None if phase == "matching-typed-config" else "hk"
            prefs = Settings(str(tmp_path / "prefs.json"), {"region": old_region})
            state = state_mod.AppState(settings=prefs)
            context = DiagnosticContext(region_override=str(old_region), allow_probe=False,
                                        hostname="fixture", elevated=False, os_name="TEST", build=1)
            prior = DiagnosticReport(host="fixture-prior") if phase != "no-prior" else None
            state.context = context
            if prior is not None:
                state.set_report(prior)
                assert state.suggested_actions() == ["fixture-action"]
            window = SimpleNamespace(
                settings=prefs, state=state, toast=Mock(), dashboard=Mock(),
                _pending_kind="scan", _scan_context=context, _scan_scenario="full",
                _report_scenario="web" if prior is not None else None, _set_status=Mock(),
            )
            page = controls.SettingsPage(state, prefs)
            published = []
            state.report_changed.connect(published.append)
            page.region_changed.connect(lambda code: MainWindow._on_region_changed(window, code))
            try:
                if phase != "matching-typed-config":
                    page.region_combo.setCurrentIndex(page.region_combo.findData("auto"))
                    assert prefs.get("region") == "auto"
                    after_switch = (state.report, state.report_historical,
                                    state.context, state.suggested_actions())
                    if phase == "matching-auto":
                        window._scan_context = DiagnosticContext(
                            region_override="auto", allow_probe=False,
                            hostname="fixture", elevated=False, os_name="TEST", build=1)
                scanned = DiagnosticReport(host="fixture-completed",
                                           checkup_scope=("full", False, "configured", 1.0, "cn"))
                expected_context = window._scan_context
                MainWindow._dispatch_task_done(window, scanned)
                window.dashboard.set_busy.assert_called_once_with(False)
                assert window._pending_kind == "" and window._scan_context is None
                assert window._scan_scenario is None
                if phase in ("old-profile", "no-prior"):
                    assert state.report is prior and state.report_historical is (prior is not None)
                    assert state.context is None and not state.suggested_actions()
                    assert published == []
                    assert window._report_scenario == ("web" if prior is not None else None)
                    window._set_status.assert_called_once_with(t("settings.region.rerun_hint"))
                else:
                    assert state.report is scanned and not state.report_historical
                    assert state.context is expected_context and published == [scanned]
                    assert window._report_scenario == "full"
                    assert state.suggested_actions() == ["fixture-action"]
                if phase != "matching-typed-config":
                    assert after_switch[0] is prior
                    assert after_switch[1:] == (prior is not None, None, [])
            finally:
                page.deleteLater()


def test_opening_settings_never_probes_or_rewrites_preferences(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt

    from app.ui.pages.settings import SettingsPage, region_mod
    from core import i18n
    from core.context import DiagnosticContext

    ctx = DiagnosticContext(hostname="TEST", elevated=False, os_name="Windows", build=1)
    calls = []

    def detect(probe):
        calls.append(probe)
        return "cn", {}

    monkeypatch.setattr(region_mod, "detect_region", detect)
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    settings = Settings(str(tmp_path / "测试 & 🧪 prefs.json"), {"backup_keep": 1, "allow_network_probe": "false"})
    page = SettingsPage(SimpleNamespace(context=ctx), settings)
    page.refresh_region_hint()
    assert calls and not any(calls)
    assert page.keep_spin.value() == 1
    assert not page.chk_probe.isChecked()

    previous = i18n.get_language()
    try:
        for language, cached_prefix, local_prefix in (
            ("en", "Last checkup detected", "Detected as"),
            ("zh", "上次体检识别为", "当前识别为"),
        ):
            i18n.set_language(language)
            ctx.cached_region = lambda: ("cn", {"reason": "latency:cn_faster", "cn_anchor_ms": 17})
            calls.clear()
            page.refresh_region_hint()
            assert page.region_hint.text().splitlines()[0].startswith(cached_prefix)
            assert "17" in page.region_hint.text()
            assert not calls
            ctx.cached_region = lambda: None
            page.refresh_region_hint()
            assert page.region_hint.text().splitlines()[0].startswith(local_prefix)
            assert calls == [False]
    finally:
        i18n.set_language(previous)
    path_label = page.path_label
    assert path_label.textFormat() == Qt.TextFormat.PlainText
    assert path_label.textInteractionFlags() == (
        Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
    )
    assert path_label.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert not path_label.hasSelectedText()
    path_label.setSelection(0, len(settings.path.encode("utf-16-le")) // 2)
    assert path_label.selectedText() == settings.path
    assert not Path(settings.path).exists()
    page.deleteLater()


def test_settings_checkbox_and_spinbox_accessibility_is_localized(app, tmp_path, monkeypatch, subtests):
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QCheckBox

    from app.ui.pages.settings import SettingsPage, region_mod
    from core import i18n

    monkeypatch.setattr(region_mod, "detect_region", lambda **_: ("cn", {}))
    prefs = Settings(str(tmp_path / "prefs.json"), {"allow_network_probe": False, "report_format": "json"})
    previous_language = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        page = SettingsPage(SimpleNamespace(context=None), prefs)
        controls = (
            (page.chk_autoscan, "autoscan"), (page.chk_probe, "probe"),
            (page.chk_update, "update"), (page.timeout_spin, "timeout"),
            (page.keep_spin, "backupkeep"), (page.chk_highrisk, "highrisk"),
            (page.chk_evidence, "evidence"),
        )

        combos = (
            (page.lang_combo, "language"), (page.region_combo, "region"), (page.fmt_combo, "reportfmt"),
        )
        chosen = tuple(combo.currentData() for combo, _ in combos)
        assert page.fmt_combo.currentData() == "json"
        write = Mock(side_effect=AssertionError("retranslation wrote preferences"))
        monkeypatch.setattr(prefs, "_write", write)
        changes = QSignalSpy(page.settings_changed)
        assert not page.chk_probe.isChecked()
        assert not page.chk_update.isEnabled()
        assert not page.timeout_spin.isEnabled()
        for language in ("en", "zh"):
            if language != "en":
                i18n.set_language(language)
                page.retranslate()
            for widget, field in controls:
                with subtests.test(language=language, field=field):
                    if isinstance(widget, QCheckBox):
                        assert widget.text() == ""
                    interface = QAccessible.queryAccessibleInterface(widget)
                    assert interface is not None
                    name = i18n.t(f"settings.{field}.title")
                    description = i18n.t(f"settings.{field}.desc")
                    assert name and not name.startswith("⟦")
                    assert description and not description.startswith("⟦")
                    assert interface.text(QAccessible.Text.Name) == name
                    assert interface.text(QAccessible.Text.Description) == description
            for combo, field in combos:
                # Qt computes the native ComboBox Name; we only supply Description.
                assert combo.accessibleName() == ""
                description = i18n.t(f"settings.{field}.title") + "\n" + i18n.t(f"settings.{field}.desc")
                interface = QAccessible.queryAccessibleInterface(combo)
                assert interface is not None
                assert interface.text(QAccessible.Text.Description) == description
                assert interface.text(QAccessible.Text.Value) == combo.currentText()
            assert tuple(combo.currentData() for combo, _ in combos) == chosen
        assert changes.count() == 0
        write.assert_not_called()
        assert not page.chk_probe.isChecked()
        assert not page.chk_update.isEnabled()
        assert not page.timeout_spin.isEnabled()
        assert not Path(prefs.path).exists()
    finally:
        if page is not None:
            page.deleteLater()
        i18n.set_language(previous_language)


def test_settings_reset_does_not_prune_backups(app, tmp_path, monkeypatch, subtests):
    from PySide6.QtWidgets import QMessageBox

    from app.ui.pages import settings as controls
    from core import i18n

    monkeypatch.setattr(controls.region_mod, "detect_region", lambda **_: ("cn", {}))
    atomic_write = Mock()
    monkeypatch.setattr(pw, "atomic_write", atomic_write)
    protected_flags = ("auto_scan_on_start", "allow_network_probe", "report_include_evidence")
    confirm = Mock()
    box_factory = Mock(return_value=confirm)
    box_factory.StandardButton = QMessageBox.StandardButton
    monkeypatch.setattr(controls, "QMessageBox", box_factory)

    for case in ("idle", "busy", "pending-retention", "cancel-pending-retention"):
        with subtests.test(case=case):
            region = "auto" if case == "idle" else "hk"
            prefs = Settings(str(tmp_path / "prefs.json"),
                             {"backup_keep": 100, "region": region,
                              **dict.fromkeys(protected_flags, False)})
            prune = Mock(return_value=[])
            state = SimpleNamespace(context=None, store=SimpleNamespace(prune=prune))
            runner = SimpleNamespace(busy=case != "idle")
            window = SimpleNamespace(
                settings=prefs, state=state, _runner=runner, _prune_pending=False,
                _closing=False, _pending_kind="", _update_check_pending=False,
                update_bar=Mock(),
            )
            window._on_setting_changed = lambda key: MainWindow._on_setting_changed(window, key)
            previous_language = i18n.get_language()
            page = None
            try:
                page = controls.SettingsPage(state, prefs)
                page.settings_changed.connect(window._on_setting_changed)
                region_changes = []
                page.region_changed.connect(region_changes.append)
                if case.endswith("pending-retention"):
                    page.keep_spin.setValue(75)
                    assert prefs.get_int("backup_keep") == 75 and window._prune_pending
                    prune.assert_not_called()
                assert not any(prefs.get_bool(flag) for flag in protected_flags)
                before_cancel = atomic_write.call_count
                confirm.exec.return_value = QMessageBox.StandardButton.No
                for language, phrases in (
                    ("en", ("automatic checkups at startup", "network probes", "raw evidence")),
                    ("zh", ("启动时自动体检", "联网探测", "原始证据")),
                ):
                    i18n.set_language(language)
                    page.btn_reset.click()
                    prompt = confirm.setText.call_args.args[0]
                    assert all(phrase in prompt for phrase in phrases)
                    confirm.setDefaultButton.assert_called_with(QMessageBox.StandardButton.No)
                    assert not any(prefs.get_bool(flag) for flag in protected_flags)
                    assert atomic_write.call_count == before_cancel
                    assert not region_changes
                i18n.set_language(previous_language)

                confirmed = not case.startswith("cancel")
                confirm.exec.return_value = (QMessageBox.StandardButton.Yes if confirmed
                                             else QMessageBox.StandardButton.No)
                page.btn_reset.click()
                confirm.setDefaultButton.assert_called_with(QMessageBox.StandardButton.No)
                assert all(prefs.get_bool(flag) is confirmed for flag in protected_flags)
                assert not prefs.get_bool("check_updates")
                assert region_changes == (["auto"] if confirmed and region != "auto" else [])
                runner.busy = False
                MainWindow._flush_pending_update_check(window)
                if confirmed:
                    assert prefs.get_int("backup_keep") == 30
                    prune.assert_not_called()
                    assert not window._prune_pending
                    page.keep_spin.setValue(40)
                    prune.assert_called_once_with(keep=40)
                else:
                    assert prefs.get_int("backup_keep") == 75
                    prune.assert_called_once_with(keep=75)
            finally:
                if page is not None:
                    page.deleteLater()
                i18n.set_language(previous_language)


def test_disable_network_remains_effective_on_disk_failure(app, tmp_path, monkeypatch):
    from app.ui.pages import settings as controls

    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    prefs = Settings(str(tmp_path / "prefs.json"), {"check_updates": True})
    page = controls.SettingsPage(SimpleNamespace(context=None), prefs)
    alert = Mock()
    monkeypatch.setattr(controls, "QMessageBox", alert)
    monkeypatch.setattr(pw, "atomic_write", Mock(side_effect=PermissionError))
    changed = []
    page.settings_changed.connect(changed.append)
    page.chk_probe.setChecked(False)
    assert not prefs.get_bool("allow_network_probe") and not prefs.get_bool("check_updates")
    assert not page.chk_update.isChecked() and not page.chk_update.isEnabled()
    assert changed == ["allow_network_probe"]
    alert.warning.assert_called_once()
    page.chk_probe.setChecked(True)
    assert not page.chk_probe.isChecked() and not prefs.get_bool("allow_network_probe")
    page.deleteLater()

    _assert_disabling_probes_commits_both_flags(app, tmp_path, monkeypatch)


def _assert_disabling_probes_commits_both_flags(app, tmp_path, monkeypatch):
    from app.ui.pages import settings as controls

    for fail_first in (False, True):
        with monkeypatch.context() as patch:
            writes = []
            seen = []
            changed = []
            alert = Mock()
            patch.setattr(controls, "QMessageBox", alert)
            patch.setattr(controls.SettingsPage, "_detect_region_basis", lambda self: (None, "", False))
            prefs = Settings(str(tmp_path / "synthetic.json"), {
                "allow_network_probe": True, "check_updates": True,
            })

            def write(data):
                writes.append((data["allow_network_probe"], data["check_updates"]))
                if fail_first:
                    raise PermissionError("simulated disk failure")

            patch.setattr(prefs, "_write", write)
            prefs.on_change(lambda key, _value: seen.append(
                (key, prefs.get_bool("allow_network_probe"), prefs.get_bool("check_updates"))
            ))
            page = controls.SettingsPage(SimpleNamespace(context=None), prefs)
            page.settings_changed.connect(changed.append)
            try:
                page.chk_probe.click()
                assert writes == [(False, False)]
                assert not prefs.get_bool("allow_network_probe") and not prefs.get_bool("check_updates")
                assert not page.chk_update.isEnabled() and not page.chk_update.isChecked()
                assert changed == ["allow_network_probe"]
                assert alert.warning.call_count == int(fail_first)
                page._on_probe(False)
                assert writes == [(False, False)]
                assert changed == ["allow_network_probe"]
                if not fail_first:
                    assert seen == [("allow_network_probe", False, False), ("check_updates", False, False)]
                    page.chk_probe.click()
                    assert writes == [(False, False), (True, False)]
                    assert prefs.get_bool("allow_network_probe") and not prefs.get_bool("check_updates")
                    assert page.chk_update.isEnabled() and not page.chk_update.isChecked()
            finally:
                page.deleteLater()
                app.processEvents()


def _assert_action_buttons_show_keyboard_focus(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    from app.ui.theme import QSS

    window = QWidget()
    window.setObjectName("Root")
    window.setStyleSheet(QSS)
    layout = QVBoxLayout(window)
    anchor = QPushButton("Starting point")
    layout.addWidget(anchor)
    buttons = []
    for role in ("Primary", "Ghost", "Danger"):
        button = QPushButton(role)
        button.setObjectName(role)
        layout.addWidget(button)
        QWidget.setTabOrder(buttons[-1] if buttons else anchor, button)
        buttons.append(button)
    QWidget.setTabOrder(buttons[-1], anchor)
    window.show()
    try:
        anchor.setFocus()
        app.processEvents()
        assert anchor.hasFocus()
        previous = anchor
        for button in buttons:
            before = button.grab().toImage()
            size_hint = button.sizeHint()
            QTest.keyClick(previous, Qt.Key.Key_Tab)
            assert button.hasFocus()
            after = button.grab().toImage()
            assert before.size() == after.size()
            assert size_hint == button.sizeHint()
            assert before != after, button.objectName()
            clicked = Mock()
            button.clicked.connect(clicked)
            QTest.keyClick(button, Qt.Key.Key_Space)
            clicked.assert_called_once()
            previous = button

        anchor.setFocus()
        buttons[0].setEnabled(False)
        QTest.keyClick(anchor, Qt.Key.Key_Tab)
        assert not buttons[0].hasFocus()
        assert buttons[1].hasFocus()
    finally:
        window.close()
        window.deleteLater()

    _assert_sidebar_focus_differs_from_selected_state(app)


def _assert_sidebar_focus_differs_from_selected_state(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QButtonGroup, QPushButton, QVBoxLayout, QWidget

    from app.ui.theme import QSS

    window = QWidget()
    window.setObjectName("Root")
    window.setStyleSheet(QSS)
    layout = QVBoxLayout(window)
    before = QPushButton("Before navigation")
    layout.addWidget(before)
    group = QButtonGroup(window)
    group.setExclusive(True)
    first, second = QPushButton("Overview"), QPushButton("Diagnostics")
    for index, button in enumerate((first, second)):
        button.setObjectName("NavButton")
        button.setCheckable(True)
        group.addButton(button, index)
        layout.addWidget(button)
    first.setChecked(True)
    clicks = QSignalSpy(group.idClicked)
    after = QPushButton("After navigation")
    layout.addWidget(after)
    window.resize(260, 260)
    window.show()

    def face_color(image):
        # Sample the blank button face away from the left-aligned text and border.
        return image.pixelColor(image.width() - 12, image.height() // 2)

    try:
        before.setFocus()
        app.processEvents()
        assert before.hasFocus()
        normal_first = first.grab().toImage()
        unchecked_second = second.grab().toImage()
        hint = first.sizeHint()

        QTest.keyClick(before, Qt.Key.Key_Tab)
        assert first.hasFocus() and first.isChecked() and clicks.count() == 0
        focused_first = first.grab().toImage()
        assert focused_first.size() == normal_first.size() and first.sizeHint() == hint
        assert focused_first != normal_first
        assert face_color(focused_first) == face_color(normal_first)

        QTest.keyClick(first, Qt.Key.Key_Down)
        assert second.hasFocus() and second.isChecked() and not first.isChecked()
        assert clicks.count() == 1 and clicks.at(0) == [1]
        focused_second = second.grab().toImage()
        QTest.keyClick(second, Qt.Key.Key_Tab)
        assert after.hasFocus() and second.isChecked() and clicks.count() == 1
        normal_second = second.grab().toImage()
        assert normal_second.size() == focused_second.size() and normal_second != focused_second
        assert face_color(normal_second) == face_color(focused_second)
        assert face_color(normal_second) != face_color(unchecked_second)

        QTest.keyClick(after, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert second.hasFocus() and second.isChecked() and clicks.count() == 1
        normal_unchecked = first.grab().toImage()
        first.setFocus()
        assert first.hasFocus() and not first.isChecked() and clicks.count() == 1
        assert first.grab().toImage() != normal_unchecked
    finally:
        window.close()
        window.deleteLater()


def test_hosts_discard_restores_edit_toggle(app, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Qt, Signal, QTimer
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QLabel, QMessageBox, QWidget

    from app.ui.main_window import MainWindow
    from app.ui.pages.hosts import HostsPage
    from core import i18n, platform_win

    class State(QObject):
        report_changed = Signal(object)

    def assert_save_confirmation():
        window = QWidget()
        window.elevated = True
        window._runner = SimpleNamespace(busy=False)
        window.pt = SimpleNamespace(start=Mock())
        window._submit_write = Mock()
        window.toast = SimpleNamespace(show_message=Mock())
        observed = []
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No

        def capture_and_cancel():
            box = app.activeModalWidget()
            if not isinstance(box, QMessageBox):
                box = window.findChild(QMessageBox)
            if box is None:
                return
            try:
                observed.append((
                    box.windowTitle(), box.text(), box.button(yes).text(), box.button(no).text(),
                    box.defaultButton() is box.button(no), box.icon(),
                ))
            finally:
                box.done(int(no))

        stop = QTimer(window)
        stop.setSingleShot(True)
        stop.timeout.connect(window.close)
        try:
            stop.start(2000)
            QTimer.singleShot(0, capture_and_cancel)
            MainWindow._save_hosts_text(window, "# synthetic draft")
            stop.stop()
            assert observed == [(
                i18n.t("msg.hosts_save_title"), i18n.t("msg.hosts_save_body"),
                i18n.t("btn.confirm_save"), i18n.t("btn.no"), True, QMessageBox.Icon.Warning,
            )]
            window.elevated = False
            MainWindow._save_hosts_text(window, "# synthetic draft")
            window.toast.show_message.assert_called_once_with(i18n.t("msg.need_admin_hosts"))
            window._submit_write.assert_not_called()
            window.pt.start.assert_not_called()
        finally:
            window.close()
            window.deleteLater()

    original = "192.0.2.1 fixture.example\n"
    with monkeypatch.context() as patch:
        read = Mock(return_value=original)
        write = Mock(side_effect=AssertionError("unexpected filesystem write"))
        patch.setattr(platform_win, "read_text_file", read)
        patch.setattr(platform_win, "atomic_write", write)
        before = i18n.get_language()
        try:
            for lang, enter, exit_text, discard in (
                    ("en", "Advanced edit", "Exit editing", "Discard"),
                    ("zh", "高级编辑", "退出编辑", "放弃修改")):
                i18n.set_language(lang)
                assert_save_confirmation()
                state = State()
                page = HostsPage(state)
                emitted = []
                page.request_save_text.connect(emitted.append)
                actions = (QSignalSpy(page.request_clean), QSignalSpy(page.request_restore))
                page.show()
                try:
                    app.processEvents()
                    assert not page.btn_edit.isChecked()
                    assert page.btn_edit.text() == enter
                    QTest.mouseClick(page.btn_edit, Qt.MouseButton.LeftButton)
                    assert page.btn_edit.isChecked() and page.editor_panel.isVisible()
                    assert page.btn_edit.text() == exit_text
                    assert page.btn_cancel_edit.text() == discard
                    assert page.btn_save.isEnabled() and not page.btn_reload.isEnabled()
                    keys = ("hosts.warn", "hosts.tip")
                    visible_text = {label.text() for label in page.findChildren(QLabel) if label.isVisible()}
                    assert {i18n.t(key) for key in keys} <= visible_text
                    labels = (page.edit_warning, page.action_warning)
                    assert all(label.isVisible() for label in labels)
                    assert tuple(label.text() for label in labels) == tuple(i18n.t(key) for key in keys)
                    page.editor.setPlainText("synthetic discard draft")
                    cursor = page.editor.textCursor()
                    cursor.setPosition(6)
                    page.editor.setTextCursor(cursor)
                    for language in (("zh", "en") if lang == "en" else ("en", "zh")):
                        i18n.set_language(language)
                        page.retranslate()
                        assert tuple(label.text() for label in labels) == tuple(i18n.t(key) for key in keys)
                        assert page.btn_edit.isChecked() and page.editor_panel.isVisible()
                        assert page.editor.toPlainText() == "synthetic discard draft"
                        assert page.editor.textCursor().position() == 6
                    assert all(spy.count() == 0 for spy in actions)
                    app.processEvents()  # Apply queued geometry after panel visibility and language changes.
                    QTest.mouseClick(page.btn_cancel_edit, Qt.MouseButton.LeftButton)
                    assert not page.editor_panel.isVisible() and not page.btn_save.isEnabled()
                    assert page.btn_reload.isEnabled()
                    assert not page.btn_edit.isChecked()
                    assert page.btn_edit.text() == enter
                    QTest.mouseClick(page.btn_edit, Qt.MouseButton.LeftButton)
                    assert page.btn_edit.isChecked() and page.editor_panel.isVisible()
                    assert page.editor.toPlainText() == original
                    assert page.btn_save.isEnabled() and not page.btn_reload.isEnabled()
                    assert emitted == []
                finally:
                    page.close()
                    page.deleteLater()
        finally:
            i18n.set_language(before)
        assert read.call_count == 2
        write.assert_not_called()


def test_hosts_reload_clears_the_empty_placeholder_span(app, monkeypatch):
    from PySide6.QtCore import QObject, QPoint, Qt, Signal
    from PySide6.QtTest import QSignalSpy, QTest

    from app.ui.pages.hosts import HostsPage
    from core.i18n import t
    from core import platform_win

    class State(QObject):
        report_changed = Signal(object)

    empty = "# Synthetic comment only"
    read = Mock(return_value=empty)
    write = Mock(side_effect=AssertionError("unexpected filesystem write"))
    monkeypatch.setattr(platform_win, "read_text_file", read)
    monkeypatch.setattr(platform_win, "atomic_write", write)
    page = HostsPage(State())
    page.resize(1100, 600)
    page.show()
    try:
        app.processEvents()
        grid = page.table
        assert grid.rowCount() == 1 and grid.columnSpan(0, 0) == 4
        for records in (
            "192.0.2.7 first.example",
            "192.0.2.7 first.example\n192.0.2.8 second.example",
        ):
            read.return_value = records
            QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
            app.processEvents()
            assert grid.rowCount() == len(records.splitlines())
            assert grid.columnSpan(0, 0) == 1
            assert grid.item(0, 1).text() == "192.0.2.7"
            assert grid.item(0, 2).text() == "first.example"
            for column in (1, 2, 3):
                point = QPoint(grid.columnViewportPosition(column) + 4, grid.rowViewportPosition(0) + 4)
                actual = grid.indexAt(point)
                assert (actual.row(), actual.column()) == (0, column)
            read.return_value = empty
            QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
            assert grid.rowCount() == 1 and grid.columnSpan(0, 0) == 4

        # A read failure must not leave cleanup offered for old evidence.
        cleanup = QSignalSpy(page.request_clean)
        read.return_value = "# keep\n0.0.0.0 blocked.example"
        QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
        assert grid.rowCount() == 1 and page.btn_clean.isEnabled()
        assert page.btn_clean.text() != t("btn.clean_hosts")

        read.side_effect = PermissionError("synthetic unavailable")
        QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
        assert grid.rowCount() == 0 and "synthetic unavailable" in page.status_label.text()
        assert not page._records
        assert not page.btn_clean.isEnabled() and page.btn_clean.text() == t("btn.clean_hosts")
        page.btn_clean.click()
        assert cleanup.count() == 0

        read.side_effect = None
        read.return_value = "192.0.2.42 normal.example"
        QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
        assert grid.rowCount() == 1 and not page.btn_clean.isEnabled()
        read.return_value = "# keep\n0.0.0.0 new-blocked.example"
        QTest.mouseClick(page.btn_reload, Qt.MouseButton.LeftButton)
        assert grid.rowCount() == 1 and page.btn_clean.isEnabled()
        page.btn_clean.click()
        assert cleanup.count() == 1
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
    write.assert_not_called()
    _check_hosts_table_keyboard_focus(app, monkeypatch)


def _check_hosts_table_keyboard_focus(app, monkeypatch):
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtTest import QSignalSpy, QTest

    from app.ui.pages import hosts
    from core import i18n

    class State(QObject):
        report_changed = Signal(object)

    payload = "192.0.2.7 first.example\n192.0.2.8 second.example\n192.0.2.9 third.example"
    read = Mock(return_value=payload)
    monkeypatch.setattr(hosts, "pw", SimpleNamespace(HOSTS_PATH="mock-path-no-real-file", read_text_file=read))
    old_language = i18n.get_language()
    try:
        for language in ("en", "zh"):
            i18n.set_language(language)
            read.reset_mock()
            state = State()
            page = hosts.HostsPage(state)
            page.resize(1100, 600)
            page.show()
            try:
                app.processEvents()
                grid = page.table
                assert grid.rowCount() == 3
                spies = [QSignalSpy(signal) for signal in
                         (page.request_clean, page.request_restore, page.request_save_text)]
                for key, modifier, target in (
                    (Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier, page.btn_restore),
                    (Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier, page.lookup_result_text),
                ):
                    grid.setCurrentCell(1, 1)
                    grid.setFocus()
                    QTest.keyClick(grid, key, modifier)
                    assert app.focusWidget() is target
                    assert (grid.currentRow(), grid.currentColumn()) == (1, 1)
                # The inserted read-only inspector remains keyboard navigable;
                # an empty query disables Find but does not trap backward focus.
                QTest.keyClick(page.lookup_result_text, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
                assert app.focusWidget() is page.lookup_input
                QTest.keyClick(page.lookup_input, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
                assert app.focusWidget() is page.btn_edit
                page.lookup_input.setText("first.example")
                page.lookup_input.setFocus()
                QTest.keyClick(page.lookup_input, Qt.Key.Key_Tab)
                assert app.focusWidget() is page.lookup_button
                assert page._lookup_result is None
                grid.setFocus()
                QTest.keyClick(grid, Qt.Key.Key_Down)
                assert grid.currentRow() == 2 and app.focusWidget() is grid
                assert not page.editor_panel.isVisible()
                assert page.editor.toPlainText() == payload and page._raw == payload
                assert all(spy.count() == 0 for spy in spies)
                read.assert_called_once_with("mock-path-no-real-file")
            finally:
                page.close()
                page.deleteLater()
                app.processEvents()
    finally:
        i18n.set_language(old_language)


def _assert_localized_busy_close_dialog(monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMessageBox, QWidget
    from core.i18n import get_language, set_language, t

    class Surface(QWidget):
        def __init__(self):
            super().__init__()
            self._runner = SimpleNamespace(busy=True, cancel=Mock(return_value=True))
            self._pending_kind = "scan"
            self._closing = False
            self._update_check_pending = True
            self.toast = SimpleNamespace(show_message=Mock())
            self._set_status = Mock()
            self.pt = SimpleNamespace(stop=Mock())

    local = get_language()
    yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
    try:
        for language in ("en", "zh"):
            set_language(language)
            window = Surface()
            dialogs = []

            def decline(box):
                dialogs.append(box.windowTitle())
                assert box.windowTitle() == t("msg.exit_title")
                assert box.text() == t("msg.exit_body")
                assert box.standardButtons() == yes | no
                assert box.button(yes).text() == t("msg.exit_cancel_task")
                assert box.button(no).text() == t("msg.exit_keep_running")
                assert box.defaultButton() == box.button(no)
                return box.standardButton(box.defaultButton())

            with monkeypatch.context() as patch:
                patch.setattr(QMessageBox, "exec", decline)
                event = QCloseEvent()
                MainWindow.closeEvent(window, event)
                assert not event.isAccepted() and not window._closing
                assert window.isEnabled() and window._update_check_pending
                assert len(dialogs) == 1
                for kind in ("repair", "rollback", "hosts_save", "backup", "dryrun"):
                    window._pending_kind = kind
                    event = QCloseEvent()
                    MainWindow.closeEvent(window, event)
                    assert not event.isAccepted()
                    window.toast.show_message.assert_called_with(t("msg.exit_guarded_wait"))
                assert len(dialogs) == 1
                window._runner.cancel.assert_not_called()
                window.pt.stop.assert_not_called()
                window._set_status.assert_not_called()

                window._pending_kind = "scan"
                patch.setattr(QMessageBox, "exec", lambda box: yes)
                event = QCloseEvent()
                MainWindow.closeEvent(window, event)
                assert not event.isAccepted() and window._closing
                assert not window.isEnabled() and not window._update_check_pending
                window._runner.cancel.assert_called_once_with()
                window._set_status.assert_called_once_with(t("msg.exit_wait_status"))
                window.pt.stop.assert_not_called()
            window.deleteLater()
    finally:
        set_language(local)


def test_close_waits_for_real_worker_and_never_restarts_update(app, tmp_path, monkeypatch):
    _assert_localized_busy_close_dialog(monkeypatch)
    _assert_action_buttons_show_keyboard_focus(app)
    for kind in ("repair", "dryrun"):
        path = tmp_path / kind
        path.mkdir()
        with monkeypatch.context() as isolated:
            _assert_dashboard_reopen_keeps_running_repair_plan_locked(app, path, isolated, kind)
    from app.ui import main_window as ui
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ui.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(ui, "write_audit", Mock())
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    prefs = Settings(str(tmp_path / "prefs.json"),
                     {"auto_scan_on_start": False, "allow_network_probe": False})
    state = state_mod.AppState(settings=prefs)
    window = ui.MainWindow(state, settings=prefs)
    _assert_localized_window_accessibility(window)
    started, release = threading.Event(), threading.Event()

    def scan(**kwargs):
        started.set()
        assert release.wait(5)
        return None

    monkeypatch.setattr(state, "run_diagnosis", scan)
    window.show()
    window.start_scan()
    try:
        assert started.wait(5)
        window._update_check_pending = True
        assert not window.close()
        assert window._runner.busy and window.isVisible()
    finally:
        release.set()
        assert window._runner.wait()
        app.processEvents()
    assert not window.isVisible() and not window._runner.busy
    assert not window._update_check_pending and state.report is None
    window.deleteLater()


def _deliver_test_export(window, fmt, decision):
    """Strict synthetic pending owner for downstream renderer/dialog tests."""
    from app.ui.pages.report import ReportExportRequest, ReportPage

    page = window.report_page
    owner = object()
    policy = window.settings.get("report_include_evidence")
    request = ReportExportRequest(owner, window.state.report,
                                  window.state.report_historical, window.settings,
                                  policy, fmt, decision)
    page._export_settings = window.settings
    page._export_owner = owner
    page._pending_export = request
    page.consume_export_request = lambda token: ReportPage.consume_export_request(page, token)
    try:
        MainWindow._export_report(window, request)
        assert page._pending_export is None
    finally:
        page._pending_export = None
        page._export_owner = None


def _assert_export_success_keyboard(app, monkeypatch):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox, QWidget

    from app import report as report_module
    from app.ui import main_window
    from core.models import DiagnosticReport

    report = DiagnosticReport(host="synthetic")
    path = "synthetic-report-path"
    window = QWidget()
    window.state = SimpleNamespace(report=report, report_historical=False)
    window.settings = Settings("synthetic-unused-prefs.json", {})
    window.report_page = SimpleNamespace(refresh_audit=Mock())
    try:
        with monkeypatch.context() as patch:
            exporter = Mock(return_value=path)
            audit = Mock()
            launch = Mock()
            patch.setattr(report_module.ReportExporter, "export", exporter)
            patch.setattr(main_window, "write_audit", audit)
            patch.setattr(main_window.pw, "run_cmd", launch)
            for action in ("escape", "return", "open"):
                observed = []
                for mock in (exporter, audit, launch, window.report_page.refresh_audit):
                    mock.reset_mock()

                def interact():
                    box = app.activeModalWidget()
                    if not isinstance(box, QMessageBox):
                        if box is not None and hasattr(box, "reject"):
                            box.reject()
                        observed.append(False)
                        return
                    try:
                        if action == "open":
                            QTest.mouseClick(box.button(QMessageBox.StandardButton.Open), Qt.MouseButton.LeftButton)
                        else:
                            key = Qt.Key.Key_Escape if action == "escape" else Qt.Key.Key_Return
                            QTest.keyClick(box, key)
                        observed.append(not box.isVisible())
                    finally:
                        if box.isVisible():
                            box.done(0)

                QTimer.singleShot(0, interact)
                _deliver_test_export(window, "json", "include")
                assert observed == [True], f"{action} did not close the export success dialog"
                exporter.assert_called_once_with(report, "json")
                audit.assert_called_once_with(event="export", target="JSON 报告", detail=path, ok=True)
                window.report_page.refresh_audit.assert_called_once_with()
                if action == "open":
                    launch.assert_called_once_with(["explorer", "/select,", path], timeout=5)
                else:
                    launch.assert_not_called()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def _assert_full_export_evidence_confirmation(monkeypatch):
    from dataclasses import replace
    from app.ui.pages import report as report_page
    from core import i18n
    from core.models import DiagnosticReport

    previous_language = i18n.get_language()
    try:
        for language in ("en", "zh"):
            i18n.set_language(language)
            for fmt in ("html", "json", "text"):
                for policy in (False, True, None):
                    for outcome in ("cancel", "save", "omit", "policy", "report", "history",
                                    "historical-save", "settings", "malformed-policy", "malformed-policy-int",
                                    "malformed-policy-null", "malformed-history", "malformed-history-int", "missing-history"):
                        current = [policy]
                        settings = Settings("synthetic-unused-prefs.json", {"report_include_evidence": policy})
                        settings.get = Mock(side_effect=lambda _key: current[0])
                        settings.get_bool = Mock(side_effect=AssertionError("no coercion"))
                        settings.set = Mock()
                        settings.save = Mock()
                        report = DiagnosticReport()
                        historical = outcome == "historical-save"
                        state = SimpleNamespace(report=report, report_historical=historical)
                        request_export = Mock()
                        surface = SimpleNamespace(state=state, _export_settings=settings,
                                                  request_export=request_export, _export_owner=None,
                                                  _pending_export=None)
                        include, omit, cancel = Mock(), Mock(), Mock()
                        dialog = Mock()
                        dialog.addButton.side_effect = [include, omit, cancel] if policy is True else [omit, cancel]
                        box = Mock(return_value=dialog)
                        box.Icon = SimpleNamespace(Warning=1)
                        box.ButtonRole = SimpleNamespace(AcceptRole=2, RejectRole=3)

                        def finish():
                            request_export.emit.assert_not_called()
                            dialog.setDefaultButton.assert_called_once_with(cancel)
                            dialog.setEscapeButton.assert_called_once_with(cancel)
                            assert surface._export_owner is not None
                            report_page.ReportPage._confirm_full_export(surface, fmt)
                            box.assert_called_once_with(surface)
                            if outcome == "policy":
                                current[0] = not policy
                            elif outcome == "report":
                                state.report = DiagnosticReport()
                            elif outcome == "history":
                                state.report_historical = not historical
                            elif outcome == "settings":
                                surface._export_settings = Settings("synthetic-unused-prefs.json", {"report_include_evidence": policy})
                            elif outcome in ("malformed-policy", "malformed-policy-int", "malformed-policy-null"):
                                current[0] = {"malformed-policy":"false", "malformed-policy-int":1, "malformed-policy-null":None}[outcome]
                            elif outcome in ("malformed-history", "malformed-history-int"):
                                state.report_historical = None if outcome == "malformed-history" else 0
                            elif outcome == "missing-history":
                                del state.report_historical

                        seen = []

                        def consume(request):
                            assert report_page.valid_export_request(request)
                            assert request is surface._pending_export and request.owner is surface._export_owner
                            assert request.report is report and request.settings is settings
                            assert request.historical is historical and request.policy is policy
                            assert request.fmt == fmt
                            assert not report_page.ReportPage.consume_export_request(surface, replace(request))
                            assert surface._pending_export is request
                            assert report_page.ReportPage.consume_export_request(surface, request)
                            assert surface._pending_export is None and surface._export_owner is request.owner
                            report_page.ReportPage._confirm_full_export(surface, fmt)
                            box.assert_called_once_with(surface)
                            assert not report_page.ReportPage.consume_export_request(surface, request)
                            seen.append(request.decision)

                        request_export.emit.side_effect = consume
                        dialog.exec.side_effect = finish
                        chosen = "omit" if policy is not True or outcome == "omit" else "include"
                        dialog.clickedButton.return_value = cancel if outcome == "cancel" else (omit if chosen == "omit" else include)
                        with monkeypatch.context() as isolated:
                            isolated.setattr(report_page, "QMessageBox", box)
                            clipboard = Mock(side_effect=AssertionError("unexpected clipboard access"))
                            isolated.setattr(report_page, "QApplication", SimpleNamespace(clipboard=clipboard))
                            report_page.ReportPage._confirm_full_export(surface, fmt)
                            clipboard.assert_not_called()

                        assert surface._export_owner is None and surface._pending_export is None
                        settings.get_bool.assert_not_called()
                        settings.set.assert_not_called()
                        settings.save.assert_not_called()
                        if policy is None:
                            box.assert_not_called()
                            request_export.emit.assert_not_called()
                            box.information.assert_called_once_with(surface, i18n.t("report.export_title"),
                                                                     i18n.t("report.export_confirm.evidence_invalid"))
                            continue
                        expected = i18n.t("report.export_confirm.message")
                        settings.get.assert_any_call("report_include_evidence")
                        evidence_key = "evidence_on" if policy else "evidence_off"
                        expected += "\n\n" + i18n.t(f"report.export_confirm.{evidence_key}")
                        if historical:
                            expected += "\n\n" + i18n.t("report.export_confirm.historical")
                            if fmt == "json":
                                expected += "\n\n" + i18n.t("report.export_confirm.historical_json")
                        dialog.setText.assert_called_once_with(expected)
                        omit.setAutoDefault.assert_called_once_with(False)
                        if policy:
                            include.setAutoDefault.assert_called_once_with(False)
                        else:
                            include.setAutoDefault.assert_not_called()
                            assert all(call.args[0] != i18n.t("report.export_confirm.save")
                                       for call in dialog.addButton.call_args_list)
                        if outcome in ("save", "omit", "historical-save"):
                            request_export.emit.assert_called_once()
                            assert seen == [chosen]
                            box.information.assert_not_called()
                        else:
                            request_export.emit.assert_not_called()
                            if outcome in ("policy", "settings", "malformed-policy", "malformed-policy-int", "malformed-policy-null",
                                           "report", "history", "malformed-history", "malformed-history-int", "missing-history"):
                                key = ("report.export_confirm.evidence_changed" if outcome in ("policy", "settings", "malformed-policy", "malformed-policy-int", "malformed-policy-null")
                                       else "report.export_confirm.changed")
                                box.information.assert_called_once_with(surface, i18n.t("report.export_title"), i18n.t(key))
                            else:
                                box.information.assert_not_called()
    finally:
        i18n.set_language(previous_language)


def test_full_report_export_respects_raw_evidence_setting(app, monkeypatch, subtests, tmp_path):
    import html
    import re
    from xml.etree import ElementTree as ET

    from PySide6.QtWidgets import QMessageBox

    from app import report as export_module
    from app.ui import main_window
    from core import i18n
    from core.models import DiagnosticReport, Metric

    _assert_export_success_keyboard(app, monkeypatch)
    _assert_full_export_evidence_confirmation(monkeypatch)

    marker = "SYNTHETIC-RAW-EVIDENCE"
    report = DiagnosticReport(host="SYNTHETIC-HOST", results=[
        CheckResult(check_id="lab", title="Lab", category="Fixture", severity=Severity.WARN,
                    summary="SYNTHETIC-SUMMARY", detail="SYNTHETIC-DETAIL",
                    metrics=[Metric("Metric & units", "SYNTHETIC-METRIC", note="Written as < units"),
                             Metric("Other metric", "2", ok=False)],
                    evidence={"command": {"stdout": [marker]}}),
    ])
    original = report.to_dict()
    original_result = report.results[0]
    original_evidence = original_result.evidence
    atomic_write = Mock()
    success_box = Mock()
    success_box.exec.return_value = QMessageBox.StandardButton.Ok
    message_box = Mock(return_value=success_box)
    message_box.StandardButton = QMessageBox.StandardButton
    monkeypatch.setattr(main_window, "QMessageBox", message_box)
    monkeypatch.setattr(main_window, "write_audit", Mock())
    monkeypatch.setattr(export_module.ReportExporter, "_resolve",
                        lambda self, ext, path: f"synthetic.{ext}")
    backup_marker = "SYNTHETIC-PROFILE-PATH"
    backup_dir = tmp_path / backup_marker / "fixture-account" / "Backups"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr(export_module.ReportExporter, "backup_dir", str(backup_dir))
    monkeypatch.setattr(export_module.pw, "atomic_write", atomic_write)

    previous_language = i18n.get_language()
    try:
        for lang, backup_page in (("en", "Backups & Rollback"), ("zh", "备份与回滚")):
            i18n.set_language(lang)
            assert i18n.t("nav.backup") == backup_page
            for label, data, include in (
                ("default", {}, True), ("opt-out", {"report_include_evidence": False}, False),
                ("one-time-omit", {"report_include_evidence": True}, False),
                ("opt-in", {"report_include_evidence": True}, True),
            ):
                settings = Settings("synthetic-settings-not-written.json", data)
                window = SimpleNamespace(settings=settings, state=SimpleNamespace(report=report, report_historical=False),
                                         report_page=SimpleNamespace(refresh_audit=Mock()))
                decision = "include" if include else "omit"
                original_policy = settings.get("report_include_evidence")
                for fmt in ("html", "json", "text"):
                    with subtests.test(preference=label, format=fmt, language=lang):
                        atomic_write.reset_mock()
                        _deliver_test_export(window, fmt, decision)
                        assert settings.get("report_include_evidence") is original_policy
                        atomic_write.assert_called_once()
                        _, body = atomic_write.call_args.args
                        assert backup_marker not in body and "fixture-account" not in body
                        assert (marker in body) is include
                        for expected in ("SYNTHETIC-HOST", "SYNTHETIC-SUMMARY",
                                         "SYNTHETIC-DETAIL", "SYNTHETIC-METRIC"):
                            assert expected in body
                        if fmt != "json":
                            hint = i18n.t("report.backups_in_app", page=backup_page)
                            assert hint in (html.unescape(body) if fmt == "html" else body)
                            assert backup_page in hint
                        if fmt == "html":
                            match = re.search(r'<table class="kv">.*?</table>', body, re.DOTALL)
                            assert match is not None
                            table = ET.fromstring(match.group())
                            columns = table.findall("./thead/tr/th")
                            assert [c.get("scope") for c in columns] == ["col", "col", "col"]
                            rows = table.findall("./tbody/tr")
                            assert len(rows) == 2
                            for row, metric in zip(rows, report.results[0].metrics):
                                label, value, note = row
                                assert (label.tag, label.get("scope"), label.text) == (
                                    "th", "row", metric.name)
                                assert len(label) == 0  # Metric names remain plain escaped text.
                                assert (value.tag, value.text) == ("td", metric.value)
                                assert (note.tag, note.text or "") == ("td", metric.note)
                        if fmt == "json":
                            expected = (original if include else
                                        original | {"results": [original["results"][0] | {"evidence": {}}]})
                            assert json.loads(body) == expected
                        assert window.state.report is report and report.to_dict() == original
                        assert report.results[0] is original_result and original_result.evidence is original_evidence
                        notice = i18n.t("report.export.historical_notice")
                        assert notice not in body
                        window.state.report_historical = True
                        try:
                            atomic_write.reset_mock()
                            _deliver_test_export(window, fmt, decision)
                            assert settings.get("report_include_evidence") is original_policy
                            atomic_write.assert_called_once()
                            historical_body = atomic_write.call_args.args[1]
                            if fmt == "json":
                                assert historical_body == body
                            else:
                                assert notice in html.unescape(historical_body)
                                assert (marker in historical_body) is include
                            assert window.state.report is report and report.to_dict() == original
                            assert report.results[0] is original_result and original_result.evidence is original_evidence
                        finally:
                            window.state.report_historical = False
    finally:
        i18n.set_language(previous_language)


def _assert_audit_window_count(page, monkeypatch):
    from app.ui.pages import report as report_page
    from core.i18n import get_language, set_language, t

    entries = [{"event": "rollback", "target": "Synthetic older rollback"}]
    entries.extend({"event": "scan", "target": f"Synthetic scan {index}"} for index in range(298))

    def latest_records(limit):
        assert limit == 300
        return list(reversed(entries))[:limit]

    previous = get_language()
    reader = Mock(side_effect=latest_records)
    with monkeypatch.context() as isolated:
        isolated.setattr(report_page, "read_audit", reader)
        try:
            for language in ("en", "zh"):
                set_language(language)
                page.filter.setCurrentIndex(2)  # Rollbacks
                page.refresh_audit()
                assert page.table.rowCount() == 1 and page.audit_count.text() == t("report.count", n=1)

                entries.append({"event": "scan", "target": "Synthetic record 300"})
                page.refresh_audit()
                assert page.table.rowCount() == 1
                assert page.audit_count.text() == t("report.count_recent", n=1, limit=300)

                entries.append({"event": "scan", "target": "Synthetic record 301"})
                page.refresh_audit()
                assert page.table.rowCount() == 0
                assert page.audit_count.text() == t("report.count_recent", n=0, limit=300)
                page.filter.setCurrentIndex(0)  # All events in the retained window
                assert page.table.rowCount() == 300
                assert page.audit_count.text() == t("report.count_recent", n=300, limit=300)

                reader.side_effect = OSError("Synthetic audit read failure")
                page.refresh_audit()
                assert page.table.rowCount() == 300
                assert page.audit_count.text() == t("report.audit_refresh_failed_cached")
                reader.side_effect = latest_records
                entries.pop()
                entries.pop()
        finally:
            set_language(previous)
            reader.side_effect = lambda _limit: []
            page.filter.setCurrentIndex(0)
            page.refresh_audit()


def test_feedback_preview_copies_only_after_click(app, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton
    from app.ui.pages import report as report_page
    from core.branding import VERSION
    from core.i18n import get_language, set_language, t
    from core.models import DiagnosticReport

    monkeypatch.setattr(report_page, "read_audit", lambda count: [])
    state = SimpleNamespace(report=None, report_changed=Mock())
    page = report_page.ReportPage(state)
    _assert_audit_window_count(page, monkeypatch)
    assert not page.feedback_button.isEnabled()
    clipboard = SimpleNamespace(text=lambda: clipboard.value, value="test sentinel")
    clipboard.setText = lambda value: setattr(clipboard, "value", value)
    monkeypatch.setattr(report_page, "QApplication", SimpleNamespace(clipboard=lambda: clipboard))
    private = "synthetic-private.local"
    state.report = DiagnosticReport(
        host=private,
        results=[CheckResult("proxy", private, private, Severity.WARN, detail=private)],
    )
    page.on_report(state.report)
    assert page.feedback_button.isEnabled()
    previous_lang = get_language()
    expected = f"LanPulse {VERSION}\nCheck status:\n- proxy: warn"
    page.show()
    original_exec = QDialog.exec
    try:
        for language, snapshot, warning, field_name in (
            ("en", "This preview is a snapshot and does not update while open.",
             "These results are from a previous checkup and may not reflect the current network.",
             "Feedback summary text"),
            ("zh", "此预览为快照，打开后不会刷新。",
             "这些结果来自上一轮体检，可能不反映当前网络状况。", "反馈摘要文本"),
        ):
            set_language(language)
            for historical in (False, True):
                state.report_historical = historical
                captured = []

                def dismiss_preview(dialog):
                    try:
                        hint = dialog.findChild(QLabel)
                        preview = dialog.findChild(QPlainTextEdit)
                        name = QAccessible.queryAccessibleInterface(preview).text(QAccessible.Text.Name)
                        state.report_historical = not historical
                        captured.append((hint.text(), name, preview.toPlainText(), preview.isReadOnly()))
                    finally:
                        dialog.reject()

                def timed_exec(dialog):
                    QTimer.singleShot(0, lambda: dismiss_preview(dialog))
                    return original_exec(dialog)

                with monkeypatch.context() as real_dialog:
                    real_dialog.setattr(QDialog, "exec", timed_exec)
                    page.feedback_button.click()
                assert captured == [(
                    t("report.feedback.hint") + "\n\n" + snapshot + ("\n\n" + warning if historical else ""),
                    field_name, expected, True,
                )]
                assert clipboard.text() == "test sentinel"
    finally:
        page.close()
        set_language(previous_lang)
        state.report_historical = False

    previews = []

    def fake_exec(dialog):
        assert clipboard.text() == "test sentinel"
        preview = dialog.findChild(QPlainTextEdit)
        assert preview.isReadOnly()
        assert private not in preview.toPlainText()
        assert "- proxy: warn" in preview.toPlainText()
        if previews:
            copy = next(b for b in dialog.findChildren(QPushButton)
                        if b.text() == t("report.feedback.copy"))
            copy.click()
        previews.append(preview.toPlainText())
        return 0

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    try:
        page.feedback_button.click()
        assert clipboard.text() == "test sentinel"
        page.feedback_button.click()
        assert clipboard.text() == previews[1]
    finally:
        page.close()


def _assert_localized_window_accessibility(window):
    from PySide6.QtGui import QAccessible, QTextDocument

    from app.ui.pages.diagnose import DiagnosePage
    from core import i18n
    from core.models import DiagnosticReport, Metric

    fixture = CheckResult(check_id="synthetic", title="Synthetic", category="Fixture", metrics=[
        Metric("metric.link_speed", "expected <fixture>", "expected & note", ok=True),
        Metric("metric.link_speed", "attention <fixture>", "attention & note", ok=False),
        Metric("metric.link_speed", "neutral <fixture>", "neutral & note", ok=None),
    ])

    report = DiagnosticReport(results=[
        CheckResult("warn-a", "Synthetic warning", "Fixture", severity=Severity.WARN),
        CheckResult("warn-b", "Synthetic warning", "Fixture", severity=Severity.WARN),
        CheckResult("skip", "Synthetic skip", "Fixture", severity=Severity.SKIP),
        CheckResult("failed", "Synthetic failure", "Fixture", severity=Severity.SKIP, error="synthetic"),
    ])
    state = SimpleNamespace(report=report, report_historical=False, report_changed=Mock())
    diagnose = DiagnosePage(state)
    assert diagnose._report is state.report is report

    def name(widget):
        interface = QAccessible.queryAccessibleInterface(widget)
        assert interface is not None
        return interface.text(QAccessible.Text.Name)

    def check(scenario, settings, dismiss, results, details, expected_hint, attention_hint):
        for button, (glyph, key) in zip(window._nav_buttons, window._nav_specs):
            label = i18n.t(key)
            assert name(button) == label
            assert button.text() == f"{glyph}   {label}"
        assert name(window._nav_buttons[0]) == scenario
        assert name(window.btn_settings) == settings
        assert window.btn_settings.text() == f"⚙   {settings}"
        assert name(window.btn_update_dismiss) == dismiss
        assert window.btn_update_dismiss.text() == "✕"
        assert name(window.diagnose_page.table) == results
        assert name(window.diagnose_page.detail_view) == details
        diagnose.retranslate()
        assert diagnose.summary_chips.count() == 6
        for index, (status, count) in enumerate((("warn", 2), ("skip", 1), ("failed", 1))):
            badge = diagnose.summary_chips.itemAt(2 * index).widget()
            label = diagnose.summary_chips.itemAt(2 * index + 1).widget()
            expected = i18n.t("page.diagnose.chip_tip", label=i18n.t(f"sev.{status}"), n=count)
            assert badge.toolTip() == expected
            assert label.text() == f"×{count}"
            assert name(label) == expected
        document = QTextDocument()
        markup = window.diagnose_page._render_html(fixture)
        assert "<fixture>" not in markup and "&lt;fixture&gt;" in markup
        assert "&amp; note" in markup
        document.setHtml(markup)
        plain = " ".join(document.toPlainText().split())
        assert f"expected <fixture> ({expected_hint}) expected & note" in plain
        assert f"attention <fixture> ({attention_hint}) attention & note" in plain
        assert "neutral <fixture> neutral & note" in plain
        assert plain.count(expected_hint) == plain.count(attention_hint) == 1

    assert name(window.diagnose_page.table) == i18n.t("diagnose.accessible.results")
    assert name(window.diagnose_page.detail_view) == i18n.t("diagnose.accessible.details")

    previous_language = i18n.get_language()
    try:
        window._on_language_changed("en")
        check("Scenarios", "Settings", "Dismiss update notice",
              "Diagnostic results", "Selected diagnostic details", "As expected", "Needs attention")
        window._on_language_changed("zh")
        check("场景", "设置", "关闭更新提示", "诊断结果", "所选检测项详情", "符合预期", "需留意")
        window.update_bar.show()
        assert not window.update_bar.isHidden()
        window.btn_update_dismiss.click()
        assert window.update_bar.isHidden()
    finally:
        diagnose.close()
        diagnose.deleteLater()
        i18n.set_language(previous_language)
        window.retranslate()


def _assert_dashboard_reopen_keeps_running_repair_plan_locked(app, tmp_path, monkeypatch, kind):
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ui_main.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(ui_main.MainWindow, "_maybe_check_updates", lambda self: None)
    prefs = Settings(str(tmp_path / "prefs.json"), {"auto_scan_on_start": False})
    state = state_mod.AppState(settings=prefs)
    window = MainWindow(state, settings=prefs)
    state.report = object()
    suggested = Mock(return_value=(["firewall.ensure_enabled", "tcp.autotuning"], {}))
    monkeypatch.setattr(window, "_suggested_with_params", suggested)
    runner = SimpleNamespace(busy=False, run=Mock())
    window._runner = runner
    requested = Mock()
    page = window.repair_page
    page.request_execute.connect(requested)
    try:
        window.switch_page(window.PAGE_OVERVIEW)
        button = window.dashboard.btn_fix
        button.setEnabled(True)
        button.click()
        assert window.stack.currentWidget() is page
        suggested.assert_called_once_with()
        rows = tuple(page._rows.values())
        assert len(rows) == 2
        rows[0].check.setChecked(False)
        assert page.selected_ids() == ["tcp.autotuning"]

        runner.busy = True
        window._pending_kind = kind
        page.set_running(True, "synthetic progress")
        page.set_progress(1, 2, "synthetic halfway")
        window._nav_buttons[window.PAGE_OVERVIEW].click()
        assert window.stack.currentWidget() is window.dashboard
        button.click()

        assert window.stack.currentWidget() is page
        assert tuple(page._rows.values()) == rows
        assert page.selected_ids() == ["tcp.autotuning"]
        assert page.progress.value() == 50 and page.phase_label.text() == "synthetic halfway"
        assert not page.btn_run.isEnabled() and not page.btn_dry.isEnabled()
        assert all(not row.check.isEnabled() for row in rows)
        suggested.assert_called_once_with()
        requested.assert_not_called()
        runner.run.assert_not_called()

        runner.busy = False
        window._pending_kind = ""
        page.set_running(False)
        assert page.btn_run.isEnabled() and page.btn_dry.isEnabled()
        window._nav_buttons[window.PAGE_OVERVIEW].click()
        button.click()
        assert suggested.call_count == 2
        assert tuple(page._rows.values()) != rows
    finally:
        window.deleteLater()
