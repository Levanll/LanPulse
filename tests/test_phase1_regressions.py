"""Phase 1 (v1.3.3 紧急止血) 回归测试。

覆盖本轮修复的硬约束与关键链路（全本地 mock / tmp_path，不联网、不改系统）：
  1. RepairEngine.execute(): apply() 返回 FAILED 时不得走 verify()、必须记 fail
  2. repair_summary_lines(): aborted=True 时不得报“执行完成：成功 0 项”
  3. 暂停的协议栈重置必须在创建备份会话前拒绝；独立受支持动作的状态备份失败仍中止整轮
  4. RepairEngine.plan(): dns.restore_dhcp 传 servers=[] 不误杀；dns.set_public 仍拦截 []
  5. allow_probe=False 隐私边界：connectivity / dns_resolve / mtu / proxy 均不得发外网请求
  6. Settings.get_bool("false") / get_int("backup_keep") 与 BackupStore.prune(0) 边界
  7. UI/门禁契约：extract_best_mtu、MainWindow 不再调不存在的 repair_page.refresh()、
     check_site.check() 无 detail 失败也计数、LanPulse.iss 删除日志不反转
"""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.backup import BackupStore  # noqa: E402
from core.checks import _netprobe  # noqa: E402
from core.checks import dns_resolve_check, mtu_check, proxy_check  # noqa: E402
from core.checks.connectivity_check import ConnectivityCheck  # noqa: E402
from core.checks.dns_resolve_check import DnsResolveCheck  # noqa: E402
from core.checks.mtu_check import MtuCheck  # noqa: E402
from core.checks.proxy_check import ProxyCheck  # noqa: E402
from core.models import ActionResult, ActionState, CheckResult, DiagnosticReport, Severity  # noqa: E402
from core.repair import engine as E  # noqa: E402
from core.repair.base import REGISTRY, BaseAction  # noqa: E402
from core.repair.engine import RepairEngine, RepairPlan, RepairReport, repair_summary_lines  # noqa: E402
from core.settings import Settings  # noqa: E402


class _FakeCtx:
    primary = None
    adapters: list = []
    _cache: dict = {}
    allow_probe = False
    elevated = True
    hostname = "EXAMPLE-PC"

    def cmd(self, argv, timeout=15):
        return 1, ""


def test_execute_apply_failed_does_not_verify_or_clear_partial(tmp_path, monkeypatch):
    """apply() 直接返回 FAILED 时必须跳过 verify、计入 fail_count 并保留原 error。"""

    class _FailApplyAction(BaseAction):
        action_id = "test.fail_apply"
        verify_called = False

        def backup(self, store, session, ctx):
            return []

        def apply(self, ctx):
            return ActionResult(
                action_id=self.action_id,
                state=ActionState.FAILED,
                message="netsh 失败",
                error="原始错误码 5",
            )

        def verify(self, ctx):
            _FailApplyAction.verify_called = True
            return True, "误报校验通过"

    monkeypatch.setattr(REGISTRY, "get", lambda aid, p=None: _FailApplyAction())
    eng = RepairEngine(store=BackupStore(root=str(tmp_path / "bk")), dry_run=False)
    rep = eng.execute(RepairPlan(action_ids=["test.fail_apply"]), _FakeCtx())

    assert _FailApplyAction.verify_called is False
    assert rep.partial is True
    assert rep.fail_count == 1
    assert rep.ok_count == 0
    assert rep.results[0].state is ActionState.FAILED
    assert rep.results[0].verified is False
    assert rep.results[0].error == "原始错误码 5"


def test_repair_summary_lines_reports_aborted():
    rep = RepairReport(
        session_id="20261212-000000_aborted",
        aborted=True,
        abort_reason="动作「tcp.reset_stack」备份失败",
    )
    text = "\n".join(repair_summary_lines(rep))
    assert "中止" in text
    assert "备份失败" in text
    assert "执行完成：成功 0 项" not in text


