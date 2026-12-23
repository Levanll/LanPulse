"""Structured certificate failure observations; all sockets and TLS are synthetic."""
from dataclasses import replace
from html import escape
from types import SimpleNamespace
from unittest.mock import Mock

import json
import socket
import ssl

import pytest

from app import i18n_en, i18n_zh
from core import i18n
from core.checks import web_timing_check as web
from core.models import DiagnosticReport, Metric, Severity
from core.region import get_profile


_ABSENT = object()


def _stub_tls(monkeypatch, exc=None):
    address = ("192.0.2.7", 443)
    rows = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address)]
    lookup = Mock(return_value=rows)
    sock = Mock()
    factory = Mock(return_value=sock)
    context = Mock()
    wrapped = Mock()
    wrapped.getpeercert.return_value = {}
    wrapped.recv.return_value = b"HTTP/1.1 200 OK\r\n\r\n"
    if exc is None:
        context.wrap_socket.return_value = wrapped
    else:
        context.wrap_socket.side_effect = exc
    default_context = Mock(return_value=context)
    monkeypatch.setattr(web.socket, "getaddrinfo", lookup)
    monkeypatch.setattr(web.socket, "socket", factory)
    monkeypatch.setattr(web.ssl, "create_default_context", default_context)
    return address, lookup, sock, factory, context, wrapped, default_context


