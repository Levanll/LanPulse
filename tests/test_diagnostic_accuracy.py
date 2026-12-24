"""诊断准确度回归。仅用内存中的模拟结果与命令输出。"""
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import struct

from core import platform_win as pw
from core.backup import BackupStore
from core.checks.adapter_check import AdapterCheck
from core.checks import _netprobe, bufferbloat_check as load, dns_resolve_check as dns
from core.checks import gateway_check, tcp_check, web_timing_check as web
from core.checks import dns_hijack_check as hijack, mtu_check as mtu
from core.checks.dns_server_check import DnsServerCheck
from core.checks.ip_check import IpConfigCheck
from core.checks.web_timing_check import LayerTiming
from core.i18n import t
from core.models import CheckResult, DiagnosticReport, Severity
from core.region import PROFILES, get_profile
from core.repair import base as repair_base
from core.repair import engine as engine_mod
from core.repair.engine import RepairEngine, create_manual_backup
from core.rootcause import analyze, health_score
from core.rootcause import _rule_dns_slow, _rule_mtu_mismatch
from core.scenarios import checks_for


def result(key, severity=Severity.OK, **kwargs):
    return CheckResult(check_id=key, title=key, category="test", summary=key,
                       severity=severity, **kwargs)


def test_report_and_rules_score_same_critical_outage():
    checks = [result(str(i)) for i in range(13)] + [result("connectivity", Severity.CRITICAL)]
    report = DiagnosticReport(results=checks)
    assert report.score == health_score(checks) == report.to_dict()["score"] == 55
    assert health_score([result("skip", Severity.SKIP), result("failed", error="timeout")]) == 0


def test_primary_uses_total_cost_then_physical(monkeypatch):
    def adapter(name, index, route, interface):
        return dict(Name=name, Status="Up", ifIndex=index, InterfaceMetric=interface,
                    InterfaceGuid=f"{{00000000-0000-0000-0000-{index:012d}}}",
                    Gateway=dict(NextHop="192.0.2.1", RouteMetric=route),
                    Ips=[dict(IPAddress="192.0.2.2", PrefixOrigin=3)],
                    Ips6=[dict(IPAddress="::1", AddressState=0),
                          dict(IPAddress="2001:db8::1", AddressState=4)])
    items = [adapter("LAN", 1, 1, 40), adapter("VPN", 2, 10, 5)]
    monkeypatch.setattr(pw, "run_ps_json", lambda *a, **kw: items)
    adapters = pw.collect_adapters()
    best = pw.primary_adapter(adapters)
    assert best.name == "VPN" and best.route_metric == 15
    assert best.dhcp and best.ipv6 == ["2001:db8::1"]
    items[0]["Gateway"]["InterfaceMetric"] = 14
    assert pw.primary_adapter(pw.collect_adapters()).name == "LAN"

    # The explicit DHCP setting and the legacy address-origin guard are separate.
    from core.dhcp_suggestions import can_suggest_ipv4_renew

    assert "InterfaceMetric, Dhcp" in pw._ADAPTER_PS
    assert "$byIndex.Count -eq 1" in pw._ADAPTER_PS
    for raw, origin, enabled, expected in (
        ("Enabled", "WellKnown", True, "enabled"),
        ("Enabled", 3, True, "enabled"),
        ("Disabled", 3, False, "disabled"),
        (None, "Manual", None, "unknown"),
        ("Unexpected", 3, None, "unknown"),
        (True, "Manual", None, "unknown"),
    ):
        sample = dict(items[0], IPv4Dhcp=raw)
        sample["Ips"] = [dict(IPAddress="192.0.2.2", PrefixLength=24, PrefixOrigin=origin)]
        monkeypatch.setattr(pw, "run_ps_json", lambda *a, **kw: [sample])
        adapter_info = pw.collect_adapters()[0]
        assert adapter_info.ipv4_dhcp_enabled is enabled
        assert can_suggest_ipv4_renew(adapter_info) == (origin == 3 and enabled is True)
        report = IpConfigCheck().run(
            SimpleNamespace(primary=adapter_info, adapters=[adapter_info], allow_probe=False))
        key = f"value.ipv4_dhcp_{expected}"
        assert report.summary_args["mode"] == key
        assert t(key) in report.detail
        assert [m.value for m in report.metrics if m.name == "metric.ipv4_dhcp_setting"] == [t(key)]
        assert report.evidence["primary"]["ipv4_dhcp_enabled"] is enabled


def test_web_scenario_can_diagnose_slow_dns_without_hiding_dns_server():
    assert {"dns_resolve", "gateway", "connectivity"} <= set(checks_for("web"))
    checks = [result("dns_resolve", Severity.WARN, evidence={"avg_ms": 290}),
              result("gateway"), result("connectivity"), result("dns_server", Severity.WARN)]
    a = analyze(checks)
    assert a.root_causes[0].rule_id == "dns_slow"
    assert a.explained == {"dns_resolve"}
    assert a.unexplained == checks[-1:]


def test_unreadable_hosts_is_not_hijacking(tmp_path, monkeypatch):
    hosts = result("hosts", Severity.CRITICAL, evidence={"error": "missing"})
    other = result("dns_hijack", Severity.WARN)
    a = analyze([hosts, other])
    assert [c.rule_id for c in a.root_causes] == ["dns_hijack"]
    assert a.unexplained == [hosts] and not a.root_causes[0].excluded

    for check in (_assert_hosts_read_failures, _assert_hosts_missing_parent_or_leaf,
                  _assert_hosts_link_and_reparse_metadata):
        with monkeypatch.context() as isolated:
            check(tmp_path, isolated)


def _assert_hosts_read_failures(tmp_path, monkeypatch):
    from core.checks.hosts_check import HostsCheck
    from core.i18n import get_language, set_language

    monkeypatch.setattr(pw, "HOSTS_PATH", str(tmp_path / "hosts"))

    def win_error(code, exc_type=OSError):
        exc = exc_type("synthetic error")
        exc.winerror = code
        return exc

    class Unreadable:
        def __init__(self, failure):
            self.failure = failure

        @property
        def hosts_text(self):
            raise self.failure

    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            baseline = [result("other_check")]
            for failure, missing in (
                (FileNotFoundError("synthetic absence"), True),
                (win_error(2), True),
                (win_error(3, FileNotFoundError), False),
                (PermissionError("synthetic denied"), False),
                (win_error(5), False),
                (win_error(32), False),
                (OSError("synthetic read failed " * 100), False),
            ):
                found = HostsCheck().run(Unreadable(failure))
                key = ("check.hosts.summary_missing" if missing
                       else "check.hosts.summary_read_error")
                assert found.summary_key == key
                assert found.summary == t(key, err=type(failure).__name__)
                assert "⟦" not in found.summary + found.detail
                assert found.severity is (Severity.CRITICAL if missing else Severity.SKIP)
                assert found.action_ids == (["hosts.restore_default"] if missing else [])
                assert found.evidence["missing"] is missing
                assert len(found.evidence["error"]) <= 300
                assert found.advice == []
                report = DiagnosticReport(host="fixture", os_name="Windows",
                                          results=baseline + [found])
                if not missing:
                    assert report.score == health_score(baseline)
                    assert report.problems() == []
            empty = HostsCheck().run(SimpleNamespace(hosts_text=""))
            assert empty.severity is Severity.CRITICAL
            assert empty.action_ids == ["hosts.restore_default"]
            assert t("check.hosts.problem.zero") in empty.summary
            observed = HostsCheck().run(SimpleNamespace(hosts_text="127.0.0.1 local.test"))
            assert observed.severity is Severity.WARN
            assert observed.action_ids == [] and observed.evidence["cleanup_eligible"] is False
            eligible = HostsCheck().run(SimpleNamespace(hosts_text="# keep\n127.0.0.1 local.test"))
            assert eligible.action_ids == ["hosts.clean_bad_lines"]
            assert eligible.evidence["cleanup_eligible"] is True
    finally:
        set_language(previous)


def _assert_hosts_missing_parent_or_leaf(tmp_path, monkeypatch):
    from core.checks import hosts_check

    class ReadHosts:
        @property
        def hosts_text(self):
            return pw.read_text_file(pw.HOSTS_PATH)

    leaf = tmp_path / "hosts"
    monkeypatch.setattr(pw, "HOSTS_PATH", str(leaf))
    confirmed = hosts_check.HostsCheck().run(ReadHosts())
    assert confirmed.severity is Severity.CRITICAL
    assert confirmed.action_ids == ["hosts.restore_default"]

    for unverified_path in (tmp_path / "missing" / "hosts", leaf):
        monkeypatch.setattr(pw, "HOSTS_PATH", str(unverified_path))
        if unverified_path == leaf:
            def denied_parent_stat(path, *, follow_symlinks):
                assert path == str(tmp_path)
                assert follow_symlinks is False
                raise PermissionError("synthetic parent metadata denial")

            monkeypatch.setattr(hosts_check, "stat", denied_parent_stat)
        unverified = hosts_check.HostsCheck().run(ReadHosts())
        assert unverified.severity is Severity.SKIP
        assert unverified.action_ids == []
        assert not unverified.evidence["missing"]


def _assert_hosts_link_and_reparse_metadata(tmp_path, monkeypatch):
    from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_IFDIR, S_IFLNK
    from core.checks import hosts_check

    leaf = str(tmp_path / "hosts")
    monkeypatch.setattr(pw, "HOSTS_PATH", leaf)

    class FollowsMissingTarget:
        @property
        def hosts_text(self):
            exc = FileNotFoundError("synthetic open missed the target")
            exc.winerror = 2
            raise exc

    for mode in ("present_link", "reparse_parent", "denied_leaf"):
        paths = []

        def fake_stat(path, *, follow_symlinks):
            assert follow_symlinks is False
            paths.append(path)
            if path == str(tmp_path):
                attrs = FILE_ATTRIBUTE_REPARSE_POINT if mode == "reparse_parent" else 0
                return SimpleNamespace(st_mode=S_IFDIR, st_file_attributes=attrs)
            assert path == leaf and mode != "reparse_parent"
            if mode == "denied_leaf":
                raise PermissionError("synthetic leaf metadata denial")
            return SimpleNamespace(st_mode=S_IFLNK)

        monkeypatch.setattr(hosts_check, "stat", fake_stat)
        result = hosts_check.HostsCheck().run(FollowsMissingTarget())
        assert result.severity is Severity.SKIP and result.action_ids == []
        assert not result.evidence["missing"]
        assert paths == ([str(tmp_path)] if mode == "reparse_parent"
                         else [str(tmp_path), leaf])


def test_gateway_route_missing_is_not_link_loss():
    loopback = "127.0.0.0 255.0.0.0 On-link 127.0.0.1 331"
    ctx = SimpleNamespace(primary=None, allow_probe=False, cmd=Mock(return_value=(0, loopback)),
                          ps_json=Mock(return_value={"observed": True, "rows": []}))
    r = gateway_check.GatewayCheck().run(ctx)
    assert r.severity == Severity.CRITICAL
    assert analyze([r]).unexplained == [r]


def test_gateway_measured_loss_does_not_explain_adapter(monkeypatch, subtests):
    _assert_echo_error_not_counted_as_reply(monkeypatch, subtests)
    line = "0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.2 25"
    ctx = SimpleNamespace(primary=None, allow_probe=True, cmd=Mock(return_value=(0, line)),
                          ps_json=Mock(return_value={"observed": True, "rows": []}))
    stats = _netprobe.PingStats("192.0.2.1", sent=2, received=1, loss_pct=50, rtt_avg_ms=3)
    monkeypatch.setattr(_netprobe, "ping", Mock(return_value=stats))
    r = gateway_check.GatewayCheck().run(ctx)
    adapter = result("adapter", Severity.WARN)
    a = analyze([r, adapter])
    assert [c.rule_id for c in a.root_causes] == ["gateway_poor"]
    assert a.unexplained == [adapter]



