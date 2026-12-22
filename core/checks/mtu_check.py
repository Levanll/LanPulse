"""检测单元：MTU 与分片。

所选网卡的配置值与单个目标的 IPv4 DF ping 成功包大小分别是不同观测。
后者可能经过隧道、VPN 或其他路由，并不证明所选网卡配置错误。
保留原有探测目标、二分、等待时间和次数预算；只解释观测，不自动建议修改持久 MTU。
"""
from __future__ import annotations

import time

from ..context import DiagnosticContext
from ..i18n import t
from ..models import CheckResult, Metric, Severity
from . import _netprobe

# 以太网标准 MTU 1500 → ICMP payload 1472（减去 20 字节 IP 头 + 8 字节 ICMP 头）。
IP_ICMP_OVERHEAD = 28
# PPPoE / 部分 VPN 的实际 MTU 常见 1492 / 1480 / 1420，都在这个探测区间内。
PROBE_MIN_PAYLOAD = 1280 - IP_ICMP_OVERHEAD
PROBE_MAX_PAYLOAD = 1472
# 小包用于寻找返回可用 ICMP 响应的测试目标，不代表一般联网可达性。
REACH_PAYLOAD = 64
MAX_PROBES = 10
TOTAL_BUDGET = 8.0
# 仅用于区分明显差值与接近的样本，不是故障阈值或 MTU 修复依据。
PMTU_GAP_THRESHOLD = 20

# 保留独立调用的默认目标，体检使用当前区域剖面。
PROBE_TARGETS = ("223.5.5.5", "8.8.8.8")


class MtuCheck:
    check_id = "mtu"
    title = "check.mtu.title"
    category = "check.mtu.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        primary = ctx.primary
        metrics: list[Metric] = []
        advice: list[str] = []
        severity = Severity.OK

        configured = primary.mtu if primary and primary.mtu else 0
        mtu_source = (t("value.mtu_source_adapter", name=primary.name) if configured
                      else t("value.not_from_adapter"))
        if not configured:
            configured, mtu_source = _mtu_from_netsh(ctx, primary.name if primary else "")

        metrics.append(Metric("metric.configured_mtu",
                              str(configured) if configured else t("common.unknown"),
                              mtu_source, ok=None))

        if not ctx.allow_probe:
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.SKIP,
                summary=t("check.mtu.summary_skipped"),
                summary_key="check.mtu.summary_skipped",
                metrics=metrics,
                evidence={"configured_mtu": configured, "measured_mtu": None,
                          "target": "", "attempts": 0, "probe_disabled": True},
            )

        # ---- 实测 ----
        profile = ctx.profile
        # 空串会变成"往空目标发包"，_probe_path_mtu 会把它当成一个必然失败的
        # 目标白白耗掉一次可达性确认；先剔掉再按顺序去重取前两个。
        targets = tuple(dict.fromkeys(
            ip for ip in (profile.mtu_target, *(ip for ip, _ in profile.ping_targets)) if ip
        ))[:2]
        measured, target, attempts, skip_reason = _probe_path_mtu(targets)
        # 1500 是探测上限。巨帧接口通过此上限，只能证明至少为 1500。
        if measured == PROBE_MAX_PAYLOAD + IP_ICMP_OVERHEAD and configured > measured:
            measured, skip_reason = None, t("check.mtu.skip.ceiling")
        metrics.append(Metric("metric.measured_mtu",
                              str(measured) if measured else t("status.not_measured"),
                              t("check.mtu.note.probe_target", target=target or t("common.none")),
                              ok=None))
        metrics.append(Metric("metric.probe_target", target or t("common.none"),
                              t("check.mtu.note.target_unused")))
        metrics.append(Metric("metric.probe_attempts", str(attempts),
                              t("check.mtu.note.attempts", n=MAX_PROBES,
                                sec=f"{TOTAL_BUDGET:.0f}")))
        if measured is None:
            # 测不出来 = 没有证据，绝不能推断「MTU 有问题」。
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.INFO,
                summary=t("check.mtu.summary_not_measured", reason=skip_reason,
                          value=configured or t("common.unknown")),
                detail=t("check.mtu.detail_not_measured", reason=skip_reason,
                         value=configured or t("common.unknown")),
                metrics=metrics,
                advice=[t("check.mtu.advice.probe")],
                action_ids=[],
                evidence={"configured_mtu": configured, "measured_mtu": None,
                          "attempts": attempts, "target": target,
                          "skip_reason": skip_reason},
            )

        if configured:
            gap = configured - measured
            metrics.append(Metric(
                "metric.mtu_gap", t("value.bytes_signed", n=gap),
                t("check.mtu.note.gap", n=PMTU_GAP_THRESHOLD),
                ok=None))
            if gap >= PMTU_GAP_THRESHOLD:
                severity = Severity.INFO
                summary_key = "check.mtu.problem.cfg_gt_pmtu"
                mtu_args = {"cfg": configured, "pmtu": measured, "gap": gap}
                advice.append(t("check.mtu.advice.optimize"))
            elif gap <= -PMTU_GAP_THRESHOLD:
                severity = Severity.INFO
                summary_key = "check.mtu.problem.cfg_lt_pmtu"
                mtu_args = {"cfg": configured, "pmtu": measured}
                advice.append(t("check.mtu.advice.raise"))
            else:
                summary_key = "check.mtu.summary_ok"
                mtu_args = {"cfg": configured, "pmtu": measured, "gap": gap,
                            "tol": PMTU_GAP_THRESHOLD}
        else:
            severity = Severity.INFO
            summary_key = "check.mtu.problem.no_cfg"
            mtu_args = {"pmtu": measured}
            advice.append(t("check.mtu.advice.probe"))

        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            summary=t(summary_key, **mtu_args),
            summary_key=summary_key,
            summary_args=mtu_args,
            detail=t("check.mtu.detail.ok", target=target, n=attempts,
                     payload=measured - IP_ICMP_OVERHEAD,
                     overhead=IP_ICMP_OVERHEAD, mtu=measured),
            metrics=metrics,
            advice=advice,
            action_ids=[],
            evidence={"configured_mtu": configured, "measured_mtu": measured,
                      "target": target, "attempts": attempts,
                      "payload": measured - IP_ICMP_OVERHEAD},
        )


