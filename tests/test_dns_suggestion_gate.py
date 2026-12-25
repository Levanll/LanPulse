"""Offline checks for suggestions only; never apply a repair."""
import unittest

from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions


def check(name, severity, actions=(), *, error="", evidence=None):
    return CheckResult(name, name, "network", severity=severity,
                       action_ids=list(actions), error=error, evidence=evidence or {})


def report(*upstream, dns=None, other=()):
    return DiagnosticReport(results=[
        dns or check("dns_resolve", Severity.WARN, ("dns.set_public",)),
        *upstream, *other,
    ])


class DnsSuggestionGate(unittest.TestCase):
    def test_healthy_upstream_does_not_prove_public_dns_safe(self):
        r = report(check("gateway", Severity.INFO), check("connectivity", Severity.OK))
        self.assertEqual(suggested_repair_actions(r), [])
        analysis = analyze(r.results)
        cause = next(c for c in analysis.root_causes if c.rule_id == "dns_slow")
        self.assertEqual(cause.action_ids, ["dns.flush_cache"])
        self.assertEqual(analysis.actions(), ["dns.flush_cache"])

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
        self.assertEqual(suggested_repair_actions(r), ["dns.flush_cache"])


    def test_historical_rootcause_action_never_default_selected(self):
        analysis = Analysis(root_causes=[
            RootCause("legacy", "x", "x", "x",
                      action_ids=["dns.set_public", "dns.flush_cache", "dns.set_public",
                                  "tcp.autotuning"]),
        ])
        self.assertEqual(analysis.actions(), ["dns.flush_cache", "tcp.autotuning"])


    def test_current_check_failure_and_slow_copy(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from core import i18n
        from core.region import get_profile
        from core.checks import dns_resolve_check as dns
        profile = get_profile("hk")
        old = i18n.get_language()
        try:
            for language in ("en", "zh"):
                i18n.set_language(language)
                for ms, ok, severity, actions, advice in (
                    (profile.resolve_normal_ms + 1, True, Severity.WARN, [],
                     "check.dns_resolve.advice.switch_public"),
                    (profile.resolve_slow_ms + 1, True, Severity.CRITICAL, [],
                     "check.dns_resolve.advice.switch_public"),
                    (None, False, Severity.CRITICAL, ["dns.flush_cache"],
                     "check.dns_resolve.advice.flush"),
                ):
                    with self.subTest(language=language, ms=ms, ok=ok), patch.object(
                        dns, "_resolve", side_effect=lambda name, **kw: dns._Probe(
                            name, ok, ms, ["192.0.2.5"] if ok else [], "synthetic" if not ok else ""
                        )
                    ):
                        r = dns.DnsResolveCheck().run(SimpleNamespace(profile=profile, allow_probe=True))
                        self.assertEqual(r.severity, severity)
                        self.assertEqual(r.action_ids, actions)
                        self.assertIn(i18n.t(advice), r.advice)
                        self.assertNotIn("223.5.5.5", " ".join(r.advice))
        finally:
            i18n.set_language(old)


    def test_current_dns_server_advice_does_not_suggest_public_replacement(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from core import i18n
        from core.checks import dns_server_check as dns
        from core.platform_win import AdapterInfo
        old = i18n.get_language()
        try:
            for language in ("en", "zh"):
                i18n.set_language(language)
                for address, severity, actions, suffix in (
                    ("0.0.0.0", Severity.WARN, ["dns.restore_dhcp"], "invalid_addr"),
                    ("8.8.8.8", Severity.OK, [], None),
                ):
                    with self.subTest(language=language, address=address), patch.object(
                        dns, "_netsh_servers", return_value=({}, {})
                    ), patch.object(dns.socket, "create_connection") as connect:
                        primary = AdapterInfo(name="Synthetic", dns_v4=[address], is_virtual=False)
                        r = dns.DnsServerCheck().run(SimpleNamespace(
                            primary=primary, adapters=[primary], allow_probe=False))
                        self.assertEqual(r.severity, severity)
                        self.assertEqual(r.action_ids, actions)
                        if suffix is None:
                            self.assertEqual(r.advice, [])
                            self.assertEqual(r.summary_key, "check.dns_server.summary_reported")
                        else:
                            self.assertIn(i18n.t("check.dns_server.advice." + suffix), r.advice)
                        self.assertNotIn("223.5.5.5", " ".join(r.advice))
                        self.assertNotIn("119.29.29.29", " ".join(r.advice))
                        connect.assert_not_called()
        finally:
            i18n.set_language(old)


    def test_real_legacy_dns_hijack_cause_does_not_offer_public_dns(self):
        stale_actions = ["dns.set_public", "dns.flush_cache", "dns.set_public", "tcp.autotuning"]
        result = check("dns_hijack", Severity.CRITICAL, stale_actions)
        analysis = analyze([result, check("hosts", Severity.OK)])
        cause, = analysis.root_causes
        self.assertEqual(cause.rule_id, "dns_hijack")
        self.assertEqual(cause.action_ids, ["dns.flush_cache", "tcp.autotuning"])
        self.assertEqual(cause.to_dict()["action_ids"], cause.action_ids)
        self.assertEqual(analysis.to_dict()["root_causes"][0]["action_ids"], cause.action_ids)
        self.assertEqual(analysis.actions(), cause.action_ids)
        self.assertEqual(result.action_ids, stale_actions)  # Preserve original report evidence.
