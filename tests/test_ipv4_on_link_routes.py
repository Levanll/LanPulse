"""Synthetic Windows route print output. No packets or configuration changes."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.checks import _netprobe
from core.checks.gateway_check import GatewayCheck, _inspect_ipv4_routes, parse_default_routes
from core.platform_win import run_cmd
from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import analyze, suggested_repair_actions


def default(hop, ip="192.0.2.2", metric=15):
    return f"0.0.0.0 0.0.0.0 {hop} {ip} {metric}"


def simulate(rows, monkeypatch, adapter_gateway=None, rc=0):
    primary = (SimpleNamespace(name="Adapter", gateway=adapter_gateway)
               if adapter_gateway is not None else None)
    cmd = Mock(return_value=(rc, "\n".join(rows)))
    ps = Mock(return_value={"observed": True, "rows": []})
    ping = Mock(return_value=_netprobe.PingStats(
        "synthetic", sent=2, received=2, loss_pct=0, rtt_avg_ms=1))
    monkeypatch.setattr(_netprobe, "ping", ping)
    ctx = SimpleNamespace(primary=primary, allow_probe=True, cmd=cmd, ps_json=ps)
    result = GatewayCheck().run(ctx)
    cmd.assert_called_once_with(("route", "print", "-4"), timeout=15)
    assert ps.call_count == 1  # Only the existing IPv6 passive read.
    return result, ping


@pytest.mark.parametrize("hop", ["On-link", "在链路上", "0.0.0.0"])
def test_on_link_only_does_not_claim_failure_or_probe(hop, monkeypatch):
    result, ping = simulate([default(hop)], monkeypatch, adapter_gateway="198.51.100.1")
    assert result.severity is Severity.SKIP
    assert result.summary_key == "check.gateway.summary_ipv4_on_link"
    assert result.evidence["ipv4_on_link_count"] == 1
    assert result.evidence["gateway"] == ""
    assert not result.advice and not result.action_ids
    assert parse_default_routes(default(hop)) == []
    ping.assert_not_called()


@pytest.mark.parametrize("hop", ["On-link", "0.0.0.0"])
def test_on_link_rows_do_not_displace_measurable_gateway(hop, monkeypatch):
    result, ping = simulate([default(hop, metric=1), default("198.51.100.1", "198.51.100.2", 42)],
                            monkeypatch)
    assert result.severity is Severity.OK
    assert result.evidence["ipv4_on_link_count"] == 1
    assert result.evidence["gateway"] == "198.51.100.1"
    ping.assert_called_once_with("198.51.100.1", count=2, wait_ms=1000, timeout=6)
    assert not result.advice and not result.action_ids


@pytest.mark.parametrize("row", ["", "0.0.0.0 0.0.0.0 192.0.2.1 10",
                                  "0.0.0.0 0.0.0.0 unrecognized 192.0.2.2 15",
                                  "0.0.0.0 0.0.0.0 192.0.2.999 192.0.2.2 15"])
def test_empty_unrecognized_or_persistent_only_output_is_not_proof_of_no_route(row, monkeypatch):
    result, ping = simulate([row], monkeypatch)
    assert result.severity is Severity.SKIP
    assert result.summary_key == "check.gateway.summary_ipv4_unknown"
    assert not result.advice
    ping.assert_not_called()


def test_persistent_default_does_not_mask_active_absence(monkeypatch):
    for heading in ("Persistent Routes:", "永久路由："):
        rows = ["127.0.0.0 255.0.0.0 On-link 127.0.0.1 331", heading,
                "0.0.0.0 0.0.0.0 192.0.2.1 10"]
        result, ping = simulate(rows, monkeypatch)
        assert result.severity is Severity.CRITICAL
        assert result.advice and not result.action_ids
        ping.assert_not_called()


@pytest.mark.parametrize("row", ["", "127.0.0.0 255.0.0.0 On-link 127.0.0.1 331"])
def test_adapter_fallback_still_works_when_no_default_row_is_present(row, monkeypatch):
    result, ping = simulate([row], monkeypatch, adapter_gateway="198.51.100.1")
    assert result.severity is Severity.OK and result.evidence["gateway"] == "198.51.100.1"
    ping.assert_called_once_with("198.51.100.1", count=2, wait_ms=1000, timeout=6)


def test_command_failure_preserves_skip_and_does_not_count_text_as_data(monkeypatch):
    result, ping = simulate([default("0.0.0.0")], monkeypatch, rc=1)
    assert result.severity is Severity.SKIP
    assert result.summary_key == "check.gateway.summary_skip"
    ping.assert_not_called()


@pytest.mark.parametrize("hop", ["0.0.0.0", "unrecognized"])
def test_ambiguous_default_route_does_not_add_public_dns_suggestion(hop, monkeypatch):
    gateway, _ = simulate([default(hop), default("198.51.100.1", "198.51.100.2", 42)], monkeypatch)
    link = CheckResult(check_id="connectivity", title="Link", category="link",
                       severity=Severity.OK, summary="Connected")
    dns = CheckResult(check_id="dns_resolve", title="DNS", category="dns",
                      severity=Severity.WARN, summary="Slow",
                      action_ids=["dns.flush_cache", "dns.set_public"])
    report = DiagnosticReport(results=[link, gateway, dns])
    assert suggested_repair_actions(report) == ["dns.flush_cache"]
    cause = next(c for c in analyze(report.results).root_causes if c.rule_id == "dns_slow")
    assert "dns.set_public" not in cause.action_ids


def test_unknown_or_truncated_active_default_does_not_claim_absence(monkeypatch):
    for incomplete in (default("other-locale-on-link"), "0.0.0.0 0.0.0.0 192.0.2.1 10"):
        result, ping = simulate(["127.0.0.0 255.0.0.0 On-link 127.0.0.1 331",
                                 incomplete, "Persistent Routes:"], monkeypatch)
        assert result.severity is Severity.SKIP
        assert result.summary_key == "check.gateway.summary_ipv4_unknown"
        assert result.evidence["ipv4_unparsed_default"] is True
        assert not result.advice
        ping.assert_not_called()


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true",
                    reason="hosted Windows passive command only")
def test_windows_ci_passive_ipv4_route_and_interface_state(monkeypatch):
    status, output = run_cmd(("route", "print", "-4"), timeout=15)
    if status != 0:
        pytest.fail("Windows did not return an IPv4 route table", pytrace=False)
    if not _inspect_ipv4_routes(output).observed:
        pytest.fail("No readable rows in the hosted Windows active IPv4 table", pytrace=False)

    # This exercises LanPulse's production PowerShell/JSON adapter collector.
    # Do not include hostnames, MACs, addresses, or runner configuration in output.
    from core.platform_win import collect_adapters

    try:
        adapters = collect_adapters()
        readable = any(a.ipv4_dhcp_enabled is not None for a in adapters)
    except Exception:
        # PowerShell/JSON exceptions can contain identifiers from the raw snapshot.
        pytest.fail("Could not read hosted Windows IPv4 DHCP interface state", pytrace=False)
    if not readable:
        pytest.fail("No readable IPv4 DHCP interface state on hosted Windows", pytrace=False)

    # This replacement runs only inside the fresh PowerShell process. It emits a
    # synthetic nonterminating error, without touching host interfaces.
    from core import platform_win as pw
    fake_cmdlet = """
