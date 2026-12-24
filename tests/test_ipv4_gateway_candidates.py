"""Synthetic route-table candidates are not evidence of IPv4 link failure."""
from types import SimpleNamespace
from unittest.mock import Mock
import json

import pytest

from app import i18n_en, i18n_zh
from core import i18n
from core.checks import _netprobe, gateway_check
from core.models import CheckResult, DiagnosticReport, Metric, Severity
from core.rootcause import analyze, Confidence, suggested_repair_actions


def _ctx(first=25, second=75, *, allow_probe=False, reverse=False):
    rows = [f"0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.2 {first}"]
    if second is not None:
        rows.append(f"0.0.0.0 0.0.0.0 198.51.100.1 198.51.100.2 {second}")
    if reverse:
        rows.reverse()
    return SimpleNamespace(
        primary=None,
        allow_probe=allow_probe,
        cmd=Mock(return_value=(0, "\n".join(rows))),
        ps_json=Mock(return_value={"observed": True, "rows": []}),
    )


def _assert_candidate_evidence(ctx, result, first, second, *, reverse=False, poor=False):
    candidates = [dict(gateway="192.0.2.1", interface="192.0.2.2", metric=first)]
    if second is not None:
        candidates.append(dict(gateway="198.51.100.1", interface="198.51.100.2", metric=second))
    if reverse:
        candidates.reverse()
    # Stable ties must retain route-print order, not choose a different target.
    candidates.sort(key=lambda row: row["metric"])
    expected = candidates[0]
    raw = ctx.cmd.return_value[1]
    assert result.evidence == {
        "default_routes": candidates,
        "ipv4_default_table_observed": True,
        "ipv4_on_link_count": 0,
        "ipv4_unparsed_default": False,
        "ipv6_default_routes": {"status":"observed","rows":[]},
        "gateway": expected["gateway"],
        "poor_link": poor,
        "route_print_rc": 0,
        "route_print": raw,
    }
    candidate = next(m for m in result.metrics if m.name == "metric.active_gateway")
    assert candidate.value == expected["gateway"] and candidate.ok is None
    assert candidate.note == i18n.t("check.gateway.note.route",metric=expected["metric"],interface=expected["interface"])
    ctx.cmd.assert_called_once_with(("route","print","-4"),timeout=15)
    ctx.ps_json.assert_called_once_with("gateway_ipv6_default_routes",gateway_check._IPV6_DEFAULT_ROUTES_PS,
                                        timeout=gateway_check._IPV6_ROUTE_TIMEOUT)
    return expected


@pytest.mark.parametrize(("first", "second"), [(25, 75), (25, 25)])
def test_two_default_routes_are_neutral(first, second, monkeypatch):
    ping = Mock()
    monkeypatch.setattr(_netprobe, "ping", ping)
    ctx = _ctx(first, second)
    result = gateway_check.GatewayCheck().run(ctx)
    _assert_candidate_evidence(ctx,result,first,second)
    assert result.severity is Severity.OK
    assert result.evidence["gateway"] == "192.0.2.1"
    assert DiagnosticReport(results=[result]).score == 100
    assert not result.advice and not result.action_ids
    assert result.summary_key == "check.gateway.summary_ok_extra"
    metric = next(m for m in result.metrics if m.name == "metric.multi_gateway")
    assert (metric.value, metric.ok) == ("2", None)
    ping.assert_not_called()


