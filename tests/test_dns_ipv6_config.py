"""Diagnose synthetic Windows adapter snapshots without any probes."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.checks import dns_server_check as dns
from core.models import Severity
from core.platform_win import AdapterInfo


def adapter(name="Lab", status="Up", v4=(), v6=()):
    return AdapterInfo(name=name, description="Synthetic adapter", status=status,
                       dns_v4=list(v4), dns_v6=list(v6))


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

    def test_empty_or_invalid_ipv6_keeps_existing_missing_dns(self):
        for values in ([], ["::", "ff02::1", "not-an-address", 42]):
            with self.subTest(values=values):
                result = self.run_check(adapter(v6=values))
                self.assertIs(result.severity, Severity.CRITICAL)
                self.assertIn("dns.restore_dhcp", result.action_ids)

    def test_ipv4_fallback_is_still_used_when_ipv6_is_also_reported(self):
        result = self.run_check(adapter(v6=["2001:db8::53"]), fallback={"Lab": ["192.0.2.53"]})
        self.assertEqual(result.evidence["servers"], ["192.0.2.53"])
        self.assertEqual(result.evidence["ipv6_configured"][0]["servers"], ["2001:db8::53"])
        self.assertIs(result.severity, Severity.OK)
