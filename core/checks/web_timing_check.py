"""检测单元：网页分层计时。

观察 LanPulse 对固定样本目标直接建立请求时各已测层级的情况，
不等同浏览器/其他应用访问路径，也不独立确认故障根因：

    DNS 解析 → TCP 连接 → TLS 握手 → 首字节(TTFB) → 内容传输

各层计时保留独立证据；慢或失败只描述此测量，不独立决定修复动作。

实现说明：
  * 只用标准库（socket + ssl + http.client），不引入 requests。
  * 只发 HEAD 或极小 GET，不下载页面正文——检测不该消耗用户流量。
  * 证书检查：有效期、域名匹配、链是否可信。
  * 记录首个响应中的重定向目标，不跟随跳转。
"""
from __future__ import annotations

import socket
import ipaddress
import math
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ..context import DiagnosticContext
from ..i18n import t as translate
from ..models import CheckResult, Metric, Severity

#: 每个目标的总预算（秒）
PER_TARGET_TIMEOUT = 8.0

#: 分层耗时阈值（毫秒）。
#: DNS 阈值随区域变化（见 region.py），这里给的是连接与首字节的通用阈值。
TCP_GOOD_MS = 150.0
TCP_SLOW_MS = 500.0
TLS_GOOD_MS = 300.0
TLS_SLOW_MS = 900.0
TTFB_GOOD_MS = 400.0
TTFB_SLOW_MS = 1500.0

#: 重定向超过这个次数视为异常（常见于被劫持或被运营商插入跳转）
MAX_REDIRECTS = 5


@dataclass
class LayerTiming:
    """一次网页访问的分层耗时。单位毫秒，None 表示该层未执行。"""

    url: str = ""
    dns_ms: float | None = None
    tcp_ms: float | None = None
    tls_ms: float | None = None
    ttfb_ms: float | None = None
    status: int = 0
    final_url: str = ""
    redirects: list[str] = field(default_factory=list)
    cert_subject: str = ""
    cert_expire_days: int | None = None
    cert_error: str = ""
    error: str = ""
    via: str = ""
    # None means no caught certificate-verification exception; unknown is a caught one.
    cert_verification_category: str | None = None

    @property
    def total_ms(self) -> float:
        parts = [self.dns_ms, self.tcp_ms, self.tls_ms, self.ttfb_ms]
        return sum(p for p in parts if p is not None)

    @property
    def ok(self) -> bool:
        # Legacy timing-group criterion. This is not proof of HTTP success
        # or a valid complete response; status observations are separate.
        return not self.error and 100 <= self.status < 500


def _connect(addresses: list, deadline: float) -> tuple[socket.socket, str]:
    """按系统解析顺序尝试 IPv4/IPv6，保留实际连上的地址。"""
    error: OSError = OSError("无可用地址")
    for index, (family, kind, proto, _, address) in enumerate(addresses):
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("连接超时")
        try:
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(remaining / (len(addresses) - index))
                sock.connect(address)
                return sock, address[0]
            except OSError:
                sock.close()
                raise
        except OSError as exc:
            error = exc
    raise error