def _probe_path_mtu(targets: tuple[str, ...] = PROBE_TARGETS) -> tuple[int | None, str, int, str]:
    """最多两次可达性确认，加上覆盖 221 个候选 MTU 的八次二分。"""
    deadline = time.perf_counter() + TOTAL_BUDGET
    attempts = 0
    #: Keep timeout distinct from an explicit fragmentation-needed response;
    #: it is inconclusive, not proof of a PMTU black hole.
    last_reason = "no_icmp"

    def probe(ip: str, payload: int) -> bool | None:
        nonlocal attempts, last_reason
        remaining = deadline - time.perf_counter()
        if remaining <= 0 or attempts >= MAX_PROBES:
            last_reason = "budget"
            return None
        attempts += 1
        stats = _netprobe.ping(ip, count=1, wait_ms=900, payload=payload,
                               df=True, timeout=min(2.0, remaining))
        if time.perf_counter() >= deadline:
            last_reason = "budget"
            return None
        if stats.frag_blocked:
            return False  # Windows 可能把分片差错报文也算作已接收
        if stats.ok and not stats.unreachable:
            return True
        last_reason = "large_timeout" if stats.timed_out else "no_icmp"
        return None

    for target in targets:
        if probe(target, REACH_PAYLOAD):
            break
    else:
        return None, "", attempts, t("check.mtu.skip.no_target")

    low, high = PROBE_MIN_PAYLOAD - 1, PROBE_MAX_PAYLOAD + 1
    while high - low > 1:
        mid = (low + high) // 2
        passed = probe(target, mid)
        if passed is None:
            return None, target, attempts, _skip_reason(last_reason, attempts, deadline, target)
        if passed:
            low = mid
        else:
            high = mid
    if low < PROBE_MIN_PAYLOAD:
        return None, target, attempts, t("check.mtu.skip.too_small", n=PROBE_MIN_PAYLOAD)
    return low + IP_ICMP_OVERHEAD, target, attempts, ""


def _skip_reason(last_reason: str, attempts: int, deadline: float, target: str) -> str:
    """把「这次探测为什么没有结论」翻译成给人看的原因。

    预算耗尽优先于具体现象：已经没时间了，就不该再说"目标不回 ICMP"，
    那会让用户以为是对方禁 ping，而实际是本地探测预算用完了。
    """
    if last_reason == "budget" or attempts >= MAX_PROBES or time.perf_counter() >= deadline:
        return t("check.mtu.skip.budget")
    if last_reason == "large_timeout":
        return t("check.mtu.skip.large_timeout")
    return t("check.mtu.skip.no_icmp", ip=target)


def _mtu_from_netsh(ctx: DiagnosticContext, iface: str) -> tuple[int, str]:
    """列顺序为 MTU、状态、接收字节、发送字节、接口全名。"""
    if not iface:
        return 0, t("value.not_read")
    rc, out = ctx.cmd(("netsh", "interface", "ipv4", "show", "subinterfaces"), timeout=15)
    if rc == 0:
        for line in out.splitlines():
            fields = line.strip().split(None, 4)
            if len(fields) != 5 or fields[-1].casefold() != iface.casefold():
                continue
            # 前四列是纯数字列（MTU / 状态 / 收发字节）。只校验第一列会把
            # 「1500 x 1 2 网卡名」这类脏行也当成合法数据。
            # 上限放宽到 65535：9014 巨帧网卡是真实存在的配置。
            if (all(f.isdecimal() for f in fields[:4])
                    and 500 <= int(fields[0]) <= 65535):
                return int(fields[0]), t("value.netsh_subifaces")
    return 0, t("value.not_read")


__all__ = ["MtuCheck", "PROBE_TARGETS"]
