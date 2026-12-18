"""Validate IPv6 routing-table observations without probing the network."""
import os
import sys
from time import perf_counter
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.checks import gateway_check as gateway
from core.context import DiagnosticContext
from core.models import Severity


def row(index=11, next_hop="fe80::abcd", metric=31, alias="Wi-Fi"):
    return {"InterfaceIndex": index, "InterfaceAlias": alias,
            "NextHop": next_hop, "RouteMetric": metric}


def observed(*rows):
    return {"observed": True, "rows": list(rows)}


class IPv6DefaultRouteTests(unittest.TestCase):
    def test_multiple_routes_expose_kinds_without_next_hop_addresses(self):
        rows = gateway._ipv6_route_evidence(observed(row(), row(17, "::", 45, "VPN")))["rows"]
        self.assertEqual(rows, [
            {"interface_index": 11, "interface": "Wi-Fi", "route_metric": 31,
             "next_hop_kind": "link_local"},
            {"interface_index": 17, "interface": "VPN", "route_metric": 45,
             "next_hop_kind": "on_link"},
        ])

    def test_single_route_and_unknown_interface(self):
        info = gateway._ipv6_route_evidence({"observed": True, "rows": row(alias=None)})
        self.assertEqual(info["rows"][0]["interface"], "#11")

    def test_empty_is_distinct_from_invalid_or_failed_data(self):
        self.assertEqual(gateway._ipv6_route_evidence(observed()), {"status": "observed", "rows": []})
        for data in (None, {"observed": False, "rows": []}, {"observed": True},
                     observed(row(next_hop="192.0.2.1")), observed(row(index=True))):
            with self.subTest(data=data):
                self.assertEqual(gateway._ipv6_route_evidence(data),
                                 {"status": "unavailable", "rows": []})

    def test_dual_stack_does_not_change_ipv4_outcome_or_probe(self):
        text = "0.0.0.0 0.0.0.0 192.0.2.1 192.0.2.42 25"
        ctx = SimpleNamespace(primary=None, allow_probe=False,
                              cmd=Mock(return_value=(0, text)), ps_json=Mock())
        ctx.ps_json.side_effect = [RuntimeError("synthetic collection failure"), observed(row())]
        with patch.object(gateway._netprobe, "ping") as ping:
            without = gateway.GatewayCheck().run(ctx)
            with_ipv6 = gateway.GatewayCheck().run(ctx)
        ping.assert_not_called()
        self.assertIs(with_ipv6.severity, Severity.OK)
        for attr in ("severity", "summary", "advice", "action_ids"):
            self.assertEqual(getattr(without, attr), getattr(with_ipv6, attr))
        self.assertEqual(without.evidence["gateway"], with_ipv6.evidence["gateway"])
        self.assertEqual(without.evidence["default_routes"], with_ipv6.evidence["default_routes"])
        self.assertIsNone(next(m for m in with_ipv6.metrics if m.name == "metric.ipv6_default_routes").ok)

    def test_legacy_ipv4_failure_still_includes_ipv6_observation(self):
        ctx = SimpleNamespace(primary=None, allow_probe=False,
                              cmd=Mock(return_value=(1, "synthetic command failure")),
                              ps_json=Mock(return_value=observed(row())))
        result = gateway.GatewayCheck().run(ctx)
        self.assertIs(result.severity, Severity.SKIP)
        self.assertEqual(result.action_ids, [])
        self.assertEqual(result.evidence["ipv6_default_routes"]["status"], "observed")

    @unittest.skipUnless(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true",
                         "hosted Windows passive command only")
    def test_windows_ci_passive_route_query_returns_structured_observation(self):
        ctx = DiagnosticContext(elevated=False, hostname="", os_name="", build=0, allow_probe=False)
        # No route values are printed or serialized by this smoke test.
        started = perf_counter()
        try:
            raw = ctx.ps_json("gateway_ipv6_default_routes", gateway._IPV6_DEFAULT_ROUTES_PS,
                              timeout=gateway._IPV6_ROUTE_TIMEOUT)
        except RuntimeError as exc:
            # Classify the failure without including command stdout, stderr or route data.
            if "(rc=-1)" in str(exc):
                self.fail("Passive Windows route collection exceeded the subprocess timeout")
            self.fail("Passive Windows route collection failed before producing valid JSON")
        if not isinstance(raw, dict):
            self.fail("Expected a PowerShell result envelope")
        if raw.get("observed") is not True:
            self.fail("PowerShell could not read the active route table")
        self.assertEqual(gateway._ipv6_route_evidence(raw)["status"], "observed",
                         "Route rows did not match the expected schema")
        self.assertLess(perf_counter() - started, 10.0)
