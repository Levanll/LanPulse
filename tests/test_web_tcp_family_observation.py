"""Pure family labels from already recorded TCP connection evidence."""
from html import escape
from types import SimpleNamespace
from unittest.mock import Mock
import json
import math
import socket
import ssl
import pytest
from core import i18n
from core.checks import web_timing_check as web
from core.checks.web_timing_check import LayerTiming
from core.models import DiagnosticReport, Severity
from core.region import get_profile
from app import i18n_en, i18n_zh


@pytest.mark.parametrize("via,elapsed,expected",[
    ("192.0.2.7",0.0,"ipv4"),
    ("192.168.1.7",1,"ipv4"),
    ("2001:db8::7",1.0,"ipv6"),
    ("64:ff9b::c000:207",1.0,"ipv6"),
    ("::ffff:192.0.2.7",3.0,"ipv4_mapped"),
    ("::FFFF:c000:207",3.0,"ipv4_mapped"),
    ("fe80::7%17",1.0,"unknown"),
    ("192.0.2.7:80",1.0,"unknown"),
    ("[2001:db8::7]",1.0,"unknown"),
    ("192.0.2.007",1.0,"unknown"),
    (" 192.0.2.7",1.0,"unknown"),
    ("192.0.2.7\n",1.0,"unknown"),
    ("secret.invalid",1.0,"unknown"),
    ("",1.0,"unknown"),
    (b"192.0.2.7",1.0,"unknown"),
    (True,1.0,"unknown"),
    ("192.0.2.7",None,"unknown"),
    ("192.0.2.7",True,"unknown"),
    ("192.0.2.7",-1.0,"unknown"),
    ("192.0.2.7",math.inf,"unknown"),
    ("192.0.2.7",math.nan,"unknown"),
    ("192.0.2.7",10**1000,"unknown"),
])
def test_strict_existing_destination_and_elapsed(via,elapsed,expected):
    timing=LayerTiming(via=via,tcp_ms=elapsed)
    assert web._connected_address_family(timing)==expected


@pytest.mark.parametrize("first_family",["ipv6","ipv4"])
def test_existing_single_probe_sequential_fallback_and_no_extra_connect(monkeypatch,first_family):
    v4=(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("192.0.2.7",80))
    v6=(socket.AF_INET6,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("2001:db8::7",80,0,0))
    rows=[v6,v4] if first_family=="ipv6" else [v4,v6]
    lookup=Mock(return_value=rows)
    first,second=Mock(),Mock()
    first.connect.side_effect=OSError("synthetic no connection")
    second.recv.return_value=b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n"
    factory=Mock(side_effect=[first,second])
    monkeypatch.setattr(web.socket,"getaddrinfo",lookup)
    monkeypatch.setattr(web.socket,"socket",factory)
    result=web._probe("http://example.invalid/")
    assert web._connected_address_family(result)==("ipv4" if first_family=="ipv6" else "ipv6")
    assert lookup.call_count==1 and factory.call_count==2
    first.connect.assert_called_once_with(rows[0][4])
    second.connect.assert_called_once_with(rows[1][4])
    first.close.assert_called_once()
    second.close.assert_called_once()
    second.sendall.assert_called_once()
    second.recv.assert_called_once_with(2048)
    assert result.status==407


def test_tls_cert_failure_does_not_erase_connected_family(monkeypatch):
    rows=[(socket.AF_INET6,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("2001:db8::7",443,0,0))]
    sock=Mock()
    lookup=Mock(return_value=rows)
    factory=Mock(return_value=sock)
    tls=Mock()
    exc=ssl.SSLCertVerificationError("synthetic certificate failure")
    exc.verify_message="synthetic invalid trust"
    tls.wrap_socket.side_effect=exc
    monkeypatch.setattr(web.socket,"getaddrinfo",lookup)
    monkeypatch.setattr(web.socket,"socket",factory)
    monkeypatch.setattr(web.ssl,"create_default_context",Mock(return_value=tls))
    timing=web._probe("https://example.invalid/")
    assert not timing.ok and timing.cert_error
    assert web._connected_address_family(timing)=="ipv6"
    assert lookup.call_count==factory.call_count==1
    sock.connect.assert_called_once_with(rows[0][4])
    tls.wrap_socket.assert_called_once()
    sock.sendall.assert_not_called()
    sock.close.assert_called_once()


@pytest.mark.parametrize("lang",["en","zh"])
def test_neutral_family_fact_ui_exports_no_raw_address(monkeypatch,lang):
    from app.report import _metrics_html,_build_text
    from app.ui.i18n_ui import tr_metric
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    try:
        i18n.set_language(lang)
        profile=get_profile("hk")
        values=iter([("2001:db8::7",200),("::ffff:192.0.2.7",503)])
        def mock_probe(url):
            via,status=next(values)
            return LayerTiming(url=url,via=via,status=status,error="" if status==200 else "HTTP 503",
                               dns_ms=10.0,tcp_ms=20.0,tls_ms=40.0,ttfb_ms=35.0)
        fake=Mock(side_effect=mock_probe)
        monkeypatch.setattr(web,"_probe",fake)
        r=web.WebTimingCheck().run(SimpleNamespace(profile=profile,allow_probe=True))
        assert r.severity is Severity.WARN and r.action_ids==[]
        assert fake.call_count==2
        family=[m for m in r.metrics if m.name=="metric.web_tcp_address_family"]
        assert [m.note for m in family]==["check.web_timing.tcp_family_observed","check.web_timing.tcp_family_mapped"]
        assert [m.value.split(" · ")[1] for m in family]==["IPv6","IPv4-mapped IPv6"]
        assert all(m.ok is None for m in family)
        assert all("via" not in item for item in r.evidence["timings"])
        html=_metrics_html(family)
        txt=_build_text(DiagnosticReport(results=[r]))
        raw=json.dumps(r.to_dict(),ensure_ascii=False)
        for m in family:
            note=i18n.t(m.note)
            assert tr_metric(m)==(i18n.t("metric.web_tcp_address_family"),note)
            assert escape(note) in html and note in txt
        assert not any(ip in output for ip in ("2001:db8::7","192.0.2.7") for output in (html,txt,raw))
    finally:
        i18n.set_language(previous)
