"""Synthetic repair-guidance regressions. No actual connections or registry writes."""
from types import SimpleNamespace
from unittest.mock import Mock
import socket

import pytest

from core.checks import proxy_check as proxy
from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import analyze, suggested_repair_actions, Confidence
from core.i18n import get_language, set_language, t
from core.repair import proxy_actions as actions
from app import i18n_en, i18n_zh


@pytest.fixture
def isolated(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("real socket forbidden"))
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(proxy, "_read_registry", Mock(side_effect=AssertionError("registry forbidden")))
    monkeypatch.setattr(proxy, "_winhttp_proxy", Mock(side_effect=AssertionError("WinHTTP forbidden")))
    monkeypatch.setattr(proxy, "_check_pac", Mock(side_effect=AssertionError("actual PAC probe forbidden")))
    yield forbidden
    forbidden.assert_not_called()


def check(monkeypatch, *, server="", enable=1, pac="", pac_result=None, probes=True,
          winhttp="", alive=()):
    monkeypatch.setattr(proxy, "_read_registry", Mock(return_value=proxy.ProxySettings(
        enable=enable, server=server, auto_config_url=pac)))
    monkeypatch.setattr(proxy, "_winhttp_proxy", Mock(return_value=winhttp))
    check_pac = Mock(return_value=(pac_result, "synthetic"))
    monkeypatch.setattr(proxy, "_check_pac", check_pac)
    connect = Mock(side_effect=lambda host, port: (host, port) in alive)
    monkeypatch.setattr(proxy, "_port_listening", connect)
    result = proxy.ProxyCheck().run(SimpleNamespace(allow_probe=probes))
    return result, connect, check_pac


@pytest.mark.parametrize(("pac_result", "winhttp"), [
    (None, None), (None, ""), (None, "proxy.invalid:80"),
    (False, None), (False, ""), (False, "proxy.invalid:80"),
    (True, None), (True, ""), (True, "proxy.invalid:80"),
])
def test_mixed_config_does_not_auto_repair(monkeypatch, isolated, pac_result, winhttp):
    result, connect, check_pac = check(monkeypatch,
        server="http=127.0.0.1:8000;https=[::1]:8001;ftp=proxy.invalid:80",
        pac="https://proxy.invalid/config.pac", pac_result=pac_result, winhttp=winhttp,
        alive=[("::1", 8001)])
    assert result.severity is Severity.WARN
    assert result.evidence["local_dead"] == [("127.0.0.1", 8000)]
    assert result.evidence["local_alive"] == [("::1", 8001)]
    assert result.evidence["remote"] == [("proxy.invalid", 80)]
    assert result.evidence["pac_reachable"] is pac_result
    assert connect.call_count == 2 and check_pac.call_count == 1
    report = DiagnosticReport(results=[result])
    assert report.score == 82
    root, = analyze(report.results).root_causes
    assert root.confidence == Confidence.MEDIUM and root.excluded == []
    assert root.evidence and "127.0.0.1:8000" in root.evidence[0]
    assert result.action_ids == root.action_ids == suggested_repair_actions(report) == []


@pytest.mark.parametrize("server,enable,pac,probes,expected", [
    ("127.0.0.1:7890", 1, "", True, Severity.WARN),
    ("", 1, "", False, Severity.WARN),
    ("http=", 1, "", True, Severity.INFO),
    (" ; ", 1, "", True, Severity.INFO),
    ("127.foo:80", 1, "", True, Severity.INFO),
    ("127.0.0.1:65536", 1, "", True, Severity.INFO),
    ("127.0.0.1:0", 1, "", True, Severity.INFO),
    ("localhost:8080", 1, "", True, Severity.INFO),
    ("[::ffff:127.0.0.1]:8080", 1, "", True, Severity.INFO),
    ("0.0.0.0:8080", 1, "", True, Severity.INFO),
    ("127.0.0.1:7890", 2, "", True, Severity.INFO),
    ("127.0.0.1:7890", 1, "", False, Severity.OK),
    ("", 1, "https://proxy.invalid/pac", True, Severity.OK),
])
def test_narrow_warning_only_for_observation(monkeypatch, isolated, server, enable, pac, probes, expected):
    result, connect, _ = check(monkeypatch, server=server, enable=enable, pac=pac, probes=probes)
    assert result.severity is expected
    assert result.evidence["proxy_server"] == server
    assert result.action_ids == []
    if server == "127.0.0.1:7890" and enable == 1 and probes:
        connect.assert_called_once_with("127.0.0.1", 7890)
    else:
        connect.assert_not_called()
    if server == "127.0.0.1:7890" and enable == 1 and not probes:
        metric, = [m for m in result.metrics if m.name == t("metric.local_proxy", host="127.0.0.1", port=7890)]
        assert metric.value == t("status.not_run") and metric.ok is None
    causes = analyze([result]).root_causes
    assert bool(causes) is (expected is Severity.WARN)


@pytest.mark.parametrize("bad_name", ["none", "empty", "tuple", "bool", "hostname",
                                      "port", "string_port", "mixed", "remote"])