@pytest.mark.parametrize("action_id", ["tcp.reset_stack", "adapter.reset_stack"])
def test_reset_stack_paused_and_independent_state_backup_failure_aborts_without_apply(tmp_path, monkeypatch, action_id):
    """Paused stack never reaches backup; supported firewall state capture failure blocks apply."""
    from unittest.mock import Mock
    from core import i18n, platform_win as pw
    from core.repair import firewall_actions
    profiles = {"domain": "ON", "private": "OFF", "public": "ON"}
    actual_read = Mock(return_value=profiles)
    monkeypatch.setattr(firewall_actions, "read_firewall_profiles", actual_read)
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC")
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    native = Mock(side_effect=AssertionError("no native command"))
    monkeypatch.setattr(pw, "run_cmd", native)
    store = BackupStore(root=str(tmp_path / "bk"))
    begin = Mock(wraps=store.begin)
    monkeypatch.setattr(store, "begin", begin)
    save = Mock(wraps=store.save)
    monkeypatch.setattr(store, "save", save)
    capture = Mock(side_effect=RuntimeError("synthetic state capture failure"))
    monkeypatch.setattr(store, "capture_state", capture)
    monkeypatch.setattr(store, "capture_registry", native)
    stack_apply = Mock(side_effect=AssertionError("paused action cannot apply"))
    active_apply = Mock(side_effect=AssertionError("backup failure cannot apply"))
    monkeypatch.setattr(type(REGISTRY.get(action_id)), "apply", stack_apply)
    monkeypatch.setattr(type(REGISTRY.get("firewall.ensure_enabled")), "apply", active_apply)

    eng = RepairEngine(store=store, dry_run=False)
    rep = eng.execute(RepairPlan(action_ids=[action_id]), _FakeCtx())
    assert rep.aborted is True and rep.abort_reason == i18n.t("repair.stack.paused")
    assert not rep.session_id and rep.results == []
    stack_apply.assert_not_called()
    begin.assert_not_called()
    save.assert_not_called()
    capture.assert_not_called()
    assert not list((tmp_path / "bk").glob("*/manifest.json"))

    # Exercise the real active firewall backup implementation under a failed
    # capture, not a fake success or registry_missing fall-through.
    ctx = _FakeCtx()
    ctx.primary = SimpleNamespace(name="Synthetic", interface_guid="{12345678-1234-1234-1234-123456789abc}", is_virtual=False)
    rep = eng.execute(RepairPlan(action_ids=["firewall.ensure_enabled"]), ctx)
    begin.assert_called_once()
    capture.assert_called_once()
    assert capture.call_args.kwargs["key"] == "firewall:profiles"
    assert capture.call_args.kwargs["kind"] == "firewall"
    assert capture.call_args.kwargs["payload"] == {"profiles": profiles}
    actual_read.assert_called_once()
    active_apply.assert_not_called()
    stack_apply.assert_not_called()
    assert rep.aborted is True and "备份失败" in rep.abort_reason
    assert "synthetic state capture failure" in rep.abort_reason
    assert rep.results == [] and rep.session_id
    session = capture.call_args.args[0]
    assert session.session_id == rep.session_id and session.path == rep.session_path
    assert session.items == [] and Path(session.path).is_dir()
    # begin() creates directories only; the failed export must not produce
    # a manifest that would imply a captured registry snapshot.
    assert not Path(session.manifest_path).exists()
    save.assert_not_called()
    native.assert_not_called()


def test_plan_allows_restore_dhcp_with_empty_servers_and_keeps_set_public_guard(tmp_path):
    eng = RepairEngine(store=BackupStore(str(tmp_path)), dry_run=True)
    ctx = _FakeCtx()

    plan_none = eng.plan(["dns.restore_dhcp"], ctx, servers=None)
    assert "dns.restore_dhcp" in plan_none.action_ids

    plan_empty = eng.plan(["dns.restore_dhcp"], ctx, servers=[])
    assert "dns.restore_dhcp" in plan_empty.action_ids

    with pytest.raises(ValueError, match="servers 不能为空"):
        eng.plan(["dns.set_public"], ctx, servers=[])

    plan_mtu = eng.plan([("mtu.optimize", {"target_mtu": 1440})], ctx)
    assert plan_mtu.action_ids == []
    assert plan_mtu.skipped_action_ids == ["mtu.optimize"]
    assert plan_mtu.params == {}
    from core.i18n import t
    assert t("repair.mtu.persistent_baseline_unavailable") in plan_mtu.notes[0]