def test_absolute_metric_is_not_a_health_penalty_and_summaries_are_neutral(monkeypatch):
    ping = Mock(side_effect=AssertionError("no active probe"))
    monkeypatch.setattr(_netprobe, "ping", ping)
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    prior = i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for first, second in ((0,None),(99,None),(100,None),(115,None),(120,None),(99999,None),
                                  (99,100),(100,99),(115,120),(120,115),(115,115)):
                for reverse in (False,True):
                    ctx = _ctx(first,second,reverse=reverse)
                    r = gateway_check.GatewayCheck().run(ctx)
                    expected = _assert_candidate_evidence(ctx,r,first,second,reverse=reverse)
                    assert r.severity is Severity.OK and DiagnosticReport(results=[r]).score == 100
                    assert not r.advice and not r.action_ids and not analyze([r]).root_causes
                    key = "check.gateway.summary_ok" if second is None else "check.gateway.summary_ok_extra"
                    args = {"gw":expected["gateway"]}
                    if second is not None:
                        args["n"] = 1
                    assert r.summary_key == key and r.summary_args == args
                    assert r.summary == i18n.t(key,**args)
                    assert ("实际出口未验证" if lang=="zh" else "Actual egress not verified" if second is not None
                            else "actual egress not verified") in r.summary
            # No table candidate, only adapter-reported gateway. Keep fallback
            # selection/evidence, but do not claim it was configured correctly.
            ctx = _ctx()
            ctx.cmd.return_value = (0,"")
            ctx.primary = SimpleNamespace(name="LAN",gateway="192.0.2.1")
            fallback = gateway_check.GatewayCheck().run(ctx)
            assert fallback.severity is Severity.OK and fallback.summary_key == "check.gateway.summary_ok_nogw"
            assert fallback.summary_args == {} and fallback.summary == i18n.t("check.gateway.summary_ok_nogw")
            assert ("实际出口未验证" if lang=="zh" else "Actual egress not verified") in fallback.summary
            assert fallback.evidence == {
                "default_routes":[],"ipv4_default_table_observed":False,"ipv4_on_link_count":0,
                "ipv4_unparsed_default":False,"ipv6_default_routes":{"status":"observed","rows":[]},
                "gateway":"192.0.2.1","poor_link":False,"route_print_rc":0,"route_print":"",
            }
            assert not fallback.advice and not fallback.action_ids
            assert all(m.name != "metric.active_gateway" for m in fallback.metrics)
            ctx.cmd.assert_called_once_with(("route","print","-4"),timeout=15)
            ctx.ps_json.assert_called_once_with("gateway_ipv6_default_routes",gateway_check._IPV6_DEFAULT_ROUTES_PS,
                                                timeout=gateway_check._IPV6_ROUTE_TIMEOUT)
        # Previously stored INFO grading remains 96 through the real model
        # JSON roundtrip, even though its summary key can now relocalize.
        historical = CheckResult("gateway","check.gateway.title","check.gateway.category",
            severity=Severity.INFO,summary="Old stored warning",summary_key="check.gateway.summary_ok",
            summary_args={"gw":"192.0.2.1"},metrics=[Metric("metric.active_gateway","192.0.2.1","old metric",False)],
            advice=["Old stored high metric advice"],evidence={"default_routes":[
                {"gateway":"192.0.2.1","interface":"192.0.2.2","metric":115}]},action_ids=[])
        saved = json.loads(DiagnosticReport(results=[historical]).to_json())
        loaded = CheckResult.from_dict(saved["results"][0])
        assert loaded.to_dict() == saved["results"][0] and loaded.severity is Severity.INFO
        assert saved["score"] == DiagnosticReport(results=[loaded]).score == 96
        assert loaded.metrics[0].ok is False and loaded.advice == historical.advice
        assert not suggested_repair_actions(DiagnosticReport(results=[loaded]))
        for lang in ("zh","en"):
            i18n.set_language(lang)
            visible = loaded.localized_summary(lambda key,args:i18n.t(key,**args))
            assert ("实际出口未验证" if lang=="zh" else "actual egress not verified") in visible
            assert loaded.severity is Severity.INFO and DiagnosticReport(results=[loaded]).score == 96
        ping.assert_not_called()
    finally:
        i18n.set_language(prior)


