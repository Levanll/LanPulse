"""Compare existing local snapshots. No IO, scoring, or repair decisions."""
from collections import Counter
from dataclasses import dataclass
from enum import Enum

from .models import DiagnosticReport, Severity


class ScopeMismatch(str, Enum):
    MISSING_SCOPE = "missing_scope"
    SCENARIO = "scenario"
    PROBE_PERMISSION = "probe_permission"
    REGION_SETTING = "region_setting"
    TIMEOUT = "timeout"
    EFFECTIVE_REGION = "effective_region"
    PRIVILEGES = "privileges"


# Order matches DiagnosticReport.checkup_scope. Only reason IDs leave this helper.
_SCOPE_FIELDS = (
    ScopeMismatch.SCENARIO,
    ScopeMismatch.PROBE_PERMISSION,
    ScopeMismatch.REGION_SETTING,
    ScopeMismatch.TIMEOUT,
    ScopeMismatch.EFFECTIVE_REGION,
)


@dataclass(frozen=True)
class CheckupComparison:
    comparable_scope: bool
    lower: int = 0
    higher: int = 0
    same: int = 0
    excluded: int = 0
    mismatches: tuple[ScopeMismatch, ...] = ()


def _scope_mismatches(before: DiagnosticReport, after: DiagnosticReport) -> tuple[ScopeMismatch, ...]:
    previous_scope, current_scope = before.checkup_scope, after.checkup_scope
    if previous_scope is None or current_scope is None:
        reasons = [ScopeMismatch.MISSING_SCOPE]
    else:
        reasons = [
            reason
            for reason, previous, current in zip(_SCOPE_FIELDS, previous_scope, current_scope)
            if previous != current
        ]
    if before.elevated != after.elevated:
        reasons.append(ScopeMismatch.PRIVILEGES)
    return tuple(reasons)


def _assessed(report: DiagnosticReport) -> tuple[set[str], dict[str, Severity]]:
    counts = Counter(r.check_id for r in report.results if r.check_id)
    usable = {
        r.check_id: r.severity
        for r in report.results
        if r.check_id and counts[r.check_id] == 1
        and not r.failed and r.severity is not Severity.SKIP
    }
    return set(counts), usable


def compare_checkups(before: DiagnosticReport, after: DiagnosticReport) -> CheckupComparison:
    if (before.checkup_scope is None or before.checkup_scope != after.checkup_scope
            or before.elevated != after.elevated):
        return CheckupComparison(comparable_scope=False, mismatches=_scope_mismatches(before, after))
    before_ids, before_usable = _assessed(before)
    after_ids, after_usable = _assessed(after)
    comparable = before_usable.keys() & after_usable.keys()
    changes = Counter(after_usable[key].rank - before_usable[key].rank for key in comparable)
    return CheckupComparison(
        comparable_scope=True,
        lower=sum(count for change, count in changes.items() if change < 0),
        higher=sum(count for change, count in changes.items() if change > 0),
        same=changes[0],
        excluded=len(before_ids | after_ids) - len(comparable),
    )
