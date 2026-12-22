"""Web-layer observations are not permission to change DNS or security settings."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from core import i18n
from core.checks import web_timing_check as web
from core.checks.web_timing_check import LayerTiming
from core.models import CheckResult, DiagnosticReport, Severity
from core.region import get_profile
from core.rootcause import Analysis, Confidence, RootCause, analyze, suggested_repair_actions
from app import i18n_en, i18n_zh


def result(key,severity,**kwargs):
    return CheckResult(check_id=key,title=key,category="test",summary=key,severity=severity,**kwargs)


@pytest.mark.parametrize("lang,case,expected,problem,advice",[
    ("zh","cert",Severity.CRITICAL,"cert_problem","cert_advice"),
    ("zh","no_sample",Severity.CRITICAL,"no_sample","no_sample_advice"),
    ("zh","dns_ttfb",Severity.WARN,"dns_problem","dns_advice"),
    ("zh","tls",Severity.WARN,"tls_problem","tls_advice"),
    ("zh","tcp",Severity.WARN,"tcp_problem","tcp_advice"),
    ("zh","ok",Severity.OK,"sample_ok",None),
    ("en","cert",Severity.CRITICAL,"cert_problem","cert_advice"),
    ("en","no_sample",Severity.CRITICAL,"no_sample","no_sample_advice"),
    ("en","dns_ttfb",Severity.WARN,"dns_problem","dns_advice"),
    ("en","tls",Severity.WARN,"tls_problem","tls_advice"),
    ("en","tcp",Severity.WARN,"tcp_problem","tcp_advice"),
    ("en","ok",Severity.OK,"sample_ok",None),
])
def test_web_sample_scoped_and_no_dangerous_repairs(monkeypatch,lang,case,expected,problem,advice):
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    i18n.set_language(lang)
    try:
        def probe(url):
            if case=="cert":
                return LayerTiming(url=url,status=0,cert_error="synthetic-cert",error="synthetic-cert")
            if case=="no_sample":
                return LayerTiming(url=url,status=0,error="synthetic-timeout")
            return LayerTiming(url=url,dns_ms=300.0 if case=="dns_ttfb" else 10.0,
                               tcp_ms=700.0 if case=="tcp" else 20.0,tls_ms=1000.0 if case=="tls" else 40.0,
                               ttfb_ms=2600.0 if case=="dns_ttfb" else 35.0,status=200)
        fake=Mock(side_effect=probe)
        monkeypatch.setattr(web,"_probe",fake)
        ctx=SimpleNamespace(profile=get_profile("hk"),allow_probe=True)
        r=web.WebTimingCheck().run(ctx)
        assert r.severity is expected and r.action_ids==[]
        assert r.advice[0]==i18n.t("check.web_timing.scope")
        if case=="ok":
            assert r.summary.startswith(i18n.t("check.web_timing.sample_ok",dns="10ms",tcp="20ms",ttfb="35ms"))
            assert "HTTP 200" in r.summary
        else:
            kwargs={"cert":{"error":"synthetic-cert"},"dns_ttfb":{"ms":"300"},"tls":{"ms":"1000"},"tcp":{"ms":"700"}}.get(case,{})
            assert i18n.t("check.web_timing."+problem,**kwargs) in r.summary
            assert i18n.t("check.web_timing."+advice) in r.advice
        if case=="dns_ttfb":
            assert i18n.t("check.web_timing.ttfb_problem",ms="2600") in r.summary
            assert i18n.t("check.web_timing.ttfb_advice") in r.advice
        assert len(r.evidence["timings"])==fake.call_count==len(ctx.profile.resolve_domains[:2])
        assert not any("临时关闭" in a or "temporarily disable" in a.lower() for a in r.advice)
        assert suggested_repair_actions(DiagnosticReport(results=[r]))==[]
        analysis=analyze([r])
        assert analysis.actions()==[]
        if case!="ok":
            root,=analysis.root_causes
            assert root.rule_id=="web_break" and root.confidence==Confidence.MEDIUM and root.excluded==[]
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("gateway",[Severity.OK,Severity.CRITICAL])
def test_legacy_web_action_ids_never_default_select_others_unchanged(gateway):
    stale=result("web_timing",Severity.WARN,action_ids=["dns.set_public","dns.flush_cache","tcp.autotuning"])
    link=result("connectivity",Severity.OK)
    gw=result("gateway",gateway)
    report=DiagnosticReport(results=[link,gw,stale])
    assert suggested_repair_actions(report)==[]
    analysis=analyze(report.results)
    assert all(rc.rule_id!="web_break" or not rc.action_ids for rc in analysis.root_causes)
    assert analysis.actions()==[]
    dns=result("dns_resolve",Severity.WARN,action_ids=["dns.flush_cache","dns.set_public"],
               evidence={"avg_ms":250,"thresholds":{"normal":150}})
    assert suggested_repair_actions(DiagnosticReport(results=[link,gw,dns,stale]))==(
        ["dns.flush_cache","dns.set_public"] if gateway is Severity.OK else ["dns.flush_cache"])
    assert Analysis(root_causes=[RootCause("web_break","x","x","x",action_ids=["dns.flush_cache"])]).actions()==[]


def test_no_probe_when_disabled_and_failed_check_not_causal(monkeypatch):
    fake=Mock(side_effect=AssertionError("no probe"))
    monkeypatch.setattr(web,"_probe",fake)
    r=web.WebTimingCheck().run(SimpleNamespace(allow_probe=False))
    assert r.severity is Severity.SKIP and r.action_ids==[]
    fake.assert_not_called()
    failed=result("web_timing",Severity.CRITICAL,error="synthetic check exception",action_ids=["dns.flush_cache"])
    assert not analyze([failed]).root_causes
    assert suggested_repair_actions(DiagnosticReport(results=[failed]))==[]
