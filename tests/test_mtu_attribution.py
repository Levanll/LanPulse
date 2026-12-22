"""MTU path samples are not persistent adapter repair prerequisites."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n
from core.action_ids import ACTIONS
from core.checks import mtu_check as mtu, _netprobe
from core.models import CheckResult, DiagnosticReport, Severity
from core.platform_win import AdapterInfo
from core.region import get_profile
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions

ID = "mtu.optimize"
TARGET = "192.0.2.1"


@pytest.mark.parametrize("cfg,measured,severity,key", [
    (1500, 1400, Severity.INFO, "check.mtu.problem.cfg_gt_pmtu"),
    (1400, 1500, Severity.INFO, "check.mtu.problem.cfg_lt_pmtu"),
    (1492, 1500, Severity.OK, "check.mtu.summary_ok"),
    (1500, 1500, Severity.OK, "check.mtu.summary_ok"),
    (1500, 1492, Severity.OK, "check.mtu.summary_ok"),
    (1500, 1480, Severity.INFO, "check.mtu.problem.cfg_gt_pmtu"),
    (9000, 1500, Severity.INFO, ""),
    (9000, 1420, Severity.INFO, "check.mtu.problem.cfg_gt_pmtu"),
])
def test_configured_adapter_and_target_sample_separate(monkeypatch, cfg, measured, severity, key):
    # Heuristic primary differs from a tunnel's MTU. The provider deliberately
    # has no outgoing interface attribution.
    primary = AdapterInfo(name="LAN", status="Up", if_index=1, mtu=cfg, gateway=TARGET)
    vpn = AdapterInfo(name="Synthetic tunnel", status="Up", if_index=2, mtu=1400, is_virtual=True)
    ctx = SimpleNamespace(primary=primary, adapters=[primary, vpn], profile=get_profile("cn"),
                          allow_probe=True, cmd=Mock(side_effect=AssertionError("extra command")))
    probe = Mock(return_value=(measured, TARGET, 9, ""))
    monkeypatch.setattr(mtu, "_probe_path_mtu", probe)
    ping = Mock(side_effect=AssertionError("no real ping"))
    monkeypatch.setattr(_netprobe, "ping", ping)
    result = mtu.MtuCheck().run(ctx)
    probe.assert_called_once()
    ctx.cmd.assert_not_called()
    ping.assert_not_called()
    assert result.severity is severity
    assert result.summary_key == key
    assert not result.action_ids
    assert result.evidence["configured_mtu"] == cfg and result.evidence["target"] == TARGET
    assert result.evidence["attempts"] == 9
    if cfg > 1500 and measured == 1500:
        assert result.evidence["measured_mtu"] is None
        assert result.evidence["skip_reason"] == i18n.t("check.mtu.skip.ceiling")
    else:
        assert result.evidence["measured_mtu"] == measured
        assert result.evidence["payload"] == measured - 28
        assert next(m for m in result.metrics if m.name == "metric.mtu_gap").ok is None
    assert all(m.ok is None for m in result.metrics)
    report = DiagnosticReport(results=[result])
    assert suggested_repair_actions(report) == []
    assert not analyze(report.results).root_causes
    assert report.score == (96 if severity is Severity.INFO else 100)


def test_missing_config_still_only_reports_sample(monkeypatch):
    probe = Mock(return_value=(1420, TARGET, 9, ""))
    monkeypatch.setattr(mtu, "_probe_path_mtu", probe)
    ctx = SimpleNamespace(primary=None, profile=get_profile("cn"), allow_probe=True)
    result = mtu.MtuCheck().run(ctx)
    assert result.severity is Severity.INFO and result.summary_key == "check.mtu.problem.no_cfg"
    assert result.evidence["measured_mtu"] == 1420 and result.evidence["configured_mtu"] == 0
    assert result.action_ids == []


def test_probe_disabled_no_measurement(monkeypatch):
    probe = Mock(side_effect=AssertionError("no probe"))
    monkeypatch.setattr(mtu, "_probe_path_mtu", probe)
    ctx = SimpleNamespace(primary=AdapterInfo(name="LAN", mtu=1500), allow_probe=False)
    result = mtu.MtuCheck().run(ctx)
    assert result.severity is Severity.SKIP and result.evidence["probe_disabled"] is True
    assert result.action_ids == [] and result.evidence["measured_mtu"] is None
    probe.assert_not_called()


@pytest.mark.parametrize("severity", [Severity.WARN, Severity.CRITICAL])
def test_legacy_cause_and_all_check_ids_cannot_suggest_mtu(severity):
    old = CheckResult("mtu", "mtu", "stack", severity=severity,
                      summary="old report with causal claim", action_ids=[ID],
                      evidence={"configured_mtu": 1500, "measured_mtu": 1400, "target": TARGET})
    unrelated = CheckResult("dns_resolve", "dns", "dns", severity=Severity.WARN,
                            action_ids=[ID, "dns.flush_cache"], evidence={"avg_ms": 250, "thresholds": {"normal": 150}})
    report = DiagnosticReport(results=[old, unrelated,
                                       CheckResult("connectivity","network","network",severity=Severity.SKIP),
                                       CheckResult("gateway","gateway","network",severity=Severity.SKIP)])
    assert suggested_repair_actions(report) == ["dns.flush_cache"]
    analysis = analyze(report.results)
    assert "mtu_mismatch" not in [rc.rule_id for rc in analysis.root_causes]
    assert old in analysis.unexplained
    assert all(ID not in rc.action_ids for rc in analysis.root_causes)
    assert analysis.actions() == ["dns.flush_cache"]
    direct = Analysis(root_causes=[RootCause("legacy", "t", "i", "a", action_ids=[ID, "dns.flush_cache"])])
    assert direct.actions() == ["dns.flush_cache"]


def test_bilingual_report_plan_guards_and_engine_compatibility():
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import RepairPage, extract_best_mtu
    from app.ui.main_window import MainWindow
    from core.repair.mtu_actions import MtuOptimizeAction
    from app.ui.i18n_ui import tr_result_summary
    app = QApplication.instance() or QApplication(["mtu-attribution", "-platform", "offscreen"])
    class State(QObject):
        report_changed = Signal(object)
        report_historical = False
        def suggested_actions(self): return [ID, "dns.flush_cache"]
    state = State()
    report = DiagnosticReport(results=[CheckResult("mtu", "mtu", "c", severity=Severity.WARN,
                                                   evidence={"measured_mtu": 1400}, action_ids=[ID])])
    state.report = report
    page = RepairPage(state)
    prior = i18n.get_language()
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.on_report(report)
            assert list(page._rows) == ["dns.flush_cache"] and page._row_params == {}
            fake = SimpleNamespace(state=state)
            assert MainWindow._suggested_with_params(fake) == (["dns.flush_cache"], {})
            result = CheckResult("mtu", "mtu", "stack", severity=Severity.INFO,
                                 summary_key="check.mtu.problem.cfg_gt_pmtu",
                                 summary_args={"cfg": 1500, "pmtu": 1400, "gap": 100})
            assert tr_result_summary(result) == i18n.t(result.summary_key, **result.summary_args)
        assert not ACTIONS[ID].default_selected
        assert MtuOptimizeAction(extract_best_mtu(report)).target_mtu == 1400
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(prior)
        app.processEvents()