def _assert_echo_error_not_counted_as_reply(monkeypatch, subtests):
    reply_en = "Reply from 192.0.2.1: bytes=32 time=8ms TTL=64"
    reply_zh = "来自 192.0.2.1 的回复: 字节=32 时间=8ms TTL=64"
    ttl_en = "Reply from 198.51.100.1: TTL expired in transit."
    ttl_zh = "来自 198.51.100.1 的回复: TTL 传输中过期。"
    unreachable_en = "Reply from 198.51.100.1: Destination host unreachable."
    unreachable_zh = "来自 198.51.100.1 的回复: 无法访问目标主机。"
    timeout_en = "Request timed out."
    counts_en = "Packets: Sent = 2, Received = 2, Lost = 0 (0% loss)"
    counts_zh = "数据包: 已发送 = 2，已接收 = 2，丢失 = 0 (0% 丢失)"
    cases = (
        ("ttl_en", ttl_en, ttl_en, counts_en, 0, 100, True, Severity.INFO),
        ("ttl_zh", ttl_zh, ttl_zh, counts_zh, 0, 100, True, Severity.INFO),
        ("ttl_and_echo_en", ttl_en, reply_en, counts_en, 1, 50, False, Severity.WARN),
        ("ttl_and_echo_zh", ttl_zh, reply_zh, counts_zh, 1, 50, False, Severity.WARN),
        ("unreachable_and_echo", unreachable_en, reply_en, counts_en, 1, 50, False, Severity.WARN),
        ("unreachable_only_zh", unreachable_zh, unreachable_zh, counts_zh, 0, 100, True, Severity.INFO),
        ("complete_echoes", reply_en, reply_en, counts_en, 2, 0, False, Severity.OK),
        ("timeout", timeout_en, timeout_en,
         "Packets: Sent = 2, Received = 0, Lost = 2 (100% loss)",
         0, 100, False, Severity.INFO),
    )
    for label, first, second, counts, replies, loss, unreachable, severity in cases:
        with subtests.test(case=label), monkeypatch.context() as patch:
            text = "\n".join((first, second, counts))
            run_cmd = Mock(return_value=(0, text))
            patch.setattr(_netprobe.pw, "run_cmd", run_cmd)
            route = "0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.2 25"
            ctx = SimpleNamespace(primary=None, allow_probe=True,
                                  cmd=Mock(return_value=(0, route)),
                                  ps_json=Mock(return_value={"observed": True, "rows": []}))
            # Uses the real gateway, probe command builder, and parser; no command runs.
            result_gw = gateway_check.GatewayCheck().run(ctx)
            run_cmd.assert_called_once_with(
                ["ping", "-n", "2", "-w", "1000", "192.0.2.1"], timeout=6)
            assert result_gw.severity is severity
            m = next(m for m in result_gw.metrics if m.name == "metric.gateway_loss")
            assert (m.value, m.ok) == (f"{loss}%", None if not replies else loss == 0)
            assert result_gw.action_ids == []
            assert result_gw.evidence["poor_link"] is (replies > 0 and loss == 50)
            stats = _netprobe.parse_ping("192.0.2.1", text)
            assert (stats.sent, stats.received, stats.loss_pct) == (2, replies, loss)
            assert stats.ok is bool(replies)
            assert stats.unreachable is unreachable
            assert stats.timed_out is (label == "timeout")
            assert stats.rtt_avg_ms == (8 if replies else None)
            assert stats.raw == text and stats.returncode == 0
            assert not stats.frag_blocked

def test_dns_total_failure_uses_profile_and_shows_problem(monkeypatch, subtests):
    _assert_dns_budget_results(monkeypatch, subtests)
    profile = get_profile("hk")
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    resolve = Mock(side_effect=lambda name, **kw: dns._Probe(name, False, None, []))
    monkeypatch.setattr(dns, "_resolve", resolve)
    r = dns.DnsResolveCheck().run(ctx)
    assert tuple(c.args[0] for c in resolve.call_args_list) == profile.resolve_domains
    assert r.summary == t("check.dns_resolve.problem.all_fail", n=len(profile.resolve_domains))
    assert r.severity == Severity.CRITICAL
    assert not analyze([r, result("connectivity"), result("gateway")]).root_causes



def _assert_dns_budget_results(monkeypatch, subtests):
    from dataclasses import replace

    profile = replace(get_profile("hk"), resolve_domains=("a.example", "b.example", "c.example", "d.example"))
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    cases = [
        ("shortened_all_failed", ((False, 2.3),) * 3 + ((False, 1.1),),
         1, Severity.SKIP, [], "summary_incomplete"),
        ("overrunning_all_failed", ((False, 2.7),) * 3,
         2, Severity.SKIP, [], "summary_incomplete"),
        ("good_queries_then_shortened", ((True, 2.3),) * 3 + ((False, 1.1),),
         1, Severity.OK, [], "summary_ok_partial"),
        ("partial_average_not_a_slow_verdict", ((True, 2.3),) * 3 + ((False, 1.1),),
         1, Severity.OK, [], "summary_ok_partial"),
        ("confirmed_failure_remains", ((False, 2.3), (True, 2.3), (True, 2.3), (False, 1.1)),
         1, Severity.WARN, ["dns.flush_cache"], ""),
        ("successful_shortened_attempt_counts", ((True, 2.3),) * 3 + ((True, 0.1),),
         0, Severity.OK, [], "summary_ok"),
        ("complete_slow_remains", ((True, 1.0),) * 4,
         0, Severity.WARN, [], ""),
    ]
    for label, sample, incomplete, severity, actions, key in cases:
        with subtests.test(case=label), monkeypatch.context() as patch:
            now = 0.0
            timings = iter(sample)
            slow = label in ("partial_average_not_a_slow_verdict", "confirmed_failure_remains",
                             "complete_slow_remains")
            measured = profile.resolve_normal_ms + 1 if slow else 15.0

            def probe(name, *, timeout):
                nonlocal now
                ok, elapsed = next(timings)
                now += elapsed
                return dns._Probe(name, ok, measured if ok else None,
                                  ["192.0.2.53"] if ok else [], "synthetic failure" if not ok else "")

            patch.setattr(dns, "time", SimpleNamespace(perf_counter=lambda: now))
            patch.setattr(dns, "_resolve", probe)
            r = dns.DnsResolveCheck().run(ctx)
            assert r.severity == severity
            assert r.action_ids == actions
            assert r.evidence["dns_budget_incomplete"] == incomplete
            assert r.summary_key == ("check.dns_resolve." + key if key else "")
            if incomplete:
                assert r.evidence["probes"][-1]["status"] == "budget_limited"
                assert r.evidence["probes"][-1]["ok"] is None
                assert r.metrics[len(sample)].ok is None
                assert r.metrics[0].ok is None
                if label == "confirmed_failure_remains":
                    assert r.evidence["probes"][0]["ok"] is False
                    assert r.metrics[1].ok is False
                averages = [m for m in r.metrics if m.name == "metric.avg_resolve_ms"]
                assert all(m.ok is None for m in averages)
                assert t("check.dns_resolve.detail.incomplete", n=incomplete) in r.detail
                assert not any(c.rule_id == "dns_slow" for c in
                               analyze([r, result("connectivity"), result("gateway")]).root_causes)
            else:
                assert r.evidence["probes"][-1]["ok"] is True

def test_dns_ipv4_scope_records_all_attempted_method_labels(monkeypatch):
    from dataclasses import replace
    from core.i18n import get_language, set_language
    from app.ui.i18n_ui import tr_metric_value

    profile = replace(get_profile("hk"), resolve_domains=("a.example", "b.example"))
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            for methods, key in (
                (("dnsapi", "dnsapi"), "value.dnsapi"),
                (("getaddrinfo", "getaddrinfo"), "value.getaddrinfo"),
                (("dnsapi", "getaddrinfo"), "check.dns_resolve.method_mixed"),
                (("getaddrinfo", "dnsapi"), "check.dns_resolve.method_mixed"),
                (("dnsapi", "synthetic-private-method"), "common.unknown"),
                ((None, "dnsapi"), "common.unknown"),
            ):
                probes = [
                    dns._Probe(name, True, 12.0, ["192.0.2.1"], via=method)
                    for name, method in zip(profile.resolve_domains, methods)
                ]
                resolve = Mock(side_effect=probes)
                monkeypatch.setattr(dns, "_resolve", resolve)
                report = dns.DnsResolveCheck().run(ctx)
                assert tuple(c.args[0] for c in resolve.call_args_list) == profile.resolve_domains
                assert all(c.kwargs == {"timeout": dns.PER_DOMAIN_TIMEOUT}
                           for c in resolve.call_args_list)
                assert report.severity is Severity.OK and report.action_ids == []
                assert report.summary_key == "check.dns_resolve.summary_ok"
                assert report.evidence == {
                    "probes": [p.to_dict() for p in probes],
                    "dns_budget_incomplete": 0,
                    "avg_ms": 12.0,
                    "thresholds": {"excellent": profile.resolve_excellent_ms,
                                   "normal": profile.resolve_normal_ms,
                                   "slow": profile.resolve_slow_ms,
                                   "per_domain_timeout": dns.PER_DOMAIN_TIMEOUT,
                                   "total_budget": dns.TOTAL_BUDGET},
                    "hijacked": [],
                }
                metric = next(m for m in report.metrics if m.name == "metric.resolve_methods")
                assert metric.value == key and metric.ok is None
                assert tr_metric_value(metric) == t(key)
                assert metric.note == "check.dns_resolve.note.method_scope"
                assert report.detail.splitlines() == [
                    t("check.dns_resolve.detail.ok", name=name, ips="192.0.2.1", ms="12")
                    for name in profile.resolve_domains
                ] + [t("check.dns_resolve.detail.method_scope")]
                assert "synthetic-private-method" not in str(metric)
                assert "synthetic-private-method" not in report.detail
                assert "IPv4" in report.summary
                assert "IPv4" in report.detail and "getaddrinfo" in report.detail
                assert "DnsQuery" in report.detail
                assert health_score([report]) == 100
    finally:
        set_language(previous)


def test_dns_ipv4_scope_keeps_budget_and_aggregate_outcomes(monkeypatch):
    from dataclasses import replace
    from core.i18n import get_language, set_language

    profile = replace(get_profile("hk"), resolve_domains=("a.example", "b.example", "c.example", "d.example"))
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            cases = (
                ((False, False, False, False), (1.0,) * 4, 0, Severity.CRITICAL,
                 ["dns.flush_cache"], "check.dns_resolve.problem.all_fail"),
                ((True, False, True, True), (1.0,) * 4, 0, Severity.WARN,
                 ["dns.flush_cache"], "check.dns_resolve.problem.partial"),
                ((True, True, True, True), (1.0,) * 4, 0, Severity.WARN,
                 [], "check.dns_resolve.problem.avg_slow"),
                ((True, True, True, True), (1.0,) * 4, 0, Severity.CRITICAL,
                 [], "check.dns_resolve.problem.avg_very_slow"),
                ((True, True, True, False), (2.3, 2.3, 2.3, 1.1), 1, Severity.OK,
                 [], "check.dns_resolve.summary_ok_partial"),
                ((False, False, False), (2.7,) * 3, 2, Severity.SKIP,
                 [], "check.dns_resolve.summary_incomplete"),
            )
            for flags, elapsed, incomplete, severity, actions, summary_key in cases:
                now = 0.0
                calls = []
                probes = []

                def probe(name, *, timeout):
                    nonlocal now
                    i = len(calls)
                    calls.append((name, timeout))
                    now += elapsed[i]
                    slow = summary_key.endswith("avg_very_slow")
                    ms = profile.resolve_slow_ms + 1 if slow else (
                        profile.resolve_normal_ms + 1 if summary_key.endswith("avg_slow") else 12.0
                    )
                    p = dns._Probe(name, flags[i], ms if flags[i] else None,
                                   ["192.0.2.1"] if flags[i] else [],
                                   via="getaddrinfo" if i == 1 else "dnsapi")
                    probes.append(p)
                    return p

                monkeypatch.setattr(dns, "time", SimpleNamespace(perf_counter=lambda: now))
                monkeypatch.setattr(dns, "_resolve", probe)
                report = dns.DnsResolveCheck().run(ctx)
                assert report.severity is severity and report.action_ids == actions
                assert [name for name, timeout in calls] == list(profile.resolve_domains[:len(flags)])
                assert report.evidence["dns_budget_incomplete"] == incomplete
                expected = [p.to_dict() for p in probes]
                if incomplete:
                    expected[-1].update(ok=None, status="budget_limited")
                assert report.evidence["probes"] == expected
                if summary_key.endswith("all_fail"):
                    assert report.summary == t(summary_key, n=4)
                elif summary_key.endswith("partial") and not incomplete:
                    assert report.summary == t(summary_key, n=1)
                elif summary_key.endswith("avg_very_slow"):
                    assert report.summary == t(summary_key, ms=f"{profile.resolve_slow_ms+1:.0f}")
                elif summary_key.endswith("avg_slow"):
                    assert report.summary == t(summary_key, ms=f"{profile.resolve_normal_ms+1:.0f}",
                                               limit=f"{profile.resolve_normal_ms:.0f}")
                else:
                    assert report.summary_key == summary_key
                assert "IPv4" in report.summary
                assert health_score([report]) == {
                    Severity.OK: 100, Severity.WARN: 82, Severity.CRITICAL: 55, Severity.SKIP: 0
                }[severity]
                metric = next(m for m in report.metrics if m.name == "metric.resolve_methods")
                assert metric.value == "check.dns_resolve.method_mixed"
                assert metric.ok is None
                assert report.detail.endswith(t("check.dns_resolve.detail.method_scope"))
                if incomplete:
                    assert report.evidence["probes"][-1]["ok"] is None
                    assert not any(c.rule_id == "dns_slow" for c in
                                   analyze([report, result("connectivity"), result("gateway")]).root_causes)
                elif summary_key.endswith(("avg_very_slow", "avg_slow")):
                    cause = next(c for c in analyze([report, result("connectivity"), result("gateway")]).root_causes
                                 if c.rule_id == "dns_slow")
                    assert cause.action_ids == ["dns.flush_cache"]
                    assert cause.impact_key == "rootcause.dns_slow.impact"
                    assert "IPv4" in t(cause.impact_key)
        # Disabling probes still returns the original skip path.
        resolve = Mock(side_effect=AssertionError("probe not allowed"))
        monkeypatch.setattr(dns, "_resolve", resolve)
        skipped = dns.DnsResolveCheck().run(SimpleNamespace(profile=profile, allow_probe=False))
        assert skipped.severity is Severity.SKIP
        assert skipped.summary_key == "check.dns_resolve.summary_skipped"
        resolve.assert_not_called()
    finally:
        set_language(previous)


