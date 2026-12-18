import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.checks import proxy_check as proxy
from core.models import Severity


class PacOfflineTests(unittest.TestCase):
    def test_disabled_does_not_touch_filesystem_or_socket(self):
        for url in ("https://example.invalid/proxy.pac",
                    "file:///C:/local/proxy.pac", "file:///Z:/mapped/proxy.pac",
                    "file://host.invalid/share/proxy.pac"):
            with self.subTest(url=url), patch("os.path.isfile") as file_exists, \
                    patch.object(proxy.socket, "create_connection") as connect:
                self.assertIsNone(proxy._check_pac(url, allow_probe=False)[0])
                file_exists.assert_not_called()
                connect.assert_not_called()

    def test_disabled_file_pac_is_not_reported_missing(self):
        settings = proxy.ProxySettings(auto_config_url="file://host.invalid/share/proxy.pac")
        with patch.object(proxy, "_read_registry", return_value=settings), \
                patch.object(proxy, "_winhttp_proxy", return_value=""), \
                patch("os.path.isfile", return_value=False) as file_exists:
            result = proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False))
        self.assertIs(result.severity, Severity.OK)
        self.assertIsNone(result.evidence["pac_reachable"])
        self.assertEqual(result.action_ids, [])
        file_exists.assert_not_called()