@pytest.mark.parametrize("code,expected", [
    (9, "not_yet_valid"), (10, "expired"),
    (18, "self_signed"), (19, "self_signed"),
    (2, "issuer_path"), (20, "issuer_path"), (21, "issuer_path"),
    (62, "hostname_mismatch"), (64, "ip_mismatch"),
    (0, "unknown"), (-1, "unknown"), (999, "unknown"),
    (True, "unknown"), (False, "unknown"), ("9", "unknown"),
    (9.0, "unknown"), (None, "unknown"), ([], "unknown"),
    (_ABSENT, "unknown"),
])
def test_caught_verification_only_exact_structured_code_and_no_retry(monkeypatch, code, expected):
    exc = ssl.SSLCertVerificationError("synthetic certificate failure")
    exc.verify_message = "untrusted generic wording, not the categorization source"
    if code is not _ABSENT:
        exc.verify_code = code
    address, lookup, sock, factory, context, wrapped, default_context = _stub_tls(monkeypatch, exc)
    timing = web._probe("https://example.invalid/")
    assert timing.cert_verification_category == expected
    assert web._certificate_verification_note(timing) == "check.web_timing.cert_" + expected
    assert timing.cert_error == str(exc)
    assert timing.error == f"证书校验失败：{exc.verify_message}"
    assert not timing.ok and timing.status == 0
    assert timing.tls_ms is None and timing.ttfb_ms is None
    assert timing.dns_ms is not None and timing.tcp_ms is not None
    lookup.assert_called_once_with("example.invalid", 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    factory.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    sock.connect.assert_called_once_with(address)
    default_context.assert_called_once_with()
    context.wrap_socket.assert_called_once_with(sock, server_hostname="example.invalid")
    sock.sendall.assert_not_called()
    sock.recv.assert_not_called()
    wrapped.getpeercert.assert_not_called()
    wrapped.sendall.assert_not_called()
    sock.close.assert_called_once()


@pytest.mark.parametrize("failure", [False, True])
def test_success_or_generic_tls_exception_has_no_category(monkeypatch, failure):
    exc = ssl.SSLError("certificate expired in free text") if failure else None
    address, lookup, sock, factory, context, wrapped, default_context = _stub_tls(monkeypatch, exc)
    timing = web._probe("https://example.invalid/")
    assert timing.cert_verification_category is None
    assert web._certificate_verification_note(timing) is None
    assert not timing.cert_error
    default_context.assert_called_once_with()
    context.wrap_socket.assert_called_once_with(sock, server_hostname="example.invalid")
    sock.connect.assert_called_once_with(address)
    assert lookup.call_count == factory.call_count == 1
    if failure:
        assert not timing.ok and timing.error.startswith("TLS 握手失败")
        sock.close.assert_called_once()
        wrapped.sendall.assert_not_called()
    else:
        assert timing.ok and timing.status == 200
        wrapped.sendall.assert_called_once()
        wrapped.recv.assert_called_once_with(2048)
        wrapped.close.assert_called_once()


@pytest.mark.parametrize("change", [
    {"cert_verification_category": None},
    {"cert_verification_category": True},
    {"cert_verification_category": "PRIVATE"},
    {"cert_verification_category": ["expired"]},
    {"cert_error": ""},
    {"error": ""},
    {"status": 200},
    {"status": False},
    {"tls_ms": 0.0},
    {"ttfb_ms": 0.0},
])
def test_no_metric_for_unconfirmed_or_contradictory_marker(change):
    sample = web.LayerTiming(cert_error="synthetic", error="synthetic", cert_verification_category="expired")
    assert web._certificate_verification_note(sample) == "check.web_timing.cert_expired"
    assert web._certificate_verification_note(replace(sample, **change)) is None


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_localized_neutral_metric_exports_and_original_result_unchanged(monkeypatch, lang):
    from app.report import _metrics_html, _build_text
    from app.ui.i18n_ui import tr_metric

    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    try:
        i18n.set_language(lang)
        profile = get_profile("hk")
        exc = ssl.SSLCertVerificationError("synthetic certificate failure")
        exc.verify_message = "synthetic validity problem"
        exc.verify_code = 10
        _stub_tls(monkeypatch, exc)
        sample = web._probe("https://example.invalid/")
        assert sample.cert_verification_category == "expired"
        good = web.LayerTiming(status=200, dns_ms=1.0, tcp_ms=1.0, tls_ms=1.0, ttfb_ms=1.0)
        samples = (sample, good)
        def run(include):
            values = iter(samples)
            fake = Mock(side_effect=lambda url: replace(next(values), url=url))
            if not include:
                values = iter((replace(sample, cert_verification_category=None), good))
            monkeypatch.setattr(web, "_probe", fake)
            result = web.WebTimingCheck().run(SimpleNamespace(profile=profile, allow_probe=True))
            assert fake.call_count == 2
            return result
        baseline = run(False)
        result = run(True)
        assert baseline.severity is result.severity is Severity.CRITICAL
        assert result.action_ids == baseline.action_ids == []
        assert result.evidence == baseline.evidence
        assert result.summary == baseline.summary and result.detail == baseline.detail
        assert result.advice == baseline.advice
        metric = [m for m in result.metrics if m.name == "metric.web_tls_verification"]
        assert len(metric) == 1 and metric[0].ok is None
        assert [m for m in result.metrics if m.name != "metric.web_tls_verification"] == baseline.metrics
        assert metric[0].note == "check.web_timing.cert_expired"
        assert metric[0].value == profile.resolve_domains[0]
        raw = json.dumps(result.to_dict(), ensure_ascii=False)
        assert "cert_verification_category" not in raw and "verify_code" not in raw
        note = i18n.t(metric[0].note)
        assert tr_metric(metric[0]) == (i18n.t("metric.web_tls_verification"), note)
        assert escape(note) in _metrics_html(metric)
        assert note in _build_text(DiagnosticReport(results=[result]))
        assert "192.0.2.7" not in _metrics_html(metric)

        # Every closed category is localizable in both export formats. Unknown
        # here means a caught verification failure, not a generic raw note.
        from app.report import _metric_note
        all_notes = [web._certificate_verification_note(replace(sample, cert_verification_category=category))
                     for category in ("not_yet_valid", "expired", "self_signed", "issuer_path",
                                      "hostname_mismatch", "ip_mismatch", "unknown")]
        assert set(all_notes) == web.WEB_CERT_VERIFICATION_NOTE_KEYS
        assert len(all_notes) == 7
        closed = [Metric("metric.web_tls_verification", "sample", key, ok=None) for key in all_notes]
        raw_notes = [Metric("metric.web_tls_verification", "sample", raw_note, ok=None)
                     for raw_note in ("check.web_timing.cert_advice", "check.web_timing.cert_PRIVATE", "PRIVATE <literal>")]
        assert i18n.t(raw_notes[0].note) != raw_notes[0].note
        both = closed + raw_notes
        export_result = replace(result, metrics=both)
        report_html = _metrics_html(both)
        report_text = _build_text(DiagnosticReport(results=[export_result]))
        for m in closed:
            value = i18n.t(m.note)
            assert value != m.note and _metric_note(m) == value
            assert escape(value) in report_html and value in report_text
        for m in raw_notes:
            assert _metric_note(m) == m.note
            assert escape(m.note) in report_html and m.note in report_text
    finally:
        i18n.set_language(old)
