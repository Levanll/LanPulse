"""Synthetic IPv4 address scope presentation; no real provider or network."""
from types import SimpleNamespace
from unittest.mock import Mock
import html
import json
import socket

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app import i18n_en, i18n_zh, report as report_module
from app.ui.i18n_ui import tr_metric, tr_metric_value
from app.ui.pages.diagnose import DiagnosePage
from app.ui.theme import QSS
from core import i18n, platform_win as pw
from core.checks import ip_check as ip
from core.models import CheckResult, DiagnosticReport, Metric, Severity
from core.rootcause import analyze, suggested_repair_actions


def test_scope_boundaries_are_explicit_and_neutral():
    cases = {
        "rfc1918": ("10.0.0.0", "10.255.255.255", "172.16.0.0", "172.31.255.255",
                    "192.168.0.0", "192.168.255.255"),
        "shared": ("100.64.0.0", "100.127.255.255"),
        "other": ("9.255.255.255", "11.0.0.0", "172.15.255.255", "172.32.0.0",
                  "192.167.255.255", "192.169.0.0", "100.63.255.255", "100.128.0.0",
                  "8.8.8.8", "127.0.0.1", "169.254.1.1", "192.0.2.1", "198.18.0.1",
                  "224.0.0.1", "240.0.0.1", "0.0.0.0", "255.255.255.255"),
        "unknown": ("", "bad", "256.1.2.3", "10.0.0.1/24", "10.0.0.01", " 10.0.0.1",
                    "10.0.0.1\n", "10.0.0.1 ", "2001:db8::1", "::ffff:10.0.0.1",
                    None, False, True, 1, 167772161, b"10.0.0.1", [], {}),
    }
    for kind, values in cases.items():
        for value in values:
            assert ip._ipv4_address_scope(value) == kind
            assert ip._address_scope_metric(value) == Metric(
                "metric.address_type", f"check.ip.scope.{kind}", f"check.ip.scope.note.{kind}", ok=None)
            if kind != "unknown":
                assert ip.is_private(value) is (kind in ("rfc1918", "shared"))
    assert ip.is_private("100.64.0.1") is True  # Exact historical evidence meaning retained.
    assert ip.is_private("bad") is False


def _adapter(address):
    return pw.AdapterInfo(name="Synthetic interface", status="Up", if_index=1,
                          interface_guid="12345678-1234-1234-1234-123456789abc",
                          ipv4=[address] if address else [], prefix_len=24,
                          ipv4_dhcp_enabled=True, dhcp=True,
                          dhcp_renew_identity_valid=True, ipv4_primary_address_state="preferred")


def _result(address):
    adapter = _adapter(address)
    return ip.IpConfigCheck().run(SimpleNamespace(primary=adapter, adapters=[adapter]))


def _old_metric(address):
    # Exact prior observed metric expression. Only this display field differs.
    return Metric("metric.address_type", i18n.t("value.private") if ip.is_private(address)
                  else i18n.t("value.public"),
                  i18n.t("check.ip.note.nat") if ip.is_private(address)
                  else i18n.t("check.ip.note.public_direct"), ok=True)


def _without_scope(result):
    data = result.to_dict()
    data.pop("timestamp")
    data["metrics"] = [m for m in data["metrics"] if m["name"] != "metric.address_type"]
    return data


