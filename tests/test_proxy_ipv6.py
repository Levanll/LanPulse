"""Read-only proxy diagnosis; no real networking or registry access."""
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from core.checks import proxy_check as proxy
from core.models import Severity


class IPv6ProxyTests(unittest.TestCase):
    def diagnose(self, server, *, allow_probe=True, closed=False):
        settings = proxy.ProxySettings(enable=1, server=server)
        with patch.object(proxy, "_read_registry", return_value=settings), \
                patch.object(proxy, "_winhttp_proxy", return_value=""), \
                patch.object(proxy.socket, "create_connection") as connect:
            if closed:
                connect.side_effect = ConnectionRefusedError()
            else:
                connect.return_value = MagicMock()
            result = proxy.ProxyCheck().run(SimpleNamespace(allow_probe=allow_probe))
        return result, connect

    def test_bracketed_loopback_closed(self):
        result, connect = self.diagnose("http=[::1]:7890", closed=True)
        connect.assert_called_once_with(("::1", 7890), timeout=proxy.LOCAL_PROBE_TIMEOUT)
        self.assertIs(result.severity, Severity.CRITICAL)
        self.assertEqual(result.evidence["local_dead"], [("::1", 7890)])

    def test_expanded_loopback_listening(self):
        result, connect = self.diagnose("[0:0:0:0:0:0:0:1]:7890")
        connect.assert_called_once_with(("::1", 7890), timeout=proxy.LOCAL_PROBE_TIMEOUT)
        self.assertIs(result.severity, Severity.INFO)
        self.assertEqual(result.evidence["local_alive"], [("::1", 7890)])

    def test_remote_ipv6_and_malformed_port_do_not_probe(self):
        for endpoint in ("[2001:db8::1]:7890", "[::1]:0", "[::1]:65536", "[::1]:abc"):
            with self.subTest(endpoint=endpoint):
                result, connect = self.diagnose(endpoint)
                connect.assert_not_called()
                self.assertEqual(result.action_ids, [])

    def test_disabled_probe_never_connects(self):
        result, connect = self.diagnose("[::1]:7890", allow_probe=False)
        connect.assert_not_called()
        self.assertEqual(result.evidence["remote"], [])
        self.assertEqual(result.action_ids, [])

    def test_real_ipv6_loopback_with_synthetic_registry(self):
        try:
            listener = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        except OSError as exc:
            self.skipTest(f"IPv6 socket unavailable: {exc}")
        with listener:
            try:
                listener.bind(("::1", 0))
                listener.listen(1)
            except OSError as exc:
                self.skipTest(f"IPv6 loopback unavailable: {exc}")
            port = listener.getsockname()[1]
            settings = proxy.ProxySettings(enable=1, server=f"[::1]:{port}")
            with patch.object(proxy, "_read_registry", return_value=settings), \
                    patch.object(proxy, "_winhttp_proxy", return_value=""):
                result = proxy.ProxyCheck().run(SimpleNamespace(allow_probe=True))
            self.assertEqual(result.evidence["local_alive"], [("::1", port)])

    def test_defaults_and_existing_ipv4(self):
        self.assertEqual(proxy._parse_server("::1;[::1];http=127.0.0.1:8080;example.invalid"),
                         [("::1", 80), ("::1", 80), ("127.0.0.1", 8080), ("example.invalid", 80)])
