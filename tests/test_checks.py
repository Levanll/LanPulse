"""检测单元的单元测试。

这些测试锁的是「检测项的记账口径」，不是网络结果本身：不联网、不碰系统配置，
用假的 ctx / 假的探测原语，验证三项契约：

  1. 单项预算只覆盖本检测项自己的探测，不含共享的一次性准备（区域识别）；
  2. 预算真的耗尽时必须报 SKIP 而不是给出虚假结论；
  3. 结论里的数值来自实测，不是硬编码。

第 1 条对应一个真实缺陷：区域识别在 8.8.8.8 / 9.9.9.9 不可达的网络上要跑 12s+，
如果把它算进 connectivity 的 10s 预算，首次体检必然在第一个 TCP 探测前就超时，
于是一个本来正常的网络被报成「结论不完整」。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.checks import _netprobe  # noqa: E402
from core.checks.connectivity_check import ConnectivityCheck  # noqa: E402
from core.models import Severity  # noqa: E402
from core import region as R  # noqa: E402


# --------------------------------------------------------------------------- #
# 测试替身
# --------------------------------------------------------------------------- #
class _SlowProfileCtx:
    """模拟"首次取 profile 很慢"的上下文，其余行为与真实 ctx 一致。"""

    def __init__(self, prepare_seconds: float = 0.0, profile_key: str = R.REGION_CN):
        self._prepare = prepare_seconds
        self._profile = R.get_profile(profile_key)
        self.allow_probe = True
        self.region_key = profile_key
        self.hostname = "TEST-PC"
        self.elevated = False
        self.adapters: list = []

    @property
    def profile(self):
        if self._prepare:
            time.sleep(self._prepare)
        return self._profile


def _ok_ping(target, **kwargs):
    return _netprobe.PingStats(
        target=target, sent=2, received=2, loss_pct=0,
        rtt_avg_ms=6.0, rtt_min_ms=6.0, rtt_max_ms=6.0,
    )


def _ok_tcp(host, port, **kwargs):
    return _netprobe.TcpProbe(host=host, port=port, ok=True, connect_ms=40.0)


def _ok_resolve(name, **kwargs):
    return _netprobe.ResolveProbe(
        name=name, ok=True, ms=12.0, addresses=["192.0.2.42"],
    )


@pytest.fixture
def stub_probes(monkeypatch):
    """把三项探测全部替换为瞬时成功的假实现。"""
    monkeypatch.setattr(_netprobe, "ping", _ok_ping)
    monkeypatch.setattr(_netprobe, "tcp_connect", _ok_tcp)
    monkeypatch.setattr(_netprobe, "resolve_timed", _ok_resolve)


# --------------------------------------------------------------------------- #
# 1. 共享准备时间不得计入本项预算
# --------------------------------------------------------------------------- #
class TestBudgetAccounting:
    def test_slow_profile_does_not_consume_connectivity_budget(
            self, stub_probes, monkeypatch):
        """区域识别再慢，也不能让 connectivity 判超时。

        这是回归测试，参数刻意构造成「准备耗时 > 本项预算」——正是线上那次
        12s 区域识别吃掉 10s 预算的形态。把 TOTAL_BUDGET 缩小只是为了让测试
        跑得快，两者的大小关系才是被验证的东西。
        """
        import core.checks.connectivity_check as C

        monkeypatch.setattr(C, "TOTAL_BUDGET", 0.3)
        ctx = _SlowProfileCtx(prepare_seconds=0.5)  # 准备耗时超出预算
        result = ConnectivityCheck().run(ctx)

        assert result.severity is not Severity.SKIP
        assert result.evidence["tcp"], "区域识别耗时应被排除，TCP 探测必须跑得到"
        assert len(result.evidence["tcp"]) == 2

    def test_budget_still_applies_to_own_probes(self, stub_probes, monkeypatch, subtests):
        """在 TCP 前或首个 TCP 后耗尽预算，均不得把未测的 DNS 判为失败。"""
        with monkeypatch.context() as probes:
            self._assert_tcp_latency_samples(probes, subtests)

        import core.checks.connectivity_check as C
        from dataclasses import replace
        from types import SimpleNamespace

        monkeypatch.setattr(C, "TOTAL_BUDGET", 1.0)
        monkeypatch.setattr(C, "time", SimpleNamespace(perf_counter=lambda: now))

        def slow_ping(target, **kwargs):
            nonlocal now
            now = ping_duration
            return _ok_ping(target)

        def slow_tcp(host, port, **kwargs):
            nonlocal now
            now += 2.0
            return _ok_tcp(host, port)

        monkeypatch.setattr(_netprobe, "ping", slow_ping)
        monkeypatch.setattr(_netprobe, "tcp_connect", slow_tcp)
        for ping_duration, expected_tcp in ((2.0, 0), (0.0, 1)):
            now = 0.0
            ctx = _SlowProfileCtx()
            ctx._profile = replace(ctx.profile, resolve_domains=("dns-only.example",))
            result = ConnectivityCheck().run(ctx)
            assert len(result.evidence["tcp"]) == expected_tcp
            assert result.severity is (Severity.OK if expected_tcp else Severity.SKIP)
            assert result.evidence["dns"] is None
            assert ctx.profile.resolve_domains[0] not in result.detail
            assert "dns.flush_cache" not in result.action_ids

        # Nominal three-second attempts used to start at 5.8s and 8.8s,
        # allowing the second one to run to 11.8s and count as a full failure.
        monkeypatch.setattr(C, "TOTAL_BUDGET", 10.0)
        attempts = []

        def budget_ping(target, **kwargs):
            nonlocal now
            now += ping_duration
            return _ok_ping(target)

        def budget_tcp(host, port, *, timeout):
            nonlocal now
            attempts.append(("tcp", timeout))
            now += min(timeout, .3 if tcp_ok == "first_then_fast_failure" and len(attempts) == 2 else 3.0)
            ok = len(attempts) == 1 if isinstance(tcp_ok, str) else tcp_ok
            return _netprobe.TcpProbe(host, port, ok=ok, connect_ms=7.0, error="synthetic")

        def budget_dns(name, *, timeout):
            nonlocal now
            attempts.append(("dns", timeout))
            now += timeout
            if tcp_ok == "first_then_fast_failure":
                return _netprobe.ResolveProbe(name=name, ok=True, ms=1.0,
                                             addresses=["192.0.2.53"])
            return _netprobe.ResolveProbe(name=name, ok=False, error="synthetic")

        monkeypatch.setattr(_netprobe, "ping", budget_ping)
        monkeypatch.setattr(_netprobe, "tcp_connect", budget_tcp)
        monkeypatch.setattr(_netprobe, "resolve_timed", budget_dns)

        for ping_duration, tcp_ok, expected, incomplete, dns_cut, requests in (
            (5.8, False, Severity.SKIP, 1, True, [("tcp", 3.0), ("tcp", 1.2)]),
            (5.8, True, Severity.OK, 0, True, [("tcp", 3.0), ("tcp", 1.2)]),
            (5.8, "first", Severity.OK, 1, True, [("tcp", 3.0), ("tcp", 1.2)]),
            (5.0, "first_then_fast_failure", Severity.OK, 1, False,
             [("tcp", 3.0), ("tcp", 2.0), ("dns", 1.7)]),
            (3.4, True, Severity.OK, 0, True, [("tcp", 3.0), ("tcp", 3.0), ("dns", .6)]),
            (0.0, False, Severity.CRITICAL, 0, False, [("tcp", 3.0), ("tcp", 3.0), ("dns", 2.0)]),
            (10.0, False, Severity.SKIP, 2, False, []),
        ):
            now = 0.0
            attempts.clear()
            result = ConnectivityCheck().run(_SlowProfileCtx())
            assert [kind for kind, _ in attempts] == [kind for kind, _ in requests]
            assert [value for _, value in attempts] == pytest.approx([value for _, value in requests])
            assert result.severity is expected
            assert result.evidence["tcp_budget_incomplete"] == incomplete
            assert result.evidence["dns_budget_limited"] is dns_cut
            assert result.evidence["elapsed_s"] <= 10
            assert ("dns.flush_cache" in result.action_ids) is (ping_duration == 0.0)
            if ping_duration == 5.8 and not tcp_ok:
                assert result.evidence["tcp"][-1]["ok"] is None
                assert result.evidence["tcp"][-1]["status"] == "budget_limited"
                assert result.metrics[3].ok is None

            if isinstance(tcp_ok, str) or ping_duration == 3.4:
                from core.models import CheckResult, DiagnosticReport
                from core.rootcause import analyze, suggested_repair_actions

                gateway = CheckResult("gateway", "gateway", "network", Severity.OK)
                slow_dns = CheckResult("dns_resolve", "dns", "network", Severity.WARN,
                                       action_ids=["dns.set_public"])
                report = DiagnosticReport(results=[result, gateway, slow_dns])
                assert "dns.set_public" not in suggested_repair_actions(report)
                cause = next(c for c in analyze(report.results).root_causes if c.rule_id == "dns_slow")
                assert "dns.set_public" not in cause.action_ids

        # Socket hostname lookup/address attempts can run longer than requested.
        # Do not launch a new probe or treat the overrun as definitive failure.
        now = 0.0
        attempts.clear()
        ping_duration = 5.8

        def overrunning_tcp(host, port, *, timeout):
            nonlocal now
            attempts.append(("tcp", timeout))
            now += 4.5
            return _netprobe.TcpProbe(host, port, ok=False, error="platform overrun")

        monkeypatch.setattr(_netprobe, "tcp_connect", overrunning_tcp)
        result = ConnectivityCheck().run(_SlowProfileCtx())
        assert attempts == [("tcp", 3.0)]
        assert result.severity is Severity.SKIP
        assert result.evidence["elapsed_s"] > 10
        assert result.evidence["tcp"][0]["ok"] is None
        assert result.evidence["dns"] is None

    def _assert_tcp_latency_samples(self, monkeypatch, subtests):
        from dataclasses import replace
        from types import SimpleNamespace

        import core.checks.connectivity_check as C
        from core.i18n import get_language, set_language, t

        cases = (
            ("skipped", 900.0, 6.0, Severity.OK, None),
            ("limited", 900.0, 6.0, Severity.OK, None),
            ("skipped", 300.0, 6.0, Severity.OK, None),
            ("limited", 300.0, 6.0, Severity.OK, None),
            ("skipped", 900.0, 450.0, Severity.WARN, "latency_high"),
            ("complete", 900.0, 6.0, Severity.WARN, "handshake_slow"),
            ("complete", 300.0, 6.0, Severity.INFO, "handshake_fair"),
            ("complete", 40.0, 6.0, Severity.OK, None),
        )
        for remaining_targets, connect_ms, ping_ms, expected, message in cases:
            with subtests.test(targets=remaining_targets, tcp_ms=connect_ms, ping_ms=ping_ms):
                now = 0.0
                calls = []
                ctx = _SlowProfileCtx()
                monkeypatch.setattr(C, "time", SimpleNamespace(perf_counter=lambda: now))

                def ping(target, **kwargs):
                    nonlocal now
                    now = {"skipped": 7.0, "limited": 5.8, "complete": 0.0}[remaining_targets]
                    return replace(_ok_ping(target), rtt_avg_ms=ping_ms,
                                   rtt_min_ms=ping_ms, rtt_max_ms=ping_ms)

                def tcp(host, port, *, timeout):
                    nonlocal now
                    calls.append((host, port, timeout))
                    if remaining_targets == "limited" and len(calls) == 2:
                        now += timeout
                        return _netprobe.TcpProbe(host, port, ok=False, error="synthetic timeout")
                    now += 3.0 if remaining_targets != "complete" else connect_ms / 1000
                    return _netprobe.TcpProbe(host, port, ok=True, connect_ms=connect_ms)

                monkeypatch.setattr(_netprobe, "ping", ping)
                monkeypatch.setattr(_netprobe, "tcp_connect", tcp)
                result = ConnectivityCheck().run(ctx)
                incomplete = remaining_targets != "complete"
                assert len(calls) == (1 if remaining_targets == "skipped" else 2)
                assert result.evidence["tcp_budget_incomplete"] == int(incomplete)
                assert result.evidence["tcp"][0]["connect_ms"] == connect_ms
                if remaining_targets == "limited":
                    assert result.evidence["tcp"][1]["status"] == "budget_limited"
                if incomplete:
                    assert t("check.connectivity.detail.tcp_incomplete", n=1) in result.detail
                assert result.severity is expected
                messages = {
                    "latency_high": t("check.connectivity.problem.latency_high", ms=f"{ping_ms:.0f}"),
                    "handshake_slow": t("check.connectivity.problem.handshake_slow",
                                        fast=f"{connect_ms:.0f}", slow=f"{connect_ms:.0f}"),
                    "handshake_fair": t("check.connectivity.problem.handshake_fair",
                                        fast=f"{connect_ms:.0f}", slow=f"{connect_ms:.0f}"),
                }
                assert {key for key, text in messages.items() if text in result.summary} == (
                    {message} if message else set())
                assert result.action_ids == []
                if expected is Severity.OK and incomplete:
                    assert result.summary_key == "check.connectivity.summary_ok_partial"
                    assert result.summary_args == {"n": 1}
                    old_language = get_language()
                    try:
                        for language, count, scope in (
                            ("en", "Inconclusive TCP targets: 1", "HTTPS and page loads were not verified"),
                            ("zh", "1 个目标未获有效结果", "未验证 HTTPS 或网页"),
                        ):
                            set_language(language)
                            localized = result.localized_summary(lambda key, args: t(key, **args))
                            assert count in localized and scope in localized
                    finally:
                        set_language(old_language)
                elif expected is Severity.OK:
                    assert result.summary_key == "check.connectivity.summary_ok"
                else:
                    assert result.summary_key == ""

    def test_elapsed_excludes_profile_preparation(self, stub_probes):
        """报告里的 elapsed_s 是用户可读的耗时，也必须是本项真实探测耗时。"""
        result = ConnectivityCheck().run(_SlowProfileCtx(prepare_seconds=0.4))
        assert result.evidence["elapsed_s"] < 0.4


# --------------------------------------------------------------------------- #
# 2. 结论来自实测
# --------------------------------------------------------------------------- #
class TestConnectivityVerdicts:
    def test_good_network_reports_ok(self, stub_probes):
        result = ConnectivityCheck().run(_SlowProfileCtx(profile_key=R.REGION_CN))
        assert result.severity is Severity.OK
        assert result.summary_key == "check.connectivity.summary_ok"

        from core.i18n import t
        key = "check.connectivity.summary_ok"
        assert result.evidence["tcp"] and result.evidence["elapsed_s"] >= 0
        assert "TCP" in result.summary
        assert "TCP" in t(key, **result.summary_args)

    def test_all_tcp_fail_is_critical(self, stub_probes, monkeypatch):
        def _fail(host, port, **kwargs):
            return _netprobe.TcpProbe(host=host, port=port, ok=False, error="refused")

        monkeypatch.setattr(_netprobe, "tcp_connect", _fail)
        result = ConnectivityCheck().run(_SlowProfileCtx())
        assert result.severity is Severity.CRITICAL

        from core.i18n import t

        assert t("check.connectivity.advice.proxy_firewall") in result.advice
        assert "TCP" in result.summary

        monkeypatch.setattr(_netprobe, "ping", lambda name, **kw: _netprobe.PingStats(target=name))

        no_ping = ConnectivityCheck().run(_SlowProfileCtx())
        assert no_ping.severity is Severity.CRITICAL
        assert no_ping.metrics[0].ok is None
        assert t("check.connectivity.advice.wan") in no_ping.advice
        assert "IPv4 ping" in t("check.connectivity.advice.wan")
        monkeypatch.setattr(_netprobe, "resolve_timed",
                            lambda name, **kw: _netprobe.ResolveProbe(name=name, ok=False))
        result = ConnectivityCheck().run(_SlowProfileCtx())
        assert result.severity is Severity.CRITICAL
        assert result.metrics[0].ok is None
        assert t("check.connectivity.advice.wan") not in result.advice
        assert t("check.connectivity.advice.proxy_firewall") not in result.advice
        assert result.action_ids == ["dns.flush_cache"]
        assert "IPv4" in t("check.connectivity.problem.dns_fail")

    def test_unresolvable_dns_is_at_least_warn(self, stub_probes, monkeypatch):
        def _fail(name, **kwargs):
            return _netprobe.ResolveProbe(name=name, ok=False, error="no address")

        monkeypatch.setattr(_netprobe, "resolve_timed", _fail)
        result = ConnectivityCheck().run(_SlowProfileCtx())
        assert result.severity.rank >= Severity.WARN.rank
        # 解析不了要给出可执行建议，而不是只报错
        assert "dns.flush_cache" in result.action_ids
