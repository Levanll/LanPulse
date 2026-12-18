import unittest

from tools.check_site import release_asset_errors, release_urls


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        tag, _, urls = release_urls("1.4.0")
        self.data = {
            "tag_name": tag,
            "draft": False,
            "prerelease": False,
            "assets": [{"name": name, "size": 1, "state": "uploaded",
                        "browser_download_url": url}
                       for name, url in urls.items()],
        }

    def errors(self):
        return release_asset_errors(self.data, "1.4.0")

    def test_accepts_three_published_assets(self):
        self.assertEqual(self.errors(), [])

    def test_rejects_incomplete_release(self):
        self.data["assets"].pop()
        self.assertIn("SHA256SUMS.txt", self.errors()[0])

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