def test_allow_probe_false_blocks_all_four_checks_from_network(monkeypatch):
    """allow_probe=False 时 connectivity / dns_resolve / mtu / proxy 均不得发起外网探测。"""
    ctx = _FakeCtx()

    def _forbid(*args, **kwargs):
        raise AssertionError("allow_probe=False 时禁止发起外网探测")

    monkeypatch.setattr(_netprobe, "ping", _forbid)
    monkeypatch.setattr(_netprobe, "tcp_connect", _forbid)
    monkeypatch.setattr(_netprobe, "resolve_timed", _forbid)
    monkeypatch.setattr(dns_resolve_check, "_resolve", _forbid)
    monkeypatch.setattr(mtu_check, "_probe_path_mtu", _forbid)
    monkeypatch.setattr(proxy_check.socket, "create_connection", _forbid)
    monkeypatch.setattr(
        proxy_check,
        "_read_registry",
        lambda: proxy_check.ProxySettings(
            enable=0,
            server="",
            override="",
            auto_config_url="https://example.com/proxy.pac",
        ),
    )
    monkeypatch.setattr(proxy_check, "_winhttp_proxy", lambda _ctx: "")

    r_conn = ConnectivityCheck().run(ctx)
    assert r_conn.severity is Severity.SKIP
    assert r_conn.summary_key == "check.connectivity.summary_skipped"

    r_dns = DnsResolveCheck().run(ctx)
    assert r_dns.severity is Severity.SKIP
    assert r_dns.summary_key == "check.dns_resolve.summary_skipped"

    r_mtu = MtuCheck().run(ctx)
    assert r_mtu.severity is Severity.SKIP
    assert r_mtu.summary_key == "check.mtu.summary_skipped"

    r_proxy = ProxyCheck().run(ctx)
    assert r_proxy.severity is Severity.OK
    assert r_proxy.evidence["pac_reachable"] is None

    from core.checks.gateway_check import GatewayCheck
    ctx.primary = SimpleNamespace(name="LAN", gateway="192.0.2.1")
    ctx.cmd = lambda *a, **kw: (0, "")
    ctx.ps_json = lambda *a, **kw: {"observed": True, "rows": []}
    assert GatewayCheck().run(ctx).evidence["gateway"] == "192.0.2.1"
    monkeypatch.setattr(proxy_check, "_read_registry", lambda: proxy_check.ProxySettings(
        enable=1, server="127.0.0.1:8080", override="", auto_config_url="http://localhost/pac"))
    proxy = ProxyCheck().run(ctx)
    assert proxy.evidence["pac_reachable"] is None
    assert not proxy.evidence["local_dead"]


def test_settings_bool_int_and_backup_prune_boundaries(tmp_path):
    s = Settings(path=str(tmp_path / "settings.json"))
    s.set("allow_network_probe", "false", save=False)
    assert s.get_bool("allow_network_probe") is False

    s.set("check_updates", "0", save=False)
    assert s.get_bool("check_updates") is False

    s.set("check_updates", "TRUE", save=False)
    assert s.get_bool("check_updates") is True

    s.set("backup_keep", 0, save=False)
    assert s.get_int("backup_keep") == 1

    s.set("backup_keep", -5, save=False)
    assert s.get_int("backup_keep") == 1

    s.set("backup_keep", True, save=False)
    assert s.get_int("backup_keep") == 30

    store = BackupStore(root=str(tmp_path / "bk"))
    with pytest.raises(ValueError, match="keep"):
        store.prune(0)
    with pytest.raises(ValueError, match="keep"):
        store.prune(-1)