def test_dns_ipv4_scope_preserves_mixed_public_and_flagged_sample(monkeypatch):
    from dataclasses import replace
    from core.i18n import get_language, set_language

    profile = replace(get_profile("hk"), resolve_domains=("a.example", "b.example"))
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    probes = [
        dns._Probe("a.example", True, 12.0, ["8.8.8.8", "0.0.0.0"], via="dnsapi"),
        dns._Probe("b.example", True, 12.0, ["8.8.4.4"], via="getaddrinfo"),
    ]
    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            resolve = Mock(side_effect=probes)
            monkeypatch.setattr(dns, "_resolve", resolve)
            report = dns.DnsResolveCheck().run(ctx)
            assert resolve.call_count == 2
            assert report.severity is Severity.WARN
            assert report.action_ids == ["dns.flush_cache"]
            assert health_score([report]) == 82
            assert report.evidence["hijacked"] == [
                {"name": "a.example", "addresses": ["8.8.8.8", "0.0.0.0"]}
            ]
            assert report.evidence["probes"] == [p.to_dict() for p in probes]
            assert report.summary == t("check.dns_resolve.problem.hijacked", n=1,
                                       names="a.example→0.0.0.0")
            assert "a.example→8.8.8.8" not in report.summary
            assert "IPv4" in report.summary
            assert not any(c.rule_id == "dns_slow" for c in
                           analyze([report, result("connectivity"), result("gateway")]).root_causes)
            # The separate explicit A-record comparison still excludes mixed
            # public/non-public answers; it is not the sampled lookup rule.
            assert hijack._classify(["8.8.8.8", "0.0.0.0"],
                                    [["1.1.1.1"], ["9.9.9.9"]]) == "different"
            assert hijack._classify(["0.0.0.0"],
                                    [["1.1.1.1"], ["9.9.9.9"]]) == "suspicious"
            separate_analysis = analyze([result("dns_hijack", Severity.WARN), result("hosts")])
            cause = next(c for c in separate_analysis.root_causes if c.rule_id == "dns_hijack")
            assert separate_analysis.explained == {"dns_hijack"}
            assert cause.check_ids == ["dns_hijack"] and cause.action_ids == []
            assert cause.impact_key == "rootcause.dns_hijack.impact"
            assert "IPv4" in t(cause.impact_key)
    finally:
        set_language(previous)


def test_dns_ipv4_method_legacy_and_new_roundtrip_render(monkeypatch):
    import json
    from dataclasses import replace
    from app.report import _build_text, _metrics_html
    from app.ui.i18n_ui import tr_metric, tr_metric_value
    from core.i18n import get_language, set_language
    from core.models import Metric

    profile = replace(get_profile("hk"), resolve_domains=("a.example", "b.example"))
    previous = get_language()
    try:
        set_language("en")
        monkeypatch.setattr(dns, "_resolve", Mock(side_effect=[
            dns._Probe("a.example", True, 12.0, ["192.0.2.1"], via="dnsapi"),
            dns._Probe("b.example", False, None, [], via="getaddrinfo"),
        ]))
        fresh = dns.DnsResolveCheck().run(SimpleNamespace(profile=profile, allow_probe=True))
        legacy = CheckResult.from_dict(json.loads(json.dumps(fresh.to_dict())))
        index = next(i for i, m in enumerate(legacy.metrics) if m.name == "metric.resolve_methods")
        legacy.metrics[index] = Metric("metric.resolve_via", "dnsapi", "Windows DnsQuery API", True)
        legacy.summary = "Synthetic historical partial failure"
        # Actually serialize and restore each full result/report, not just a
        # language lookup. The legacy row represents the first recorded method
        # even though the saved per-probe evidence contains both methods.
        for original, name, value, note, ok in (
            (legacy, "metric.resolve_via", "dnsapi", "Windows DnsQuery API", True),
            (fresh, "metric.resolve_methods", "check.dns_resolve.method_mixed",
             "check.dns_resolve.note.method_scope", None),
        ):
            snapshot = DiagnosticReport(results=[original])
            raw = json.loads(snapshot.to_json())
            restored = CheckResult.from_dict(raw["results"][0])
            assert restored.to_dict() == original.to_dict()
            assert raw["score"] == 82
            assert restored.severity is Severity.WARN
            assert restored.action_ids == ["dns.flush_cache"]
            assert restored.evidence["probes"] == fresh.evidence["probes"]
            metric = restored.metrics[index]
            assert (metric.name, metric.value, metric.note, metric.ok) == (name, value, note, ok)
            assert health_score([restored]) == 82
            for lang in ("en", "zh"):
                set_language(lang)
                expected_value = t("value.dnsapi" if name == "metric.resolve_via"
                                   else "check.dns_resolve.method_mixed")
                assert tr_metric(metric)[0] == t(name)
                assert tr_metric_value(metric) == expected_value
                html = _metrics_html([metric])
                txt = _build_text(DiagnosticReport(results=[restored]), historical=True)
                assert f'<th scope="row">{t(name)}</th>' in html and expected_value in html
                assert t(name) in txt and expected_value in txt
                if name == "metric.resolve_via":
                    assert f'<th scope="row">{t("metric.resolve_methods")}</th>' not in html
                    assert t("check.dns_resolve.method_mixed") not in html
                else:
                    assert tr_metric(metric)[1] == t(note)
                    assert t(note) in html and t(note) in txt
                    assert f'<th scope="row">{t("metric.resolve_via")}</th>' not in html
                # Never treat unrelated dynamic values as translation keys.
                literal = Metric("metric.probe_domains", "value.dnsapi")
                assert tr_metric_value(literal) == "value.dnsapi"
                assert "value.dnsapi" in _metrics_html([literal])
            assert restored.to_dict() == original.to_dict()
    finally:
        set_language(previous)


def test_tcp_disabled_shows_problem_but_missing_read_never_recommends_reset():
    ctx = SimpleNamespace(cmd=Mock(return_value=(0, "Receive Window Auto-Tuning Level : disabled")))
    r = tcp_check.TcpParamCheck().run(ctx)
    assert r.severity == Severity.WARN
    assert t("check.tcp.problem.autotuning_bad", value="disabled") in r.summary
    assert r.action_ids == ["tcp.autotuning"]

    off = "Receive Window Auto-Tuning Level : disabled"
    for tcp, ip in (
        ((0, off), (5, "Synthetic access denied")),
        ((0, off), (0, "")),
        ((5, off), (0, "Synthetic IP settings")),
        ((0, "Unrecognized key : value"), (0, "Synthetic IP settings")),
        ((0, ""), (0, "Synthetic IP settings")),
    ):
        ctx = SimpleNamespace(cmd=Mock(side_effect=[tcp, ip, (0, "")]))
        report = tcp_check.TcpParamCheck().run(ctx)
        assert report.severity is Severity.SKIP
        assert report.summary_key == "check.tcp.summary_unverified"
        assert report.action_ids == []
        assert report.evidence == {"tcp_global_rc": tcp[0], "ip_global_rc": ip[0],
                                   "heuristics_rc": 0}
    ctx = SimpleNamespace(cmd=Mock(side_effect=[
        (0, "Receive Window Auto-Tuning Level : unrecognized"),
        (0, "Synthetic IP settings"), (5, "Window Scaling Heuristics : enabled"),
    ]))
    report = tcp_check.TcpParamCheck().run(ctx)
    assert report.severity is Severity.INFO
    assert not report.action_ids
    assert next(m for m in report.metrics if m.name == "metric.autotuning").ok is None
    assert not any(m.name == "metric.scaling_heuristics" for m in report.metrics)



