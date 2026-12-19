r"""站点自检：部署前挡住页面层面的常见错误。

本工具存在的原因与 check_consistency.py 相同——手工维护的静态页面必然
漂移，而没人会主动去点每个链接。检查项：

  1. 页面引用的本地资源（图片/CSS/JS）必须存在，且相对路径在 Pages 的
     目录结构下能解析（site/ 是站点根，en/ 是多一层）；
  2. 页面里写死的版本号必须与 core/branding.py 一致——否则发版后
     下载链接会指向不存在的文件；
  3. 下载链接的文件名必须与 installer 实际产出的命名一致；
  4. 双语页面必须互相链接（缺一侧用户会困在单语页面）；
  5. 站点必需文件齐全（index.html / style.css / en/index.html / favicon）。

用法：python tools/check_site.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

try:
    from _console import setup_console

    setup_console()
except ImportError:
    pass

from core.branding import VERSION  # noqa: E402

SITE = ROOT / "site"

REQUIRED = (
    "index.html",
    "style.css",
    "latest.json",
    "en/index.html",
    "assets/favicon.svg",
)

failures = 0


def check(msg: str, ok: bool, detail: str = "") -> bool:
    global failures
    mark = "[OK]  " if ok else "[FAIL]"
    print(f"  {mark} {msg}")
    if not ok:
        failures += 1
        if detail:
            print(f"         {detail}")
    return ok


def local_refs(html: str) -> list[str]:
    """提取页面里所有本地资源引用（img src / link href / script src）。"""
    refs: list[str] = []
    for m in re.finditer(r'<img[^>]+src="([^"]+)"', html):
        refs.append(m.group(1))
    for m in re.finditer(r'<link[^>]+href="([^"]+)"', html):
        refs.append(m.group(1))
    for m in re.finditer(r'<script[^>]+src="([^"]+)"', html):
        refs.append(m.group(1))
    return refs


def resolve(page: Path, ref: str) -> Path | None:
    """把页面里的相对引用解析成磁盘路径。外链返回 None。"""
    if ref.startswith(("http://", "https://", "//", "mailto:", "#", "data:")):
        return None
    target = (page.parent / ref).resolve()
    if target.is_dir():
        target = target / "index.html"
    return target


REPO = "Levanll/LanPulse"
RELEASES = f"https://github.com/{REPO}/releases"
MAX_CHECKSUM_BYTES = 4096
_SHA256_DIGEST = re.compile(r"sha256:([0-9a-fA-F]{64})")


def release_urls(version: str) -> tuple[str, str, dict[str, str]]:
    tag = f"v{version}"
    names = (
        f"LanPulse-{version}-Setup.exe",
        f"LanPulse-{version}-win64-portable.zip",
        "SHA256SUMS.txt",
    )
    return tag, f"{RELEASES}/tag/{tag}", {
        name: f"{RELEASES}/download/{tag}/{name}" for name in names
    }


class DownloadLinks(HTMLParser):
    """Collect actual anchors, not comments or other elements."""

    def __init__(self) -> None:
        super().__init__()
        self.urls: Counter[str] = Counter()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for key, value in attrs:
                if key == "href" and value and "/releases/" in value and "/download/" in value:
                    self.urls[value] += 1


def release_asset_errors(data: object, version: str) -> list[str]:
    """Validate metadata only: never fetch a release binary."""
    tag, _, urls = release_urls(version)
    if (not isinstance(data, dict) or data.get("tag_name") != tag
            or data.get("draft") is not False or data.get("prerelease") is not False
            or not isinstance(data.get("assets"), list)):
        return [f"{tag} is not a published stable release"]
    errors = []
    for name, url in urls.items():
        matches = [asset for asset in data["assets"]
                   if isinstance(asset, dict) and asset.get("name") == name]
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one asset")
            continue
        asset = matches[0]
        size = asset.get("size")
        if (asset.get("state") != "uploaded" or type(size) is not int or size <= 0
                or asset.get("browser_download_url") != url):
            errors.append(f"{name}: not uploaded, empty, or URL mismatch")
        digest = asset.get("digest")
        if not isinstance(digest, str) or not _SHA256_DIGEST.fullmatch(digest):
            errors.append(f"{name}: missing or invalid SHA-256 digest")
        if name == "SHA256SUMS.txt" and type(size) is int and size > MAX_CHECKSUM_BYTES:
            errors.append("SHA256SUMS.txt: exceeds verification size limit")
    return errors


class _ChecksumRedirects(HTTPRedirectHandler):
    """Token-free download of one fixed text asset from GitHub's CDN."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if (u.scheme != "https" or u.netloc not in
                {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise URLError("Untrusted release checksum redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_checksum(url: str) -> bytes:
    request = Request(url, headers={"Accept": "text/plain"})
    with build_opener(_ChecksumRedirects()).open(request, timeout=15) as response:
        return response.read(MAX_CHECKSUM_BYTES + 1)


def release_checksum_errors(data: dict, version: str, checksum: bytes) -> list[str]:
    """Compare the exact checksum text with GitHub's uploaded asset digests."""
    _, _, urls = release_urls(version)
    matches = {a["name"]: a for a in data["assets"]
               if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"] in urls}
    by_name = {n: a["digest"].split(":", 1)[1].lower() for n, a in matches.items()}
    size = matches["SHA256SUMS.txt"]["size"]
    if not 0 < len(checksum) <= MAX_CHECKSUM_BYTES or len(checksum) != size:
        return ["SHA256SUMS.txt: size mismatch"]
    if hashlib.sha256(checksum).hexdigest() != by_name.pop("SHA256SUMS.txt"):
        return ["SHA256SUMS.txt: digest does not match the uploaded checksum file"]
    try:
        lines = checksum.decode("ascii").splitlines()
    except UnicodeDecodeError:
        return ["SHA256SUMS.txt: expected ASCII checksum lines"]
    if len(lines) != len(by_name):
        return ["SHA256SUMS.txt: wrong number of binary checksums"]
    found = {}
    for line in lines:
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]([^ /\\]+)", line)
        if not m or m[2] not in by_name or m[2] in found:
            return ["SHA256SUMS.txt: malformed, unknown, or duplicate entry"]
        found[m[2]] = m[1].lower()
    return [] if found == by_name else ["SHA256SUMS.txt: checksums differ from the uploaded binaries"]


def published_release_errors(version: str) -> list[str]:
    tag, _, urls = release_urls(version)
    url = f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"
    request = Request(url)
    # The trusted Pages job can use its short-lived repository token rather
    # than the shared anonymous API limit. Never forward it through a redirect.
    token = os.getenv("LANPULSE_PAGES_GITHUB_TOKEN")
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
        errors = release_asset_errors(data, version)
        if errors:
            return errors
        return release_checksum_errors(data, version, _fetch_checksum(urls["SHA256SUMS.txt"]))
    except HTTPError as exc:
        return [f"Could not verify {tag}: HTTP {exc.code}"]
    except (URLError, OSError, ValueError) as exc:
        return [f"Could not verify {tag}: {type(exc).__name__}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-release", action="store_true",
                        help="Require uploaded assets for the pinned stable release")
    args = parser.parse_args(argv)
    global failures
    failures = 0
    print("=" * 60)
    print("LanPulse 站点自检")
    print("=" * 60)

    if not SITE.is_dir():
        print(f"[X] site 目录不存在：{SITE}")
        return 2

    # ---- 1. 必需文件 ----
    print("\n[1] 必需文件")
    for rel in REQUIRED:
        p = SITE / rel
        check(f"site/{rel}", p.is_file())

    pages = [p for p in (SITE / "index.html", SITE / "en" / "index.html") if p.is_file()]

    # ---- 2. 本地资源可解析 ----
    print("\n[2] 本地资源引用")
    for page in pages:
        html = page.read_text(encoding="utf-8")
        rel_page = page.relative_to(ROOT)
        missing = []
        checked = 0
        for ref in local_refs(html):
            target = resolve(page, ref)
            if target is None:
                continue
            checked += 1
            if not target.is_file():
                missing.append(f"{ref} -> {target}")
        check(f"{rel_page} 的 {checked} 个本地资源全部存在",
              not missing, "；".join(missing[:4]))

    # ---- 3. 版本号一致 ----
    print("\n[3] 版本号")
    tag, _, urls = release_urls(VERSION)
    want_setup = f"LanPulse-{VERSION}-Setup.exe"
    want_zip = f"LanPulse-{VERSION}-win64-portable.zip"
    for page in pages:
        html = page.read_text(encoding="utf-8")
        rel_page = page.relative_to(ROOT)
        found_versions = set(re.findall(r"LanPulse-(\d+\.\d+\.\d+)-", html))
        stale = sorted(v for v in found_versions if v != VERSION)
        check(f"{rel_page} 只引用当前版本 {VERSION}",
              not stale, f"出现了旧版本：{stale}")

    # 下载链接的文件名必须与 installer 的产物命名规则一致
    iss = (ROOT / "installer" / "LanPulse.iss").read_text(encoding="utf-8")
    m = re.search(r'^\s*OutputBaseFilename\s*=\s*(\S+)', iss, re.M)
    if m:
        base = m.group(1).replace("{#MyAppVersion}", VERSION)
        check(f"安装包名与 installer 一致（{base}.exe）",
              want_setup == f"{base}.exe",
              f"页面写的是 {want_setup}")
    expected_downloads = Counter({urls[want_setup]: 2, urls[want_zip]: 2, urls["SHA256SUMS.txt"]: 1})
    for page in pages:
        html = page.read_text(encoding="utf-8")
        links = DownloadLinks()
        links.feed(html)
        links.close()
        actual = links.urls
        check(f"{page.relative_to(ROOT)} 的下载链接固定到 {tag}",
              actual == expected_downloads, f"发现：{dict(actual)}")

    try:
        manifest = json.loads((SITE / "latest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        check("site/latest.json 可解析", False, str(exc))
    else:
        check("更新清单版本正确且保留旧客户端兼容地址",
              isinstance(manifest, dict) and manifest.get("version") == VERSION
              and manifest.get("url") == f"{RELEASES}/latest", f"期望 {RELEASES}/latest")

    if args.check_release and failures == 0:
        errors = published_release_errors(VERSION)
        check(f"{tag} 的安装包、绿色包和校验文件已发布",
              not errors, "；".join(errors))

    # ---- 4. 双语互链 ----
    print("\n[4] 双语互链")
    zh = (SITE / "index.html")
    en = (SITE / "en" / "index.html")
    if zh.is_file() and en.is_file():
        zh_html = zh.read_text(encoding="utf-8")
        en_html = en.read_text(encoding="utf-8")
        check("中文页链到 English", 'href="en/"' in zh_html)
        check("英文页链回中文", 'href="../"' in en_html)
        # 语言标记要与内容语言一致，否则屏幕阅读器与搜索引擎会误判
        check("lang 属性正确",
              'lang="zh-CN"' in zh_html and 'lang="en"' in en_html)

    # ---- 5. 页面没有引用站点外的本地路径 ----
    # 从 site/ 里往外交（../docs/...）在 Pages 上必然 404，
    # 因为站点根就是 site/。
    print("\n[5] 越界引用")
    for page in pages:
        html = page.read_text(encoding="utf-8")
        escapes = [r for r in local_refs(html) if r.startswith("../docs/")
                   or r.startswith("../core/") or r.startswith("../tools/")]
        check(f"{page.relative_to(ROOT)} 未引用站点外资源",
              not escapes, "；".join(escapes[:4]))

    print("\n" + "=" * 60)
    if failures == 0:
        print("全部通过。")
    else:
        print(f"发现 {failures} 项问题，需要修复。")
    print("=" * 60)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