def test_extract_best_mtu_and_ui_contracts():
    from app.ui.pages.repair import extract_best_mtu

    report = DiagnosticReport(
        results=[
            CheckResult(
                check_id="mtu",
                title="t",
                category="c",
                severity=Severity.WARN,
                summary="s",
                evidence={"measured_mtu": 1460},
            )
        ]
    )
    assert extract_best_mtu(report) == 1460

    bad_report = DiagnosticReport(
        results=[
            CheckResult(
                check_id="mtu",
                title="t",
                category="c",
                severity=Severity.WARN,
                summary="s",
                evidence={"measured_mtu": True},
            )
        ]
    )
    assert extract_best_mtu(bad_report) is None

    # 静态 AST 核对：MainWindow._render_repair_report 不得调用不存在的 repair_page.refresh()，
    # 且 MainWindow 不得再把 dns_page/hosts_page 绑成无确认直连。
    src = (ROOT / "app" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "self.repair_page.refresh()" not in src
    tree = ast.parse(src)
    render_fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "_render_repair_report"
    )
    render_src = ast.get_source_segment(src, render_fn) or ""
    assert "aborted" in render_src
    assert "self.repair_page.set_running(False" in render_src


def test_check_site_counts_failures_without_detail():
    spec = importlib.util.spec_from_file_location("check_site_mod", ROOT / "tools" / "check_site.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    mod.failures = 0
    assert mod.check("missing file", False) is False
    assert mod.failures == 1


def test_inno_setup_remove_logs_logic_not_inverted():
    iss = (ROOT / "installer" / "LanPulse.iss").read_text(encoding="utf-8")
    assert "CustomMessage('RemoveLogsPrompt'), [LogsDir]),\n         mbConfirmation, MB_YESNO, IDNO) = IDYES then" in iss


def test_repair_confirmation_guards_direct_cancel_and_changed_page_plan(monkeypatch):
    from unittest.mock import Mock
    from app.ui import main_window as ui

    window = Mock(elevated=True)
    window._runner.busy = False
    window._execute_ids = ui.MainWindow._execute_ids.__get__(window)
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, "confirm_repair_actions", confirm)
    ui.MainWindow._apply_dns_plan(window, "dhcp", [])
    window._execute_ids(["hosts.restore_default"])
    window.hosts_page.reviewed_cleanup.return_value = ("a" * 64, (2,))
    window._execute_ids(["hosts.clean_bad_lines"])
    assert confirm.call_count == 3
    window._do_execute.assert_not_called()
    _check_repair_checkbox_accessible_names()
    _check_repair_page_confirmation_requires_the_same_plan(monkeypatch)


def _check_repair_checkbox_accessible_names():
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication

    from app.ui.pages.repair import RepairPage
    from core import i18n

    class State(QObject):
        report_changed = Signal(object)
        report_historical = False

    app = QApplication.instance() or QApplication(["repair-checkbox-test", "-platform", "offscreen"])
    state = State()
    page = RepairPage(state)
    ids = ("dns.flush_cache", "tcp.autotuning")
    requests = QSignalSpy(page.request_execute)
    original = i18n.get_language()
    page.resize(1100, 800)
    page.show()
    try:
        for language in ("en", "zh"):
            i18n.set_language(language)
            page.show_actions(list(ids))
            rows = [page._rows[aid] for aid in ids]
            for aid, row in zip(ids, rows):
                accessible = QAccessible.queryAccessibleInterface(row.check)
                assert accessible.role() == QAccessible.Role.CheckBox
                assert accessible.text(QAccessible.Text.Name) == row.title.text() == i18n.t(f"action.{aid}.title")
                assert not row.check.text()
            assert rows[0].title.text() != rows[1].title.text()
            before = [row.check.isChecked() for row in rows]
            rows[0].check.setFocus()
            app.processEvents()
            QTest.keyClick(rows[0].check, Qt.Key.Key_Tab)
            assert app.focusWidget() is rows[1].check
            QTest.keyClick(rows[1].check, Qt.Key.Key_Space)
            assert [row.check.isChecked() for row in rows] == [before[0], not before[1]]
            assert requests.count() == 0
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        i18n.set_language(original)

