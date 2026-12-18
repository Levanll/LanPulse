"""Offline checks for suggestions only; never apply a repair."""
import unittest

from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import analyze, suggested_repair_actions


def check(name, severity, actions=(), *, error="", evidence=None):
    return CheckResult(name, name, "network", severity=severity,
                       action_ids=list(actions), error=error, evidence=evidence or {})


def report(*upstream, dns=None, other=()):
    return DiagnosticReport(results=[
        dns or check("dns_resolve", Severity.WARN, ("dns.set_public",)),
        *upstream, *other,
    ])


class DnsSuggestionGate(unittest.TestCase):
    def test_healthy_upstream_keeps_slow_dns_suggestion(self):
        r = report(check("gateway", Severity.INFO), check("connectivity", Severity.OK))
        self.assertEqual(suggested_repair_actions(r), ["dns.set_public"])

    def test_unhealthy_or_skipped_upstream_blocks_slow_dns_switch(self):
        for name, other in (("gateway", "connectivity"), ("connectivity", "gateway")):
            for severity in (Severity.WARN, Severity.CRITICAL, Severity.SKIP):
                with self.subTest(check=name, severity=severity):
                    r = report(check(name, severity), check(other, Severity.OK))
                    self.assertEqual(suggested_repair_actions(r), [])
                    cause = next(c for c in analyze(r.results).root_causes if c.rule_id == "dns_slow")
                    self.assertNotIn("dns.set_public", cause.action_ids)

    def test_missing_checks_do_not_prove_healthy_upstream(self):
        self.assertEqual(suggested_repair_actions(report(check("gateway", Severity.OK))), [])
        self.assertEqual(suggested_repair_actions(report(check("connectivity", Severity.OK))), [])

    def test_failed_check_despite_ok_status_blocks_switch(self):
        r = report(check("gateway", Severity.OK, error="synthetic failure"),
                   check("connectivity", Severity.OK))
        self.assertEqual(suggested_repair_actions(r), [])
        cause = next(c for c in analyze(r.results).root_causes if c.rule_id == "dns_slow")
        self.assertNotIn("dns.set_public", cause.action_ids)

    def test_hijack_evidence_does_not_turn_slowness_into_switch(self):
        r = report(check("gateway", Severity.OK), check("connectivity", Severity.OK),
                   dns=check("dns_resolve", Severity.CRITICAL, ("dns.set_public", "dns.flush_cache"),
                             evidence={"hijacked": ["synthetic"]}))
        self.assertEqual(suggested_repair_actions(r), ["dns.flush_cache"])

    def test_independent_suggestion_preserves_order_and_deduplicates(self):
        r = report(check("gateway", Severity.WARN),
                   dns=check("dns_resolve", Severity.WARN, ("dns.set_public", "dns.flush_cache")),
                   other=[check("dns_server", Severity.WARN,
                                ("dns.set_public", "dns.flush_cache"))])
        self.assertEqual(suggested_repair_actions(r), ["dns.flush_cache", "dns.set_public"])
