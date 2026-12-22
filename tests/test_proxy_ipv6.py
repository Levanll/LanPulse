"""Read-only proxy diagnosis; no real networking or registry access."""
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from core.checks import proxy_check as proxy
from core.models import Severity
from core.i18n import get_language, set_language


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
        self.assertIs(result.severity, Severity.WARN)
        self.assertEqual(result.action_ids, [])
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


        language = get_language()
        try:
            for lang, label in (("en", "Classic WinHTTP proxy not verified"), ("zh", "未核实传统 WinHTTP 代理")):
                set_language(lang)
                with patch.object(proxy, "_read_registry", return_value=settings):
                    ctx = SimpleNamespace(allow_probe=False, cmd=lambda *a, **k: (5, "synthetic"))
                    result = proxy.ProxyCheck().run(ctx)
                self.assertEqual(next(m.value for m in result.metrics if m.name == "metric.winhttp_proxy"), label)
        finally:
            set_language(language)

        from contextlib import nullcontext
        DWORD, QWORD, SZ, EXPAND_SZ, MULTI_SZ = 4, 11, 1, 2, 7
        for name, value, kind, expected in [
            ("missing_key", FileNotFoundError(), DWORD, proxy.ProxySettings()),
            ("ProxyEnable", FileNotFoundError(), DWORD, proxy.ProxySettings()),
            ("ProxyEnable", PermissionError("synthetic"), DWORD, None),
            ("ProxyEnable", "1", SZ, None),
            ("ProxyEnable", -1, DWORD, None),
            ("ProxyEnable", 1, QWORD, None),
            ("ProxyEnable", 2, DWORD, proxy.ProxySettings(enable=2)),
            ("ProxyServer", "a.invalid:80", DWORD, None),
            ("ProxyServer", "a.invalid:80", SZ, proxy.ProxySettings(server="a.invalid:80")),
            ("ProxyServer", PermissionError("synthetic"), SZ, None),
            ("AutoConfigURL", "https://example.invalid/a.pac", EXPAND_SZ,
             proxy.ProxySettings(auto_config_url="https://example.invalid/a.pac")),
            ("AutoConfigURL", ["synthetic"], MULTI_SZ, None),
        ]:
            def open_key(*_):
                if name == "missing_key":
                    raise value
                return nullcontext(object())

            def query(_key, field):
                if field != name:
                    raise FileNotFoundError()
                if isinstance(value, Exception):
                    raise value
                return value, kind

            fake = SimpleNamespace(HKEY_CURRENT_USER=1, OpenKey=open_key, QueryValueEx=query,
                                   REG_DWORD=DWORD, REG_SZ=SZ, REG_EXPAND_SZ=EXPAND_SZ)
            with self.subTest(registry_fixture=name), patch.dict(proxy.sys.modules, winreg=fake), patch.object(
                proxy.sys, "platform", "win32"
            ), patch.object(proxy.socket, "create_connection") as connect:
                self.assertEqual(proxy._read_registry(), expected)
                if expected is None:
                    cmd = MagicMock()
                    result = proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False, cmd=cmd))
                    self.assertIs(result.severity, Severity.SKIP)
                    self.assertEqual(result.action_ids, [])
                    cmd.assert_not_called()
                connect.assert_not_called()
