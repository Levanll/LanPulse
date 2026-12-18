"""Generate minimal public-feedback text without serializing a report."""
from core.branding import VERSION
from core.models import DiagnosticReport, Severity
from core.registry import CHECK_COST


def build_feedback_summary(report: DiagnosticReport) -> str:
    """Use only built-in detection IDs and status values, never report text."""
    statuses: dict[str, str] = {}
    for result in report.results:
        if type(result.check_id) is not str or result.check_id not in CHECK_COST:
            continue
        if result.failed:
            status = "failed"
        elif isinstance(result.severity, Severity):
            status = result.severity.value
        else:
            continue
        statuses[result.check_id] = status
    lines = [f"LanPulse {VERSION}", "Check status:"]
    lines.extend(f"- {check_id}: {statuses[check_id]}"
                 for check_id in CHECK_COST if check_id in statuses)
    return "\n".join(lines)
