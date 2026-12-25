"""根因分析引擎 —— 把 N 个检测项的证据合成少数几条结论。

为什么需要：用户看到"14 项里 3 项异常"并不知道根因是什么。
DNS 慢、MTU 不对、网关丢包这三件事可能指向同一个原因，也可能各自独立。
逐项罗列把"判断"这件事推给了用户——而普通用户不该被要求做判断。

设计：
  * **规则驱动**，不是启发式猜测。每条规则明确写出"看到什么证据 → 判定为什么"。
  * **证据链可追溯**：每条根因附带命中证据与"已排除的可能"，用户能核对。
  * **置信度分级**而非伪精确百分比：高 / 中 / 低。
  * **直接映射修复动作**：根因 → action_ids，与修复引擎闭环。

与检测项的关系：检测项负责"测量"，本模块负责"解释"。两者解耦——
新增检测项不会自动产生根因，需要显式加规则（这是刻意的，
避免臆造因果）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .dhcp_suggestions import can_suggest_ipv4_renew, dhcp_target_identity
from .checks.proxy_check import is_numeric_loopback_endpoint
from .firewall_repair_evidence import canonical_profile_state, validate_profile_map
from .action_ids import STACK_RESET_IDS, PROXY_PAUSED_IDS
from .models import CheckResult, DiagnosticReport, Severity
from .i18n import t


class Confidence:
    """置信度档位。用档位而非百分比，避免给出经不起追问的精确数字。"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    LABELS_ZH = {HIGH: "高", MEDIUM: "中", LOW: "低"}
    RANK = {HIGH: 3, MEDIUM: 2, LOW: 1}

    @classmethod
    def label(cls, value: str) -> str:
        return cls.LABELS_ZH.get(value, "?")


@dataclass
class RootCause:
    """一条根因结论。"""

    rule_id: str
    #: i18n key：一句话结论
    title_key: str
    #: i18n key：影响说明（"这会导致什么现象"）
    impact_key: str
    #: i18n key：建议怎么做
    advice_key: str
    confidence: str = Confidence.MEDIUM
    #: 命中的证据（人类可读，来自各检测项的具体值）
    evidence: list[str] = field(default_factory=list)
    #: 已排除的可能（"为什么不是别的原因"）——这是可信度的关键
    excluded: list[str] = field(default_factory=list)
    #: 直接可执行的修复动作
    action_ids: list[str] = field(default_factory=list)
    #: 涉及哪些检测项
    check_ids: list[str] = field(default_factory=list)
    #: 排序权重（越大越靠前），由规则自己给
    weight: int = 50

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "title_key": self.title_key,
            "impact_key": self.impact_key,
            "advice_key": self.advice_key,
            "confidence": self.confidence,
            "evidence": list(self.evidence),
            "excluded": list(self.excluded),
            "action_ids": list(self.action_ids),
            "check_ids": list(self.check_ids),
            "weight": self.weight,
        }


# --------------------------------------------------------------------------- #
# 规则
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Rule:
    """一条根因判定规则。

    `evaluate(results)` 返回 RootCause 或 None。None 表示本规则不成立。
    """

    rule_id: str
    #: 需要哪些检测项在场才评估（缺任一则跳过，不误判）
    requires: tuple[str, ...]
    evaluate: Callable[[dict[str, CheckResult]], RootCause | None]


def _by_id(results: list[CheckResult]) -> dict[str, CheckResult]:
    return {r.check_id: r for r in results}


def _sev(r: CheckResult | None) -> Severity:
    return r.severity if r is not None else Severity.SKIP


def _metric_value(r: CheckResult | None, contains: str) -> str:
    """从 metrics 里按名称模糊取一个值，用于证据展示。"""
    if r is None:
        return ""
    for m in r.metrics:
        if contains in m.name or contains in m.note:
            return m.value
    return ""


# ---- 规则 1：DNS 解析慢 ----------------------------------------------------
def _dns_upstream_severities(
    results: dict[str, CheckResult],
) -> tuple[Severity, Severity]:
    def observed(check_id: str) -> Severity:
        result = results.get(check_id)
        if result is None or result.failed:
            return Severity.SKIP
        if check_id == "connectivity" and result.severity in (Severity.OK, Severity.INFO):
            # Partial positive samples do not establish a healthy upstream
            # link for diagnosis.
            incomplete_tcp = result.evidence.get("tcp_budget_incomplete")
            if (type(incomplete_tcp) is int and incomplete_tcp > 0
                    or result.evidence.get("dns_budget_limited") is True):
                return Severity.SKIP
        return result.severity

    return observed("connectivity"), observed("gateway")


