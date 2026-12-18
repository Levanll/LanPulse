"""检测单元：默认网关与路由表。

只读地解析 `route print -4`，区分网关、直连与未确认的默认路由。
启用探测时，仅对可用的 IPv4 网关测量 RTT。

关于 ping 网关失败：大量家用路由器与安全网关默认禁 ICMP，ping 不通不代表链路坏。
因此网关 ping 失败只给 INFO，绝不给 WARN——把「路由器不回 ping」误报成故障，
是这类工具最容易被骂的地方。
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Any

from ..context import DiagnosticContext
from ..i18n import t
from ..models import CheckResult, Metric, Severity
from . import _netprobe

# 网关 RTT 分级：有线内网通常 <2ms，Wi-Fi 5~20ms，>100ms 说明无线链路或网关有异常。
GW_RTT_GOOD_MS = 10.0
GW_RTT_SLOW_MS = 100.0
# 单条默认路由的 metric 越大越不优先；>100 说明存在更优先的其它出口。
ROUTE_METRIC_HIGH = 100

_DEFAULT_DEST = "0.0.0.0"
_ON_LINK_NAMES = frozenset(("on-link", "在链路上"))
_PERSISTENT_HEADINGS = frozenset(("persistent routes", "永久路由", "永久性路由", "持久路由"))


# Read only the local active table. Filter after the query so a host simply
# having no IPv6 default route is distinguishable from collection failure.
_IPV6_DEFAULT_ROUTES_PS = """
& {
  try {
    $rows = @(Get-NetRoute -AddressFamily IPv6 -PolicyStore ActiveStore -ErrorAction Stop |
      Where-Object { $_.DestinationPrefix -eq '::/0' } |
      Select-Object InterfaceIndex, InterfaceAlias, NextHop, RouteMetric)
    [pscustomobject]@{ observed = $true; rows = $rows }
  } catch {
    [pscustomobject]@{ observed = $false; rows = @() }
  }
}
""".strip()
_IPV6_ROUTE_TIMEOUT = 8.0


def _ipv6_route_evidence(data: Any) -> dict:
    unavailable = {"status": "unavailable", "rows": []}
    if not isinstance(data, dict) or data.get("observed") is not True:
        return unavailable
    raw_rows = data.get("rows")
    if isinstance(raw_rows, dict):
        raw_rows = [raw_rows]
    if not isinstance(raw_rows, list):
        return unavailable
    rows = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            return unavailable
        index, metric = raw.get("InterfaceIndex"), raw.get("RouteMetric")
        if type(index) is not int or index <= 0 or type(metric) is not int or metric < 0:
            return unavailable
        hop = raw.get("NextHop")
        if not isinstance(hop, str):
            return unavailable
        try:
            address = ipaddress.IPv6Address(hop)
        except ValueError:
            return unavailable
        alias = raw.get("InterfaceAlias")
        # Avoid exporting raw IPv6 next-hop addresses, which may describe VPNs.
        hop_kind = ("on_link" if address.is_unspecified
                    else "link_local" if address.is_link_local else "gateway")
        rows.append({
            "interface_index": index,
            "interface": alias if isinstance(alias, str) and alias else f"#{index}",
            "route_metric": metric,
            "next_hop_kind": hop_kind,
        })
    return {"status": "observed", "rows": rows}


def _observe_ipv6_default_routes(ctx: DiagnosticContext) -> dict:
    # Local passive reading is independent of the active network probe switch.
    try:
        data = ctx.ps_json("gateway_ipv6_default_routes", _IPV6_DEFAULT_ROUTES_PS,
                           timeout=_IPV6_ROUTE_TIMEOUT)
    except (RuntimeError, OSError):
        data = None
    return _ipv6_route_evidence(data)


def _ipv6_route_metric(observation: dict) -> Metric:
    rows = observation["rows"]
    if observation["status"] != "observed":
        return Metric("metric.ipv6_default_routes", t("status.not_run"),
                      t("check.gateway.note.ipv6_unavailable"), ok=None)
    detail = t("sep.list").join(
        t("check.gateway.note.ipv6_candidate", interface=row["interface"],
          metric=row["route_metric"], kind=t("check.gateway.ipv6_kind." + row["next_hop_kind"]))
        for row in rows[:4]
    )
    note = t("check.gateway.note.ipv6_observation")
    return Metric("metric.ipv6_default_routes", str(len(rows)),
                  f"{note} {detail}" if detail else note, ok=None)


class GatewayCheck:
    check_id = "gateway"
    title = "check.gateway.title"
    category = "check.gateway.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        primary = ctx.primary
        metrics: list[Metric] = []
        problems: list[str] = []
        advice: list[str] = []
        severity = Severity.OK

        ipv6_routes = _observe_ipv6_default_routes(ctx)
        rc, out = ctx.cmd(("route", "print", "-4"), timeout=15)
        ipv4 = _inspect_ipv4_routes(out) if rc == 0 else _IPv4Routes()
        routes = ipv4.gateways
        metrics.append(Metric(
            "metric.route_count",
            str(len(routes) + ipv4.on_link) if ipv4.observed and not ipv4.unparsed_default else "?",
            t("check.gateway.note.route_count") if ipv4.observed and not ipv4.unparsed_default
            else t("check.gateway.note.route_count_fail") if rc != 0
            else t("check.gateway.summary_ipv4_unknown"),
            ok=(True if routes and not ipv4.unparsed_default else False if ipv4.absent else None)))
        if ipv4.on_link:
            metrics.append(Metric("metric.ipv4_on_link_routes", str(ipv4.on_link),
                                  t("check.gateway.summary_ipv4_on_link"), ok=None))
        metrics.append(_ipv6_route_metric(ipv6_routes))

        if primary is not None:
            metrics.append(Metric("metric.adapter_gateway",
                                  primary.gateway or t("common.none"),
                                  primary.name, ok=bool(primary.gateway)))

        if rc != 0:
            severity = Severity.SKIP
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=severity,
                summary=t("check.gateway.summary_skip"),
                summary_key="check.gateway.summary_skip",
                detail=t("check.gateway.detail_skip", rc=rc, out=out[:300]),
                metrics=metrics,
                evidence={"route_print_rc": rc, "route_print": out[:2000],
                          "ipv6_default_routes": ipv6_routes},
            )

        poor_link = False
        unverified_key = ""
        adapter_gateway = primary.gateway if primary else ""
        adapter_fallback = (_is_ipv4_gateway(adapter_gateway)
                            and not (ipv4.on_link or ipv4.unparsed_default))
        if not routes and not (ipv4.absent or adapter_fallback):
            # 直连条目没有可探测下一跳；无法解读的表也不是“无路由”。
            severity = Severity.SKIP
            unverified_key = ("check.gateway.summary_ipv4_on_link"
                              if ipv4.on_link and not ipv4.unparsed_default
                              else "check.gateway.summary_ipv4_unknown")
            evidence_gw = ""
        elif ipv4.absent and not adapter_fallback:
            severity = Severity.CRITICAL
            problems.append(t("check.gateway.problem.no_route"))
            advice.append(t("check.gateway.advice.no_route"))
            evidence_gw = ""
        else:
            best = min(routes, key=lambda r: r["metric"]) if routes else None
            gateway = (best or {}).get("gateway") or adapter_gateway
            evidence_gw = gateway
            if best is not None:
                metrics.append(Metric(
                    "metric.active_gateway", best["gateway"],
                    t("check.gateway.note.route", metric=best["metric"],
                      interface=best["interface"]),
                    ok=True))
                if best["metric"] >= ROUTE_METRIC_HIGH:
                    severity = Severity.INFO
                    metrics[-1].ok = False
                    advice.append(t("check.gateway.advice.high_metric"))

            # ---- 多条默认路由 ----
            if len(routes) > 1:
                # 候选数量不能证明选路错误，也不代表已验证实际出口。
                metrics.append(Metric(
                    "metric.multi_gateway", str(len(routes)),
                    t("sep.list").join(
                        t("check.gateway.note.multi", gw=r["gateway"], metric=r["metric"])
                        for r in routes[:4]),
                    ok=None))

            # ---- 网关 RTT ----
            if ctx.allow_probe and _is_ipv4_gateway(gateway):
                stats = _netprobe.ping(gateway, count=2, wait_ms=1000, timeout=6)
                rtt = stats.rtt_avg_ms
                latency = Metric(
                    "metric.gateway_latency",
                    t("value.ms", n=f"{rtt:.0f}") if (stats.ok and rtt is not None)
                    else t("status.no_response"),
                    t("check.gateway.note.loss", loss=stats.loss_pct),
                    ok=None if (not stats.ok or rtt is None) else rtt < GW_RTT_SLOW_MS)
                metrics.append(latency)
                # 路由器禁 ICMP 时 loss 必然 100%，但那是"测不到"而不是"丢包"。
                # 标成 False 会让界面出现刺眼的红色 100%，与「不代表链路坏」的
                # 结论直接冲突，所以这种情况下 ok 用中性 None。
                metrics.append(Metric(
                    "metric.gateway_loss", f"{stats.loss_pct}%",
                    ok=None if not stats.ok else (stats.loss_pct == 0)))
                poor_link = stats.ok and (
                    stats.loss_pct >= 50 or (rtt is not None and rtt > GW_RTT_SLOW_MS)
                )
                if stats.ok and stats.loss_pct >= 50:
                    severity = _worse(severity, Severity.WARN)
                    problems.append(t("check.gateway.note.loss", loss=stats.loss_pct))
                    _add_advice(advice, t("check.gateway.advice.gw_slow"))
                elif stats.ok and stats.loss_pct > 0:
                    severity = _worse(severity, Severity.INFO)
                if stats.ok and rtt is not None and rtt > GW_RTT_SLOW_MS:
                    severity = _worse(severity, Severity.WARN)
                    problems.append(t("check.gateway.problem.gw_slow", ms=f"{rtt:.0f}"))
                    # 丢包与高延迟命中的是同一条建议：重复添加只会让界面出现
                    # 两行一模一样的文案。
                    _add_advice(advice, t("check.gateway.advice.gw_slow"))
                elif stats.ok and rtt is not None and rtt > GW_RTT_GOOD_MS:
                    severity = _worse(severity, Severity.INFO)
                    problems.append(t("check.gateway.problem.gw_mid", ms=f"{rtt:.0f}"))
                elif not stats.ok:
                    # 网关禁 ICMP 很常见（大量家用路由器默认丢弃 echo），ping 不通不构成故障证据：
                    # 只给 INFO 并在说明里讲清「这不代表链路坏」，绝不升级为 WARN。
                    severity = _worse(severity, Severity.INFO)
                    problems.append(t("check.gateway.problem.gw_icmp", gw=gateway))
                    latency.note = t("check.gateway.note.icmp")

        detail_lines = [
            t("check.gateway.detail.route", gw=r["gateway"],
              interface=r["interface"], metric=r["metric"])
            for r in routes
        ]
        if ipv4.on_link:
            detail_lines.append(t("check.gateway.summary_ipv4_on_link"))
        if ipv4.unparsed_default or not ipv4.observed:
            detail_lines.append(t("check.gateway.summary_ipv4_unknown"))
        if not detail_lines:
            detail_lines.append(t("check.gateway.detail.no_route"))
        ok_key, ok_args = ((unverified_key, {}) if unverified_key
                           else _ok_summary(evidence_gw, len(routes)))
        summary_text = (t("sep.summary").join(problems) if problems
                        else t(ok_key, **ok_args))
        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            summary=summary_text,
            summary_key="" if problems else ok_key,
            summary_args={} if problems else ok_args,
            detail="\n".join(detail_lines),
            metrics=metrics,
            advice=advice,
            action_ids=[],
            evidence={
                "default_routes": routes,
                "ipv4_default_table_observed": ipv4.observed,
                "ipv4_on_link_count": ipv4.on_link,
                "ipv4_unparsed_default": ipv4.unparsed_default,
                "ipv6_default_routes": ipv6_routes,
                "gateway": evidence_gw,
                "poor_link": poor_link,
                "route_print_rc": rc,
                "route_print": out[:4000],
            },
        )


@dataclass
class _IPv4Routes:
    gateways: list[dict] = field(default_factory=list)
    on_link: int = 0
    observed: bool = False
    unparsed_default: bool = False

    @property
    def absent(self) -> bool:
        return self.observed and not (self.gateways or self.on_link or self.unparsed_default)


def _ipv4_address(value: object) -> ipaddress.IPv4Address | None:
    if isinstance(value, str):
        try:
            return ipaddress.IPv4Address(value)
        except ValueError:
            pass
    return None


def _is_ipv4_gateway(value: object) -> bool:
    address = _ipv4_address(value)
    return address is not None and not address.is_unspecified


def _is_metric(value: str) -> bool:
    return 0 < len(value) <= 10 and value.isascii() and value.isdecimal()


def _inspect_ipv4_routes(text: str) -> _IPv4Routes:
    """Active IPv4 rows have five columns; persistent rows lack the interface column."""
    result = _IPv4Routes()
    for line in text.splitlines():
        if line.strip().rstrip(":：").casefold() in _PERSISTENT_HEADINGS:
            # Only ignore entries after a recognized persistent-section heading.
            break
        parts = line.split()
        is_default = parts[:2] == [_DEFAULT_DEST, "0.0.0.0"]
        if len(parts) != 5:
            result.unparsed_default |= is_default
            continue
        dest, mask, gateway, interface, metric = parts
        hop = _ipv4_address(gateway)
        on_link = gateway.casefold() in _ON_LINK_NAMES or (hop is not None and hop.is_unspecified)
        if not (on_link or hop is not None) or not _is_metric(metric) or any(
                _ipv4_address(value) is None for value in (dest, mask, interface)):
            result.unparsed_default |= is_default
            continue
        result.observed = True
        if not is_default:
            continue
        if on_link:
            result.on_link += 1
        else:
            result.gateways.append({"gateway": gateway, "interface": interface, "metric": int(metric)})
    result.gateways.sort(key=lambda r: r["metric"])
    return result


def parse_default_routes(text: str) -> list[dict]:
    """Return active IPv4 default routes with a usable gateway, not on-link rows."""
    return _inspect_ipv4_routes(text).gateways


def _worse(current: Severity, candidate: Severity) -> Severity:
    return candidate if candidate.rank > current.rank else current


def _add_advice(advice: list[str], text: str) -> None:
    """按内容去重地追加建议。

    高丢包与高延迟命中的是同一条建议，两条分支都直接 append 会让界面
    显示两行完全相同的文字。
    """
    if text and text not in advice:
        advice.append(text)


def _ok_summary(gateway: str, count: int) -> tuple[str, dict]:
    if not gateway:
        return "check.gateway.summary_ok_nogw", {}
    if count > 1:
        return "check.gateway.summary_ok_extra", {"gw": gateway, "n": count - 1}
    return "check.gateway.summary_ok", {"gw": gateway}


__all__ = ["GatewayCheck", "parse_default_routes"]