def _probe(url: str, timeout: float = PER_TARGET_TIMEOUT) -> LayerTiming:
    """对单个 URL 做分层计时。"""
    t = LayerTiming(url=url)
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        t.error = "URL 无效"
        return t

    deadline = time.perf_counter() + timeout

    # ---- 1. DNS ----
    start = time.perf_counter()
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        if not addresses:
            raise OSError("无可用地址")
    except OSError as exc:
        t.error = f"DNS 解析失败：{exc}"
        return t
    t.dns_ms = (time.perf_counter() - start) * 1000.0

    # ---- 2. TCP ----
    try:
        start = time.perf_counter()
        sock, t.via = _connect(addresses, deadline)
        t.tcp_ms = (time.perf_counter() - start) * 1000.0
    except OSError as exc:
        t.error = f"TCP 连接失败：{exc}"
        return t

    stage = "TLS" if parsed.scheme == "https" else "HTTP"
    try:
        # ---- 3. TLS ----
        if parsed.scheme == "https":
            ctx = ssl.create_default_context()
            start = time.perf_counter()
            try:
                # 预算用完就直接判超时：用 max(0.001, ...) 会在已经超预算后
                # 继续发起握手与请求，整轮体检被拖长，且耗时数据不再可信。
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise TimeoutError("请求超时")
                sock.settimeout(remaining)
                sock = ctx.wrap_socket(sock, server_hostname=host)
                t.tls_ms = (time.perf_counter() - start) * 1000.0
            except ssl.SSLCertVerificationError as exc:
                t.cert_error = str(exc)
                t.cert_verification_category = _verification_category(getattr(exc, "verify_code", None))
                t.error = f"证书校验失败：{exc.verify_message or exc}"
                return t
            except ssl.SSLError as exc:
                t.error = f"TLS 握手失败：{exc}"
                return t

            # 证书信息
            try:
                cert = sock.getpeercert()
                if cert:
                    t.cert_subject = dict(x[0] for x in cert.get("subject", ())).get(
                        "commonName", "")
                    not_after = cert.get("notAfter", "")
                    if not_after:
                        from email.utils import parsedate_to_datetime

                        exp = parsedate_to_datetime(not_after)
                        t.cert_expire_days = int(
                            (exp - parsedate_to_datetime(
                                time.strftime("%a, %d %b %Y %H:%M:%S GMT",
                                              time.gmtime()))).total_seconds() // 86400
                        )
            except (ValueError, TypeError, KeyError):
                # 证书能通过校验但解析字段失败，不影响连接结论
                pass

        # ---- 4. TTFB + 重定向 ----
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            "User-Agent: LanPulse/1.1\r\n"
            "Accept: */*\r\n"
            "Range: bytes=0-0\r\n"      # 只要 1 字节，避免下载正文
            "Connection: close\r\n\r\n"
        )
        start = time.perf_counter()
        stage = "HTTP"
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("请求超时")
        sock.settimeout(remaining)
        sock.sendall(request.encode("ascii", errors="replace"))
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("请求超时")
        sock.settimeout(remaining)
        raw = sock.recv(2048)
        t.ttfb_ms = (time.perf_counter() - start) * 1000.0

        text = raw.decode("iso-8859-1", errors="replace")
        # 空响应时 text 为 ""，用 splitlines()[0] 会 IndexError 崩掉整个检测项。
        first_line = text.splitlines()[0] if text else ""
        parts = first_line.split()
        if len(parts) < 2 or not parts[0].startswith("HTTP/") or not (
                len(parts[1]) == 3 and parts[1].isascii() and parts[1].isdigit()):
            t.error = "HTTP 响应为空或状态行无效"
            return t
        t.status = int(parts[1])
        if not t.ok:
            t.error = f"HTTP {t.status}"
        # 记录重定向目标（不跟随，避免额外请求拖长检测）
        for line in text.split("\r\n"):
            if line.lower().startswith("location:"):
                t.final_url = line.split(":", 1)[1].strip()
                t.redirects.append(t.final_url)
                break
    except OSError as exc:
        t.error = f"{stage} 通信失败：{exc}"
    finally:
        try:
            sock.close()
        except OSError:
            pass

    return t


def _grade(ms: float | None, good: float, slow: float) -> str:
    """把耗时映射到等级 key。"""
    if ms is None:
        return "metric.grade_unknown"
    if ms < good:
        return "metric.grade_good"
    if ms < slow:
        return "metric.grade_fair"
    return "metric.grade_poor"


def _ms(value: float | None) -> str:
    """把可选耗时格式化成给人看的文本；缺测显示「—」而不是「0ms」。

    0.0ms 与"没测到"必须区分开：前者是极快的真实测量，后者是没有数据。
    """
    return f"{value:.0f}ms" if value is not None else "—"


WEB_HTTP_NOTE_KEYS = frozenset({
    "check.web_timing.http_unknown", "check.web_timing.http_1xx",
    "check.web_timing.http_2xx", "check.web_timing.http_3xx",
    "check.web_timing.http_401", "check.web_timing.http_403",
    "check.web_timing.http_407", "check.web_timing.http_416",
    "check.web_timing.http_4xx", "check.web_timing.http_5xx",
})


def _first_http_status(timing: LayerTiming) -> int | None:
    """A parsed token from the existing one-read sample, not a complete response."""
    status = timing.status
    if type(status) is not int or not 100 <= status <= 599:
        return None
    if type(timing.error) is not str or timing.cert_error:
        return None
    # Existing 5xx path records the status itself as an error. Other errors
    # may contradict a parsed token, so do not classify it as confirmed.
    if timing.error and not (500 <= status <= 599 and timing.error == f"HTTP {status}"):
        return None
    return status


