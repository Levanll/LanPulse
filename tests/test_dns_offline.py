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
        for address in ("127.0.0.1", "::1"):
            with self.subTest(address=address):
                result, probe = self.check(False, [address])
                probe.assert_not_called()
                self.assertIs(result.severity, Severity.OK)
                self.assertEqual(result.action_ids, [])
                metric = next(m for m in result.metrics if m.name == "metric.loopback_dns")
                self.assertIsNone(metric.ok)

    def test_offline_checks_still_report_invalid_configuration(self):
        result, probe = self.check(False, ["127.0.0.1", "0.0.0.0"])
        probe.assert_not_called()
        self.assertIs(result.severity, Severity.WARN)
        self.assertIn("dns.restore_dhcp", result.action_ids)

    def test_enabled_loopback_keeps_existing_diagnosis(self):
        for listening, expected in ((True, Severity.INFO), (False, Severity.WARN)):
            with self.subTest(listening=listening):
                result, probe = self.check(True, ["127.0.0.1"], listening)
                probe.assert_called_once_with()
                self.assertIs(result.severity, expected)
