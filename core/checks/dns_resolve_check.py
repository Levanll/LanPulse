"""检测单元：域名解析与响应速度。

与其他检测项不同，这里**真实发出 DNS 查询**来量响应时间——DNS 配置看起来正确、
但解析已经坏掉的情况非常常见（上游 DNS 无响应、被运营商劫持、代理软件残留等），
只有真查一次才能发现。

实现要点：
  * 直接 ctypes 调 `dnsapi!DnsQuery_W`（A 记录），走的是 Windows 自己的解析器，
    只观察本次 IPv4 地址查询，不代表浏览器解析路径；不加任何第三方库。
  * 每个域名最多等 2 秒、整轮最多 8 秒（超时的查询线程被放弃，进程退出时自然回收）。
  * 只做本地解析，不上传任何数据、不下载任何内容。
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from dataclasses import dataclass

from ..context import DiagnosticContext
from ..i18n import t
from ..i18n_args import resolve_args as _resolve_args
from ..models import CheckResult, Metric, Severity
from ..region import RegionProfile
from . import _netprobe

# 旧调用方引用的默认域名，实际检测由区域剖面决定。
PROBE_DOMAINS = ("www.baidu.com", "www.qq.com", "www.taobao.com", "www.bilibili.com")

# 单域名超时 2 秒 / 整轮 8 秒：再慢也已经超过「用户能感知」的阈值，
# 继续等下去只会拖长体检总时长而不改变结论。
PER_DOMAIN_TIMEOUT = 2.0
TOTAL_BUDGET = 8.0

# At least one returned fixed blocking target is a reason to review local
# mapping/filter policy; other returned addresses and browser paths can differ.
BLOCKING_TARGETS = {"0.0.0.0", "127.0.0.1", "::1", "::", "255.255.255.255"}
HIJACK_CRITICAL_COUNT = 2  # 命中 2 个及以上大站被屏蔽，就按严重处理

# 返回码 → i18n key。文案在语言包里，这里只保留码表。
_RC_KEYS = {
    0: "rc.0",
    9003: "rc.9003",
    9002: "rc.9002",
    9501: "rc.9501",
    1460: "rc.1460",
    11001: "rc.11001",
    11002: "rc.11002",
    11003: "rc.11003",
    11004: "rc.11004",
}


@dataclass
class _Probe:
    name: str
    ok: bool
    ms: float | None
    addresses: list[str]
    error: str = ""
    via: str = "dnsapi"

    def to_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "ms": self.ms,
                "addresses": self.addresses, "error": self.error, "via": self.via}


class DnsResolveCheck:
    check_id = "dns_resolve"
    title = "check.dns_resolve.title"
    category = "check.dns_resolve.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        if not ctx.allow_probe:
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.SKIP,
                summary=t("check.dns_resolve.summary_skipped"),
                summary_key="check.dns_resolve.summary_skipped",
            )

        profile = ctx.profile
        deadline = time.perf_counter() + TOTAL_BUDGET
        probes: list[_Probe] = []
        limited: set[int] = set()
        for name in profile.resolve_domains:
            remaining = deadline - time.perf_counter()
            if remaining <= 0.2:
                break
            timeout = min(PER_DOMAIN_TIMEOUT, remaining)
            probe = _resolve(name, timeout=timeout)
            # Success is evidence even if the time budget was short. Failure
            # after a shortened budget or overrun is not a full-timeout sample.
            # Both resolvers otherwise expose only human-readable error text.
            if not probe.ok and (timeout < PER_DOMAIN_TIMEOUT or time.perf_counter() > deadline):
                limited.add(len(probes))
            probes.append(probe)

        incomplete = len(profile.resolve_domains) - len(probes) + len(limited)
        ok = [p for p in probes if p.ok]
        failed = [p for i, p in enumerate(probes) if not p.ok and i not in limited]
        times = [p.ms for p in ok if p.ms is not None]
        avg = round(sum(times) / len(times), 1) if times else None

        metrics: list[Metric] = []
        problems: list[str] = []
        advice: list[str] = []
        actions: list[str] = []
        severity = Severity.OK

        if not probes:
            # 只在系统时间被大幅跳变等极端情况下出现；没有样本就不能下结论。
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.SKIP,
                summary=t("check.dns_resolve.summary_skip"),
                summary_key="check.dns_resolve.summary_skip",
                detail=t("check.dns_resolve.detail_skip", budget=f"{TOTAL_BUDGET:.0f}"),
                metrics=[Metric("metric.total_budget",
                                t("value.seconds", n=f"{TOTAL_BUDGET:.0f}"), ok=None)],
                evidence={"probes": [], "budget": TOTAL_BUDGET,
                          "dns_budget_incomplete": incomplete},
            )

        sample_note = (
            t("check.dns_resolve.note.probe_domains_incomplete",
              ok=len(ok), fail=len(failed), n=incomplete) if incomplete
            else t("check.dns_resolve.note.probe_domains", ok=len(ok), fail=len(failed))
        )
        metrics.append(Metric("metric.probe_domains", str(len(probes)), sample_note,
                              ok=None if incomplete else not failed))
        for i, p in enumerate(probes):
            if i in limited:
                metrics.append(Metric(p.name, t("check.dns_resolve.budget_unverified"), ok=None))
                continue
            status = (t("value.ms", n=f"{p.ms:.0f}") if (p.ok and p.ms is not None)
                      else (p.error or t("status.failed")))
            metrics.append(Metric(p.name, status, t("sep.list").join(p.addresses[:4]),
                                  ok=p.ok))
        if avg is not None:
            metrics.append(Metric("metric.avg_resolve_ms", t("value.ms", n=f"{avg:.0f}"),
                                  t("check.dns_resolve.budget_unverified") if incomplete
                                  else t(_grade_key(avg, profile)),
                                  ok=None if incomplete else avg <= profile.resolve_normal_ms))
            metrics.append(Metric("metric.min_max_ms",
                                  f"{min(times):.0f}ms / {max(times):.0f}ms"))

        # ---- 全部失败 ----
        bad: list[_Probe] = []
        if not ok and incomplete:
            severity = Severity.SKIP
        elif not ok:
            severity = Severity.CRITICAL
            problems.append(t("check.dns_resolve.problem.all_fail", n=len(probes)))
            advice.append(t("check.dns_resolve.advice.flush"))
            actions.append("dns.flush_cache")
        else:
            # ---- 慢 ----
            if not incomplete and avg is not None and avg > profile.resolve_slow_ms:
                severity = _worse(severity, Severity.CRITICAL)
                problems.append(
                    t("check.dns_resolve.problem.avg_very_slow", ms=f"{avg:.0f}"))
                advice.append(t("check.dns_resolve.advice.switch_public"))
            elif not incomplete and avg is not None and avg > profile.resolve_normal_ms:
                severity = _worse(severity, Severity.WARN)
                problems.append(t("check.dns_resolve.problem.avg_slow",
                                  ms=f"{avg:.0f}", limit=f"{profile.resolve_normal_ms:.0f}"))
                advice.append(t("check.dns_resolve.advice.switch_public"))
            # ---- 部分失败 ----
            if failed and len(failed) < len(probes):
                severity = _worse(severity, Severity.WARN)
                problems.append(t("check.dns_resolve.problem.partial", n=len(failed)))
                actions.append("dns.flush_cache")
            # ---- 劫持 / 屏蔽 ----
            bad = [p for p in ok if any(a in BLOCKING_TARGETS for a in p.addresses)]
            if bad:
                severity = _worse(severity, Severity.CRITICAL if len(bad) >= HIJACK_CRITICAL_COUNT
                                  else Severity.WARN)
                # 展示的必须是"命中的那个屏蔽地址"，不能盲取第一个：
                # 一个域名可能同时解析出正常地址与 0.0.0.0，取首位会显示成
                # 「www.example.com→203.0.113.5」这种自相矛盾的证据。
                names = t("sep.list").join(
                    f"{p.name}→{next((a for a in p.addresses if a in BLOCKING_TARGETS), p.addresses[0])}"
                    for p in bad[:4])
                problems.append(t("check.dns_resolve.problem.hijacked",
                                  n=len(bad), names=names))
                advice.append(t("check.dns_resolve.advice.check_hosts"))
                actions.append("dns.flush_cache")

        # Each probe can fall back independently. Report recorded labels, not
        # successful completion or all underlying API attempts.
        metrics.append(Metric(
            "metric.resolve_methods", _lookup_method_key(probes),
            "check.dns_resolve.note.method_scope", ok=None))

        detail_lines = []
        for i, p in enumerate(probes):
            if i in limited:
                detail_lines.append(t("check.dns_resolve.detail.budget", name=p.name))
            elif p.ok and p.ms is not None:
                ips = t("sep.list").join(p.addresses[:4]) or t("check.dns_resolve.no_a_record")
                detail_lines.append(t("check.dns_resolve.detail.ok",
                                      name=p.name, ips=ips, ms=f"{p.ms:.0f}"))
            else:
                detail_lines.append(t("check.dns_resolve.detail.fail",
                                      name=p.name, err=p.error))
        if incomplete:
            detail_lines.append(t("check.dns_resolve.detail.incomplete", n=incomplete))
            if not ok:
                ok_key = "check.dns_resolve.summary_incomplete"
                ok_args = {"n": incomplete}
            else:
                ok_key = "check.dns_resolve.summary_ok_partial"
                ok_args = {"ok": len(ok), "n": incomplete}
        else:
            ok_key, ok_args = _ok_summary(avg, ok, profile)
        detail_lines.append(t("check.dns_resolve.detail.method_scope"))
        summary_text = t("sep.summary").join(problems) if problems else t(ok_key, **_resolve_args(ok_args))
        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            summary=summary_text,
            summary_key="" if problems else ok_key,
            summary_args={} if problems else ok_args,
            detail="\n".join(detail_lines),
            metrics=metrics,
            advice=advice,
            action_ids=_unique(actions),
            evidence={
                "probes": [p.to_dict() if i not in limited else
                           {**p.to_dict(), "ok": None, "status": "budget_limited"}
                           for i, p in enumerate(probes)],
                "dns_budget_incomplete": incomplete,
                "avg_ms": avg,
                "thresholds": {"excellent": profile.resolve_excellent_ms,
                               "normal": profile.resolve_normal_ms,
                               "slow": profile.resolve_slow_ms, "per_domain_timeout": PER_DOMAIN_TIMEOUT,
                               "total_budget": TOTAL_BUDGET},
                "hijacked": [{"name": p.name, "addresses": p.addresses} for p in bad],
            },
        )


# --------------------------------------------------------------------------- #
# DnsQuery_W 绑定
# --------------------------------------------------------------------------- #
_DNS_TYPE_A = 1
_DNS_QUERY_BYPASS_CACHE = 0x00000008
_DNS_FREE_RECORD_LIST = 1


class _DNS_RECORD(ctypes.Structure):
    pass


# 与 Windows 的 DNS_RECORD 前段布局对齐：pNext / pszName / wType / wDataLength /
# Flags / dwTtl / dwReserved，之后是 Data 联合体；A 记录即 4 字节 IP 地址。
# 只读前段字段，其余联合体成员不参与解析。
_DNS_RECORD._fields_ = [
    ("pNext", ctypes.c_void_p),
    ("pszName", ctypes.c_wchar_p),
    ("wType", ctypes.c_ushort),
    ("wDataLength", ctypes.c_ushort),
    ("Flags", ctypes.c_uint32),
    ("dwTtl", ctypes.c_uint32),
    ("dwReserved", ctypes.c_uint32),
    ("A", ctypes.c_uint32),
]

_PDNS_RECORD = ctypes.POINTER(_DNS_RECORD)
_dnsapi = None


def _load_dnsapi():
    """按需加载 dnsapi.dll。非 Windows 或加载失败时返回 None，由调用方回退。"""
    global _dnsapi
    if _dnsapi is not None:
        return _dnsapi or None
    if sys.platform != "win32":
        _dnsapi = False
        return None
    try:
        lib = ctypes.WinDLL("dnsapi", use_last_error=True)
        lib.DnsQuery_W.argtypes = [ctypes.c_wchar_p, ctypes.c_ushort, ctypes.c_uint32,
                                   ctypes.c_void_p, ctypes.POINTER(_PDNS_RECORD),
                                   ctypes.c_void_p]
        lib.DnsQuery_W.restype = ctypes.c_long
        lib.DnsRecordListFree.argtypes = [_PDNS_RECORD, ctypes.c_int]
        lib.DnsRecordListFree.restype = None
        _dnsapi = lib
    except (OSError, AttributeError):
        # 只可能发生在非 Windows 或系统 DLL 缺位，此时按回退路径处理，不影响体检。
        _dnsapi = False
        return None
    return lib


def _query_once(name: str) -> tuple[int, list[str]]:
    """执行一次 DnsQuery_W，返回 (错误码, A 记录地址列表)。"""
    lib = _load_dnsapi()
    if lib is None:
        raise RuntimeError(t("err.dnsapi_unavailable"))
    result = _PDNS_RECORD()
    rc = lib.DnsQuery_W(name, _DNS_TYPE_A, _DNS_QUERY_BYPASS_CACHE,
                        None, ctypes.byref(result), None)
    addresses: list[str] = []
    try:
        node = result
        while node:
            record = node.contents
            if record.wType == _DNS_TYPE_A:
                raw = record.A
                addresses.append(".".join(str((raw >> shift) & 0xFF)
                                          for shift in (0, 8, 16, 24)))
            node = ctypes.cast(record.pNext, _PDNS_RECORD) if record.pNext else _PDNS_RECORD()
    finally:
        if result:
            lib.DnsRecordListFree(result, _DNS_FREE_RECORD_LIST)
    return rc, addresses


def _resolve(name: str, *, timeout: float) -> _Probe:
    """带硬超时的单域名解析：worker 线程跑 DnsQuery，主线程只等到 deadline。

    线程无法被强制杀死，但它是 daemon 且只做一次 API 调用，超时后即被放弃，
    不会泄漏系统资源，也不会阻塞体检结束。
    """
    box: dict = {}

    def worker() -> None:
        try:
            started = time.perf_counter()
            rc, addresses = _query_once(name)
            ms = round((time.perf_counter() - started) * 1000, 1)
            box.update(rc=rc, addresses=addresses, ms=ms, via="dnsapi")
        except (OSError, RuntimeError) as exc:
            box.update(error=f"{type(exc).__name__}: {exc}", via="dnsapi")

    thread = threading.Thread(target=worker, name=f"dnsquery-{name}", daemon=True)
    thread.start()
    thread.join(timeout)

    if thread.is_alive():
        return _Probe(name=name, ok=False, ms=round(timeout * 1000, 1), addresses=[],
                      error=t("err.resolve_timeout", sec=f"{timeout:.1f}"))
    if "error" in box:
        # dnsapi 不可用（非 Windows 等）：换标准库计时，保证功能可用而非直接失败。
        fallback = _netprobe.resolve_timed(name, timeout=timeout)
        return _Probe(name=name, ok=fallback.ok, ms=fallback.ms,
                      addresses=fallback.addresses, error=fallback.error, via="getaddrinfo")
    rc = int(box.get("rc", 0))
    addresses = list(box.get("addresses") or [])
    if rc != 0 or not addresses:
        # DnsQuery 返回 0 但没有 A 记录（只有 CNAME/AAAA）也视为取不到地址
        return _Probe(name=name, ok=False, ms=box.get("ms"), addresses=addresses,
                      error=t("err.dnsquery_rc", rc=rc, text=_rc_text(rc)))
    return _Probe(name=name, ok=True, ms=box.get("ms"), addresses=addresses)


def _lookup_method_key(probes: list[_Probe]) -> str:
    labels: set[str] = set()
    for probe in probes:
        if type(probe.via) is not str or probe.via not in ("dnsapi", "getaddrinfo"):
            return "common.unknown"
        labels.add(probe.via)
    if labels == {"dnsapi"}:
        return "value.dnsapi"
    if labels == {"getaddrinfo"}:
        return "value.getaddrinfo"
    if labels == {"dnsapi", "getaddrinfo"}:
        return "check.dns_resolve.method_mixed"
    return "common.unknown"


def _rc_text(rc: int) -> str:
    return t(_RC_KEYS.get(rc, "rc.unknown"))


def _grade_key(avg: float, profile: RegionProfile) -> str:
    """返回等级对应的 i18n key（而非译文）。

    用于 summary_args：渲染时会按当前语言解析，
    否则英文界面里会残留中文的「优秀/良好」。
    """
    if avg <= profile.resolve_excellent_ms:
        return "grade.excellent"
    if avg <= profile.resolve_normal_ms:
        return "grade.normal"
    if avg <= profile.resolve_slow_ms:
        return "grade.slow"
    return "grade.very_slow"


def _worse(current: Severity, candidate: Severity) -> Severity:
    return candidate if candidate.rank > current.rank else current


def _unique(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def _ok_summary(avg: float | None, ok: list[_Probe], profile: RegionProfile) -> tuple[str, dict]:
    if avg is None:
        return "check.dns_resolve.summary_ok_noms", {"n": len(ok)}
    # grade 同样传 key，避免英文界面里出现中文等级词
    return ("check.dns_resolve.summary_ok",
            {"n": len(ok), "ms": f"{avg:.0f}", "grade": _grade_key(avg, profile)})


__all__ = ["DnsResolveCheck", "PROBE_DOMAINS"]