def test_two_default_routes_keep_measured_loss_and_probe_target(monkeypatch):
    # Exactly the same existing ping and independent measured boundaries for
    # relative route preferences on either side of the old threshold.
    for first, second, reverse, target in ((75,25,False,"198.51.100.1"),(120,115,False,"198.51.100.1"),
                                            (100,100,True,"198.51.100.1"),(100,None,False,"192.0.2.1")):
        for received, loss_pct, rtt, severity, poor, latency_ok, loss_ok, advice in (
            (2,0,1,Severity.OK,False,True,True,False),
            (2,0,10,Severity.OK,False,True,True,False),
            (2,0,100,Severity.INFO,False,False,True,False),
            (2,0,100.01,Severity.WARN,True,False,True,True),
            (2,0,None,Severity.OK,False,None,True,False),
            (1,50,3,Severity.WARN,True,True,False,True),
            (1,50,120,Severity.WARN,True,False,False,True),
            (0,100,None,Severity.INFO,False,None,None,False),
        ):
            stats = _netprobe.PingStats(target,sent=2,received=received,loss_pct=loss_pct,rtt_avg_ms=rtt)
            ping = Mock(return_value=stats)
            monkeypatch.setattr(_netprobe,"ping",ping)
            ctx = _ctx(first,second,allow_probe=True,reverse=reverse)
            result = gateway_check.GatewayCheck().run(ctx)
            _assert_candidate_evidence(ctx,result,first,second,reverse=reverse,poor=poor)
            ping.assert_called_once_with(target,count=2,wait_ms=1000,timeout=6)
            assert result.severity is severity
            latency = next(m for m in result.metrics if m.name=="metric.gateway_latency")
            loss = next(m for m in result.metrics if m.name=="metric.gateway_loss")
            assert latency.ok is latency_ok and loss.ok is loss_ok and loss.value == f"{loss_pct}%"
            assert latency.value == (i18n.t("value.ms",n=f"{rtt:.0f}") if rtt is not None and received else i18n.t("status.no_response"))
            assert result.advice == ([i18n.t("check.gateway.advice.gw_slow")] if advice else [])
            assert not result.action_ids
            assert [cause.rule_id for cause in analyze([result]).root_causes] == (["gateway_poor"] if poor else [])
            assert DiagnosticReport(results=[result]).score == {Severity.OK:100,Severity.INFO:96,Severity.WARN:82}[severity]


def test_gateway_candidates_do_not_unlock_public_dns_suggestion():
    link = CheckResult(check_id="connectivity", title="Link", category="link",
                       severity=Severity.OK, summary="Connected")
    dns = CheckResult(check_id="dns_resolve", title="DNS", category="dns",
                      severity=Severity.WARN, summary="Slow",
                      action_ids=["dns.flush_cache", "dns.set_public"])
    for first, second, expected_confidence, expects_switch in [
        (25,None,Confidence.HIGH,False),(115,None,Confidence.HIGH,False),
        (25,75,Confidence.MEDIUM,False),(115,120,Confidence.MEDIUM,False),
        (115,115,Confidence.MEDIUM,False),
    ]:
        gateway = gateway_check.GatewayCheck().run(_ctx(first,second))
        assert gateway.severity is Severity.OK
        report = DiagnosticReport(results=[link,gateway,dns])
        assert ("dns.set_public" in suggested_repair_actions(report)) is expects_switch
        cause = next(c for c in analyze(report.results).root_causes if c.rule_id=="dns_slow")
        assert cause.confidence is expected_confidence
        assert ("dns.set_public" in cause.action_ids) is expects_switch
        # Old INFO gateway observations are still interpreted with the same
        # DNS policy, confidence and suggested action set.
        legacy = CheckResult.from_dict({**gateway.to_dict(),"severity":"info"})
        old_report = DiagnosticReport(results=[link,legacy,dns])
        old_cause = next(c for c in analyze(old_report.results).root_causes if c.rule_id=="dns_slow")
        assert old_cause.confidence is cause.confidence and old_cause.action_ids == cause.action_ids
        assert suggested_repair_actions(old_report) == suggested_repair_actions(report)