def _dns_upstream_is_healthy(severities: tuple[Severity, Severity]) -> bool:
    # INFO includes routers that ignore ICMP without other evidence of failure.
    return all(severity in (Severity.OK, Severity.INFO) for severity in severities)


def _has_ambiguous_ipv4_default_routes(results: dict[str, CheckResult]) -> bool:
    gateway = results.get("gateway")
    if gateway is None or gateway.failed:
        return False
    routes = gateway.evidence.get("default_routes")
    on_link = gateway.evidence.get("ipv4_on_link_count", 0)
    return (bool(isinstance(routes, list) and len(routes) > 1)
            or (type(on_link) is int and on_link > 0)
            or gateway.evidence.get("ipv4_unparsed_default") is True
            or gateway.evidence.get("ipv4_default_table_observed") is False)


def _verified_dhcp_renew_target(results: dict[str, CheckResult]) -> bool:
    """Do not use a stale or disagreeing result to recommend an adapter action."""
    scope = [results[key] for key in ("ip", "adapter") if key in results]
    if not scope or not any("adapter.renew_dhcp" in r.action_ids for r in scope):
        return False
    targets = set()
    for result in scope:
        primary = result.evidence.get("primary")
        if result.failed or not isinstance(primary, dict) or not can_suggest_ipv4_renew(primary):
            return False
        target = dhcp_target_identity(primary)
        if target is None:
            return False
        targets.add(target)
    return len(targets) == 1


def _verified_hosts_cleanup(results: dict[str, CheckResult]) -> bool:
    r = results.get("hosts")
    return bool(r is not None and not r.failed and isinstance(r.evidence, dict)
                and r.severity in (Severity.WARN, Severity.CRITICAL)
                and r.evidence.get("cleanup_eligible") is True
                and "hosts.clean_bad_lines" in r.action_ids)


def _verified_firewall_off(results: dict[str, CheckResult]) -> bool:
    """Only a current-format complete all-OFF observation may suggest enabling.

    A report is not authorization or proof of current policy; the repair
    action independently reads and validates current state before writing.
    Older reports lack the typed complete-snapshot evidence and fail closed.
    """
    r = results.get("firewall")
    if (r is None or r.failed or r.severity is not Severity.WARN
            or r.summary_key != "check.firewall.summary_all_off"
            or type(r.summary_args) is not dict
            or set(r.summary_args) != {"profiles_parts"}
            or type(r.summary_args.get("profiles_parts")) is not list
            or r.summary_args["profiles_parts"] != ["profile.domain", "profile.private", "profile.public"]
            or type(r.action_ids) is not list or "firewall.ensure_enabled" not in r.action_ids
            or type(r.evidence) is not dict):
        return False
    e = r.evidence
    if (type(e.get("returncode")) is not int or e["returncode"] != 0
            or type(e.get("unverified_profile_count")) is not int
            or e["unverified_profile_count"] != 0):
        return False
    try:
        states = validate_profile_map(e.get("confirmed_profile_states"))
    except ValueError:
        return False
    if any(value != "OFF" for value in states.values()):
        return False
    profiles = e.get("profiles")
    return (type(profiles) is dict and set(profiles) == set(states)
            and all(type(profiles[key]) is dict and "state_conflict" not in profiles[key]
                    and canonical_profile_state(profiles[key].get("state")) == states[key]
                    for key in states))