def _http_status_note(status: int | None) -> str:
    if status is None:
        return "check.web_timing.http_unknown"
    if status < 200:
        return "check.web_timing.http_1xx"
    if status < 300:
        return "check.web_timing.http_2xx"
    if status < 400:
        return "check.web_timing.http_3xx"
    if status == 401:
        return "check.web_timing.http_401"
    if status == 403:
        return "check.web_timing.http_403"
    if status == 407:
        return "check.web_timing.http_407"
    if status == 416:
        return "check.web_timing.http_416"
    if status < 500:
        return "check.web_timing.http_4xx"
    return "check.web_timing.http_5xx"


WEB_ADDRESS_FAMILY_NOTE_KEYS = frozenset({
    "check.web_timing.tcp_family_observed", "check.web_timing.tcp_family_mapped",
    "check.web_timing.tcp_family_unknown",
})


def _connected_address_family(timing: LayerTiming) -> str:
    """Classify the destination recorded by the existing successful TCP connect."""
    raw, elapsed = timing.via, timing.tcp_ms
    if (type(raw) is not str or not 1 <= len(raw) <= 45 or not raw.isascii()
            or "%" in raw or any(c.isspace() for c in raw)
            or type(elapsed) not in (int, float)):
        return "unknown"
    try:
        if not math.isfinite(elapsed) or elapsed < 0:
            return "unknown"
        address = ipaddress.ip_address(raw)
    except (ValueError, OverflowError):
        return "unknown"
    if isinstance(address, ipaddress.IPv4Address):
        return "ipv4"
    if address.ipv4_mapped is not None:
        return "ipv4_mapped"
    return "ipv6"


def _address_family_value(family: str) -> tuple[str, str]:
    return {
        "ipv4": ("IPv4", "check.web_timing.tcp_family_observed"),
        "ipv6": ("IPv6", "check.web_timing.tcp_family_observed"),
        "ipv4_mapped": ("IPv4-mapped IPv6", "check.web_timing.tcp_family_mapped"),
    }.get(family, ("—", "check.web_timing.tcp_family_unknown"))


# OpenSSL X509_V_ERR_* constants, documented by x509_vfy.h and
# X509_STORE_CTX_get_error. Do not derive categories from localized error text.
_CERT_VERIFICATION_CATEGORIES = {
    9: "not_yet_valid",
    10: "expired",
    18: "self_signed",
    19: "self_signed",
    2: "issuer_path",
    20: "issuer_path",
    21: "issuer_path",
    62: "hostname_mismatch",
    64: "ip_mismatch",
}
_CERT_VERIFICATION_NOTES = {
    "not_yet_valid": "check.web_timing.cert_not_yet_valid",
    "expired": "check.web_timing.cert_expired",
    "self_signed": "check.web_timing.cert_self_signed",
    "issuer_path": "check.web_timing.cert_issuer_path",
    "hostname_mismatch": "check.web_timing.cert_hostname_mismatch",
    "ip_mismatch": "check.web_timing.cert_ip_mismatch",
    "unknown": "check.web_timing.cert_unknown",
}
WEB_CERT_VERIFICATION_NOTE_KEYS = frozenset(_CERT_VERIFICATION_NOTES.values())


def _verification_category(code: object) -> str:
    return _CERT_VERIFICATION_CATEGORIES.get(code, "unknown") if type(code) is int else "unknown"


def _certificate_verification_note(timing: LayerTiming) -> str | None:
    category = timing.cert_verification_category
    # Only a caught certificate verification failure can populate the marker.
    # Reject inconsistent synthetic or malformed records instead of inferring
    # certificate failure from a free-text error or a generic SSL exception.
    if (type(category) is not str or category not in _CERT_VERIFICATION_NOTES
            or type(timing.cert_error) is not str or not timing.cert_error
            or type(timing.error) is not str or not timing.error
            or type(timing.status) is not int or timing.status != 0
            or timing.tls_ms is not None or timing.ttfb_ms is not None):
        return None
    return _CERT_VERIFICATION_NOTES[category]


def _worse(current: Severity, candidate: Severity) -> Severity:
    return candidate if candidate.rank > current.rank else current