def test_legacy_malformed_evidence_no_root_or_action(bad_name):
    bad = {
        "none": None, "empty": "", "tuple": (), "bool": [("127.0.0.1", True)],
        "hostname": [("127.foo", 80)], "port": [("127.0.0.1", 99999)],
        "string_port": [("::1", "80")], "mixed": [["127.0.0.1", 80], "bad"],
        "remote": [("8.8.8.8", 80)],
    }[bad_name]
    result = CheckResult("proxy", "", "", Severity.CRITICAL, "legacy false certainty",
                         evidence={"proxy_enable": 1, "local_dead": bad},
                         action_ids=["proxy.reset", "proxy.restore_auto"])
    assert not analyze([result]).root_causes
    assert suggested_repair_actions(DiagnosticReport(results=[result])) == []


def test_failed_and_legacy_aggregate_preservation():
    failed = CheckResult("proxy", "", "", Severity.CRITICAL, "bad",
                         evidence={"proxy_enable": 1,"local_dead":[("127.0.0.1",80)]},
                         error="synthetic", action_ids=["proxy.reset"])
    other = CheckResult("tcp", "", "", Severity.WARN, "real unrelated",
                        action_ids=["proxy.restore_auto", "tcp.autotuning"])
    legacy = CheckResult("proxy", "", "", Severity.CRITICAL, "Every webpage fails",
                         evidence={"proxy_enable": 1,"local_dead":[["::1", 80]]},
                         action_ids=["proxy.reset"])
    assert not analyze([failed]).root_causes
    root, = analyze([legacy]).root_causes
    assert root.action_ids == [] and root.excluded == []
    assert "::1" in root.evidence[0] and "Every webpage fails" not in root.evidence[0]
    assert suggested_repair_actions(DiagnosticReport(results=[failed, other])) == ["tcp.autotuning"]
    assert suggested_repair_actions(DiagnosticReport(results=[legacy, other])) == ["tcp.autotuning"]
    # Compatibility action IDs are retained, but even an explicitly constructed
    # row must not preselect a proxy configuration change.
    from core.action_ids import ACTIONS
    assert not ACTIONS["proxy.reset"].default_selected
    assert not ACTIONS["proxy.restore_auto"].default_selected


def test_bilingual_guidance_and_preview_receipt(monkeypatch, isolated):
    old = get_language()
    monkeypatch.setattr(actions, "read_proxy_scope", lambda: actions.ProxyScope.PER_USER)
    monkeypatch.setattr(actions, "read_proxy_state", Mock(return_value={
        "ProxyEnable": 1, "ProxyServer": "127.0.0.1:80", "ProxyOverride": "synthetic",
    }))
    for name in ("_write_dword", "_delete_value", "notify_proxy_changed"):
        monkeypatch.setattr(actions, name, Mock(side_effect=AssertionError("repair forbidden")))
    try:
        for lang, catalog in (("en",i18n_en.CATALOG),("zh",i18n_zh.CATALOG)):
            set_language(lang)
            result,_,_=check(monkeypatch,server="127.0.0.1:80")
            root,=analyze([result]).root_causes
            text=" ".join(result.advice + [t(root.advice_key),t("repair.nothing_to_fix")])
            if lang=="en":
                assert "work/school" in text and "Manual proxy setup" in text and "No automatic repair" in text
            else:
                assert "单位或学校" in text and "手动代理设置" in text and "未推荐自动修复" in text
            assert "PAC" in text and "VPN" in text
            for key in ("preview.proxy_reset.note","msg.proxy_reset_done","action.proxy.reset.description"):
                assert ("not verified" in catalog[key] or "not guaranteed" in catalog[key]) if lang=="en" else ("未验证" in catalog[key] or "不保证" in catalog[key])
        preview=actions.ProxyResetAction().preview(None)
        assert "ProxyEnable=0" in preview.after and "ProxyServer 删除" in preview.after
        assert "未验证浏览器路径" in preview.note and "直连" not in preview.after
    finally:
        set_language(old)


def test_offscreen_plan_and_report_no_automatic_proxy_action(monkeypatch, isolated):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import RepairPage
    from app.report import _build_html, _build_text

    class State(QObject):
        report_changed = Signal(object)
        report_historical = False

        def suggested_actions(self):
            return suggested_repair_actions(self.report)

    app = QApplication.instance() or QApplication(["proxy-guidance", "-platform", "offscreen"])
    old = get_language()
    state = State()
    page = RepairPage(state)
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            result, _, _ = check(monkeypatch, server="127.0.0.1:80")
            state.report = DiagnosticReport(results=[result])
            state.report_changed.emit(state.report)
            assert page.selected_ids() == []
            assert not page.btn_run.isEnabled() and not page.btn_dry.isEnabled()
            assert page._empty_plan_hint.text() == t("repair.nothing_to_fix")
            assert state.report.score == 82 and state.report.by_severity()["critical"] == 0
            assert result.advice[0] in _build_text(state.report)
            # HTML must preserve the guidance through escaped output.
            from html import escape
            assert escape(result.advice[0]) in _build_html(state.report)
            set_language("zh" if lang == "en" else "en")
            page.retranslate()
            assert page._empty_plan_hint.text() == t("repair.nothing_to_fix")
            assert page.selected_ids() == []
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        set_language(old)