def suggested_repair_actions(report: DiagnosticReport) -> list[str]:
    """Aggregate report suggestions, not manually selected repair actions."""
    results = {result.check_id: result for result in report.results}
    allow_dhcp_renew = _verified_dhcp_renew_target(results)
    allow_hosts_cleanup = (sum(r.check_id == "hosts" for r in report.results) == 1
                           and _verified_hosts_cleanup(results))
    allow_firewall_enable = (sum(r.check_id == "firewall" for r in report.results) == 1
                             and _verified_firewall_off(results))
    seen: dict[str, None] = {}
    for result in report.problems():
        # Current or historical web samples cannot establish which DNS,
        # proxy or trust settings are intended; do not recommend repairs.
        if result.check_id == "web_timing":
            continue
        for action in result.action_ids:
            # Even a legacy report must not default-select a proxy change.
            # An endpoint result cannot establish the intended proxy or policy.
            if action in PROXY_PAUSED_IDS:
                continue
            # A path sample is not tied to the adapter that a persistent
            # MTU action would modify. Block legacy suggestions from any check.
            if action == "mtu.optimize" or action in STACK_RESET_IDS:
                continue
            # A DNS answer alone and a legacy report cannot establish safe
            # HOSTS line deletion; only the dedicated current snapshot can.
            if action == "hosts.clean_bad_lines" and (
                    result.check_id != "hosts" or not allow_hosts_cleanup):
                continue
            if action == "adapter.renew_dhcp" and (
                    not allow_dhcp_renew or result.check_id not in ("ip", "adapter") or result.failed):
                continue
            if action == "firewall.ensure_enabled" and (
                    not allow_firewall_enable or result.check_id != "firewall" or result.failed):
                continue
            # Even healthy public samples cannot establish that private/domain/VPN
            # names are safe with public DNS. Keep replacement explicitly manual,
            # including for a suggestion from another check or an older report.
            if action == "dns.set_public":
                continue
            # IP scope or an unrelated observation cannot establish whether
            # legacy LAN name resolution is needed. Retain the old action
            # only for deliberate compatibility callers, never suggestions.
            if action == "netbios.disable_public":
                continue
            seen.setdefault(action, None)
    return list(seen)