function Get-NetAdapter {
    [CmdletBinding()] param()
    Write-Error 'SYNTHETIC-SNAPSHOT-ERROR'
}
"""
    with monkeypatch.context() as patches:
        patches.setattr(pw, "_ADAPTER_PS", fake_cmdlet + pw._ADAPTER_PS)
        with pytest.raises(pw.PowerShellJSONError, match="rc=1") as caught:
            collect_adapters()
        assert "SYNTHETIC-SNAPSHOT-ERROR" not in str(caught.value)

    # Check the production PowerShell JSON wrapper preserves typed empty DNS
    # rows versus absent/null properties without printing any real adapter data.
    synthetic = pw.run_ps_json(r"""
[pscustomobject]@{
    Name='synthetic'; Dns=@(
        [pscustomobject]@{AddressFamily=2; ServerAddresses=[string[]]@()}
        [pscustomobject]@{AddressFamily=23; ServerAddresses=$null}
    )
}
""", timeout=15, require_output=True)
    with monkeypatch.context() as patches:
        patches.setattr(pw, "run_ps_json", lambda *a, **k: synthetic)
        sample, = collect_adapters()
        assert sample.dns_v4_confirmed_empty and not sample.dns_v6_confirmed_empty

    # Exercise production backup parsing on one real hosted adapter via a
    # read-only command, without logging its alias, IPs, or raw output.
    from core.platform_win import primary_adapter
    from core.repair.base import read_dns_config

    try:
        primary = primary_adapter(adapters)
        if primary is None:
            pytest.fail("No hosted Windows adapter for read-only DNS backup check", pytrace=False)
        servers, was_dhcp = read_dns_config(primary.name, strict_source=True)
    except Exception:
        pytest.fail("Could not read a complete hosted Windows DNS backup snapshot", pytrace=False)
    if not servers and not was_dhcp:
        pytest.fail("Hosted Windows DNS snapshot cannot support a static rollback", pytrace=False)