class WebTimingCheck:
    check_id = "web_timing"
    title = "check.web_timing.title"
    category = "check.web_timing.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        if not ctx.allow_probe:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=translate("check.web_timing.summary_skipped"),
                summary_key="check.web_timing.summary_skipped",
            )

        # 目标取自区域剖面：中国用百度，欧美用 Google
        profile = ctx.profile
        targets = [f"https://{d}/" for d in profile.resolve_domains[:2]]

        timings: list[LayerTiming] = []
        for url in targets:
            timings.append(_probe(url))

        ok_list = [t for t in timings if t.ok]
        failed = [t for t in timings if not t.ok]

        metrics: list[Metric] = []
        status_observations: list[str] = []
        for t in timings:
            host = urlparse(t.url).hostname or t.url
            status = _first_http_status(t)
            status_label = f"HTTP {status}" if status is not None else "—"
            status_observations.append(f"{host} · {status_label}")
            metrics.append(Metric("metric.web_http_observed", f"{host} · {status_label}",
                                  _http_status_note(status), ok=None))
            family_label, family_note = _address_family_value(_connected_address_family(t))
            metrics.append(Metric("metric.web_tcp_address_family", f"{host} · {family_label}",
                                  family_note, ok=None))
            cert_note = _certificate_verification_note(t)
            if cert_note is not None:
                metrics.append(Metric("metric.web_tls_verification", host, cert_note, ok=None))
            if not t.ok:
                metrics.append(Metric(
                    "metric.web_target", host,
                    t.error[:70],
                    ok=False,
                ))
                continue
            metrics.append(Metric(
                "metric.web_dns", _ms(t.dns_ms),
                f"{host} · {translate(_grade(t.dns_ms, profile.resolve_excellent_ms, profile.resolve_normal_ms))}",
                ok=t.dns_ms is not None and t.dns_ms <= profile.resolve_normal_ms,
            ))
            metrics.append(Metric(
                "metric.web_tcp", _ms(t.tcp_ms),
                _grade(t.tcp_ms, TCP_GOOD_MS, TCP_SLOW_MS),
                # 必须用 is not None：0.0ms 是"握手极快"的真实测量值，
                # 真值判断会把它显示成「—」并标成失败。
                ok=t.tcp_ms is not None and t.tcp_ms < TCP_SLOW_MS,
            ))
            if t.tls_ms is not None:
                metrics.append(Metric(
                    "metric.web_tls", _ms(t.tls_ms),
                    _grade(t.tls_ms, TLS_GOOD_MS, TLS_SLOW_MS),
                    ok=t.tls_ms < TLS_SLOW_MS,
                ))
            if t.ttfb_ms is not None:
                metrics.append(Metric(
                    "metric.web_ttfb", _ms(t.ttfb_ms),
                    _grade(t.ttfb_ms, TTFB_GOOD_MS, TTFB_SLOW_MS),
                    ok=t.ttfb_ms < TTFB_SLOW_MS,
                ))
            if t.cert_expire_days is not None:
                metrics.append(Metric(
                    "metric.web_cert", f"{t.cert_expire_days} 天",
                    t.cert_subject,
                    ok=t.cert_expire_days > 14,
                ))

        # ---- 判定 ----
        severity = Severity.OK
        problems: list[str] = []
        advice: list[str] = [translate("check.web_timing.scope")]
        detail_lines: list[str] = []

        # Certificate validation is evidence about this client, not the
        # browser's trust path or proof of a DNS problem.
        cert_err = [t for t in timings if t.cert_error]
        if cert_err:
            severity = _worse(severity, Severity.CRITICAL)
            problems.append(translate("check.web_timing.cert_problem", error=cert_err[0].cert_error[:60]))
            advice.append(translate("check.web_timing.cert_advice"))

        # Keep each measured slow stage independent; no causal action
        # is selected based on one sample's timing.
        slow_ttfb = [t for t in ok_list if t.ttfb_ms is not None and t.ttfb_ms > TTFB_SLOW_MS]
        slow_dns = [t for t in ok_list
                    if t.dns_ms is not None and t.dns_ms > profile.resolve_normal_ms]
        slow_tcp = [t for t in ok_list if t.tcp_ms is not None and t.tcp_ms > TCP_SLOW_MS]
        slow_tls = [t for t in ok_list if t.tls_ms is not None and t.tls_ms > TLS_SLOW_MS]

        if not ok_list:
            # Do not replace specific certificate evidence with a general access claim.
            if not cert_err:
                severity = _worse(severity, Severity.CRITICAL)
                problems.append(translate("check.web_timing.no_sample"))
                advice.append(translate("check.web_timing.no_sample_advice"))
        else:
            if slow_ttfb:
                severity = _worse(severity, Severity.WARN)
                problems.append(translate("check.web_timing.ttfb_problem", ms=f"{slow_ttfb[0].ttfb_ms:.0f}"))
                advice.append(translate("check.web_timing.ttfb_advice"))
            if slow_dns:
                severity = _worse(severity, Severity.WARN)
                problems.append(translate("check.web_timing.dns_problem", ms=f"{slow_dns[0].dns_ms:.0f}"))
                advice.append(translate("check.web_timing.dns_advice"))
            if slow_tcp:
                severity = _worse(severity, Severity.WARN)
                problems.append(translate("check.web_timing.tcp_problem", ms=f"{slow_tcp[0].tcp_ms:.0f}"))
                advice.append(translate("check.web_timing.tcp_advice"))
            if slow_tls:
                severity = _worse(severity, Severity.WARN)
                problems.append(translate("check.web_timing.tls_problem", ms=f"{slow_tls[0].tls_ms:.0f}"))
                advice.append(translate("check.web_timing.tls_advice"))
            if failed:
                severity = _worse(severity, Severity.WARN)
                problems.append(translate("check.web_timing.some_failed", n=len(failed)))

        for t in timings:
            host = urlparse(t.url).hostname or t.url
            if t.ok:
                detail_lines.append(
                    f"• {host}：DNS {_ms(t.dns_ms)} / TCP {_ms(t.tcp_ms)}"
                    + (f" / TLS {_ms(t.tls_ms)}" if t.tls_ms is not None else "")
                    + (f" / TTFB {_ms(t.ttfb_ms)}" if t.ttfb_ms is not None else "")
                    + f" ms（HTTP {t.status}）"
                )
                if t.redirects:
                    detail_lines.append("    " + translate("check.web_timing.location_unfollowed", location=t.final_url[:60]))
                if t.cert_expire_days is not None:
                    detail_lines.append(f"    证书 {t.cert_subject}，剩余 {t.cert_expire_days} 天")
            else:
                detail_lines.append(f"• {host}：{t.error}")

        if severity is Severity.OK:
            best = ok_list[0]
            summary = translate("check.web_timing.sample_ok", dns=_ms(best.dns_ms),
                                tcp=_ms(best.tcp_ms), ttfb=_ms(best.ttfb_ms))
        else:
            summary = translate("check.web_timing.sample_problems", problems="; ".join(problems))

        if status_observations:
            summary += " · " + translate("check.web_timing.status_observations",
                                          statuses="; ".join(status_observations))

        # Direct samples cannot establish an intended DNS/proxy policy or
        # certificate trust configuration. Never default-select repairs here.

        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            summary=summary,
            detail="\n".join(detail_lines),
            metrics=metrics,
            advice=advice,
            action_ids=[],
            evidence={
                "targets": [t.url for t in timings],
                "timings": [
                    {
                        "url": t.url, "ok": t.ok, "status": t.status,
                        # 用 is not None 而不是真值判断：0.0ms 是合法测量值，
                        # 真值判断会把它从证据里抹成 None，报告里查不到原始数据。
                        "dns_ms": round(t.dns_ms, 1) if t.dns_ms is not None else None,
                        "tcp_ms": round(t.tcp_ms, 1) if t.tcp_ms is not None else None,
                        "tls_ms": round(t.tls_ms, 1) if t.tls_ms is not None else None,
                        "ttfb_ms": round(t.ttfb_ms, 1) if t.ttfb_ms is not None else None,
                        "cert_days": t.cert_expire_days,
                        "cert_error": t.cert_error,
                        "error": t.error,
                    }
                    for t in timings
                ],
                "thresholds": {
                    "tcp_good_ms": TCP_GOOD_MS, "tcp_slow_ms": TCP_SLOW_MS,
                    "tls_good_ms": TLS_GOOD_MS, "tls_slow_ms": TLS_SLOW_MS,
                    "ttfb_good_ms": TTFB_GOOD_MS, "ttfb_slow_ms": TTFB_SLOW_MS,
                },
            },
        )


__all__ = ["WebTimingCheck", "LayerTiming", "_probe"]
