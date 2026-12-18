import unittest

from app.feedback_summary import build_feedback_summary
from core.branding import VERSION
from core.models import CheckResult, DiagnosticReport, Metric, Severity


class FeedbackSummary(unittest.TestCase):
    def test_emits_only_static_ids_and_statuses(self):
        secret = "synthetic.private.example"
        report = DiagnosticReport(
            host=secret, os_name=secret, report_id=secret, elevated=True, started_at=177777.0,
            results=[
                CheckResult("dns_resolve", secret, secret, Severity.WARN,
                            summary=secret, detail=secret,
                            metrics=[Metric(secret, secret, secret)],
                            evidence={secret: [secret]}, advice=[secret], action_ids=[secret],
                            summary_key=secret, summary_args={secret: secret}),
                CheckResult("gateway", secret, secret, error=secret),
                CheckResult(secret, secret, secret, Severity.CRITICAL),
                CheckResult("adapter", secret, secret, severity=secret),
            ],
        )
        self.assertEqual(build_feedback_summary(report),
                         f"LanPulse {VERSION}\nCheck status:\n- gateway: failed\n- dns_resolve: warn")

    def test_no_results_does_not_export_report_metadata(self):
        report = DiagnosticReport(host="PRIVATE", os_name="PRIVATE")
        self.assertEqual(build_feedback_summary(report), f"LanPulse {VERSION}\nCheck status:")
