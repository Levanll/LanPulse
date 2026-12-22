"""HTTP status evidence from existing samples, no probes or scoring changes."""
from html import escape
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from core import i18n
from core.checks import web_timing_check as web
from core.checks.web_timing_check import LayerTiming
from core.models import DiagnosticReport, Severity
from core.region import get_profile
from app import i18n_en, i18n_zh


@pytest.mark.parametrize("status,note,old_severity",[
    (100,"1xx",Severity.OK),
    (101,"1xx",Severity.OK),
    (103,"1xx",Severity.OK),
    (200,"2xx",Severity.OK),
    (206,"2xx",Severity.OK),
    (301,"3xx",Severity.OK),
    (302,"3xx",Severity.OK),
    (304,"3xx",Severity.OK),
    (401,"401",Severity.OK),
    (403,"403",Severity.OK),
    (404,"4xx",Severity.OK),
    (407,"407",Severity.OK),
    (416,"416",Severity.OK),
    (429,"4xx",Severity.OK),
    (500,"5xx",Severity.CRITICAL),
    (503,"5xx",Severity.CRITICAL),
    (511,"5xx",Severity.CRITICAL),
    (0,"unknown",Severity.CRITICAL),
    (99,"unknown",Severity.CRITICAL),
    (600,"unknown",Severity.CRITICAL),
    (999,"unknown",Severity.CRITICAL),
])
def test_status_fact_neutral_existing_timing_and_evidence(monkeypatch,status,note,old_severity):
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    def probe(url):
        error="" if 100<=status<500 else "HTTP "+str(status)
        return LayerTiming(url=url,status=status,error=error,dns_ms=10.0,tcp_ms=20.0,tls_ms=40.0,ttfb_ms=35.0)
    fake=Mock(side_effect=probe)
    monkeypatch.setattr(web,"_probe",fake)
    profile=get_profile("hk")
    r=web.WebTimingCheck().run(SimpleNamespace(profile=profile,allow_probe=True))
    statuses=[m for m in r.metrics if m.name=="metric.web_http_observed"]
    assert len(statuses)==fake.call_count==len(profile.resolve_domains[:2])
    for m,d,host in zip(statuses,r.evidence["timings"],profile.resolve_domains[:2]):
        assert m.ok is None and m.note=="check.web_timing.http_"+note
        assert m.value==f"{host} · "+(f"HTTP {status}" if note!="unknown" else "—")
        assert d["status"]==status and d["ok"]==(old_severity==Severity.OK)
        assert d["dns_ms"]==10.0 and d["tcp_ms"]==20.0 and d["tls_ms"]==40.0 and d["ttfb_ms"]==35.0
    old_metrics=[m for m in r.metrics if m.name not in ("metric.web_http_observed","metric.web_tcp_address_family")]
    if old_severity==Severity.OK:
        assert len(old_metrics)==len(statuses)*4
        assert set(m.name for m in old_metrics)=={"metric.web_dns","metric.web_tcp","metric.web_tls","metric.web_ttfb"}
        assert all(m.ok is True for m in old_metrics)
    else:
        assert len(old_metrics)==len(statuses) and all(m.name=="metric.web_target" and m.ok is False for m in old_metrics)
    assert r.severity is old_severity and r.action_ids==[]
    assert DiagnosticReport(results=[r]).score==DiagnosticReport(results=[web.CheckResult(r.check_id,r.title,r.category,severity=old_severity)]).score
    assert statuses[0].value in r.summary


@pytest.mark.parametrize("status,error,cert",[
    (True,"",""),
    ("200","",""),
    (200.0,"",""),
    (200,"different error",""),
    (407,"HTTP 407",""),
    (503,"HTTP 504",""),
    (200,"","synthetic certificate failure"),
    (503,None,""),
])
def test_contradictory_or_malformed_status_unknown(status,error,cert):
    timing=LayerTiming(status=status,error=error,cert_error=cert)
    assert web._first_http_status(timing) is None
    assert web._http_status_note(None)=="check.web_timing.http_unknown"


@pytest.mark.parametrize("lang",["en","zh"])
def test_mixed_sample_and_bilingual_report_export(monkeypatch,lang):
    from app.report import _metrics_html,_build_text
    from app.ui.i18n_ui import tr_metric
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    try:
        i18n.set_language(lang)
        profile=get_profile("hk")
        values=iter((407,503))
        def fake(url):
            status=next(values)
            return LayerTiming(url=url,status=status,error="" if status==407 else "HTTP 503",
                               dns_ms=10.0,tcp_ms=20.0,tls_ms=40.0,ttfb_ms=35.0)
        monkeypatch.setattr(web,"_probe",fake)
        r=web.WebTimingCheck().run(SimpleNamespace(profile=profile,allow_probe=True))
        assert r.severity is Severity.WARN and r.action_ids==[]
        assert "HTTP 407" in r.summary and "HTTP 503" in r.summary
        metrics=[m for m in r.metrics if m.name=="metric.web_http_observed"]
        assert len(metrics)==2 and all(m.ok is None for m in metrics)
        txt=_build_text(DiagnosticReport(results=[r]))
        html=_metrics_html(metrics)
        for m,code in zip(metrics,("407","5xx")):
            note=i18n.t("check.web_timing.http_"+code)
            assert tr_metric(m)==(i18n.t("metric.web_http_observed"),note)
            assert note in txt and escape(note) in html
            assert m.note not in txt and m.note not in html
        i18n.set_language("zh" if lang=="en" else "en")
        assert tr_metric(metrics[0])[1]==i18n.t("check.web_timing.http_407")
        assert escape(i18n.t("check.web_timing.http_407")) in _metrics_html(metrics)
    finally:
        i18n.set_language(previous)


def test_location_is_observed_not_followed(monkeypatch):
    fake=Mock(side_effect=lambda url:LayerTiming(url=url,status=201,dns_ms=5.0,tcp_ms=20.0,tls_ms=40.0,
               ttfb_ms=30.0,redirects=["https://example.invalid/"],final_url="https://example.invalid/"))
    monkeypatch.setattr(web,"_probe",fake)
    profile=get_profile("hk")
    r=web.WebTimingCheck().run(SimpleNamespace(profile=profile,allow_probe=True))
    assert i18n.t("check.web_timing.location_unfollowed",location="https://example.invalid/") in r.detail
    assert fake.call_count==len(profile.resolve_domains[:2])
