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

    def test_defaults_and_existing_ipv4_preserve_winhttp_evidence(self):
        self.assertEqual(proxy._parse_server("::1;[::1];http=127.0.0.1:8080;example.invalid"),
                         [("::1", 80), ("::1", 80), ("127.0.0.1", 8080), ("example.invalid", 80)])


        settings = proxy.ProxySettings(enable=0)
        for raw, code, state, summary in [
            ("Direct access (no proxy server).", 0, "", "summary_direct"),
            ("直接访问（无代理服务器）。", 0, "", "summary_direct"),
            ("Proxy Server(s) : direct.example.invalid:8080", 0, "direct.example.invalid:8080", "summary_winhttp_configured"),
            ("Proxy Server(s) : proxy.example.invalid:8080", 5, None, "summary_winhttp_unverified"),
            ("unexpected output", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s):", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): (null)", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): This is not a proxy", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): 127.0.0.1:99999", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): 999.999.0.1:80", 0, None, "summary_winhttp_unverified"),
            ("Direct access (no proxy server).\nProxy Server(s):", 0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): a.invalid:8080\nProxy Server(s): b.invalid:8080",
             0, None, "summary_winhttp_unverified"),
            ("Proxy Server(s): http=a.invalid:80;https=[2001:db8::1]:443", 0,
             "http=a.invalid:80;https=[2001:db8::1]:443", "summary_winhttp_configured"),
            ("Direct access (no proxy server).\nProxy Server(s) : proxy.example.invalid:8080",
             0, None, "summary_winhttp_unverified"),
        ]:
            with self.subTest(raw=raw, status=code), patch.object(
                proxy, "_read_registry", return_value=settings,
            ), patch.object(proxy.socket, "create_connection") as socket_connect:
                ctx = SimpleNamespace(allow_probe=False, cmd=lambda *a, **k: (code, raw))
                result = proxy.ProxyCheck().run(ctx)
                self.assertEqual(result.summary_key, f"check.proxy.{summary}")
                self.assertEqual(result.evidence["winhttp"], state or "")
                self.assertEqual(result.evidence["winhttp_observed"], state is not None)
                self.assertEqual(result.action_ids, [])
                socket_connect.assert_not_called()