def test_tcp_global_setting_observation_keeps_known_findings_only(monkeypatch):
    from core.i18n import get_language, set_language

    auto_cases = (
        ("normal", True, Severity.OK, "check.tcp.note.autotuning_ok", []),
        ("EXPERIMENTAL", None, Severity.OK, "check.tcp.note.autotuning_experimental", []),
        ("disabled", False, Severity.WARN, "check.tcp.note.autotuning_bad", ["tcp.autotuning"]),
        ("restricted", False, Severity.WARN, "check.tcp.note.autotuning_bad", ["tcp.autotuning"]),
        (" highlyrestricted ", False, Severity.WARN, "check.tcp.note.autotuning_bad", ["tcp.autotuning"]),
        ("normal-extra", None, Severity.INFO, "check.tcp.note.autotuning_unknown", []),
        ("default", None, Severity.INFO, "check.tcp.note.autotuning_unknown", []),
        (None, None, Severity.INFO, "check.tcp.note.autotuning_unknown", []),
    )
    rss_cases = (
        ("enabled", True, "check.tcp.note.rss"),
        (" ENABLED ", True, "check.tcp.note.rss"),
        (" DISABLED ", False, "check.tcp.note.rss"),
        ("default", None, "check.tcp.note.rss_unknown"),
        ("unexpected", None, "check.tcp.note.rss_unknown"),
        ("enabled-extra", None, "check.tcp.note.rss_unknown"),
        ("已启用", None, "check.tcp.note.rss_unknown"),
        (None, None, "value.not_read"),
    )
    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            for auto, auto_ok, auto_severity, auto_note, actions in auto_cases:
                for rss, rss_ok, rss_note in rss_cases:
                    # Always include a recognized neutral global parameter so
                    # missing auto/RSS can be assessed without changing skip logic.
                    out_global = "ECN Capability : disabled\n"
                    expected_params = {"ECN Capability": "disabled"}
                    # Cover both supported label families without guessing
                    # unknown native value spellings or adding new commands.
                    auto_label = ("Receive Window Auto-Tuning Level" if lang == "en"
                                  else "接收窗口自动调节级别")
                    rss_label = ("Receive-Side Scaling State" if lang == "en" else "接收方缩放状态")
                    if auto is not None:
                        out_global += f"{auto_label} : {auto}\n"
                        expected_params[auto_label] = auto.strip()
                    if rss is not None:
                        out_global += f"{rss_label} : {rss}\n"
                        expected_params[rss_label] = rss.strip()
                    out_ip = "Synthetic IP global output"
                    out_heur = "Window Scaling Heuristics : disabled"
                    cmd = Mock(side_effect=[(0, out_global), (0, out_ip), (0, out_heur)])
                    report = tcp_check.TcpParamCheck().run(SimpleNamespace(cmd=cmd))
                    assert [(c.args, c.kwargs) for c in cmd.call_args_list] == [
                        ((("netsh", "int", "tcp", "show", "global"),), {"timeout": 20}),
                        ((("netsh", "int", "ip", "show", "global"),), {"timeout": 20}),
                        ((("netsh", "int", "tcp", "show", "heuristics"),), {"timeout": 20}),
                    ]
                    severity = (Severity.INFO if rss_ok is False and auto_severity is Severity.OK
                                else auto_severity)
                    assert report.severity is severity
                    assert health_score([report]) == {Severity.OK: 100, Severity.INFO: 96,
                                                      Severity.WARN: 82}[severity]
                    assert report.action_ids == actions
                    assert report.advice == ([t("check.tcp.advice.autotuning")] if actions else []) + (
                        [t("check.tcp.advice.rss")] if rss_ok is False else []
                    )
                    metric_auto = next(m for m in report.metrics if m.name == "metric.autotuning")
                    metric_rss = next(m for m in report.metrics if m.name == "metric.rss")
                    assert metric_auto.ok is auto_ok
                    assert metric_rss.ok is rss_ok
                    assert metric_auto.note == t(auto_note)
                    assert metric_rss.note == t(rss_note)
                    assert metric_auto.value == (auto.strip() if auto is not None else t("common.unknown"))
                    assert metric_rss.value == (rss.strip() if rss is not None else t("common.unknown"))
                    assert report.evidence == {
                        "tcp_global": expected_params,
                        "heuristics": {"Window Scaling Heuristics": "disabled"},
                        "tcp_global_rc": 0, "ip_global_rc": 0, "heuristics_rc": 0,
                        "raw_tcp_global": out_global, "raw_heuristics": out_heur,
                    }
                    assert report.detail.endswith(t("check.tcp.detail.observation_scope"))
                    if actions:
                        assert report.summary == t("check.tcp.problem.autotuning_bad", value=auto.strip())
                    elif auto_severity is Severity.INFO:
                        assert report.summary == t("check.tcp.problem.autotuning_unknown")
                    else:
                        assert report.summary_key == "check.tcp.summary_ok_scaling"
                        assert report.summary == t(report.summary_key, auto=auto.strip(), scaling="disabled")
                    assert "1 Gbps" not in " ".join(report.advice)
                    assert "千兆以上" not in " ".join(report.advice)
            # No heuristics result: the simpler summary key is equally neutral.
            cmd = Mock(side_effect=[
                (0, "Receive Window Auto-Tuning Level : experimental\nReceive-Side Scaling State : default"),
                (0, "Synthetic IP global output"), (5, ""),
            ])
            report = tcp_check.TcpParamCheck().run(SimpleNamespace(cmd=cmd))
            assert report.severity is Severity.OK and health_score([report]) == 100
            assert report.action_ids == [] and report.advice == []
            assert report.summary_key == "check.tcp.summary_ok"
            assert report.summary == t(report.summary_key, auto="experimental")
            assert not any(m.name == "metric.scaling_heuristics" for m in report.metrics)
    finally:
        set_language(previous)


def test_tcp_global_setting_observation_preserves_historical_json_score_and_actions():
    import json
    from app.ui.i18n_ui import tr_metric, tr_result_summary
    from core.i18n import get_language, set_language
    from core.models import Metric

    # Former INFO could arise solely from a nonempty unknown RSS token.
    # Retain the persisted metric, original text, severity and score, while
    # allowing the historical summary key to render in current language.
    old = CheckResult(
        "tcp", "check.tcp.title", "check.tcp.category", Severity.INFO,
        summary="Stack parameters are healthy (receive window auto-tuning normal)",
        summary_key="check.tcp.summary_ok", summary_args={"auto": "normal"},
        metrics=[Metric("metric.rss", "default", "Synthetic historical RSS note", False)],
        advice=["Synthetic historical RSS advice"], action_ids=[],
        evidence={"tcp_global": {"Receive-Side Scaling State": "default"}},
    )
    restricted = CheckResult(
        "tcp", "check.tcp.title", "check.tcp.category", Severity.WARN,
        summary="Synthetic historical restricted setting",
        metrics=[Metric("metric.autotuning", "restricted", "Synthetic historical note", False)],
        advice=["Synthetic historical restore advice"], action_ids=["tcp.autotuning"],
    )
    previous = get_language()
    try:
        for original, score in ((old, 96), (restricted, 82)):
            payload = json.loads(DiagnosticReport(results=[original]).to_json())
            restored = CheckResult.from_dict(payload["results"][0])
            assert payload["score"] == score and health_score([restored]) == score
            assert restored.to_dict() == original.to_dict()
            assert restored.severity is original.severity
            assert restored.action_ids == original.action_ids
            for lang in ("en", "zh"):
                set_language(lang)
                metric = restored.metrics[0]
                assert tr_metric(metric) == (t(metric.name), metric.note)
                assert metric.value == original.metrics[0].value
                assert metric.ok is False
                if original is old:
                    assert tr_result_summary(restored) == t("check.tcp.summary_ok", auto="normal")
                else:
                    assert tr_result_summary(restored) == original.summary
                assert restored.to_dict() == original.to_dict()
    finally:
        set_language(previous)


@pytest.mark.parametrize("reply", [TimeoutError, b"", b"HTTP/1.1 200 OK\r\n"])
def test_web_uses_one_lookup_and_closes_socket(monkeypatch, reply):
    addresses = [(2, 1, 6, "", (ip, 80)) for ip in ("192.0.2.1", "192.0.2.2")]
    lookup = Mock(return_value=addresses)
    monkeypatch.setattr(web.socket, "getaddrinfo", lookup)
    first, second = Mock(), Mock()
    first.connect.side_effect = OSError("unreachable")
    second.recv.side_effect = [reply]
    monkeypatch.setattr(web.socket, "socket", Mock(side_effect=[first, second]))
    r = web._probe("http://example.org/")
    lookup.assert_called_once()
    first.close.assert_called_once()
    second.close.assert_called_once()
    assert r.via == "192.0.2.2"
    if reply and isinstance(reply, bytes):
        assert r.ok and not r.error
    else:
        assert not r.ok and "HTTP" in r.error


def test_load_reopens_short_stream_and_obeys_total_budget(monkeypatch):
    read = Mock(side_effect=lambda *a, **kw: BytesIO(b"a" * 4096))
    monkeypatch.setattr(load.urllib.request, "urlopen", read)
    thread = load._Loader("https://example.org/", 2, 10000)
    thread.run()
    assert thread.bytes_read == 10000 and read.call_count == 3


def test_load_requires_transfer_during_sample(monkeypatch):
    trial = SimpleNamespace(is_alive=lambda: True, bytes_read=900000)
    monkeypatch.setattr(load.time, "sleep", lambda _: None)
    monkeypatch.setattr(load, "_ping_rtt", lambda *a: 1)
    assert not load._sample_rtts("192.0.2.1", "example.org", 3, trial)
    def transfer(*args):
        trial.bytes_read += 1024
        return 15
    monkeypatch.setattr(load, "_ping_rtt", transfer)
    assert load._sample_rtts("192.0.2.1", "example.org", 3, trial) == [15, 15, 15]


def test_reference_servers_are_distinct_for_every_region():
    for profile in PROFILES.values():
        for target in ("192.0.2.1", profile.dns_plans[0].servers[0]):
            refs = hijack._references(profile, target)
            assert len(refs) == 2
            assert len({profile.vendor_key(ip) or ip for ip in [target, *refs]}) == 3


@pytest.mark.parametrize("local,expected", [
    ("8.8.4.4", Severity.OK),
    ("127.0.0.1", Severity.WARN),
    ("10.0.0.1", Severity.WARN),
    ("", Severity.SKIP),
])
def test_dns_distinguishes_cdn_from_local_redirects(monkeypatch, local, expected):
    profile = get_profile("hk")
    ctx = SimpleNamespace(profile=profile, allow_probe=True, primary=pw.AdapterInfo(
        name="LAN", dns_v4=["192.0.2.1"]))

    def query(server, domain):
        assert domain in profile.resolve_domains[:2]
        if server == "192.0.2.1":
            return ([local] if local else []), None
        return [server], 5

    monkeypatch.setattr(hijack, "query_dns", query)
    r = hijack.DnsHijackCheck().run(ctx)
    assert r.severity == expected
    assert not r.action_ids
    assert not analyze([r, result("hosts")]).actions()
    if expected is Severity.OK:
        assert all(m.ok is not False for m in r.metrics)


def test_mtu_all_221_boundaries_confirmed(monkeypatch):
    def ping(target, *, payload, **kwargs):
        ok = payload + 28 <= threshold
        return _netprobe.PingStats(target, received=1, frag_blocked=not ok)
    monkeypatch.setattr(_netprobe, "ping", ping)
    for threshold in range(1279, 1501):
        value, _, attempts, _ = mtu._probe_path_mtu()
        assert attempts <= mtu.MAX_PROBES
        assert value == (threshold if threshold >= 1280 else None)


def test_mtu_no_estimate_after_probe_limit(monkeypatch):
    monkeypatch.setattr(mtu, "MAX_PROBES", 2)

    def ping(target, *, payload, **kwargs):
        return _netprobe.PingStats(target, received=1, frag_blocked=payload + 28 > 1420)
    monkeypatch.setattr(_netprobe, "ping", ping)
    assert mtu._probe_path_mtu()[0] is None


def test_timeout_is_not_fragmentation(monkeypatch):
    def ping(target, *, payload, **kwargs):
        ok = payload <= 1360
        return _netprobe.PingStats(target, received=int(ok), timed_out=not ok)
    monkeypatch.setattr(_netprobe, "ping", ping)
    ctx = SimpleNamespace(primary=pw.AdapterInfo(name="LAN", mtu=1500),
                          profile=get_profile("hk"), allow_probe=True)
    r = mtu.MtuCheck().run(ctx)
    assert r.evidence["measured_mtu"] is None and not r.action_ids
    assert r.evidence["target"] == ctx.profile.mtu_target


def test_netsh_name_must_match_entire_column():
    text = "1500  1  345  345  Ethernet 10\n1492  1  123  456  Ethernet 1\n"
    ctx = SimpleNamespace(cmd=Mock(return_value=(0, text)))
    assert mtu._mtu_from_netsh(ctx, "Ethernet 1")[0] == 1492
    assert mtu._mtu_from_netsh(ctx, "Ethernet")[0] == 0


def test_dns_insufficient_or_invalid_evidence_cannot_trigger_redirect():
    assert hijack._classify(["127.0.0.1"], [["8.8.8.8"], []]) == "unknown"
    assert hijack._classify(["invalid"], [["8.8.8.8"], ["1.1.1.1"]]) == "unknown"
    assert hijack._classify(["10.0.0.1"], [["8.8.8.8"], ["10.0.0.1"]]) != "suspicious"
    assert hijack._classify(["1.1.1.1"], [["8.8.8.8"], ["1.1.1.1"]]) == "consistent"


