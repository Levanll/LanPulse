"""Synthetic DNS configuration checks; no system configuration or network I/O."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.checks import dns_server_check as dns
from core.models import Severity


def context(allow_probe, servers):
    primary = SimpleNamespace(name="Lab", description="Synthetic adapter", dns_v4=servers,
                              dhcp=True, is_virtual=False)
    return SimpleNamespace(primary=primary, adapters=[primary], allow_probe=allow_probe)


class DnsOfflineTests(unittest.TestCase):
    def check(self, allow_probe, servers, listening=False):
        with patch.object(dns, "_netsh_servers", return_value=({}, {})), \
                patch.object(dns, "_loopback_dns_listening", return_value=listening) as probe:
            result = dns.DnsServerCheck().run(context(allow_probe, servers))
        return result, probe

    def test_disabled_loopback_is_unverified_not_broken(self):
        result, probe = self.check(False, ["127.0.0.1"])
        probe.assert_not_called()
        self.assertIs(result.severity, Severity.OK)
        self.assertEqual(result.action_ids, [])
        metric = next(m for m in result.metrics if m.name == "metric.loopback_dns")
        self.assertIsNone(metric.ok)
        # With no reliable netsh source, an IPv4 DHCP address lease does not
        # establish where DNS configuration came from.
        self.assertIsNone(result.evidence["static"])
        self.assertEqual(result.summary_args["mode"], "value.dns_source_unknown")

        for label, address, expected, mode in (
            ("Statically Configured DNS Servers", "192.0.2.53", True, "value.manual_specified"),
            ("DNS servers configured through DHCP", "192.0.2.53", False, "value.dhcp_issued"),
            ("通过 DHCP 配置的 DNS 服务器", "192.0.2.53", False, "value.dhcp_issued"),
            ("DNS Servers", "192.0.2.53", None, "value.dns_source_unknown"),
            ("Statically Configured DNS Servers", "192.0.2.99", None, "value.dns_source_unknown"),
        ):
            with self.subTest(label=label, address=address):
                ctx = context(False, ["192.0.2.53"])
                ctx.cmd = lambda *a, **kw: (0, f'Configuration for interface "Lab"\n{label}: {address}')
                checked = dns.DnsServerCheck().run(ctx)
                self.assertEqual(checked.summary_args["mode"], mode)
                self.assertIs(checked.evidence["static"], expected)
                self.assertEqual(checked.evidence["servers"], ["192.0.2.53"])
                self.assertIs(checked.severity, Severity.OK)
                self.assertEqual(checked.action_ids, [])

        known = "Statically Configured DNS Servers"
        for second in ("DNS servers configured through DHCP", "DNS Servers"):
            with self.subTest(conflicting_source=second):
                body = (f'Configuration for interface "Lab"\n'
                        f'{known}: 192.0.2.53\n{second}: 192.0.2.53')
                servers, sources = dns.parse_netsh_dnsservers(body)
                self.assertEqual(servers, {"Lab": ["192.0.2.53"]})
                self.assertNotIn("Lab", sources)


    def test_offline_checks_still_report_invalid_configuration(self):
        result, probe = self.check(False, ["127.0.0.1", "0.0.0.0"])
        probe.assert_not_called()
        self.assertIs(result.severity, Severity.WARN)
        self.assertIn("dns.restore_dhcp", result.action_ids)

    def test_loopback_tcp_result_alone_cannot_offer_dns_repair(self):
        for listening in (True, False):
            with self.subTest(listening=listening):
                result, probe = self.check(True, ["127.0.0.53"], listening)
                probe.assert_called_once_with("127.0.0.53")
                self.assertIs(result.severity, Severity.INFO)
                self.assertEqual(result.advice, [])
                self.assertEqual(result.action_ids, [])
                metric = next(m for m in result.metrics if m.name == "metric.loopback_dns")
                self.assertIs(metric.ok, True if listening else None)
        mixed, _ = self.check(True, ["127.0.0.53", "0.0.0.0"], False)
        self.assertIs(mixed.severity, Severity.WARN)
        self.assertIn("dns.restore_dhcp", mixed.action_ids)
