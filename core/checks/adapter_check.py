"""检测单元：网络适配器状态。

判断“本机是否有一块真正在承载上网流量的网卡”，并暴露链路速率、
虚拟网卡占比等事实。所有结论必须能由 evidence 里的原始数据复现。

i18n 约定：`title` / `category` / `Metric.name` 存 key（UI 与报告渲染时翻译），
含动态数据的 summary / detail / note 在检测时用 t(key, **fmt) 渲染。
"""
from __future__ import annotations

import re
from decimal import Decimal

from ..context import DiagnosticContext
from ..i18n import t
from ..dhcp_suggestions import qualify_dhcp_renew
from ..models import CheckResult, Metric, Severity
from ._secondary_ipv4 import secondary_ipv4_metrics
from ._primary_ipv4_state import nonpreferred, state_metric


class AdapterCheck:
    check_id = "adapter"
    title = "check.adapter.title"
    category = "check.adapter.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        adapters = ctx.adapters
        status_reader = getattr(ctx, "windows_connectivity_status", None)
        status = status_reader() if status_reader is not None else "unknown"
        metrics: list[Metric] = [Metric(
            "metric.windows_connectivity",
            t("check.adapter.windows_connectivity." + status),
            t("check.adapter.windows_connectivity.note"),
        )]
        if not adapters:
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.CRITICAL,
                summary=t("check.adapter.summary_none"),
                summary_key="check.adapter.summary_none",
                detail=t("check.adapter.detail_none"),
                advice=[t("check.adapter.advice.device_manager")],
                metrics=metrics,
                evidence={"adapters": []},
            )

        up = [a for a in adapters if a.up]
        physical_up = [a for a in up if not a.is_virtual]
        primary = ctx.primary
        can_renew = qualify_dhcp_renew(primary, adapters)

        severity = Severity.OK
        problems: list[str] = []
        advice: list[str] = []

        if not up:
            severity = Severity.CRITICAL
            problems.append(t("check.adapter.problem.all_down"))
            advice.append(t("check.adapter.advice.check_cable"))
        elif not physical_up:
            severity = Severity.WARN
            problems.append(t("check.adapter.problem.virtual_only"))
            advice.append(t("check.adapter.advice.physical_disabled"))
        elif primary is None:
            severity = Severity.WARN
            problems.append(t("check.adapter.problem.no_ipv4"))

        # 链路速率过低提示（仅提示，不是错误：百兆网络本身正常）
        if primary and primary.link_speed:
            metrics.append(Metric("metric.link_speed", primary.link_speed, primary.name,
                                  ok=_speed_ok(primary.link_speed)))

        metrics.append(Metric(
            "metric.adapter_count", str(len(adapters)),
            t("check.adapter.note.adapter_count", up=len(up),
              virtual=sum(1 for a in adapters if a.is_virtual))))
        if primary:
            metrics.append(Metric("metric.primary_adapter", primary.name, primary.description))
            metrics.append(Metric("metric.ipv4",
                                  f"{primary.primary_ipv4}/{primary.prefix_len}"
                                  if primary.ipv4 else t("common.none"),
                                  ok=(None if primary.ipv4 and nonpreferred(primary) else bool(primary.ipv4))))
            observed_state=state_metric(primary)
            if observed_state is not None:
                metrics.append(observed_state)
            metrics.append(Metric("metric.gateway", primary.gateway or t("common.none"),
                                  ok=bool(primary.gateway)))
            if primary.primary_ipv4.startswith("169.254."):
                severity = Severity.CRITICAL
                problems.append(t("check.adapter.problem.apipa", ip=primary.primary_ipv4))
                advice.append(t("check.adapter.advice.apipa" if can_renew else "rootcause.dhcp_failed.advice"))

        secondary_rows, secondary_count = secondary_ipv4_metrics(adapters, primary)
        metrics.extend(secondary_rows)
        ok_key, ok_args = ("check.secondary_ipv4.summary", {"n": secondary_count}) if secondary_count else (
            "check.adapter.summary_ok", {})
        detail_lines = [
            t("check.adapter.detail.line",
              name=a.name,
              status=a.status,
              ip=a.primary_ipv4 or t("value.no_ip"),
              virtual=t("check.adapter.detail.virtual") if a.is_virtual else "")
            for a in adapters[:12]
        ]
        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            # 问题态文案由多条具体事实拼接而成，不含固定模板，
            # 因此仅在正常态挂 key（切换语言时正常结论会跟随，问题详情保持原文）。
            summary_key=ok_key if not problems else "",
            summary_args=ok_args if not problems else {},
            summary=t("sep.summary").join(problems) if problems else t(ok_key, **ok_args),
            detail="\n".join(detail_lines),
            metrics=metrics,
            advice=advice,
            action_ids=(["adapter.renew_dhcp"]
                        if can_renew and primary and primary.primary_ipv4.startswith("169.254.") else []),
            evidence={"adapters": [a.to_dict() for a in adapters],
                      "primary": ({**primary.to_dict(), "dhcp_renew_qualified": can_renew}
                                  if primary else None)},
        )


# 同一 100 Mbps 门槛按各单位表示；不把位与字节混用，也不猜测逗号含义。
_MIN_RATE_FOR_UNIT = {
    "bps": 100_000_000, "kbps": 100_000, "mbps": 100,
    "gbps": Decimal("0.1"), "tbps": Decimal("0.0001"),
}
_LINK_RATE = re.compile(r"([0-9]{1,20}(?:\.[0-9]{1,20})?)\s*([kKmMgGtT]?bps)")


def _speed_ok(speed: str) -> bool | None:
    """按十进制链路速率标记指标，无法识别时不显示通过或失败。"""
    rate = _LINK_RATE.fullmatch(speed.strip())
    if rate is None:
        return None
    value, unit = rate.groups()
    return Decimal(value) >= _MIN_RATE_FOR_UNIT[unit.lower()]


__all__ = ["AdapterCheck"]