def _rule_dns_slow(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("dns_resolve")
    if r is None or r.failed or r.severity not in (Severity.WARN, Severity.CRITICAL):
        return None
    # 同时被屏蔽/劫持的解析结果不能当成"慢"来解释：那会把劫持问题吞进
    # explained，用户看到的是"DNS 慢"而不是"DNS 被改了"。
    # 查询预算不足时，已测均值不能代表完整样本。
    if r.evidence.get("hijacked") or r.evidence.get("dns_budget_incomplete"):
        return None
    # 无应答、被屏蔽或个别失败不能直接解释为慢解析。
    if "avg_ms" in r.evidence:
        avg = r.evidence["avg_ms"]
        if avg is None or avg <= r.evidence.get("thresholds", {}).get("normal", 150):
            return None
    # 只有 DNS 慢，而链路本身正常时，才是真正的 DNS 问题。
    # INFO 也要算"正常"：家用路由器普遍禁 ICMP，网关 ping 不通只给 INFO，
    # 那是环境限制而不是链路异常，据此把置信度降到 MEDIUM 属于误报。
    upstream = _dns_upstream_severities(results)
    link_sev, gw_sev = upstream
    upstream_bad = (link_sev in (Severity.WARN, Severity.CRITICAL)
                    or gw_sev in (Severity.WARN, Severity.CRITICAL))
    evidence = [r.summary]
    if r.detail:
        evidence.append(r.detail.splitlines()[0])
    if _dns_upstream_is_healthy(upstream) and _has_ambiguous_ipv4_default_routes(results):
        # 多个候选、直连或不明条目不能确认实际出口，因此保留原置信度限制。
        confidence = Confidence.MEDIUM
        excluded = []
        action_ids = []
    elif _dns_upstream_is_healthy(upstream):
        confidence = Confidence.HIGH
        excluded = ["链路与网关均正常，可排除物理链路问题"]
        # 链路正常也不能证明公共 DNS 符合内网、域或 VPN 的要求。
        action_ids = ["dns.flush_cache"]
    elif upstream_bad:
        confidence = Confidence.MEDIUM
        excluded = ["链路或网关同时存在异常，DNS 慢可能是其结果而非原因"]
        # 上游断网/丢包时不诱导用户改系统 DNS：那既解决不了问题，
        # 又会把用户的 DNS 配置改成与内网环境不符的公共地址。
        action_ids = []
    else:
        confidence = Confidence.MEDIUM
        excluded = ["链路或网关未完成检测，暂无法排除上游链路影响"]
        action_ids = ["dns.flush_cache"]
    return RootCause(
        rule_id="dns_slow",
        title_key="rootcause.dns_slow.title",
        impact_key="rootcause.dns_slow.impact",
        advice_key="rootcause.dns_slow.advice",
        confidence=confidence,
        evidence=evidence,
        excluded=excluded,
        action_ids=action_ids,
        check_ids=["dns_resolve"],
        weight=90,
    )


# ---- 规则 2：HOSTS 劫持 ----------------------------------------------------
def _rule_hosts_hijack(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("hosts")
    if r is None or r.severity is not Severity.CRITICAL or not r.evidence.get("hijacked"):
        return None
    eligible = _verified_hosts_cleanup(results)
    return RootCause(
        rule_id="hosts_hijack",
        title_key="rootcause.hosts_hijack.title",
        impact_key="rootcause.hosts_hijack.impact",
        advice_key="rootcause.hosts_hijack.advice" if eligible else "hosts.cleanup.review",
        confidence=Confidence.HIGH,
        evidence=[r.summary] + (r.advice[:2] if r.advice else []),
        excluded=["HOSTS 映射可能优先于 DNS，单改 DNS 未必解决"],
        action_ids=["hosts.clean_bad_lines"] if eligible else [],
        check_ids=["hosts"],
        weight=100,      # 安全问题优先级最高
    )


# ---- 规则 3：DNS 污染（多服务器结果不一致）--------------------------------
def _rule_dns_hijack(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("dns_hijack")
    if r is None or r.severity not in (Severity.WARN, Severity.CRITICAL):
        return None
    return RootCause(
        rule_id="dns_hijack",
        title_key="rootcause.dns_hijack.title",
        impact_key="rootcause.dns_hijack.impact",
        advice_key="rootcause.dns_hijack.advice",
        confidence=Confidence.HIGH if r.severity is Severity.CRITICAL else Confidence.MEDIUM,
        evidence=[r.summary] + (r.detail.splitlines()[:3] if r.detail else []),
        excluded=(["HOSTS 检测未发现异常"] if _sev(results.get("hosts")) is Severity.OK else []),
        action_ids=list(r.action_ids),
        check_ids=["dns_hijack"],
        weight=95,
    )


# ---- 规则 4：网关丢包 / 高延迟 ---------------------------------------------
def _rule_gateway_poor(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("gateway")
    if (r is None or r.severity not in (Severity.WARN, Severity.CRITICAL)
            or not r.evidence.get("poor_link")):
        return None
    return RootCause(
        rule_id="gateway_poor",
        title_key="rootcause.gateway_poor.title",
        impact_key="rootcause.gateway_poor.impact",
        advice_key="rootcause.gateway_poor.advice",
        confidence=Confidence.HIGH,
        evidence=[r.summary] + (r.advice[:2] if r.advice else []),
        excluded=["问题发生在到网关这一段，与 DNS、外网、代理无关"],
        action_ids=[],
        check_ids=["gateway"],
        weight=88,
    )


# ---- 规则 5：APIPA / DHCP 失败 ---------------------------------------------
def _rule_dhcp_failed(results: dict[str, CheckResult]) -> RootCause | None:
    ip = results.get("ip")
    adapter = results.get("adapter")
    affected: list[CheckResult] = []
    evidence: list[str] = []
    for r in (ip, adapter):
        if r is None or r.failed:
            continue
        for m in r.metrics:
            if m.name == "metric.ipv4" and str(m.value).startswith("169.254."):
                if r not in affected:
                    affected.append(r)
                evidence.append(f"{m.name}: {m.value}")
    if not affected:
        return None
    can_renew = (_verified_dhcp_renew_target(results)
                 and any("adapter.renew_dhcp" in r.action_ids for r in affected))
    return RootCause(
        rule_id="dhcp_failed" if can_renew else "ipv4_link_local",
        title_key="rootcause.dhcp_failed.title",
        impact_key="rootcause.dhcp_failed.impact",
        advice_key="check.ip.advice.apipa" if can_renew else "rootcause.dhcp_failed.advice",
        confidence=Confidence.HIGH,
        evidence=evidence[:3],
        excluded=[],
        action_ids=["adapter.renew_dhcp"] if can_renew else [],
        check_ids=[r.check_id for r in affected],
        weight=98,
    )


# Legacy compatibility: the previous single-target MTU heuristic is
# not a causal rule and is no longer registered for report analysis.
def _rule_mtu_mismatch(results: dict[str, CheckResult]) -> RootCause | None:
    return None


# ---- 规则 7：残留代理 ------------------------------------------------------
def _rule_proxy_residual(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("proxy")
    if (r is None or r.failed or r.severity not in (Severity.WARN, Severity.CRITICAL)
            or not isinstance(r.evidence, dict)):
        return None
    evidence = r.evidence
    enabled = evidence.get("proxy_enable")
    if not (enabled is True or type(enabled) is int and enabled == 1):
        return None
    dead = evidence.get("local_dead")
    observed_failure = (
        isinstance(dead, list) and bool(dead)
        and all(isinstance(row, (list, tuple)) and len(row) == 2
                and is_numeric_loopback_endpoint(*row) for row in dead)
    )
    empty = evidence.get("proxy_server") == "" and evidence.get("auto_config_url") == ""
    if not observed_failure and not empty:
        return None
    observed = []
    if observed_failure:
        endpoints = t("sep.list").join(f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
                                       for host, port in dead)
        observed.append(t("check.proxy.problem.dead", addrs=endpoints))
    if empty:
        observed.append(t("check.proxy.problem.empty"))
    return RootCause(
        rule_id="proxy_residual",
        title_key="rootcause.proxy_residual.title",
        impact_key="rootcause.proxy_residual.impact",
        advice_key="rootcause.proxy_residual.advice",
        confidence=Confidence.MEDIUM,
        # Rebuild observed facts instead of repeating legacy summary claims.
        evidence=observed,
        excluded=[],
        action_ids=[],
        check_ids=["proxy"],
        weight=92,
    )


# ---- 规则 8：防火墙全关（安全但不影响上网）--------------------------------
def _rule_firewall_off(results: dict[str, CheckResult]) -> RootCause | None:
    if not _verified_firewall_off(results):
        return None
    r = results["firewall"]
    return RootCause(
        rule_id="firewall_off",
        title_key="rootcause.firewall_off.title",
        impact_key="rootcause.firewall_off.impact",
        advice_key="rootcause.firewall_off.advice",
        confidence=Confidence.HIGH,  # confidence in the reported profile state only
        evidence=[r.summary],
        excluded=[],
        action_ids=["firewall.ensure_enabled"],
        check_ids=["firewall"],
        weight=60,  # Security observation; not an explanation of traffic failure.
    )

# ---- 规则 9：缓冲膨胀（游戏/语音卡顿）-------------------------------------
def _rule_bufferbloat(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("bufferbloat")
    if r is None or r.severity not in (Severity.WARN, Severity.CRITICAL):
        return None
    return RootCause(
        rule_id="bufferbloat",
        title_key="rootcause.bufferbloat.title",
        impact_key="rootcause.bufferbloat.impact",
        advice_key="rootcause.bufferbloat.advice",
        confidence=Confidence.MEDIUM,
        evidence=[r.summary] + (r.metrics[:2] and [f"{m.name}: {m.value}" for m in r.metrics[:2]] or []),
        excluded=[],
        action_ids=[],
        check_ids=["bufferbloat"],
        weight=75,
    )


# ---- 规则 10：网页分层断层 ------------------------------------------------
def _rule_web_break(results: dict[str, CheckResult]) -> RootCause | None:
    r = results.get("web_timing")
    if r is None or r.failed or r.severity not in (Severity.WARN, Severity.CRITICAL):
        return None
    return RootCause(
        rule_id="web_break",
        title_key="rootcause.web_break.title",
        impact_key="rootcause.web_break.impact",
        advice_key="rootcause.web_break.advice",
        confidence=Confidence.MEDIUM,
        evidence=[r.summary] + (r.detail.splitlines()[:3] if r.detail else []),
        excluded=[],
        action_ids=[],
        check_ids=["web_timing"],
        weight=85,
    )


RULES: tuple[Rule, ...] = (
    Rule("dhcp_failed", ("ip", "adapter"), _rule_dhcp_failed),
    Rule("hosts_hijack", ("hosts",), _rule_hosts_hijack),
    Rule("dns_hijack", ("dns_hijack", "hosts"), _rule_dns_hijack),
    Rule("proxy_residual", ("proxy",), _rule_proxy_residual),
    Rule("gateway_poor", ("gateway",), _rule_gateway_poor),
    Rule("dns_slow", ("dns_resolve", "connectivity", "gateway"), _rule_dns_slow),
    Rule("web_break", ("web_timing",), _rule_web_break),
    Rule("bufferbloat", ("bufferbloat",), _rule_bufferbloat),
    Rule("firewall_off", ("firewall",), _rule_firewall_off),
)


# --------------------------------------------------------------------------- #
# 分析入口
# --------------------------------------------------------------------------- #
@dataclass
class Analysis:
    """一次根因分析的产出。"""

    root_causes: list[RootCause] = field(default_factory=list)
    #: 已被规则消费掉的检测项（剩下的异常项属于"孤立异常"）
    explained: set[str] = field(default_factory=set)
    #: 没有归入任何根因的异常检测项（仍要展示，但不臆测原因）
    unexplained: list[CheckResult] = field(default_factory=list)
    hosts_cleanup_eligible: bool = False
    firewall_enable_eligible: bool = False

    def actions(self) -> list[str]:
        """汇总所有根因建议的动作，去重保序。"""
        seen: list[str] = []
        for rc in self.root_causes:
            if rc.rule_id == "web_break":
                continue
            for a in rc.action_ids:
                if (a not in ("mtu.optimize", "dns.set_public", "netbios.disable_public") and a not in STACK_RESET_IDS and a not in PROXY_PAUSED_IDS and a not in seen
                        and (a != "hosts.clean_bad_lines" or (self.hosts_cleanup_eligible is True
                             and rc.rule_id == "hosts_hijack"))
                        and (a != "firewall.ensure_enabled" or (self.firewall_enable_eligible is True
                             and rc.rule_id == "firewall_off"))):
                    seen.append(a)
        return seen

    def to_dict(self) -> dict:
        return {
            "root_causes": [
                {**rc.to_dict(), "action_ids": [aid for aid in rc.action_ids
                                                if aid != "netbios.disable_public" and aid not in STACK_RESET_IDS and aid not in PROXY_PAUSED_IDS
                                                and (aid != "firewall.ensure_enabled"
                                                     or (self.firewall_enable_eligible is True
                                                         and rc.rule_id == "firewall_off"))]}
                for rc in self.root_causes
            ],
            "explained": sorted(self.explained),
            "unexplained": [
                {"check_id": r.check_id, "severity": r.severity.value,
                 "summary": r.summary}
                for r in self.unexplained
            ],
        }


def analyze(results: list[CheckResult]) -> Analysis:
    """对一次体检结果做根因分析。

    规则按定义顺序评估；同一检测项可被多条规则引用（例如 hosts 同时
    服务于 hosts_hijack 与 dns_hijack 的排除证据），但"已解释"只记一次。
    """
    idx = _by_id(results)
    hosts_cleanup_eligible = (sum(r.check_id == "hosts" for r in results) == 1
                              and _verified_hosts_cleanup(idx))
    firewall_enable_eligible = (sum(r.check_id == "firewall" for r in results) == 1
                                and _verified_firewall_off(idx))
    causes: list[RootCause] = []
    explained: set[str] = set()

    for rule in RULES:
        if not all(k in idx for k in rule.requires):
            continue
        if rule.rule_id == "firewall_off" and not firewall_enable_eligible:
            continue
        try:
            rc = rule.evaluate(idx)
        except (KeyError, TypeError, ValueError, AttributeError):
            # 规则是纯函数，异常说明规则本身写错了；跳过它而不是让整轮分析失败
            continue
        if rc is None:
            continue
        # Legacy results can carry arbitrary stale action IDs even in other
        # rules. Do not offer this persistent setting change through analysis.
        rc.action_ids = [aid for aid in rc.action_ids
                         if aid not in ("mtu.optimize", "dns.set_public", "netbios.disable_public") and aid not in STACK_RESET_IDS and aid not in PROXY_PAUSED_IDS
                         and (aid != "hosts.clean_bad_lines" or (hosts_cleanup_eligible
                              and rc.rule_id == "hosts_hijack"))
                         and (aid != "firewall.ensure_enabled"
                              or (firewall_enable_eligible and rc.rule_id == "firewall_off"))]
        causes.append(rc)
        explained.update(k for k in rc.check_ids if k in idx and
                         idx[k].severity in (Severity.WARN, Severity.CRITICAL))

    # 按权重排序；同权重时高置信度优先
    causes.sort(key=lambda c: (c.weight, Confidence.RANK.get(c.confidence, 0)),
                reverse=True)

    unexplained = [
        r for r in results
        if r.severity in (Severity.WARN, Severity.CRITICAL)
        and r.check_id not in explained
    ]
    return Analysis(root_causes=causes, explained=explained, unexplained=unexplained,
                    hosts_cleanup_eligible=hosts_cleanup_eligible,
                    firewall_enable_eligible=firewall_enable_eligible)


def health_score(results: list[CheckResult], *, exempt: set[str] | None = None) -> int:
    """与 UI 和报告共用 DiagnosticReport.score，允许调用方显式豁免某项。"""
    graded = [r for r in results if not exempt or r.check_id not in exempt]
    return DiagnosticReport(results=graded).score


def grade(score: int) -> str:
    """A/B/C/D/F 等级。比单纯分数更易理解。"""
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


__all__ = [
    "Confidence", "RootCause", "Rule", "RULES", "Analysis",
    "analyze", "health_score", "grade", "suggested_repair_actions",
]