def _check_repair_page_confirmation_requires_the_same_plan(monkeypatch):
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

    from app.ui.pages.repair import RepairPage
    from core import i18n

    class _State(QObject):
        report_changed = Signal(object)
        report_historical = False

    app = QApplication.instance() or QApplication(["repair-confirmation", "-platform", "offscreen"])
    state = _State()
    page = RepairPage(state)
    spy = QSignalSpy(page.request_execute)  # No connection to any system-changing handler.
    notices = []
    confirms = []
    monkeypatch.setattr(QMessageBox, "information", lambda _parent, title, body: notices.append((title, body)))
    aid = "mtu.optimize"

    def install(mtu=1472):
        page.show_actions([aid], {aid: {"target_mtu": mtu}})
        page._rows[aid].set_selected(True)

    def confirmation(mutate, accept=True):
        def run(ids):
            confirms.append(tuple(ids))
            dialog = QDialog(page)
            def while_open():
                mutate()
                (dialog.accept if accept else dialog.reject)()
            QTimer.singleShot(0, while_open)
            return dialog.exec() == QDialog.DialogCode.Accepted
        monkeypatch.setattr(page, "_confirm", run)

    def toggle_twice():
        for _ in range(2):
            page._rows[aid].check.click()

    def running_roundtrip():
        page.set_running(True)
        page.set_running(False)

    try:
        for index, mutate in enumerate((
            lambda: install(1400),
            lambda: page.show_actions([]),
            toggle_twice,
            lambda: setattr(state, "report_historical", True),
            running_roundtrip,
            lambda: page._row_params[aid].update(target_mtu=1460),
        ), start=1):
            state.report_historical = False
            install()
            confirmation(mutate)
            page.btn_run.click()
            assert spy.count() == 0
            assert len(notices) == index
            assert notices[-1] == (i18n.t("repair.plan_changed_title"), i18n.t("repair.plan_changed"))

        state.report_historical = False
        install()
        confirmation(lambda: install(1400), accept=False)
        page.btn_run.click()
        assert spy.count() == 0 and len(notices) == 6

        install()
        confirmation(lambda: None)
        page.btn_run.click()
        assert spy.count() == 1 and spy.at(0) == [[aid], False, {aid: {"target_mtu": 1472}}]

        before_dry = list(confirms)
        page.btn_dry.click()
        assert confirms == before_dry
        assert spy.count() == 2 and spy.at(1) == [[aid], True, {aid: {"target_mtu": 1472}}]
        page.set_running(True)
        page._emit(False)
        assert spy.count() == 2 and len(notices) == 6
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


def test_elevation_guard_on_cancel_failure_and_success(monkeypatch):
    from unittest.mock import Mock
    from app import sysutil
    from app.ui import main_window as ui

    monkeypatch.setattr(ui, "QMessageBox", Mock())
    for outcome in (False, OSError(), True):
        events = []
        window = Mock()
        window._runner.busy = False
        window._instance_guard.release.side_effect = lambda: events.append("release")
        window._instance_guard.acquire.side_effect = lambda: events.append("acquire") or True
        window.close.side_effect = lambda: events.append("close")

        def launch():
            events.append("launch")
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(sysutil, "relaunch_as_admin", launch)
        ui.MainWindow._elevate(window)
        assert events == ["release", "launch", "close" if outcome is True else "acquire"]


