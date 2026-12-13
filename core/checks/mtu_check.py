"""检测单元：MTU 与分片。

配置 MTU 与实际路径 MTU 不一致会形成「PMTU 黑洞」：小包（DNS、ping、握手）正常，
一旦传大文件或开 TLS 大包就被静默丢弃，表现为「网页能开一半、下载卡死、SSH 卡住」。

这里用 ping 的 DF（不分片）标志做二分探测，实测路径上能通过的最大 payload，
再加上 28 字节 IP+ICMP 头得到路径 MTU。全部探测有硬预算：单次等待回复最多 0.9 秒、总共 8 秒、
最多 10 次试探；对方禁 ICMP 或没有外网时直接跳过实测，只报告配置值，
绝不因为「测不出来」就判定网络有问题。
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
# 确认目标是否回 ICMP 用的小包：远小于任何链路 MTU，只要目标可达必能通过。
REACH_PAYLOAD = 64
MAX_PROBES = 10
TOTAL_BUDGET = 8.0
# 实测值比配置值小 20 字节以上才算「有黑洞风险」；更小的差异落在 MSS 协商能兜住的范围内。
# 超时不等于需要分片。没有明确边界时不提供修改建议。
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
        problems: list[str] = []
        advice: list[str] = []
        actions: list[str] = []
        severity = Severity.OK

        configured = primary.mtu if primary and primary.mtu else 0
        mtu_source = (t("value.mtu_source_adapter", name=primary.name) if configured
                      else t("value.not_from_adapter"))
        if not configured:
            configured, mtu_source = _mtu_from_netsh(ctx, primary.name if primary else "")

        metrics.append(Metric("metric.configured_mtu",
                              str(configured) if configured else t("common.unknown"),
                              mtu_source, ok=bool(configured) if configured else None))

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
                              ok=True if measured else None))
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
                ok=abs(gap) < PMTU_GAP_THRESHOLD))
            if gap >= PMTU_GAP_THRESHOLD:
                severity = Severity.WARN
                problems.append(t("check.mtu.problem.cfg_gt_pmtu",
                                  cfg=configured, pmtu=measured, gap=gap))
                advice.append(t("check.mtu.advice.optimize"))
                # 只有"配置值确实读自主网卡、且主网卡不是虚拟/隧道网卡"时才能
                # 建议改 MTU：primary.mtu 为 0（值来自 netsh 兜底）时动作拿不到
                # 可回滚的原值，虚拟网卡的 MTU 由隧道协议决定且回滚层拒绝恢复。
                # 这两种情况下挂 mtu.optimize 只会得到一条注定失败的修复项。
                if primary is not None and not primary.is_virtual and primary.mtu:
                    actions.append("mtu.optimize")
            elif gap <= -PMTU_GAP_THRESHOLD:
                severity = Severity.INFO
                problems.append(t("check.mtu.problem.cfg_lt_pmtu",
                                  cfg=configured, pmtu=measured))
                advice.append(t("check.mtu.advice.raise"))
        else:
            severity = Severity.INFO
            problems.append(t("check.mtu.problem.no_cfg", pmtu=measured))

        # 结论文案：有问题时拼接，正常时用带实测值的模板。
        if problems:
            summary = t("sep.summary").join(problems)
            summary_key = ""
            mtu_args = {}
        else:
            mtu_args = {
                "cfg": configured,
                "pmtu": measured,
                "gap": measured - configured,
                "tol": PMTU_GAP_THRESHOLD,
            }
            summary = t("check.mtu.summary_ok", **mtu_args)
            summary_key = "check.mtu.summary_ok"

        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            # 记录 key 供渲染层在切换语言后重新翻译；
            # 有 problems 时文案是拼接的，无法用单一 key，保持已翻译文本。
            summary=summary,
            summary_key=summary_key,
            summary_args=mtu_args,
            detail=t("check.mtu.detail.ok", target=target, n=attempts,
                     payload=measured - IP_ICMP_OVERHEAD,
                     overhead=IP_ICMP_OVERHEAD, mtu=measured),
            metrics=metrics,
            advice=advice,
            action_ids=_unique(actions),
            evidence={"configured_mtu": configured, "measured_mtu": measured,
                      "target": target, "attempts": attempts,
                      "payload": measured - IP_ICMP_OVERHEAD},
        )


def _probe_path_mtu(targets: tuple[str, ...] = PROBE_TARGETS) -> tuple[int | None, str, int, str]:
    """最多两次可达性确认，加上覆盖 221 个候选 MTU 的八次二分。"""
    deadline = time.perf_counter() + TOTAL_BUDGET
    attempts = 0
    #: 最近一次无结论的探测属于哪种情况。区分它是必要的：小包已通、大包超时
    #: 说明链路在静默丢弃大包（PMTU 黑洞的典型特征），而"目标压根不回 ICMP"
    #: 只是环境限制。两者混成一句「无 ICMP 响应」会把前者的线索抹掉。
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


def _unique(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


__all__ = ["MtuCheck", "PROBE_TARGETS"]
