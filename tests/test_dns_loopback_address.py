"""Configured loopback address is used without making actual TCP connections."""
import unittest
from unittest.mock import MagicMock, patch

from core.checks import dns_server_check as dns


class DnsLoopbackAddressTests(unittest.TestCase):
    def test_probes_the_exact_ipv4_loopback_address(self):
        with patch.object(dns.socket, "create_connection", return_value=MagicMock()) as connect:
            self.assertTrue(dns._loopback_dns_listening("127.0.0.53"))
        connect.assert_called_once_with(("127.0.0.53", 53), timeout=dns.DNS_PROBE_TIMEOUT)

    def test_refuses_non_ipv4_loopback_targets_without_contacting_them(self):
        for host in ("192.0.2.53", "127.invalid", "127.0.0.999", "::1", "localhost", 0x7f000035):
            with self.subTest(host=host), patch.object(dns.socket, "create_connection") as connect:
                self.assertFalse(dns._loopback_dns_listening(host))
                connect.assert_not_called()
