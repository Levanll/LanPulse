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


class PacFileUriTests(unittest.TestCase):
    def test_remote_or_ambiguous_file_uri_is_not_probed(self):
        uris = (
            "file://host.invalid/share/proxy.pac", "file:////host.invalid/share/proxy.pac",
            "file://///host.invalid/share/proxy.pac", "file://localhost//host.invalid/share/proxy.pac",
            r"file://\\host.invalid\share\proxy.pac", "file:///%2Fhost.invalid/share/proxy.pac",
            "file://localhost/C:/proxy.pac?unexpected=1", "file:///C:/proxy%00.pac",
        )
        for uri in uris:
            with self.subTest(uri=uri), patch("os.path.isfile") as file_exists, \
                    patch.object(proxy.socket, "create_connection") as connect:
                self.assertIsNone(proxy._check_pac(uri)[0])
                file_exists.assert_not_called()
                connect.assert_not_called()

    def test_local_fixed_drive_supports_explicit_paths_only(self):
        for uri in ("file:///C:/test%20path/proxy.pac", "file://localhost/C:/test%20path/proxy.pac",
                    "file://C:/test%20path/proxy.pac"):
            with self.subTest(uri=uri), patch.object(proxy, "_fixed_local_drive", return_value=True) as fixed, \
                    patch("os.path.isfile", return_value=True) as file_exists:
                self.assertTrue(proxy._check_pac(uri)[0])
                fixed.assert_called_once_with("C:\\")
                file_exists.assert_called_once_with("C:\\test path\\proxy.pac")

    def test_network_or_unknown_drive_is_not_probed(self):
        with patch.object(proxy, "_fixed_local_drive", return_value=False) as fixed, \
                patch("os.path.isfile") as file_exists:
            self.assertIsNone(proxy._check_pac("file:///Z:/proxy.pac")[0])
        fixed.assert_called_once_with("Z:\\")
        file_exists.assert_not_called()

    def test_missing_explicit_fixed_drive_path_is_still_detected(self):
        with patch.object(proxy, "_fixed_local_drive", return_value=True), \
                patch("os.path.isfile", return_value=False):
            self.assertIs(proxy._check_pac("file:///C:/missing.pac")[0], False)

    def test_fixed_drive_classification_uses_only_drive_root(self):
        import ctypes

        get_drive_type = unittest.mock.Mock(side_effect=[3, 4, 0])
        api = SimpleNamespace(kernel32=SimpleNamespace(GetDriveTypeW=get_drive_type))
        with patch.object(proxy.sys, "platform", "win32"), patch.object(ctypes, "windll", api, create=True):
            self.assertTrue(proxy._fixed_local_drive("C:\\"))
            self.assertFalse(proxy._fixed_local_drive("Z:\\"))
            self.assertFalse(proxy._fixed_local_drive("Y:\\"))
        self.assertEqual([c.args[0].value for c in get_drive_type.call_args_list],
                         ["C:\\", "Z:\\", "Y:\\"])
