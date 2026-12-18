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

    def test_ipv4_fallback_is_still_used_when_ipv6_is_also_reported(self):
        result = self.run_check(adapter(v6=["2001:db8::53"], dns_v4_confirmed_empty=True),
                                fallback={"Lab": ["192.0.2.53"]})
        self.assertEqual(result.evidence["servers"], ["192.0.2.53"])
        self.assertEqual(result.evidence["ipv6_configured"][0]["servers"], ["2001:db8::53"])
        self.assertIs(result.severity, Severity.OK)
