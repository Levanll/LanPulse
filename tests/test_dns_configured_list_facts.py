"""Configured DNS-list facts, synthetic fixtures only; no native or network reads."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import html
import json
import socket

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QApplication, QLabel

from app import i18n_en, i18n_zh, report as report_module
from app.ui.pages.diagnose import DiagnosePage
from app.ui.pages.dns import DnsPage, DNS_VENDORS
from app.ui.theme import QSS
from core import i18n, platform_win as pw
from core.checks import dns_server_check as dns
from core.models import CheckResult, DiagnosticReport, Metric, Severity
from core.rootcause import analyze, suggested_repair_actions


def _guard(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("unexpected native or network read"))
    for obj, attr in ((pw, "run_cmd"), (pw, "run_ps"), (pw, "run_ps_json"),
                      (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo"),
                      (dns.socket, "create_connection")):
        monkeypatch.setattr(obj, attr, forbidden)
    return forbidden


def _adapter(v4=(), v6=(), **kw):
    return pw.AdapterInfo(name="Lab", description="Synthetic adapter", status="Up",
                          dns_v4=list(v4), dns_v6=list(v6), **kw)


def _run(primary, monkeypatch, *, fallback=(), allow_probe=False, listening=False):
    # Actual existing parser and extraction with a synthetic fixed command response.
    body = 'Configuration for interface "Lab"\nStatically Configured DNS Servers: ' + "\n    ".join(fallback)
    cmd = Mock(return_value=(0, body) if fallback else (1, ""))
    loopback = Mock(return_value=listening)
    with monkeypatch.context() as scope:
        scope.setattr(dns, "_loopback_dns_listening", loopback)
        result = dns.DnsServerCheck().run(SimpleNamespace(
            primary=primary, adapters=[primary] if primary else [], allow_probe=allow_probe, cmd=cmd))
    if primary is None:
        cmd.assert_not_called()
    else:
        cmd.assert_called_once_with(("netsh", "interface", "ipv4", "show", "dnsservers"), timeout=15)
    return result, loopback


def _metric(result, name):
    return next(m for m in result.metrics if m.name == name)


def test_catalog_exact_matches_and_configured_list_only_score_delta(monkeypatch):
    old_lang = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    forbidden = _guard(monkeypatch)
    formerly_overseas = ("8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1",
                         "9.9.9.9", "149.112.112.112", "208.67.222.222", "208.67.220.220")
    custom = ("10.0.0.53", "172.16.0.53", "192.168.0.53", "100.64.0.53", "192.0.2.53")
    for address, legacy_key in dns.KNOWN_DNS.items():
        assert dns.dns_catalog_label_key(address) == "dns.catalog." + legacy_key.rsplit(".", 1)[-1]
    for address in (*custom, "127.0.0.1", "1.1.1.01", " 1.1.1.1", "210.2.4.8", None, True, []):
        assert dns.dns_catalog_label_key(address) == "dns.catalog.unconfirmed"
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            for servers, ipv6, fallback in (
                *((formerly_overseas[:n], (), ()) for n in range(1, 7)),
                *((custom[:n], (), ()) for n in range(1, 6)),
                ((formerly_overseas[0], *custom), (), ()),
                (formerly_overseas[:2], ("2001:db8::53",), ()),
                (formerly_overseas[:5], ("2001:db8::53",), ()),
                ((), (), custom), ((), ("2001:db8::53",), formerly_overseas[:2]),
                (formerly_overseas[:2], (), formerly_overseas[:2]),
                (formerly_overseas[:2], (), custom),
            ):
                result, loopback = _run(_adapter(servers, ipv6), monkeypatch, fallback=fallback)
                loopback.assert_not_called()
                configured = list(servers or fallback)
                count = _metric(result, "metric.dns_servers_ipv4_count" if ipv6 else "metric.dns_count")
                assert count.value == str(len(configured)) and count.ok is None
                catalog = _metric(result, dns.DNS_CATALOG_METRIC)
                assert catalog.ok is None
                assert catalog.note == i18n.t(dns.DNS_CATALOG_NOTE)
                assert catalog.value == i18n.t("sep.summary").join(
                    i18n.t("check.dns_server.owner_pair", ip=address,
                           owner=i18n.t(dns.dns_catalog_label_key(address))) for address in configured)
                assert result.summary_key == "check.dns_server.summary_reported"
                assert result.summary_args["head_parts"] == [
                    {"key": "check.dns_server.catalog_pair_full",
                     "args": {"ip": address, "owner": dns.dns_catalog_label_key(address)}}
                    for address in configured[:3]]
                assert result.summary != i18n.t("check.dns_server.summary_ok",
                                                mode="", head="")
                assert not any(m.name in ("metric.dns_route", "metric.dns_owner") for m in result.metrics)
                assert result.severity is Severity.OK and result.advice == result.action_ids == []
                # Exact old evidence remains, including guessed labels (not current presentation).
                expected_labels = []
                for ip in configured:
                    owner = dns.KNOWN_DNS.get(ip)
                    if owner is None:
                        owner = "dns.owner.loopback" if ip.startswith(("10.", "172.16.", "192.168.")) else "dns.owner.custom"
                    expected_labels.append({"ip": ip, "owner": owner})
                assert result.evidence == {"interface": "Lab", "servers": configured,
                    "ipv6_configured": [{"interface": "Lab", "servers": list(ipv6)}] if ipv6 else [],
                    "static": True if fallback and (not servers or servers == fallback) else None,
                    "labeled": expected_labels, "netsh": {"Lab": list(fallback)} if fallback else {}}
                # Frozen prior severity rule: count >4 or all members of the fixed
                # old set, only absent IPv6 for the latter. No other issue present here.
                old_severity = (Severity.INFO if len(configured) > 4 or
                                (not ipv6 and all(ip in formerly_overseas for ip in configured))
                                else Severity.OK)
                prior = replace(result, severity=old_severity)
                independent = CheckResult("dns_resolve", "Synthetic resolve", "Fixture",
                                          severity=Severity.WARN, action_ids=["dns.flush_cache", "dns.set_public"])
                old_report = DiagnosticReport(results=[prior, independent])
                new_report = DiagnosticReport(results=[result, independent])
                assert new_report.score == 82 and old_report.score == (78 if old_severity is Severity.INFO else 82)
                assert analyze(new_report.results).to_dict() == analyze(old_report.results).to_dict()
                assert suggested_repair_actions(new_report) == suggested_repair_actions(old_report) == ["dns.flush_cache"]
        forbidden.assert_not_called()
    finally:
        i18n.set_language(old_lang)


def test_independent_missing_invalid_and_loopback_outcomes_unchanged(monkeypatch):
    old_lang = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    forbidden = _guard(monkeypatch)
    many = ("8.8.8.8", "1.1.1.1", "9.9.9.9", "8.8.4.4", "1.0.0.1")
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            for virtual in (False, True):
                for hosts, probe, listening, severity, actions in (
                    (("0.0.0.0", *many), False, False, Severity.WARN, ["dns.restore_dhcp"]),
                    (("255.255.255.255", *many), False, False, Severity.WARN, ["dns.restore_dhcp"]),
                    (("127.0.0.53", *many), False, False, Severity.OK, []),
                    (("127.0.0.53", *many), True, True, Severity.INFO, []),
                    (("127.0.0.53", *many), True, False, Severity.INFO, []),
                    (("127.0.0.53", "0.0.0.0", *many), True, False, Severity.WARN, ["dns.restore_dhcp"]),
                ):
                    result, loopback = _run(_adapter(hosts, is_virtual=virtual), monkeypatch,
                                            allow_probe=probe, listening=listening)
                    assert result.severity is severity
                    assert result.action_ids == ([] if virtual else actions)
                    assert result.advice == ([i18n.t("check.dns_server.advice.invalid_addr")] if actions else [])
                    if probe:
                        loopback.assert_called_once_with("127.0.0.53")
                        metric = _metric(result, "metric.loopback_dns")
                        assert metric.ok is (True if listening else None)
                    else:
                        loopback.assert_not_called()
                        if "127.0.0.53" in hosts:
                            assert _metric(result, "metric.loopback_dns").ok is None
                    assert _metric(result, "metric.dns_count").ok is None
                    assert _metric(result, dns.DNS_CATALOG_METRIC).ok is None
                    assert result.evidence["servers"] == list(hosts)
                for primary, severity, count_ok, summary, actions in (
                    (_adapter(is_virtual=virtual, dns_v4_confirmed_empty=True,
                              dns_v6_confirmed_empty=True), Severity.CRITICAL, False, "", ["dns.restore_dhcp"]),
                    (_adapter(dns_v4_confirmed_empty=True), Severity.SKIP, None, "summary_ipv6_unknown", []),
                    (_adapter(v6=("2001:db8::53",), dns_v4_confirmed_empty=True),
                     Severity.SKIP, None, "summary_ipv6_unverified", []),
                    (_adapter(), Severity.SKIP, "absent", "summary_configuration_unknown", []),
                    (None, Severity.SKIP, "absent", "summary_no_primary", []),
                ):
                    result, loopback = _run(primary, monkeypatch)
                    loopback.assert_not_called()
                    assert result.severity is severity and result.action_ids == ([] if virtual else actions)
                    assert result.summary_key == ("check.dns_server." + summary if summary else "")
                    counts = [m for m in result.metrics if m.name in ("metric.dns_count", "metric.dns_servers_ipv4_count")]
                    if count_ok == "absent":
                        assert not counts
                    else:
                        assert len(counts) == 1 and counts[0].value == "0" and counts[0].ok is count_ok
                    assert not any(m.name == dns.DNS_CATALOG_METRIC for m in result.metrics)
        forbidden.assert_not_called()
    finally:
        i18n.set_language(old_lang)


class _State(QObject):
    report_changed = Signal(object)
    def __init__(self, report):
        super().__init__()
        self.report = report
        self.report_historical = False


def test_actual_bilingual_dns_catalog_detail_page_exports_and_legacy(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication(["dns-list-facts", "-platform", "offscreen"])
    old_lang = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    forbidden = _guard(monkeypatch)
    i18n.set_language("zh")
    # Stored old summary keys and metric literals remain unchanged and still relocalize
    # only through the same legacy key mechanism already supported by the renderer.
    legacy = CheckResult("dns_server", "check.dns_server.title", "check.dns_server.category",
                         severity=Severity.INFO, summary=i18n.t("check.dns_server.problem.overseas"),
                         metrics=[Metric("metric.dns_route", i18n.t("value.overseas_only"),
                                         i18n.t("check.dns_server.note.overseas"), False),
                                  Metric("metric.dns_owner", "8.8.8.8=" + i18n.t("dns.owner.google"),
                                         i18n.t("check.dns_server.note.owner_known"), True)],
                         evidence={"servers": ["8.8.8.8"], "labeled": [{"ip": "8.8.8.8", "owner": "dns.owner.google"}]})
    legacy_report = DiagnosticReport(results=[legacy])
    legacy_snapshot = legacy_report.to_dict()
    historical_key_args = {"mode": "value.manual_specified", "head_parts": [
        {"key": "check.dns_server.owner_pair_full", "args": {"ip": "8.8.8.8", "owner": "dns.owner.google"}}]}
    from core.i18n_args import resolve_args
    from app.ui.i18n_ui import tr_result_summary
    keyed_history = CheckResult("dns_server", "check.dns_server.title", "check.dns_server.category",
                                summary_key="check.dns_server.summary_ok", summary_args=historical_key_args)
    keyed_snapshot = keyed_history.to_dict()
    state = _State(legacy_report)
    diagnose, dns_page = DiagnosePage(state), DnsPage(state)
    for page in (diagnose, dns_page):
        page.setStyleSheet(QSS)
        page.resize(1080, 700)
        page.show()
    exporter = report_module.ReportExporter(out_dir=str(tmp_path))
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            result, loopback = _run(_adapter(("8.8.8.8", "10.0.0.53", "210.2.4.8", "1.1.1.1", "192.0.2.53")), monkeypatch)
            loopback.assert_not_called()
            current = DiagnosticReport(host="synthetic-host", results=[result])
            snapshot = current.to_dict()
            state.report = current
            state.report_historical = False
            state.report_changed.emit(current)
            diagnose.retranslate()
            dns_page.retranslate()
            app.processEvents()
            catalog = _metric(result, dns.DNS_CATALOG_METRIC)
            assert diagnose._detail_result is result and diagnose.detail_view.isVisible()
            detail = diagnose.detail_view.toPlainText()
            assert catalog.value in detail and catalog.note in detail
            assert diagnose.detail_view.viewport().width() > 0 and diagnose.detail_view.viewport().height() > 0
            assert html.escape(catalog.value) + "&nbsp;&nbsp;<span" in diagnose._render_html(result)
            assert i18n.t("dns.owner.custom") not in catalog.value
            assert i18n.t("dns.owner.loopback") not in catalog.value
            assert i18n.t("dns.owner.google") not in catalog.value
            assert i18n.t("check.dns_server.note.owner_known") not in catalog.note
            labels = [label for i in range(dns_page.cur_body.count())
                      for label in dns_page.cur_body.itemAt(i).widget().findChildren(QLabel)]
            # Hints may be the direct row widget rather than a child.
            labels += [dns_page.cur_body.itemAt(i).widget() for i in range(dns_page.cur_body.count())
                       if isinstance(dns_page.cur_body.itemAt(i).widget(), QLabel)]
            assert any(label.text() == catalog.note for label in labels)
            for address in result.evidence["servers"]:
                key, = [label for label in labels if label.text() == address]
                value, = [label for label in key.parentWidget().findChildren(QLabel) if label is not key]
                assert value.textFormat() == key.textFormat() == Qt.TextFormat.PlainText
                assert value.text() == i18n.t(dns.dns_catalog_label_key(address))
            h = exporter.export_html(current, str(tmp_path / (lang + ".html")))
            x = exporter.export_text(current, str(tmp_path / (lang + ".txt")))
            j = exporter.export_json(current, str(tmp_path / (lang + ".json")))
            html_text, txt_text = Path(h).read_text(encoding="utf-8"), Path(x).read_text(encoding="utf-8")
            exact_row = (f'<tr><th scope="row">{html.escape(i18n.t(dns.DNS_CATALOG_METRIC))}</th>'
                         f'<td class="mono na">{html.escape(catalog.value)}</td>'
                         f'<td class="note">{html.escape(catalog.note)}</td></tr>')
            assert exact_row in html_text and catalog.value in txt_text and catalog.note in txt_text
            data = json.loads(Path(j).read_text(encoding="utf-8"))
            assert data == snapshot and CheckResult.from_dict(data["results"][0]).to_dict() == result.to_dict()
            assert current.to_dict() == snapshot
            state.report = legacy_report
            state.report_historical = True
            state.report_changed.emit(legacy_report)
            diagnose.retranslate()
            dns_page.retranslate()
            app.processEvents()
            assert diagnose._detail_result is legacy
            plain = diagnose.detail_view.toPlainText()
            legacy_html = report_module._build_html(legacy_report, historical=True)
            legacy_text = report_module._build_text(legacy_report, historical=True)
            for metric in legacy.metrics:
                assert metric.value in plain and metric.note in plain
                assert html.escape(metric.value) in legacy_html and html.escape(metric.note) in legacy_html
                assert metric.value in legacy_text and metric.note in legacy_text
            assert legacy_report.to_dict() == legacy_snapshot and legacy_report.score == 96
            assert json.loads(legacy_report.to_json()) == legacy_snapshot
            legacy_labels = [label for i in range(dns_page.cur_body.count())
                             for label in dns_page.cur_body.itemAt(i).widget().findChildren(QLabel)]
            key, = [label for label in legacy_labels if label.text() == "8.8.8.8"]
            val, = [label for label in key.parentWidget().findChildren(QLabel) if label is not key]
            assert val.text() == DNS_VENDORS["8.8.8.8"]
            assert tr_result_summary(keyed_history) == i18n.t("check.dns_server.summary_ok", **resolve_args(historical_key_args))
            assert keyed_history.to_dict() == keyed_snapshot
        forbidden.assert_not_called()
    finally:
        for page in (diagnose, dns_page):
            page.close()
            page.deleteLater()
        i18n.set_language(old_lang)
        app.processEvents()
