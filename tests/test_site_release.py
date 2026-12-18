import hashlib
import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler

from tools.check_site import (
    _ChecksumRedirects, published_release_errors, release_asset_errors,
    release_checksum_errors, release_urls,
)


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        tag, _, urls = release_urls("1.4.0")
        binary_names = list(urls)[:2]
        self.hashes = {n: hashlib.sha256(n.encode()).hexdigest() for n in binary_names}
        self.checksum = "".join(f"{h.upper()}  {name}\r\n" for name, h in self.hashes.items()).encode()
        self.data = {
            "tag_name": tag,
            "draft": False,
            "prerelease": False,
            "assets": [{"name": name, "size": 1, "state": "uploaded",
                        "browser_download_url": url}
                       for name, url in urls.items()],
        }
        for asset in self.data["assets"]:
            if asset["name"] in self.hashes:
                asset["digest"] = "sha256:" + self.hashes[asset["name"]]
        self._set_checksum(self.checksum)

    def _set_checksum(self, body):
        checksum_asset = self.data["assets"][-1]
        checksum_asset["size"] = len(body)
        checksum_asset["digest"] = "sha256:" + hashlib.sha256(body).hexdigest()

    def errors(self):
        return release_asset_errors(self.data, "1.4.0")

    def test_accepts_three_published_assets(self):
        self.assertEqual(self.errors(), [])

        for token in ("", "synthetic-metadata-token"):
            with self.subTest(authenticated=bool(token)), patch.dict(
                os.environ, {"LANPULSE_PAGES_GITHUB_TOKEN": token},
            ), patch("tools.check_site.urlopen", return_value=io.BytesIO(
                json.dumps(self.data).encode(),
            )) as opener, patch("tools.check_site._fetch_checksum",
                                 return_value=self.checksum) as checksum_fetch:
                self.assertEqual(published_release_errors("1.4.0"), [])
                checksum_fetch.assert_called_once_with(release_urls("1.4.0")[2]["SHA256SUMS.txt"])
                request, = opener.call_args.args
                self.assertEqual(request.full_url,
                                 "https://api.github.com/repos/Levanll/LanPulse/releases/tags/v1.4.0")
                self.assertEqual(request.get_header("Authorization"), f"Bearer {token}" if token else None)
                self.assertEqual(opener.call_args.kwargs, {"timeout": 15})
                redirect = HTTPRedirectHandler().redirect_request(
                    request, None, 302, "Found", {}, "https://example.invalid/",
                )
                self.assertIsNone(redirect.get_header("Authorization"))

        self.assertEqual(release_checksum_errors(self.data, "1.4.0", self.checksum), [])
        self.assertIn("size mismatch", release_checksum_errors(self.data, "1.4.0", self.checksum + b"x")[0])
        renamed = self.checksum.replace(b"Setup.exe", b"Setup.EXE")
        self.assertIn("digest", release_checksum_errors(self.data, "1.4.0", renamed)[0])
        lines = self.checksum.splitlines(keepends=True)
        for payload in (lines[0] * 2, lines[0], renamed, self.checksum[:-1] + b"\xff",
                        b"0" * 64 + lines[0][64:] + lines[1]):
            self._set_checksum(payload)
            self.assertTrue(release_checksum_errors(self.data, "1.4.0", payload))
        self._set_checksum(b"a" * 4097)
        self.assertTrue(self.errors())

        req = opener.call_args.args[0]
        for url in ("http://release-assets.githubusercontent.com/a",
                    "https://github.com@odd.example/a", "https://external.example/a"):
            with self.assertRaises(URLError):
                _ChecksumRedirects().redirect_request(req, None, 302, "Found", {}, url)
        trusted = _ChecksumRedirects().redirect_request(
            req, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/a")
        self.assertIsNone(trusted.get_header("Authorization"))

    def test_rejects_incomplete_release(self):
        self.data["assets"].pop()
        self.assertIn("SHA256SUMS.txt", self.errors()[0])
        with patch("tools.check_site.urlopen", side_effect=HTTPError(
            "https://api.github.com", 403, "synthetic diagnostic string", {}, None,
        )):
            self.assertEqual(published_release_errors("1.4.0"),
                             ["Could not verify v1.4.0: HTTP 403"])

    def test_rejects_wrong_tag_and_unpublished_release(self):
        for key, value in [("tag_name", "v9.0.0"), ("draft", True), ("prerelease", True)]:
            with self.subTest(key=key):
                original = self.data[key]
                self.data[key] = value
                self.assertTrue(self.errors())
                self.data[key] = original

    def test_rejects_unavailable_assets(self):
        for key, value in [("size", 0), ("state", "new"),
                           ("browser_download_url", "https://example.com/bad")]:
            with self.subTest(key=key):
                asset = self.data["assets"][0]
                original = asset[key]
                asset[key] = value
                self.assertTrue(self.errors())
                asset[key] = original

    def test_rejects_duplicate_assets(self):
        self.data["assets"].append(self.data["assets"][0])
        self.assertTrue(self.errors())