def test_skipped_or_unreadable_rollback_never_audited_as_success(monkeypatch):
    from unittest.mock import Mock
    from app.ui import main_window as ui

    audit = Mock()
    monkeypatch.setattr(ui, "write_audit", audit)
    monkeypatch.setattr(ui, "QMessageBox", Mock())
    skipped = ActionResult(action_id="test", state=ActionState.SKIPPED)
    window = Mock()
    for report in (E.RollbackReport(error="missing"), E.RollbackReport(results=[skipped])):
        ui.MainWindow._render_rollback(window, report)
        assert audit.call_args.kwargs["ok"] is False
    ui.MainWindow._render_repair_report(window, RepairReport(results=[skipped]), False)
    assert audit.call_args.kwargs["ok"] is False
    window.state.mark_report_historical.assert_not_called()
    applied = ActionResult(action_id="test", state=ActionState.APPLIED)
    failed = ActionResult(action_id="test", state=ActionState.FAILED)
    rolled_back = ActionResult(action_id="test", state=ActionState.ROLLED_BACK)
    ui.MainWindow._render_repair_report(window, RepairReport(results=[applied]), True)
    ui.MainWindow._render_repair_report(window, RepairReport(aborted=True, results=[failed]), False)
    window.state.mark_report_historical.assert_not_called()
    for report in (RepairReport(results=[applied]), RepairReport(results=[failed])):
        window.state.mark_report_historical.reset_mock()
        ui.MainWindow._render_repair_report(window, report, False)
        window.state.mark_report_historical.assert_called_once()
    for report in (E.RollbackReport(results=[rolled_back]), E.RollbackReport(results=[failed])):
        window.state.mark_report_historical.reset_mock()
        ui.MainWindow._render_rollback(window, report)
        window.state.mark_report_historical.assert_called_once()

    window.state.mark_report_historical.reset_mock()
    window.backup_page.refresh.side_effect = OSError("synthetic backup list failure")
    with pytest.raises(OSError):
        ui.MainWindow._render_rollback(window, E.RollbackReport(results=[rolled_back]))
    window.state.mark_report_historical.assert_called_once()
    window.state.mark_report_historical.reset_mock()
    window.repair_page.set_running.side_effect = RuntimeError("synthetic display failure")
    with pytest.raises(RuntimeError):
        ui.MainWindow._render_repair_report(window, RepairReport(results=[applied]), False)
    window.state.mark_report_historical.assert_called_once()

    from app.ui import state as ui_state
    from core.models import DiagnosticReport
    monkeypatch.setattr(ui_state, "BackupStore", Mock())
    suggestions = Mock(return_value=["synthetic-repair"])
    monkeypatch.setattr(ui_state, "suggested_repair_actions", suggestions)
    state = ui_state.AppState()
    invalidated = Mock()
    scanned = Mock()
    state.report_invalidated.connect(invalidated)
    state.report_changed.connect(scanned)
    state.mark_report_historical()
    invalidated.assert_not_called()
    ctx = ui_state.DiagnosticContext(elevated=False, hostname="synthetic", os_name="Test", build=0,
                                     allow_probe=False, region_override="auto", timeout_scale=1.0)
    start = ui_state._checkup_scope("full", ctx)
    assert ui_state._completed_scope("full", ctx, start) is None
    # Use synthetic already-cached results. Reading the scope must never detect.
    detection = Mock(side_effect=AssertionError("scope must not probe"))
    from core import region
    monkeypatch.setattr(region, "detect_region", detection)
    monkeypatch.setattr(ctx, "cached_region", Mock(return_value=("tw", {"ignore": "raw evidence"})))
    scope = ui_state._completed_scope("full", ctx, start)
    assert scope == ("full", False, "auto", 1.0, "tw")
    ctx.cached_region.return_value = ("hk", {})
    assert ui_state._completed_scope("full", ctx, start) == ("full", False, "auto", 1.0, "hk")
    ctx.allow_probe = True
    assert ui_state._completed_scope("full", ctx, start) is None
    detection.assert_not_called()
    first = DiagnosticReport(checkup_scope=scope)
    state.set_report(first)
    assert state.checkup_comparison is None
    assert state.suggested_actions() == ["synthetic-repair"]
    state.context = object()
    state.mark_report_historical()
    state.mark_report_historical()
    assert state.report is first and state.report_historical and state.context is None
    assert state.suggested_actions() == []
    invalidated.assert_called_once()
    scanned.assert_called_once_with(first)
    state.set_report(DiagnosticReport(checkup_scope=scope))
    assert not state.report_historical
    assert state.checkup_comparison is not None and state.checkup_comparison.comparable_scope
    assert state.suggested_actions() == ["synthetic-repair"]

    window = Mock()
    window._closing = False
    window._runner.busy = False
    window.state = state
    window._report_scenario = "web"
    ui.MainWindow._rescan_previous_checkup(window)
    window._start_scan_for.assert_not_called()
    state.mark_report_historical()
    window._runner.busy = True
    ui.MainWindow._rescan_previous_checkup(window)
    window._start_scan_for.assert_not_called()
    window._runner.busy = False
    ui.MainWindow._rescan_previous_checkup(window)
    window.switch_page.assert_called_once_with(window.PAGE_OVERVIEW)
    window._start_scan_for.assert_called_once_with("web")
    assert state.report_historical  # The click alone does not validate the old report.

    _assert_repeat_uses_last_published_scenario(ui, monkeypatch)

    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import RepairPage
    from core.i18n import t
    app = QApplication.instance() or QApplication(["historical-rescan-test", "-platform", "offscreen"])
    page = RepairPage(state)
    pressed = Mock()
    page.request_rescan.connect(pressed)
    try:
        assert not page.btn_rescan.isHidden() and page.btn_rescan.isEnabled()
        assert page.btn_rescan.text() == t("btn.scan_again")
        page.set_running(True)
        page.btn_rescan.click()
        pressed.assert_not_called()
        page.set_running(False)
        page.btn_rescan.click()
        pressed.assert_called_once()
        state.set_report(DiagnosticReport())
        assert page.btn_rescan.isHidden() and not page.btn_rescan.isEnabled()
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