def test_mtu_deadline_does_not_publish_late_reply(monkeypatch):
    clock = [0.0]

    def ping(target, **kwargs):
        clock[0] += mtu.TOTAL_BUDGET + 1
        return _netprobe.PingStats(target, received=1)

    monkeypatch.setattr(mtu.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(_netprobe, "ping", ping)
    assert mtu._probe_path_mtu()[0] is None


def test_optional_checks_disabled_do_not_require_a_profile():
    ctx = SimpleNamespace(allow_probe=False)
    for check in (load.BufferbloatCheck(), web.WebTimingCheck(), hijack.DnsHijackCheck()):
        assert check.run(ctx).severity == Severity.SKIP


def test_jumbo_adapter_is_not_lowered_to_probe_ceiling(monkeypatch):
    ctx = SimpleNamespace(primary=pw.AdapterInfo(name="LAN", mtu=9000),
                          profile=get_profile("cn"), allow_probe=True)
    monkeypatch.setattr(mtu, "_probe_path_mtu", lambda _: (1500, "192.0.2.1", 9, ""))
    r = mtu.MtuCheck().run(ctx)
    assert not r.action_ids and r.evidence["measured_mtu"] is None


def test_mtu_lower_bound_matches_ui_and_action():
    from app.ui.pages.repair import extract_best_mtu
    from core.repair.mtu_actions import MtuOptimizeAction

    check = result("mtu", evidence={"measured_mtu": 1279})
    report = DiagnosticReport(results=[check])
    assert extract_best_mtu(report) is None
    with pytest.raises(ValueError):
        MtuOptimizeAction(1279)
    check.evidence["measured_mtu"] = 1280
    assert MtuOptimizeAction(extract_best_mtu(report)).target_mtu == 1280


def test_bufferbloat_alone_cannot_justify_tcp_changes():
    assert not analyze([result("bufferbloat", Severity.WARN)]).actions()


def test_dns_uses_regional_warning_threshold(monkeypatch):
    ctx = SimpleNamespace(profile=get_profile("hk"), allow_probe=True)
    monkeypatch.setattr(dns, "_resolve", lambda name, **kw: dns._Probe(name, True, 145, ["1.1.1.1"]))
    assert dns.DnsResolveCheck().run(ctx).severity == Severity.WARN
    ctx.profile = get_profile("cn")
    assert dns.DnsResolveCheck().run(ctx).severity == Severity.OK


# --------------------------------------------------------------------------- #
# v1.4.0 独立复审：9 项缺陷的行为回归
#
# 全部使用内存替身与 tmp_path，不读取真实网卡、不执行任何 netsh / reg /
# ipconfig 命令，也不发起任何网络请求。
# --------------------------------------------------------------------------- #


def _virtual_primary(**kwargs):
    """一块被识别为虚拟/隧道的"主网卡"（VPN 场景）。"""
    fields = dict(name="RelyVPN", interface_guid="{VPN-GUID}", if_index=7,
                  is_virtual=True)
    fields.update(kwargs)
    return pw.AdapterInfo(**fields)


def _plan_ctx(primary, *, elevated=True):
    return SimpleNamespace(primary=primary, adapters=[primary] if primary else [],
                           elevated=elevated, allow_probe=False, _cache={})


# ---- 1. 虚拟/VPN 主网卡联动防护 ------------------------------------------- #
def test_virtual_primary_helper_only_blocks_when_adapter_present():
    """primary 为 None 时必须放行：缺网卡是现场事实，由 backup() 显式报错。"""
    assert repair_base.virtual_primary_blocked(_plan_ctx(None)) == (True, "")
    ok, reason = repair_base.virtual_primary_blocked(_plan_ctx(_virtual_primary()))
    assert ok is False and "虚拟" in reason and "RelyVPN" in reason


def test_mtu_check_never_offers_optimize_from_unbound_single_target(monkeypatch):
    """A target-specific sample is not proof of the selected adapter's needed MTU."""
    monkeypatch.setattr(mtu, "_probe_path_mtu", lambda _: (1400, "1.1.1.1", 9, ""))

    virtual_ctx = SimpleNamespace(primary=_virtual_primary(mtu=1500),
                                  profile=get_profile("cn"), allow_probe=True)
    r_virtual = mtu.MtuCheck().run(virtual_ctx)
    assert r_virtual.severity == Severity.INFO
    assert not r_virtual.action_ids

    netsh_ctx = SimpleNamespace(primary=pw.AdapterInfo(name="LAN", mtu=0),
                                profile=get_profile("cn"), allow_probe=True,
                                cmd=Mock(return_value=(0, "1500  1  0  0  LAN\n")))
    r_netsh = mtu.MtuCheck().run(netsh_ctx)
    assert r_netsh.evidence["configured_mtu"] == 1500
    assert not r_netsh.action_ids

    physical = SimpleNamespace(primary=pw.AdapterInfo(name="LAN", mtu=1500),
                               profile=get_profile("cn"), allow_probe=True)
    assert mtu.MtuCheck().run(physical).action_ids == []


def _assert_adapter_link_speed_indicator_respects_rate_units_and_decimal(subtests):
    cases = (
        ("72.2 Mbps", False), ("256 Kbps", False), ("99999999 bps", False),
        ("100000000 bps", True), ("100000 kbps", True), ("100 Mbps", True),
        ("0.09999999999999 Gbps", False), ("0.1 Gbps", True), ("2.5 Gbps", True),
        ("10 Gbps", True), ("300 Mbps", True), ("1 Tbps", True),
        (" 100 Mbps ", True), ("72,2 Mbps", None), ("1,000 Mbps", None),
        ("unknown (100)", None), ("0.5 MBps", None), ("Infinity Gbps", None),
        ("NaN Mbps", None), ("1e309 Gbps", None), ("9" * 400 + " Gbps", None),
    )
    for speed, expected in cases:
        with subtests.test(speed=speed):
            adapter = pw.AdapterInfo(name="synthetic", status="Up", link_speed=speed,
                                     ipv4=["192.0.2.1"], prefix_len=24)
            ctx = SimpleNamespace(primary=adapter, adapters=[adapter])
            result = AdapterCheck().run(ctx)
            metric = next(m for m in result.metrics if m.name == "metric.link_speed")
            assert metric.value == speed
            assert result.evidence["primary"]["link_speed"] == speed
            assert result.severity is Severity.OK
            assert DiagnosticReport(results=[result]).score == 100
            assert not result.action_ids and not result.advice
            assert metric.ok is expected


def test_adapter_display_metrics_and_repair_action_boundaries(subtests):
    """Adapter display metrics do not affect scoring or eligibility for repair actions."""
    _assert_adapter_link_speed_indicator_respects_rate_units_and_decimal(subtests)

    # dns_server / ip / adapter 不为虚拟主网卡挂系统修改动作。
    virtual = _virtual_primary(dns_v4=[], ipv4=[], gateway="",
                               dns_v4_confirmed_empty=True, dns_v6_confirmed_empty=True)

    dns_ctx = SimpleNamespace(primary=virtual, adapters=[virtual], allow_probe=False,
                              cmd=Mock(return_value=(1, "")))
    r_dns = DnsServerCheck().run(dns_ctx)
    assert r_dns.severity == Severity.CRITICAL and not r_dns.action_ids

    ip_ctx = SimpleNamespace(primary=virtual, adapters=[virtual], allow_probe=False)
    r_ip = IpConfigCheck().run(ip_ctx)
    assert r_ip.severity == Severity.CRITICAL and not r_ip.action_ids

    apipa = _virtual_primary(ipv4=["169.254.9.9"], prefix_len=16, dns_v4=[])
    adapter_ctx = SimpleNamespace(primary=apipa, adapters=[apipa], allow_probe=False)
    r_adapter = AdapterCheck().run(adapter_ctx)
    assert r_adapter.severity == Severity.CRITICAL and not r_adapter.action_ids

    from core.rootcause import suggested_repair_actions

    for dhcp, is_virtual, expected in ((True, False, ["adapter.renew_dhcp"]),
                                      (False, False, []), (None, False, []),
                                      (True, True, [])):
        primary = pw.AdapterInfo(name="LAN", status="Up", dhcp=dhcp, is_virtual=is_virtual,
                                 if_index=17, interface_guid="{00000000-0000-0000-0000-000000000001}",
                                 ipv4_dhcp_enabled=True, dhcp_renew_identity_valid=True,
                                 ipv4=["169.254.9.9"], prefix_len=16)
        ctx = SimpleNamespace(primary=primary, adapters=[primary], allow_probe=False)
        results = [AdapterCheck().run(ctx), IpConfigCheck().run(ctx)]
        assert all(r.severity is Severity.CRITICAL and r.action_ids == expected for r in results)
        assert analyze(results).actions() == expected
        assert suggested_repair_actions(DiagnosticReport(results=results)) == expected
    no_primary = IpConfigCheck().run(SimpleNamespace(primary=None, adapters=[], allow_probe=False))
    assert not no_primary.action_ids


def test_plan_skips_virtual_primary_actions_and_keeps_the_rest(tmp_path):
    """plan() 优雅跳过虚拟主网卡动作，同批 dns.flush_cache 仍保留。"""
    eng = RepairEngine(store=BackupStore(root=str(tmp_path / "bk")), dry_run=True)
    ctx = _plan_ctx(_virtual_primary())

    plan = eng.plan(["dns.set_public", "dns.restore_dhcp", "dns.flush_cache"], ctx)
    assert plan.action_ids == ["dns.flush_cache"]
    assert set(plan.skipped_action_ids) == {"dns.set_public", "dns.restore_dhcp"}
    assert any("虚拟" in note for note in plan.notes)

    mtu_plan = eng.plan([("mtu.optimize", {"target_mtu": 1400})], ctx)
    assert "mtu.optimize" in mtu_plan.skipped_action_ids and not mtu_plan.action_ids

    # 没有网卡时探针不得替 backup() 做决定（保持原有硬失败语义）
    bare = eng.plan(["dns.set_public"], _plan_ctx(None))
    assert bare.action_ids == ["dns.set_public"]


def test_manual_backup_skips_unrollbackable_mtu_item(tmp_path, monkeypatch):
    """手工备份保留有效物理网卡的活动 MTU 记录，不为虚拟网卡生成该记录。"""
    class _Spec:
        parameterized = False

    class _EmptyRegistry:
        def ids(self):
            return []

        def spec(self, action_id):
            return _Spec()

        def get(self, action_id):
            raise AssertionError("不应为虚拟主网卡构造任何动作")

    monkeypatch.setattr(engine_mod, "REGISTRY", _EmptyRegistry())
    store = BackupStore(root=str(tmp_path / "bk"))

    virtual_session = create_manual_backup(store, _plan_ctx(_virtual_primary(mtu=1500)))
    loaded = store.load(virtual_session.session_id)
    assert [i for i in loaded.items if i.kind == "mtu"] == []

    physical_session = create_manual_backup(
        store, _plan_ctx(pw.AdapterInfo(name="LAN", if_index=1,
                                       interface_guid="{00000000-0000-0000-0000-000000000001}",
                                       mtu=1500)))
    physical = store.load(physical_session.session_id)
    assert [i.payload["mtu"] for i in physical.items if i.kind == "mtu"] == [1500]


# ---- 2. 默认路由采集排除 on-link 0.0.0.0 -------------------------------- #
def test_collect_adapters_keeps_real_gateway_over_on_link_route(monkeypatch):
    """真实网关必须保留：低跃点的 on-link 0.0.0.0 路由不得把它顶掉。"""
    items = [dict(Name="LAN", Status="Up", ifIndex=1, InterfaceMetric=25,
                  Gateway=dict(NextHop="192.0.2.1", RouteMetric=0,
                               InterfaceMetric=25),
                  Ips=[dict(IPAddress="192.0.2.42", PrefixOrigin=0)],
                  Ips6=[], NlMtu=1500, MtuSize=1500)]
    monkeypatch.setattr(pw, "run_ps_json", lambda *a, **kw: items)
    adapter = pw.collect_adapters()[0]
    assert adapter.gateway == "192.0.2.1" and adapter.route_metric == 25
    assert pw.primary_adapter([adapter]) is adapter

    # 采集脚本自身必须过滤掉 NextHop 为空 / 0.0.0.0 的默认路由，
    # 否则 PowerShell 侧就会把 on-link 路由选成"网关"。
    script = pw._ADAPTER_PS
    gateway_clause = next(line for line in script.splitlines() if "NotePropertyName Gateway" in line)
    assert "$_.NextHop -and $_.NextHop -ne '0.0.0.0'" in gateway_clause

    # Python 侧解析路径同样不接受 0.0.0.0 作为网关
    on_link = [dict(Name="LAN", Status="Up", ifIndex=1,
                    Gateway=dict(NextHop="0.0.0.0", RouteMetric=0, InterfaceMetric=5),
                    Ips=[dict(IPAddress="192.0.2.42")], Ips6=[])]
    monkeypatch.setattr(pw, "run_ps_json", lambda *a, **kw: on_link)
    parsed = pw.collect_adapters()[0]
    assert parsed.gateway == "" and parsed.route_metric == 999999


# ---- 3. DNS 劫持检测：报文解析、UDP 校验、回环首选 DNS ------------------- #
def _dns_packet(txid, *, flags=0x8180, answer_name=b"\x03www\xc0\x10",
                rdata=b"\xcb\x00\x71\x05", rtype=1, rclass=1):
    header = struct.pack(">HHHHHH", txid, flags, 1, 1, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = answer_name + struct.pack(">HHIH", rtype, rclass, 60, len(rdata)) + rdata
    return header + question + answer


def test_dns_answers_parse_mixed_labels_and_reject_error_responses():
    """混合标签+压缩指针须实际指向问题名称；错误响应不提供 A 证据。"""
    query = hijack._build_query("www.example.com", 0x1234)
    # Offset 16 points to the example.com suffix, not www.example.com.
    assert hijack._parse_answers(_dns_packet(0x1234), query) == ["203.0.113.5"]

    # 纯标签的 Answer 名称同样要能解析
    full = _dns_packet(0x1234, answer_name=b"\x03www\x07example\x03com\x00")
    assert hijack._parse_answers(full, query) == ["203.0.113.5"]

    assert hijack._parse_answers(_dns_packet(0x1234, flags=0x8183), query) == []  # NXDOMAIN
    assert hijack._parse_answers(_dns_packet(0x1234, flags=0x0100), query) is None  # 不是响应
    assert hijack._parse_answers(_dns_packet(0x1234, rclass=3), query) == []      # 非 IN 类


class _FakeSock:
    def __init__(self, replies):
        self.replies = list(replies)
        self.timeouts: list[float] = []
        self.recv_calls = 0

    def settimeout(self, value):
        self.timeouts.append(value)

    def sendto(self, data, addr):
        self.sent = (data, addr)

    def recvfrom(self, size):
        self.recv_calls += 1
        if not self.replies:
            raise TimeoutError("timed out")
        return self.replies.pop(0)

    def close(self):
        pass


def test_query_dns_ignores_foreign_source_and_obeys_total_deadline(monkeypatch):
    """只采信被查询服务器的回包，且整体等待不超过 timeout。"""
    packet = _dns_packet(0x4242)
    spoof = (packet, ("198.51.100.9", 53))
    real = (packet, ("192.0.2.53", 53))
    sock = _FakeSock([spoof, real])
    monkeypatch.setattr(hijack.socket, "socket", lambda *a, **kw: sock)
    monkeypatch.setattr(hijack.random, "randint", lambda a, b: 0x4242)
    ips, elapsed = hijack.query_dns("192.0.2.53", "www.example.com", timeout=2.0)
    # 伪造源包被忽略，继续等到了真正来自 192.0.2.53 的应答
    assert ips == ["203.0.113.5"] and elapsed is not None
    assert sock.recv_calls == 2

    # 预算耗尽后不再等待：不会用新的 settimeout 把总时长无限延长
    # 收到一个伪造包后已经超时：必须直接收尾，而不是带着新的超时再等一轮。
    starved = _FakeSock([spoof])
    monkeypatch.setattr(hijack.socket, "socket", lambda *a, **kw: starved)
    ticks = iter([0.0, 0.0, 100.0])
    monkeypatch.setattr(hijack.time, "perf_counter", lambda: next(ticks, 100.0))
    assert hijack.query_dns("192.0.2.53", "www.example.com", timeout=2.0) == ([], None)
    assert starved.recv_calls == 1
    # 每次等待都受剩余预算约束（不会被重置成 timeout 的多倍）
    assert starved.timeouts and max(starved.timeouts) <= 2.0


def test_loopback_primary_dns_skips_instead_of_probing_the_backup(monkeypatch):
    """首选 DNS 是回环时整体 SKIP，不得偷偷拿备用公网 DNS 去测。"""
    def _forbid(*args, **kwargs):
        raise AssertionError("首选 DNS 为回环时不得发起任何查询")

    monkeypatch.setattr(hijack, "query_dns", _forbid)
    ctx = SimpleNamespace(allow_probe=True, profile=get_profile("hk"),
                          primary=pw.AdapterInfo(name="LAN",
                                                 dns_v4=["127.0.0.1", "223.5.5.5"]))
    r = hijack.DnsHijackCheck().run(ctx)
    assert r.severity is Severity.SKIP
    assert r.summary_key == "check.dns_hijack.summary_no_dns"


# ---- 4. 屏蔽地址展示与 dns_slow 根因 ------------------------------------- #
def test_hijacked_summary_shows_the_blocking_address(monkeypatch):
    """同时解析出正常地址与屏蔽地址时，证据必须展示命中的屏蔽地址。"""
    monkeypatch.setattr(dns, "_resolve", lambda name, **kw: dns._Probe(
        name, True, 12.0, ["203.0.113.5", "0.0.0.0"]))
    ctx = SimpleNamespace(profile=get_profile("hk"), allow_probe=True)
    r = dns.DnsResolveCheck().run(ctx)
    assert r.severity is Severity.CRITICAL
    assert "0.0.0.0" in r.summary and "203.0.113.5" not in r.summary


def test_dns_slow_confidence_respects_link_severity_and_actions():
    """INFO 视为正常；WARN/CRITICAL 上游异常时降级且不推荐改 DNS。"""
    slow = result("dns_resolve", Severity.WARN, evidence={"avg_ms": 290})

    info_rc = _rule_dns_slow({"dns_resolve": slow,
                              "connectivity": result("connectivity"),
                              "gateway": result("gateway", Severity.INFO)})
    assert info_rc.confidence == "high"
    assert info_rc.action_ids == ["dns.flush_cache"]
    assert any("链路与网关均正常" in x for x in info_rc.excluded)

    broken = _rule_dns_slow({"dns_resolve": slow,
                             "connectivity": result("connectivity", Severity.CRITICAL),
                             "gateway": result("gateway", Severity.OK)})
    assert broken.confidence == "medium"
    assert broken.action_ids == []
    assert any("上游" in x or "结果而非原因" in x for x in broken.excluded)

    skipped = _rule_dns_slow({"dns_resolve": slow,
                              "connectivity": result("connectivity", Severity.SKIP),
                              "gateway": result("gateway", Severity.OK)})
    assert skipped.confidence == "medium"
    assert skipped.action_ids == ["dns.flush_cache"]


def test_hijacked_dns_resolve_is_not_swallowed_by_dns_slow():
    """被屏蔽/劫持的解析结果不能被 dns_slow 解释掉。"""
    hijacked = result("dns_resolve", Severity.CRITICAL,
                      evidence={"avg_ms": 400, "hijacked": [{"name": "www.example.com"}]})
    a = analyze([hijacked, result("connectivity"), result("gateway")])
    assert "dns_slow" not in [c.rule_id for c in a.root_causes]
    assert a.unexplained == [hijacked]


def test_mtu_root_cause_never_reuses_unbound_sample_as_cause():
    """Legacy mismatches and action IDs do not establish an adapter root cause."""
    no_action = result("mtu", Severity.WARN)
    assert _rule_mtu_mismatch({"mtu": no_action}) is None

    with_action = result("mtu", Severity.WARN, action_ids=["mtu.optimize"])
    assert _rule_mtu_mismatch({"mtu": with_action}) is None


# ---- 5. MTU 探测文案与解析边界 ------------------------------------------- #
def test_mtu_large_packet_timeout_is_not_reported_as_no_icmp(monkeypatch):
    """小包通、大包超时是链路静默丢包的线索，不能报成"目标不回 ICMP"。"""
    def ping(target, *, payload, **kwargs):
        if payload <= mtu.REACH_PAYLOAD:
            return _netprobe.PingStats(target, sent=1, received=1, loss_pct=0)
        return _netprobe.PingStats(target, sent=1, received=0, loss_pct=100,
                                   timed_out=True)

    monkeypatch.setattr(_netprobe, "ping", ping)
    ctx = SimpleNamespace(primary=pw.AdapterInfo(name="LAN", mtu=1500),
                          profile=get_profile("cn"), allow_probe=True)
    r = mtu.MtuCheck().run(ctx)
    assert r.evidence["measured_mtu"] is None
    assert r.evidence["skip_reason"] == t("check.mtu.skip.large_timeout")
    assert t("check.mtu.skip.no_icmp", ip=r.evidence["target"]) not in r.summary


def test_netsh_mtu_parsing_accepts_jumbo_and_rejects_dirty_columns():
    """9014 巨帧合法；前四列非数字的行必须整体丢弃。"""
    text = ("   9014  1  345  345  Ethernet 10\n"
            "   1500  x  1  2  Ethernet 2\n"
            "   4294967295  1  0  0  Loopback Pseudo-Interface 1\n")
    ctx = SimpleNamespace(cmd=Mock(return_value=(0, text)))
    assert mtu._mtu_from_netsh(ctx, "Ethernet 10")[0] == 9014
    assert mtu._mtu_from_netsh(ctx, "Ethernet 2")[0] == 0
    assert mtu._mtu_from_netsh(ctx, "Loopback Pseudo-Interface 1")[0] == 0


# ---- 6. 网页分层计时 ------------------------------------------------------ #
def test_web_timing_zero_ms_tcp_is_a_valid_measurement(monkeypatch):
    """0.0ms 是极快的真实握手，必须显示 0ms、ok=True 并保留在 evidence 里。"""
    timing = LayerTiming(url="https://www.example.com/", dns_ms=8.0, tcp_ms=0.0,
                         tls_ms=6.0, ttfb_ms=20.0, status=200)
    monkeypatch.setattr(web, "_probe", lambda url: timing)
    ctx = SimpleNamespace(profile=get_profile("hk"), allow_probe=True)
    r = web.WebTimingCheck().run(ctx)

    tcp = next(m for m in r.metrics if m.name == "metric.web_tcp")
    assert tcp.value == "0ms" and tcp.ok is True
    assert r.evidence["timings"][0]["tcp_ms"] == 0.0
    assert r.severity is Severity.OK


def test_web_probe_stops_instead_of_sending_after_budget_is_gone(monkeypatch):
    """预算耗尽后不再握手/发请求，直接按超时收尾。"""
    addresses = [(2, 1, 6, "", ("192.0.2.1", 443))]
    monkeypatch.setattr(web.socket, "getaddrinfo",
                        Mock(return_value=addresses))
    sock = Mock()
    monkeypatch.setattr(web, "_connect", lambda addrs, deadline: (sock, "192.0.2.1"))
    ticks = iter([0.0, 0.0, 0.1, 0.1, 0.2, 100.0])

    def clock():
        # 前几次给出正常的递增时间，之后固定返回"远超预算"的时刻：
        # 这样无论源码里还剩几次取时，都必然落到超时分支。
        return next(ticks, 100.0)

    monkeypatch.setattr(web.time, "perf_counter", clock)

    timing = web._probe("https://www.example.com/", timeout=8.0)
    sock.sendall.assert_not_called()
    assert not timing.ok and "超时" in timing.error


def test_web_certificate_failure_is_reported_as_certificate_problem(monkeypatch):
    """全部目标证书失败时报证书错误与校时建议，而不是笼统的"打不开"。"""
    def probe(url):
        return LayerTiming(url=url, status=0, cert_error="certificate has expired",
                           error="证书校验失败：certificate has expired")

    monkeypatch.setattr(web, "_probe", probe)
    ctx = SimpleNamespace(profile=get_profile("hk"), allow_probe=True)
    r = web.WebTimingCheck().run(ctx)

    assert r.severity is Severity.CRITICAL
    assert t("check.web_timing.cert_problem",error="certificate has expired") in r.summary
    assert t("check.web_timing.no_sample") not in r.summary
    assert t("check.web_timing.cert_advice") in r.advice
    assert r.action_ids == []


def test_web_slow_ttfb_and_slow_dns_are_both_reported_and_consistent(monkeypatch):
    """慢 TTFB 不得吞掉慢 DNS 文案，样本均不直接建议更改 DNS。"""
    both = LayerTiming(url="https://www.example.com/", dns_ms=300.0, tcp_ms=20.0,
                       tls_ms=40.0, ttfb_ms=2600.0, status=200)
    monkeypatch.setattr(web, "_probe", lambda url: both)
    ctx = SimpleNamespace(profile=get_profile("hk"), allow_probe=True)
    r = web.WebTimingCheck().run(ctx)

    assert t("check.web_timing.ttfb_problem",ms="2600") in r.summary
    assert t("check.web_timing.dns_problem",ms="300") in r.summary
    assert r.action_ids == []

    only_ttfb = LayerTiming(url="https://www.example.com/", dns_ms=20.0, tcp_ms=20.0,
                            tls_ms=40.0, ttfb_ms=2600.0, status=200)
    monkeypatch.setattr(web, "_probe", lambda url: only_ttfb)
    r2 = web.WebTimingCheck().run(ctx)
    assert t("check.web_timing.ttfb_problem",ms="2600") in r2.summary
    assert t("check.web_timing.dns_problem",ms="20") not in r2.summary
    assert "dns.set_public" not in r2.action_ids


# ---- 7. 缓冲膨胀：重连上限与备用目标 ------------------------------------- #
def test_load_caps_reconnects_on_short_error_pages(monkeypatch):
    """Captive Portal 返回 2KB 错误页时不得在 6 秒内重连上百次。"""
    read = Mock(side_effect=lambda *a, **kw: BytesIO(b"a" * 100))
    monkeypatch.setattr(load.urllib.request, "urlopen", read)
    thread = load._Loader("https://example.org/", 2, 10 ** 9)
    thread.run()
    assert read.call_count == load._Loader.MAX_REQUESTS
    assert thread.bytes_read == 100 * load._Loader.MAX_REQUESTS


def test_bufferbloat_falls_back_to_second_ping_target(monkeypatch):
    """首个目标无应答时改用第二个目标，而不是直接 SKIP。"""
    profile = get_profile("hk")
    first, second = (ip for ip, _ in profile.ping_targets[:2])

    def sample(host, domain, count=load.PING_COUNT, loader=None):
        if loader is not None:
            return [30.0, 32.0, 31.0]
        return [] if host == first else [10.0, 12.0]

    class _FakeLoader:
        def __init__(self, *args, **kwargs):
            self.bytes_read = load.MIN_LOAD_BYTES
            self.error = ""
            self.ready = SimpleNamespace(wait=lambda timeout=None: True)

        def start(self):
            pass

        def stop(self):
            pass

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    monkeypatch.setattr(load, "_sample_rtts", sample)
    monkeypatch.setattr(load, "_Loader", _FakeLoader)
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    r = load.BufferbloatCheck().run(ctx)

    assert r.evidence["target"] == second
    assert r.evidence["idle_avg_ms"] == 11.0
    assert r.evidence["grade"] in {"A", "B", "C", "D", "F"}


# ---- 8. TCP 启发式与网关指标 --------------------------------------------- #
def test_scaling_heuristics_updates_its_own_metric_only():
    """scaling 的 ok 必须写回自己那一项，不能落到后面的 param_count 上。"""
    text = ("Receive Window Auto-Tuning Level : normal\n"
            "ECN Capability : disabled\n"
            "Receive-Side Scaling State : enabled\n"
            "RFC 1323 Timestamps : disabled\n"
            "Window Scaling Heuristics : enabled\n")
    ctx = SimpleNamespace(cmd=Mock(return_value=(0, text)))
    r = tcp_check.TcpParamCheck().run(ctx)

    scaling = next(m for m in r.metrics if m.name == "metric.scaling_heuristics")
    count = next(m for m in r.metrics if m.name == "metric.param_count")
    assert scaling.ok is True
    assert count.ok is None


def test_gateway_icmp_blocked_is_neutral_and_advice_is_deduped(monkeypatch):
    """禁 ICMP 时丢包率不能标红；高丢包+高延迟不得产生重复建议。"""
    line = "0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.42 25"
    ctx = SimpleNamespace(primary=None, allow_probe=True, cmd=Mock(return_value=(0, line)),
                          ps_json=Mock(return_value={"observed": True, "rows": []}))

    blocked = _netprobe.PingStats("192.0.2.1", sent=2, received=0, loss_pct=100,
                                  timed_out=True)
    monkeypatch.setattr(_netprobe, "ping", Mock(return_value=blocked))
    r = gateway_check.GatewayCheck().run(ctx)
    loss = next(m for m in r.metrics if m.name == "metric.gateway_loss")
    assert loss.value == "100%" and loss.ok is None
    assert r.severity is Severity.INFO

    poor = _netprobe.PingStats("192.0.2.1", sent=2, received=1, loss_pct=60,
                               rtt_avg_ms=220.0)
    monkeypatch.setattr(_netprobe, "ping", Mock(return_value=poor))
    r2 = gateway_check.GatewayCheck().run(ctx)
    gw_advice = t("check.gateway.advice.gw_slow")
    assert r2.advice.count(gw_advice) == 1
    assert r2.severity is Severity.WARN


# ---- 9. /32 点对点接口 ---------------------------------------------------- #
def test_point_to_point_slash_32_does_not_report_gateway_mismatch():
    """/32 点对点接口（VPN / PPPoE）必然不含网关 IP，不构成故障。"""
    primary = pw.AdapterInfo(name="PPPoE", ipv4=["10.20.30.40"], prefix_len=32,
                             gateway="192.168.1.1", dns_v4=["223.5.5.5"])
    ctx = SimpleNamespace(primary=primary, adapters=[primary], allow_probe=False)
    r = IpConfigCheck().run(ctx)

    assert r.severity is Severity.OK
    assert not any(m.name == "metric.gateway_same_subnet" for m in r.metrics)
    assert not r.action_ids

    # 非 /32 时同网段校验照旧生效（避免这条修复把真正的错配也放过）
    misconfigured = pw.AdapterInfo(name="LAN", ipv4=["10.20.30.40"], prefix_len=24,
                                   gateway="192.168.1.1", dns_v4=["223.5.5.5"])
    r2 = IpConfigCheck().run(
        SimpleNamespace(primary=misconfigured, adapters=[misconfigured],
                        allow_probe=False))
    assert r2.severity is Severity.WARN


# --------------------------------------------------------------------------- #
# 实机闭环（Windows 11）暴露的 HOSTS 写入缺陷：os.replace 被读锁挡住
#
# DNS Client（dnscache）与安全软件常年对 hosts 持读句柄，os.replace(tmp, hosts)
# 稳定返回 PermissionError（WinError 5），清理与回滚都写不进去。修法是给 HOSTS
# 一条专用通道（pw.write_hosts_file）：先重试原子替换，再回退原地覆写；
# atomic_write 的严格原子语义必须原样保持不变。以下两项只碰 tmp_path。
# --------------------------------------------------------------------------- #


def _winerror5() -> PermissionError:
    exc = PermissionError("Access is denied")
    exc.winerror = 5
    return exc


def test_hosts_clean_and_rollback_succeed_when_os_replace_returns_winerror5(
        tmp_path, monkeypatch):
    """os.replace 恒被拒绝时，清理与回滚仍要写进去，而 atomic_write 不许放宽。"""
    import os

    from core.repair.engine import RepairPlan

    hosts = tmp_path / "hosts"
    original = ("# 内网别名\r\n"
                "192.168.1.10 nas.lan\r\n"
                "0.0.0.0 example.com\r\n"
                "127.0.0.1 localhost\r\n").encode("utf-8")
    hosts.write_bytes(original)
    expected = ("# 内网别名\r\n"
                "192.168.1.10 nas.lan\r\n"
                "127.0.0.1 localhost\r\n").encode("utf-8")

    monkeypatch.setattr(pw, "HOSTS_PATH", str(hosts))
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    monkeypatch.setattr(pw.time, "sleep", lambda _seconds: None)

    backup_root = tmp_path / "backups"
    backup_prefix = os.path.normcase(os.path.abspath(str(backup_root))) + os.sep
    real_replace = pw.os.replace

    def denied(src, dst, *args, **kwargs):
        # 备份目录里的清单与快照仍走严格原子路径：实机上被读锁挡住的是系统
        # 目录下的 hosts，不是用户数据目录，所以只拦 hosts 与其它普通文件。
        target = os.path.normcase(os.path.abspath(str(dst)))
        if target.startswith(backup_prefix):
            return real_replace(src, dst, *args, **kwargs)
        raise _winerror5()

    monkeypatch.setattr(pw.os, "replace", denied)

    # 1) 严格原子语义不许跟着放宽：非 HOSTS 文件仍然整体失败且不改写目标
    other = tmp_path / "other.txt"
    other.write_text("keep", encoding="utf-8")
    with pytest.raises(PermissionError):
        pw.atomic_write(str(other), "x")
    assert other.read_text(encoding="utf-8") == "keep"
    # 目标不存在时同样不得被"顺手创建"
    with pytest.raises(PermissionError):
        pw.atomic_write(str(tmp_path / "absent.txt"), "x")
    assert not (tmp_path / "absent.txt").exists()

    # 2) 清理：备份 + apply + verify 必须全部成功
    store = BackupStore(root=str(backup_root))
    engine = RepairEngine(store=store)
    import hashlib
    report = engine.execute(RepairPlan(action_ids=["hosts.clean_bad_lines"],
                                       params={"hosts.clean_bad_lines": {"reviewed_sha256": hashlib.sha256(original).hexdigest()}}), None)
    assert not report.aborted and report.ok_count == 1, report.abort_reason
    assert hosts.read_bytes() == expected

    # 3) 回滚：把 hosts 还原成原始字节
    restored = engine.rollback(report.session_id, None)
    assert restored.fail_count == 0 and restored.ok_count == 1
    assert hosts.read_bytes() == original

    # 4) 任何一次失败的原子替换都不得留下临时文件
    assert list(tmp_path.rglob("*.tmp")) == []


def test_write_hosts_file_rejects_symlink_and_missing_fallback(tmp_path, monkeypatch):
    """目标不存在时不得回退成原地新建；符号链接目标一律拒绝。"""
    target = tmp_path / "hosts"
    monkeypatch.setattr(pw.time, "sleep", lambda _seconds: None)

    def denied(*args, **kwargs):
        raise _winerror5()

    monkeypatch.setattr(pw.os, "replace", denied)

    # 目标不存在：即便 WinError 5 也不能"顺手创建"，否则等于把失败伪装成成功
    with pytest.raises(PermissionError):
        pw.write_hosts_file(str(target), "127.0.0.1 localhost\n")
    assert not target.exists()
    assert list(tmp_path.rglob("*.tmp")) == []

    # 符号链接：连重试都不该发生，直接拒绝写入
    monkeypatch.setattr(pw.os.path, "islink", lambda _path: True)
    with pytest.raises(ValueError):
        pw.write_hosts_file(str(target), "x")

# --------------------------------------------------------------------------- #
# 缓冲膨胀负载源：多 CA 区域感知 + 预算保护
#
# 现场缺陷：CN 剖面原先只挂 Cloudflare 与腾讯两条源——前者跨境常被整段
# 丢包，后者一旦失效就无路可走；两条都失败时整项报 SKIP，而报告只说
# "无法产生有效下载负载"，看不出是源失效还是本机限制。以下三项只替换
# _Loader / _sample_rtts / perf_counter，不发起任何真实网络请求。
# --------------------------------------------------------------------------- #


def test_bufferbloat_load_urls_are_region_aware_and_https_only():
    """CN 剖面先用国内多 CA 镜像；其它区域先走 Cloudflare；全部必须 HTTPS。"""
    cn = load._load_urls(get_profile("cn"))
    assert cn == load.CN_LOAD_URLS
    cloudflare = next(i for i, u in enumerate(cn) if "speed.cloudflare.com" in u)
    huawei = next(i for i, u in enumerate(cn) if "mirrors.huaweicloud.com" in u)
    tuna = next(i for i, u in enumerate(cn) if "mirrors.tuna.tsinghua.edu.cn" in u)
    # 国内镜像必须排在跨境源之前，否则等于把最可能失败的那条放进首选
    assert huawei < cloudflare and tuna < cloudflare

    for profile in (get_profile("us"), get_profile("hk"), None):
        urls = load._load_urls(profile)
        assert urls == load.LOAD_URLS
        assert "speed.cloudflare.com" in urls[0]

    # 严格 HTTPS：明文候选等于让中间人决定测量结果
    candidates = load.CN_LOAD_URLS + load.LOAD_URLS
    assert all(u.startswith("https://") for u in candidates)


def _fake_loader(failing=(), on_start=None):
    """按 URL 决定成败的 _Loader 替身。完全不联网，也不启动线程。"""

    class _Fake:
        def __init__(self, url, seconds, limit):
            self.url = url
            self.seconds = seconds
            self.limit = limit
            self.ready = SimpleNamespace(wait=lambda timeout=None: True)
            self.error = ""
            self.bytes_read = load.MIN_LOAD_BYTES
            if url in failing:
                self.error = "SSLError: certificate verify failed"
                self.bytes_read = 0

        def start(self):
            if on_start is not None:
                on_start()

        def stop(self):
            pass

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    return _Fake


def test_bufferbloat_sample_scope_preserves_all_grade_boundaries_and_no_actions(monkeypatch):
    from core.rootcause import Confidence
    from core.i18n import get_language, set_language

    profile = get_profile("hk")
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    target = profile.ping_targets[0][0]
    domain = profile.resolve_domains[0]
    url = load._load_urls(profile)[0]
    monkeypatch.setattr(load, "_Loader", _fake_loader())
    previous = get_language()
    try:
        for lang in ("en", "zh"):
            set_language(lang)
            for increase, letter, severity, score in (
                (-10, "A", Severity.OK, 100), (0, "A", Severity.OK, 100),
                (29, "A", Severity.OK, 100), (30, "B", Severity.OK, 100),
                (59, "B", Severity.OK, 100), (60, "C", Severity.INFO, 96),
                (119, "C", Severity.INFO, 96), (120, "D", Severity.WARN, 82),
                (249, "D", Severity.WARN, 82), (250, "F", Severity.WARN, 82),
            ):
                # An already high idle baseline is intentional; no rule may
                # claim the idle latency was normal or identify the queue.
                idle, loaded = 300.0, 300.0 + increase
                calls = []

                def sample(host, name, count=load.PING_COUNT, loader=None):
                    calls.append((host, name, count, loader is not None))
                    return [idle, idle] if loader is None else [loaded, loaded]

                monkeypatch.setattr(load, "_sample_rtts", sample)
                r = load.BufferbloatCheck().run(ctx)
                delta = max(0.0, float(increase))
                assert calls == [(target, domain, load.PING_COUNT, False),
                                 (target, domain, 3, True)]
                assert r.evidence == {
                    "target": target, "idle_samples_ms": [idle, idle],
                    "loaded_samples_ms": [loaded, loaded], "idle_avg_ms": idle,
                    "loaded_avg_ms": loaded, "delta_ms": delta, "grade": letter,
                    "load_bytes": load.MIN_LOAD_BYTES, "load_url": url, "load_error": "",
                }
                assert r.severity is severity and r.action_ids == []
                assert DiagnosticReport(results=[r]).score == health_score([r]) == score
                assert [(m.name, m.value, m.ok) for m in r.metrics] == [
                    ("metric.bufferbloat_idle", f"{idle:.0f}ms", None),
                    ("metric.bufferbloat_loaded", f"{loaded:.0f}ms", None),
                    ("metric.bufferbloat_delta", f"+{delta:.0f}ms", delta < 60),
                    ("metric.bufferbloat_grade", letter, letter in ("A", "B")),
                ]
                assert r.summary_key == "check.bufferbloat.summary_sampled"
                assert r.detail_key == "check.bufferbloat.detail_sampled"
                assert r.summary == t(r.summary_key, **r.summary_args)
                assert r.detail == t(r.detail_key, **r.summary_args)
                assert target in r.detail and url in r.detail
                assert ("does not measure upload load" in r.detail
                        and "do not prove simultaneous DNS and download packets" in r.detail
                        and "does not locate a queue" in r.detail if lang == "en"
                        else "不测上传负载" in r.detail and "不能定位排队位置" in r.detail
                        and "并不证明 DNS 与下载数据包同时传输" in r.detail)
                expected = ([] if letter in ("A", "B") else
                            ["check.bufferbloat.advice.compare"] if letter == "C" else
                            ["check.bufferbloat.advice.compare", "check.bufferbloat.advice.queue"])
                assert r.advice_keys == expected
                assert r.advice == [t(k) for k in expected]
                a = analyze([r])
                assert a.actions() == []
                if severity is Severity.WARN:
                    cause, = a.root_causes
                    assert cause.rule_id == "bufferbloat"
                    assert cause.confidence == Confidence.MEDIUM
                    assert cause.excluded == [] and cause.action_ids == []
                    assert ("does not locate a queue" in t(cause.impact_key)
                            if lang == "en" else "不能定位排队位置" in t(cause.impact_key))
                    assert ("If independent testing confirms" in t(cause.advice_key)
                            if lang == "en" else "若独立测试确认" in t(cause.advice_key))
                else:
                    assert a.root_causes == []
    finally:
        set_language(previous)


def test_bufferbloat_scope_skip_paths_do_not_grade_or_infer_health(monkeypatch):
    profile = get_profile("hk")
    disabled = SimpleNamespace(allow_probe=False)
    ctx = SimpleNamespace(profile=profile, allow_probe=True)
    sample = Mock(return_value=[])
    loader = Mock(side_effect=AssertionError("loader not expected"))
    monkeypatch.setattr(load, "_sample_rtts", sample)
    monkeypatch.setattr(load, "_Loader", loader)
    off = load.BufferbloatCheck().run(disabled)
    assert off.severity is Severity.SKIP and not off.metrics and not off.evidence
    sample.assert_not_called()
    loader.assert_not_called()

    unread = load.BufferbloatCheck().run(ctx)
    assert unread.severity is Severity.SKIP and not unread.metrics and not unread.evidence
    assert unread.summary_key == "check.bufferbloat.summary_unmeasurable"
    assert unread.detail_key == "check.bufferbloat.detail_unmeasurable"
    assert unread.detail == t(unread.detail_key)
    loader.assert_not_called()

    monkeypatch.setattr(load, "_sample_rtts", Mock(return_value=[12.0, 15.0]))
    monkeypatch.setattr(load, "_Loader", _fake_loader(failing=load._load_urls(profile)))
    absent = load.BufferbloatCheck().run(ctx)
    assert absent.severity is Severity.SKIP and not absent.metrics
    assert absent.summary_key == "check.bufferbloat.summary_no_load"
    assert absent.detail_key == "check.bufferbloat.detail_no_load"
    assert absent.detail == t(absent.detail_key)
    assert set(absent.evidence) == {"tried_urls", "load_errors"}
    assert absent.evidence["tried_urls"]
    for r in (off, unread, absent):
        assert r.action_ids == [] and not r.advice and not analyze([r]).root_causes


def test_bufferbloat_history_and_bilingual_metric_rendering(monkeypatch):
    import json
    from html import escape
    from app.report import _metrics_html, _build_text, _metric_note
    from app.ui.i18n_ui import tr_metric, tr_result_summary, tr_result_detail, tr_result_advice
    from core.i18n import get_language, set_language
    from core.models import Metric

    profile = get_profile("hk")
    monkeypatch.setattr(load, "_Loader", _fake_loader())
    monkeypatch.setattr(load, "_sample_rtts",
                        lambda host, domain, count=load.PING_COUNT, loader=None:
                        [300.0, 300.0] if loader is None else [550.0, 550.0])
    previous = get_language()
    try:
        set_language("zh")
        r = load.BufferbloatCheck().run(SimpleNamespace(profile=profile, allow_probe=True))
        old = CheckResult("bufferbloat", "check.bufferbloat.title", "check.bufferbloat.category",
                          Severity.WARN, summary="缓冲膨胀严重（F 级）", detail="旧检测原文",
                          metrics=[Metric("metric.bufferbloat_idle", "300ms", "2 次采样", True),
                                   Metric("metric.bufferbloat_grade", "F", "A 最好 / F 最差", False)],
                          advice=["旧建议原文"], evidence={"grade": "F", "delta_ms": 250.0})
        report = DiagnosticReport(results=[r, old])
        frozen = json.loads(report.to_json())
        saved, legacy = [CheckResult.from_dict(x) for x in frozen["results"]]
        assert saved.to_dict() == r.to_dict() and legacy.to_dict() == old.to_dict()
        assert DiagnosticReport(results=[saved, legacy]).score == frozen["score"]
        # The historical loader does not type-check metric names/notes. The
        # new export allowlist must not hash malformed values or translate
        # unknown note/name combinations merely because a token looks known.
        malformed = CheckResult.from_dict(json.loads(json.dumps({
            "check_id": "bufferbloat", "title": "legacy", "category": "legacy",
            "metrics": [
                {"name": ["metric.bufferbloat_idle"], "value": "300ms",
                 "note": "check.bufferbloat.note.idle"},
                {"name": "metric.bufferbloat_idle", "value": "300ms",
                 "note": ["check.bufferbloat.note.idle"]},
                {"name": "metric.bufferbloat_idle", "value": "300ms",
                 "note": "check.bufferbloat.note.loaded"},
            ],
        })))
        for m in malformed.metrics:
            assert _metric_note(m) == m.note
        # HTML has always stringified note values. Preserve that behavior for
        # list notes and unknown pairs, without extending malformed name or
        # plain-text export support outside this narrowly scoped allowlist.
        malformed_html = _metrics_html(malformed.metrics[1:])
        assert escape(str(malformed.metrics[1].note)) in malformed_html
        assert '<td class="note">check.bufferbloat.note.loaded</td>' in malformed_html
        for lang in ("en", "zh"):
            set_language(lang)
            assert tr_result_summary(saved) == t(saved.summary_key, **saved.summary_args)
            assert tr_result_detail(saved) == t(saved.detail_key, **saved.summary_args)
            assert tr_result_advice(saved) == [t(k) for k in saved.advice_keys]
            html = _metrics_html(saved.metrics + legacy.metrics)
            txt = _build_text(DiagnosticReport(results=[saved, legacy]), historical=True)
            for m in saved.metrics:
                label, note = tr_metric(m)
                assert label == t(m.name) and note == t(m.note)
                assert escape(note) in html and note in txt
                assert m.note not in html and m.note not in txt
            assert legacy.metrics[0].note in html and legacy.metrics[1].note in txt
            assert tr_result_summary(legacy) == old.summary
            assert tr_result_detail(legacy) == old.detail
            assert tr_result_advice(legacy) == old.advice
            assert legacy.to_dict() == old.to_dict()
    finally:
        set_language(previous)


def test_bufferbloat_falls_back_after_ssl_error_and_records_skip_errors(monkeypatch):
    """首源证书失败要平滑回退到第二源；全部失败时 SKIP 必须交代试过谁。"""
    profile = get_profile("cn")
    urls = load._load_urls(profile)

    def sample(host, domain, count=load.PING_COUNT, loader=None):
        return [10.0, 12.0] if loader is None else [30.0, 32.0, 31.0]

    monkeypatch.setattr(load, "_sample_rtts", sample)

    # 1) 首源证书失败 → 回退到第二源并给出评级
    monkeypatch.setattr(load, "_Loader", _fake_loader(failing=(urls[0],)))
    r = load.BufferbloatCheck().run(SimpleNamespace(profile=profile, allow_probe=True))
    assert r.severity is not Severity.SKIP
    assert r.evidence["load_url"] == urls[1]
    assert r.evidence["grade"] in {"A", "B", "C", "D", "F"}

    # 2) 全部源都报错 → SKIP，并把 tried_urls / load_errors 一起交出去
    monkeypatch.setattr(load, "_Loader", _fake_loader(failing=urls))
    skipped = load.BufferbloatCheck().run(
        SimpleNamespace(profile=profile, allow_probe=True))
    assert skipped.severity is Severity.SKIP
    assert skipped.evidence["tried_urls"]
    assert set(skipped.evidence["load_errors"]) == set(skipped.evidence["tried_urls"])
    assert all("SSLError" in msg for msg in skipped.evidence["load_errors"].values())


def test_bufferbloat_respects_total_load_budget(monkeypatch):
    """总预算耗尽后不再尝试后续 URL，并安全降级为 SKIP。"""
    profile = get_profile("cn")
    clock = [0.0]
    monkeypatch.setattr(load.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(load.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(load, "_sample_rtts",
                        lambda host, domain, count=load.PING_COUNT, loader=None:
                        [10.0, 12.0])

    def burn():
        # 单个源就把整个负载阶段预算烧掉：后续源必须直接放弃
        clock[0] += load.TOTAL_LOAD_BUDGET + 0.1

    monkeypatch.setattr(load, "_Loader", _fake_loader(failing=load._load_urls(profile),
                                                     on_start=burn))
    r = load.BufferbloatCheck().run(SimpleNamespace(profile=profile, allow_probe=True))

    assert r.severity is Severity.SKIP
    assert r.evidence["tried_urls"] == [load.CN_LOAD_URLS[0]]
