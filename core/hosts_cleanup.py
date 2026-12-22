"""Conservative, all-or-nothing plan for the existing HOSTS bulk cleanup."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import unicodedata

from .checks.hosts_check import parse_hosts
from .hosts_lookup import normalize_hosts_name

# Former HostsPage exact-domain set: an eligibility ceiling, not a second
# diagnostic classifier. Alignment must not expand the set eligible for deletion.
LEGACY_PAGE_CRITICAL_DOMAINS = frozenset({
    "www.baidu.com", "baidu.com", "www.qq.com", "qq.com", "www.taobao.com",
    "taobao.com", "www.jd.com", "jd.com", "www.weixin.qq.com", "weixin.qq.com",
    "www.bilibili.com", "bilibili.com", "www.zhihu.com", "zhihu.com",
    "update.microsoft.com", "www.microsoft.com", "login.microsoftonline.com",
    "www.apple.com", "www.icloud.com", "www.google.com", "github.com",
    "www.12306.cn", "www.alipay.com", "www.douyin.com",
})
_LEGACY_SINKS = frozenset({"0.0.0.0", "127.0.0.1", "::1", "::", "255.255.255.255"})


@dataclass(frozen=True)
class CleanupPlan:
    state: str  # ready, nothing, blocked
    reason: str = ""
    line_numbers: tuple[int, ...] = ()
    output: str | None = None


def plan_cleanup(text: str) -> CleanupPlan:
    def blocked(reason: str) -> CleanupPlan:
        return CleanupPlan("blocked", reason)

    if not isinstance(text, str):
        return blocked("format")
    # The existing reader preserves bytes via surrogateescape. Do not mutate
    # unknown encodings; plain ASCII/valid UTF-8 with a single BOM only.
    try:
        text.encode("utf-8", errors="strict")
    except UnicodeError:
        return blocked("format")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    body = text[len(bom):]
    if ("\ufeff" in body or "\r" in body.replace("\r\n", "")
            or any((unicodedata.category(c) == "Cc" and c not in "\t\r\n")
                   or c in "\u2028\u2029" for c in body)):
        return blocked("format")
    analysis = parse_hosts(text)
    if not analysis.suspicious:
        return CleanupPlan("nothing")
    lines = body.splitlines(keepends=True)
    if len(lines) != analysis.total_lines:
        return blocked("format")
    drop: set[int] = set()
    for entry in analysis.suspicious:
        if not 1 <= entry.line_no <= len(lines):
            return blocked("format")
        line = lines[entry.line_no - 1].rstrip("\r\n")
        tokens = line.split()
        # Whole-line deletion must not discard another alias or any comment marker.
        if "#" in line or len(tokens) != 2:
            return blocked("collateral")
        ip, name = tokens
        if not line.isascii() or "%" in ip or normalize_hosts_name(name) is None:
            return blocked("format")
        try:
            if str(ipaddress.ip_address(ip)) != entry.ip:
                return blocked("format")
        except ValueError:
            return blocked("format")
        # A leading BOM prevented the old GUI's raw sink comparison. A watched
        # exact hostname was still flagged by it; retain its narrower ceiling.
        legacy_ip = bom + ip if entry.line_no == 1 else ip
        old_flag = (name.lower() in LEGACY_PAGE_CRITICAL_DOMAINS
                    or (legacy_ip in _LEGACY_SINKS
                        and name.lower() not in ("localhost", "localhost.localdomain")))
        if not old_flag:
            return blocked("legacy_review")
        drop.add(entry.line_no)
    kept = "".join(line for n, line in enumerate(lines, 1) if n not in drop)
    if not kept.strip():
        return blocked("empty")
    output = bom + kept
    if parse_hosts(output).suspicious:
        return blocked("format")
    return CleanupPlan("ready", line_numbers=tuple(sorted(drop)), output=output)
