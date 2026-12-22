"""Compare existing local snapshots. Retain only fixed identifiers and states."""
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


_SCOPE_FIELDS = (
    ScopeMismatch.SCENARIO, ScopeMismatch.PROBE_PERMISSION, ScopeMismatch.REGION_SETTING,
    ScopeMismatch.TIMEOUT, ScopeMismatch.EFFECTIVE_REGION,
)


# Fixed local detection IDs; never use arbitrary report text as a translation key.
KNOWN_CHECK_IDS = (
    "adapter", "ip", "gateway", "dns_server", "dns_resolve", "hosts", "proxy", "tcp",
    "mtu", "firewall", "connectivity", "web_timing", "dns_hijack", "bufferbloat",
)


class ComparisonState(str, Enum):
    OK = "ok"
    INFO = "info"
    WARN = "warn"
    CRITICAL = "critical"
    SKIP = "skip"
    MISSING = "missing"
    FAILED = "failed"
    DUPLICATE = "duplicate"
    INVALID = "invalid"


class ComparisonChange(str, Enum):
    HIGHER = "higher"
    LOWER = "lower"
    SAME = "same"
    EXCLUDED = "excluded"


@dataclass(frozen=True)
class ComparisonRow:
    check_id: str
    before: ComparisonState
    after: ComparisonState
    change: ComparisonChange


@dataclass(frozen=True)
class CheckupComparison:
    comparable_scope: bool
    lower: int = 0
    higher: int = 0
    same: int = 0
    excluded: int = 0
    mismatches: tuple[ScopeMismatch, ...] = ()
    rows: tuple[ComparisonRow, ...] = ()
    unknown_records: int = 0


def _valid_scope(scope: object) -> bool:
    if type(scope) is not tuple or len(scope) != len(_SCOPE_FIELDS):
        return False
    scenario, probes, region, timeout, effective = scope
    return (all(type(v) is str and bool(v) for v in (scenario, region, effective))
            and type(probes) is bool and type(timeout) in (int,float)
            and 0 < timeout < float("inf"))


def _scope_mismatches(before: DiagnosticReport, after: DiagnosticReport) -> tuple[ScopeMismatch, ...]:
    previous_scope, current_scope = before.checkup_scope, after.checkup_scope
    if not _valid_scope(previous_scope) or not _valid_scope(current_scope):
        reasons = [ScopeMismatch.MISSING_SCOPE]
    else:
        reasons = [reason for reason, previous, current in zip(_SCOPE_FIELDS, previous_scope, current_scope)
                   if previous != current]
    if (type(before.elevated) is not bool or type(after.elevated) is not bool
            or before.elevated != after.elevated):
        reasons.append(ScopeMismatch.PRIVILEGES)
    return tuple(reasons)


def _assessed(report: DiagnosticReport) -> tuple[dict[str, ComparisonState], int]:
    counts = {}
    states = {}
    unknown = 0
    for result in report.results:
        cid = result.check_id
        if type(cid) is not str or cid not in KNOWN_CHECK_IDS:
            unknown += 1
            continue
        counts[cid] = counts.get(cid, 0) + 1
        if counts[cid] > 1:
            states[cid] = ComparisonState.DUPLICATE
        elif result.failed:
            states[cid] = ComparisonState.FAILED
        elif type(result.severity) is not Severity:
            states[cid] = ComparisonState.INVALID
        else:
            states[cid] = ComparisonState(result.severity.value)
    return states, unknown


_RANKS = {ComparisonState(s.value): s.rank for s in Severity if s is not Severity.SKIP}


def _change(before: ComparisonState, after: ComparisonState) -> ComparisonChange:
    if before not in _RANKS or after not in _RANKS:
        return ComparisonChange.EXCLUDED
    diff = _RANKS[after] - _RANKS[before]
    return ComparisonChange.HIGHER if diff > 0 else ComparisonChange.LOWER if diff < 0 else ComparisonChange.SAME


def compare_checkups(before: DiagnosticReport, after: DiagnosticReport) -> CheckupComparison:
    mismatches = _scope_mismatches(before, after)
    if mismatches:
        return CheckupComparison(comparable_scope=False, mismatches=mismatches)
    previous, unknown_previous = _assessed(before)
    current, unknown_current = _assessed(after)
    rows = []
    for cid in KNOWN_CHECK_IDS:
        if cid not in previous and cid not in current:
            continue
        b = previous.get(cid, ComparisonState.MISSING)
        a = current.get(cid, ComparisonState.MISSING)
        rows.append(ComparisonRow(cid, b, a, _change(b, a)))
    rows.sort(key=lambda row: tuple(ComparisonChange).index(row.change))
    return CheckupComparison(
        comparable_scope=True,
        lower=sum(row.change is ComparisonChange.LOWER for row in rows),
        higher=sum(row.change is ComparisonChange.HIGHER for row in rows),
        same=sum(row.change is ComparisonChange.SAME for row in rows),
        excluded=sum(row.change is ComparisonChange.EXCLUDED for row in rows),
        rows=tuple(rows),
        unknown_records=unknown_previous + unknown_current,
    )