def test_ip_check_exact_unchanged_evidence_score_rootcause_and_actions(monkeypatch):
    old_lang = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    forbidden = Mock(side_effect=AssertionError("unexpected provider/network operation"))
    for obj, attr in ((pw, "run_cmd"), (pw, "run_ps"), (pw, "run_ps_json"),
                      (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo")):
        monkeypatch.setattr(obj, attr, forbidden)
    cases = (
        ("10.0.0.1", "rfc1918", Severity.OK), ("100.64.0.1", "shared", Severity.OK),
        ("8.8.8.8", "other", Severity.OK), ("192.0.2.1", "other", Severity.OK),
        ("127.0.0.1", "other", Severity.OK), ("bad", "unknown", Severity.WARN),
        ("169.254.1.1", None, Severity.CRITICAL), ("", None, Severity.CRITICAL),
    )
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            for address, kind, severity in cases:
                current = _result(address)
                with monkeypatch.context() as scoped:
                    legacy = Mock(side_effect=_old_metric)
                    scoped.setattr(ip, "_address_scope_metric", legacy)
                    prior = _result(address)
                    if kind is None:
                        legacy.assert_not_called()
                    else:
                        legacy.assert_called_once_with(address)
                metrics = [m for m in current.metrics if m.name == "metric.address_type"]
                old_metrics = [m for m in prior.metrics if m.name == "metric.address_type"]
                assert current.severity is prior.severity is severity
                assert _without_scope(current) == _without_scope(prior)
                assert current.evidence == prior.evidence
                assert current.evidence["private"] is ip.is_private(address)
                assert current.action_ids == prior.action_ids and current.advice == prior.advice
                if kind is None:
                    assert not metrics and not old_metrics
                    assert current.action_ids == ["adapter.renew_dhcp"]
                else:
                    assert metrics == [ip._address_scope_metric(address)]
                    assert metrics[0].ok is None and old_metrics[0] == _old_metric(address)
                    assert not current.action_ids
                # A second synthetic check exercises the existing DHCP root
                # cause/eligibility path without querying an adapter provider.
                adapter = CheckResult("adapter", "Synthetic adapter", "Fixture",
                                      evidence={"primary": current.evidence["primary"]})
                new_report = DiagnosticReport(results=[current, adapter])
                old_report = DiagnosticReport(results=[prior, adapter])
                assert new_report.score == old_report.score
                assert new_report.overall is old_report.overall
                assert analyze(new_report.results).to_dict() == analyze(old_report.results).to_dict()
                assert analyze(new_report.results).actions() == analyze(old_report.results).actions()
                assert suggested_repair_actions(new_report) == suggested_repair_actions(old_report)
                if address == "169.254.1.1":
                    assert "adapter.renew_dhcp" in suggested_repair_actions(new_report)
            absent = ip.IpConfigCheck().run(SimpleNamespace(primary=None, adapters=[]))
            assert absent.severity is Severity.CRITICAL
            assert not any(m.name == "metric.address_type" for m in absent.metrics)
            assert not absent.action_ids
        forbidden.assert_not_called()
    finally:
        i18n.set_language(old_lang)


class _State(QObject):
    report_changed = Signal(object)

    def __init__(self, report):
        super().__init__()
        self.report = report
        self.report_historical = False


def test_actual_bilingual_scope_detail_all_formats_and_legacy_literals(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication(["scope-metric", "-platform", "offscreen"])
    old_lang = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    forbidden = Mock(side_effect=AssertionError("unexpected provider/network operation"))
    for obj, attr in ((pw, "run_cmd"), (pw, "run_ps"), (pw, "run_ps_json"), (pw, "collect_adapters"),
                      (socket, "socket"), (socket, "getaddrinfo")):
        monkeypatch.setattr(obj, attr, forbidden)
    states = ("rfc1918", "shared", "other", "unknown")
    addresses = ("10.0.0.1", "100.64.0.1", "192.0.2.1", "bad")
    i18n.set_language("zh")
    reports = [DiagnosticReport(host="synthetic-host", results=[_result(address)])
               for address in addresses]
    snapshots = [report.to_dict() for report in reports]
    # Old stored observation remains literal and is not reinterpreted from
    # the legacy private bit or current configuration.
    legacy = CheckResult("ip", "Synthetic legacy", "Fixture",
                         metrics=[_old_metric("100.64.0.1"), _old_metric("8.8.8.8")],
                         evidence={"private": True})
    legacy_report = DiagnosticReport(results=[legacy])
    legacy_snapshot = legacy_report.to_dict()
    stored = CheckResult.from_dict(json.loads(legacy_report.to_json())["results"][0])
    assert stored.to_dict() == legacy.to_dict()
    state = _State(reports[0])
    page = DiagnosePage(state)
    page.setStyleSheet(QSS)
    page.resize(1080, 700)
    page.show()
    app.processEvents()
    exporter = report_module.ReportExporter(out_dir=str(tmp_path))
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            for kind, report, snapshot in zip(states, reports, snapshots):
                state.report = report
                state.report_historical = False
                state.report_changed.emit(report)
                page.retranslate()
                app.processEvents()
                result = report.results[0]
                [metric] = [m for m in result.metrics if m.name == "metric.address_type"]
                value, note = i18n.t(metric.value), i18n.t(metric.note)
                assert metric.value == f"check.ip.scope.{kind}"
                assert metric.note == f"check.ip.scope.note.{kind}" and metric.ok is None
                assert value not in (i18n.t("value.public"), i18n.t("value.private"))
                assert note not in (i18n.t("check.ip.note.nat"), i18n.t("check.ip.note.public_direct"))
                assert page._detail_result is result and page.detail_view.isVisible()
                actual = page.detail_view.toPlainText()
                assert value in actual and note in actual
                assert page.width() == 1080 and page.height() == 700
                assert page.detail_view.viewport().width() > 0 and page.detail_view.viewport().height() > 0
                # Exact neutral metric row and no assessment attached to it.
                detail = page._render_html(result)
                assert html.escape(value) + "&nbsp;&nbsp;<span" in detail
                assert html.escape(note) in detail
                stem = tmp_path / f"{lang}-{kind}"
                h = exporter.export_html(report, str(stem.with_suffix(".html")))
                x = exporter.export_text(report, str(stem.with_suffix(".txt")))
                j = exporter.export_json(report, str(stem.with_suffix(".json")))
                from pathlib import Path
                html_text = Path(h).read_text(encoding="utf-8")
                txt_text = Path(x).read_text(encoding="utf-8")
                data = json.loads(Path(j).read_text(encoding="utf-8"))
                exact_row = (f'<tr><th scope="row">{html.escape(i18n.t("metric.address_type"))}</th>'
                             f'<td class="mono na">{html.escape(value)}</td>'
                             f'<td class="note">{html.escape(note)}</td></tr>')
                assert exact_row in html_text
                assert value in txt_text and note in txt_text
                assert data == snapshot and CheckResult.from_dict(data["results"][0]).to_dict() == result.to_dict()
                assert report.to_dict() == snapshot
                # A matching token in an unrelated metric must stay literal.
                unrelated = Metric("metric.other", metric.value, metric.note, None)
                assert tr_metric_value(unrelated) == metric.value
                assert tr_metric(unrelated)[1] == metric.note
                assert report_module._metric_note(unrelated) == metric.note
                unrecognized = Metric("metric.address_type", "synthetic unknown", "synthetic note", None)
                assert tr_metric_value(unrecognized) == unrecognized.value
                assert report_module._metric_note(unrecognized) == unrecognized.note

            state.report = legacy_report
            state.report_historical = True
            state.report_changed.emit(legacy_report)
            page.retranslate()
            app.processEvents()
            assert page._detail_result is legacy
            legacy_plain = page.detail_view.toPlainText()
            legacy_html = report_module._build_html(legacy_report, historical=True)
            legacy_text = report_module._build_text(legacy_report, historical=True)
            for old_metric in legacy.metrics:
                assert tr_metric_value(old_metric) == old_metric.value
                assert tr_metric(old_metric)[1] == old_metric.note
                assert old_metric.value in legacy_plain and old_metric.note in legacy_plain
                assert html.escape(old_metric.value) in legacy_html and html.escape(old_metric.note) in legacy_html
                assert old_metric.value in legacy_text and old_metric.note in legacy_text
            assert legacy_report.to_dict() == legacy_snapshot
        forbidden.assert_not_called()
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(old_lang)
        app.processEvents()