def _assert_repeat_uses_last_published_scenario(ui, monkeypatch):
    from types import MethodType, SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setattr(ui, "QMessageBox", Mock())
    for outcome in ("rejected", "cancelled", "failed", "region-discarded"):
        window = Mock()
        window._closing = False
        window._runner.busy = False
        window._scan_context = window._scan_scenario = window._report_scenario = None
        window._pending_kind = ""
        window._pending_scenario = "web"
        region = {"current": "auto"}
        window.settings.get.side_effect = lambda name, default: region["current"]
        window.state.create_context.side_effect = lambda: SimpleNamespace(region_override=region["current"])
        window._start_scan_for = MethodType(ui.MainWindow._start_scan_for, window)
        window.start_scan = MethodType(ui.MainWindow.start_scan, window)
        first = SimpleNamespace(checkup_scope=None)
        def publish(report):
            assert report is first and window._report_scenario == "web"

        window.state.set_report.side_effect = publish
        window._runner.run.return_value = True
        window.start_scan()
        ui.MainWindow._dispatch_task_done(window, first)
        assert window._scan_scenario is None
        window._runner.run.return_value = outcome != "rejected"
        ui.MainWindow._on_scenario_chosen(window, "slow")
        region["current"] = "tw"
        if outcome == "cancelled":
            ui.MainWindow._on_task_cancelled(window)
        elif outcome == "failed":
            ui.MainWindow._dispatch_task_failed(window, "synthetic failure")
        elif outcome == "region-discarded":
            ui.MainWindow._dispatch_task_done(window, object())
        assert window._report_scenario == "web" and window._scan_scenario is None, outcome
        window.state.set_report.assert_called_once_with(first)
        window.state.report_historical = True
        window._runner.run.return_value = True
        ui.MainWindow._rescan_previous_checkup(window)
        assert window.state.scenario_id == "slow" and window._pending_scenario == "slow"
        ui.MainWindow._on_task_cancelled(window)
        window.start_scan()
        calls = [(call.kwargs["scenario_id"], call.kwargs["ctx"].region_override)
                 for call in window._runner.run.call_args_list]
        assert calls == [("web", "auto"), ("slow", "auto"), ("web", "tw"), ("slow", "tw")], outcome
