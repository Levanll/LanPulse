"""Synthetic route-table candidates are not evidence of IPv4 link failure."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.checks import _netprobe, gateway_check
from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import analyze, Confidence, suggested_repair_actions


def _ctx(first=25, second=75, *, allow_probe=False):
    rows = [f"0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.2 {first}"]
    if second is not None:
        rows.append(f"0.0.0.0 0.0.0.0 198.51.100.1 198.51.100.2 {second}")
    return SimpleNamespace(
        primary=None,
        allow_probe=allow_probe,
        cmd=Mock(return_value=(0, "\n".join(rows))),
        ps_json=Mock(return_value={"observed": True, "rows": []}),
    )


@pytest.mark.parametrize(("first", "second"), [(25, 75), (25, 25)])
def test_two_default_routes_are_neutral(first, second, monkeypatch):
    ping = Mock()
    monkeypatch.setattr(_netprobe, "ping", ping)
    result = gateway_check.GatewayCheck().run(_ctx(first, second))
    assert result.severity is Severity.OK
    assert result.evidence["gateway"] == "192.0.2.1"
    assert DiagnosticReport(results=[result]).score == 100
    assert not result.advice and not result.action_ids
    assert result.summary_key == "check.gateway.summary_ok_extra"
    metric = next(m for m in result.metrics if m.name == "metric.multi_gateway")
    assert (metric.value, metric.ok) == ("2", None)
    ping.assert_not_called()


def test_two_default_routes_keep_independent_high_metric_notice(monkeypatch):
    ping = Mock()
    monkeypatch.setattr(_netprobe, "ping", ping)
    result = gateway_check.GatewayCheck().run(_ctx(115, 120))
    assert result.severity is Severity.INFO
    assert DiagnosticReport(results=[result]).score == 96
    assert len(result.advice) == 1
    ping.assert_not_called()


def test_two_default_routes_keep_measured_loss_and_probe_target(monkeypatch):
    stats = _netprobe.PingStats("198.51.100.1", sent=2, received=1, loss_pct=50, rtt_avg_ms=3)
    ping = Mock(return_value=stats)
    monkeypatch.setattr(_netprobe, "ping", ping)
    result = gateway_check.GatewayCheck().run(_ctx(75, 25, allow_probe=True))
    ping.assert_called_once_with("198.51.100.1", count=2, wait_ms=1000, timeout=6)
    assert result.severity is Severity.WARN
    assert result.evidence["poor_link"] is True
    assert not result.action_ids


def test_gateway_candidates_do_not_unlock_public_dns_suggestion():
    link = CheckResult(check_id="connectivity", title="Link", category="link",
                       severity=Severity.OK, summary="Connected")
    dns = CheckResult(check_id="dns_resolve", title="DNS", category="dns",
                      severity=Severity.WARN, summary="Slow",
                      action_ids=["dns.flush_cache", "dns.set_public"])
    for second, expected_confidence, expects_switch in [
        (None, Confidence.HIGH, False), (75, Confidence.MEDIUM, False),
    ]:
        gateway = gateway_check.GatewayCheck().run(_ctx(second=second))
        report = DiagnosticReport(results=[link, gateway, dns])
        assert ("dns.set_public" in suggested_repair_actions(report)) is expects_switch
        cause = next(c for c in analyze(report.results).root_causes if c.rule_id == "dns_slow")
        assert cause.confidence is expected_confidence
        assert ("dns.set_public" in cause.action_ids) is expects_switch
