"""Diagnose synthetic Windows adapter snapshots without any probes."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.checks import dns_server_check as dns
from core.models import Severity
from core import platform_win as pw
from core.platform_win import AdapterInfo


def adapter(name="Lab", status="Up", v4=(), v6=(), **observations):
    return AdapterInfo(name=name, description="Synthetic adapter", status=status,
                       dns_v4=list(v4), dns_v6=list(v6), **observations)


class DnsIPv6ConfigTests(unittest.TestCase):
    def run_check(self, main, adapters=None, fallback=None):
        ctx = SimpleNamespace(primary=main, adapters=adapters or [main], allow_probe=True)
        with patch.object(dns, "_netsh_servers", return_value=(fallback or {}, {})) as netsh, \
                patch.object(dns.socket, "create_connection") as connect:
            result = dns.DnsServerCheck().run(ctx)
        connect.assert_not_called()
        if main is None:
            netsh.assert_not_called()
        return result

    def test_configured_ipv6_only_is_not_scored_even_for_loopback(self):
        for address in ("::1", "2001:db8::53", "fe80::53%9"):
            with self.subTest(address=address):
                result = self.run_check(adapter(v6=[address]))
                self.assertIs(result.severity, Severity.SKIP)
                self.assertEqual(result.evidence["ipv6_configured"][0]["servers"], [address])
                self.assertEqual(result.evidence["servers"], [])
                self.assertEqual(result.action_ids, [])

    def test_no_ipv4_primary_reports_only_active_ipv6_adapters_without_selecting_one(self):
        for v6 in ([], ["2001:db8::53"]):
            with self.subTest(v6=v6):
                result = self.run_check(
                    None, [adapter("Wi-Fi", v4=["192.0.2.53"], v6=v6),
                           adapter("Unused", status="Disconnected", v6=["2001:db8::54"])],
                )
                self.assertEqual(result.evidence["ipv6_configured"],
                                 [{"interface": "Wi-Fi", "servers": v6}] if v6 else [])
                self.assertIs(result.severity, Severity.SKIP)
                self.assertEqual(result.summary_key, "check.dns_server.summary_no_primary")
                self.assertFalse(result.evidence["primary_identified"])
                self.assertEqual(result.action_ids, [])
                self.assertEqual(result.advice, [])
                self.assertNotIn("metric.dns_count", [m.name for m in result.metrics])

    def test_dual_stack_keeps_ipv4_evidence_and_does_not_probe_ipv6(self):
        result = self.run_check(adapter(v4=["192.0.2.53"], v6=["::1"]))
        self.assertEqual(result.evidence["servers"], ["192.0.2.53"])
        self.assertEqual(result.evidence["ipv6_configured"][0]["servers"], ["::1"])
        self.assertIs(result.severity, Severity.OK)
        self.assertEqual(result.action_ids, [])

    def test_only_confirmed_empty_families_trigger_no_dns_warning(self):
        def family(kind, servers):
            return {"AddressFamily": kind, "ServerAddresses": servers}

        both_empty = [family(2, []), family("InterNetworkV6", [])]
        mixed_v6 = [family("IPv4", []), family(23, ["2001:db8::53"])]
        duplicate = [family(2, []), family("IPv4", []), family(23, [])]
        for rows, empty, severity, suffix in (
            ([], (False, False), Severity.SKIP, "summary_configuration_unknown"),
            ([family(2, None), family(23, "")], (False, False), Severity.SKIP, "summary_configuration_unknown"),
            ([family(2, []), family(23, ["::", "ff02::1", "not-an-address", 42])],
             (True, False), Severity.SKIP, "summary_ipv6_unknown"),
            ([family(2, [])], (True, False), Severity.SKIP, "summary_ipv6_unknown"),
            (duplicate, (False, True), Severity.SKIP, "summary_configuration_unknown"),
            (mixed_v6, (True, False), Severity.SKIP, "summary_ipv6_unverified"),
            ([family(23, ["2001:db8::53"])], (False, False), Severity.SKIP,
             "summary_ipv4_unknown_ipv6_configured"),
            (both_empty, (True, True), Severity.CRITICAL, ""),
        ):
            with self.subTest(rows=rows):
                with patch.object(pw, "run_ps_json", return_value=[{"Name": "Lab", "Dns": rows}]):
                    primary, = pw.collect_adapters()
                self.assertEqual((primary.dns_v4_confirmed_empty, primary.dns_v6_confirmed_empty),
                                 empty)
                result = self.run_check(primary)
                self.assertIs(result.severity, severity)
                self.assertEqual(result.action_ids, ["dns.restore_dhcp"] if not suffix else [])
                if suffix:
                    self.assertEqual(result.advice, [])
                    self.assertEqual(result.summary_key, "check.dns_server."+suffix)
                if not empty[0]:
                    self.assertFalse(any(m.name in {"metric.dns_count", "metric.dns_servers_ipv4_count"}
                                         for m in result.metrics))
        self._check_page_configuration_evidence()

    def _check_page_configuration_evidence(self):
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtWidgets import QApplication, QLabel
        from app.ui.pages.dns import DNS_VENDORS, DnsPage
        from app.ui.theme import T
        from app.ui.widgets import SeverityBadge
        from core import i18n
        from core.models import CheckResult, DiagnosticReport

        class State(QObject):
            report_changed = Signal(object)
            report = None

        app = QApplication.instance() or QApplication(["dns-config-display-test", "-platform", "offscreen"])
        orig = i18n.get_language()
        page = None
        try:
            i18n.set_language("en")
            state = State()
            page = DnsPage(state)
            scoped_v6 = "fe80::1%<br>synthetic"
            known = "1.1.1.1"
            custom = "192.0.2.53"
            for mode in ("unknown", "empty", "v6", "failed", "failed-skip", "no-primary", "v4-vendor"):
                failed = mode in {"failed", "failed-skip"}
                evidence = {"interface":"<synthetic adapter>", "servers":[]}
                severity = Severity.SKIP
                if mode in {"empty", "failed"}:
                    evidence |= {"ipv4_confirmed_empty":True,"ipv6_confirmed_empty":True}
                    severity = Severity.CRITICAL
                if mode == "v6":
                    evidence["ipv6_configured"] = [{"interface":"Lab","servers":["2001:db8::53", scoped_v6]}]
                if mode == "v4-vendor" or failed:
                    evidence["servers"] = [known, custom]
                if failed:
                    evidence["ipv6_configured"] = [{"servers": ["2001:db8::53", scoped_v6]}]
                if mode == "v4-vendor":
                    severity = Severity.WARN
                if mode == "no-primary":
                    evidence["primary_identified"] = False
                result = CheckResult(check_id="dns_server", title="Synthetic DNS", category="DNS",
                                     summary="Synthetic result", severity=severity, evidence=evidence,
                                     error="synthetic read failure" if failed else "")
                state.report = DiagnosticReport(results=[result])
                state.report_changed.emit(state.report)
                for language in ("en", "zh"):
                    i18n.set_language(language)
                    page.retranslate()
                    labels = [
                        label for i in range(page.cur_body.count())
                        for label in page.cur_body.itemAt(i).widget().findChildren(QLabel)
                    ]
                    texts = [label.text() for label in labels]
                    empty,unknown = (i18n.t("status.not_configured"),
                                     i18n.t("check.dns_server.value_configuration_unknown"))
                    assert (empty in texts) == (mode == "empty")
                    assert (unknown in texts) == (mode not in {"empty", "v4-vendor"})
                    badge = page.cur_body.itemAt(0).widget().findChild(SeverityBadge)
                    assert badge._sev == ("failed" if failed else severity.value)
                    if failed:
                        assert known not in texts and custom not in texts
                    if mode == "v4-vendor":
                        for address, owner in ((known, DNS_VENDORS[known]), (custom, i18n.t("dns.owner.custom"))):
                            key = next(label for label in labels if label.text() == address)
                            value = next(label for label in key.parentWidget().findChildren(QLabel) if label is not key)
                            assert key.textFormat() == value.textFormat() == Qt.TextFormat.PlainText
                            assert value.text() == owner
                            assert value.styleSheet() == f"color:{T.TEXT};"
                    ipv6_labels = [label for label in labels if scoped_v6 in label.text()]
                    assert bool(ipv6_labels) == (mode == "v6")
                    if ipv6_labels:
                        assert ipv6_labels[0].text() == f"2001:db8::53, {scoped_v6}"
                        assert ipv6_labels[0].textFormat() == Qt.TextFormat.PlainText
                    raw = [label for label in labels if label.text()=="<synthetic adapter>"]
                    assert bool(raw) == (not failed and mode != "no-primary")
                    if raw:
                        assert raw[0].textFormat() == Qt.TextFormat.PlainText
            state.report_changed.emit(DiagnosticReport(results=[]))
            assert page.cur_body.count() == 1
            assert page.cur_body.itemAt(0).widget().text() == i18n.t("page.dns.not_included")
        finally:
            if page is not None:
                page.close()
                page.deleteLater()
                app.processEvents()
            i18n.set_language(orig)

    def test_ipv4_fallback_is_still_used_when_ipv6_is_also_reported(self):
        result = self.run_check(adapter(v6=["2001:db8::53"], dns_v4_confirmed_empty=True),
                                fallback={"Lab": ["192.0.2.53"]})
        self.assertEqual(result.evidence["servers"], ["192.0.2.53"])
        self.assertEqual(result.evidence["ipv6_configured"][0]["servers"], ["2001:db8::53"])
        self.assertIs(result.severity, Severity.OK)
