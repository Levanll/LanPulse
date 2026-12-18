"""检测单元：DNS 服务器配置。

只看「配了没配、配得合不合理」，不发任何查询。真正的解析速度由 dns_resolve 负责，
两者分工明确，避免同一个失败被两处重复报错。

判定口径：
  * 配置无法确认 → SKIP；主网卡两类 DNS 均确认为空 → CRITICAL；
  * DNS 指向无效地址 → WARN；回环地址的 TCP 局部检查只作提示；
  * 只配了境外公共 DNS → INFO（国内直连 8.8.8.8 常见 100~300ms，能通但慢）。
"""
from __future__ import annotations

import ipaddress
import socket

from .. import platform_win as pw
from ..context import DiagnosticContext
from ..i18n import t
from ..i18n_args import resolve_args as _resolve_args
from ..models import CheckResult, Metric, Severity

# 已知公共 DNS → i18n key。归属名用于报告里说人话：
# 用户看到「阿里 223.5.5.5」比看到一串数字更踏实。
KNOWN_DNS: dict[str, str] = {
    "223.5.5.5": "dns.owner.aliyun",
    "223.6.6.6": "dns.owner.aliyun",
    "119.29.29.29": "dns.owner.tencent",
    "182.254.116.116": "dns.owner.tencent",
    "114.114.114.114": "dns.owner.dns114",
    "114.114.115.115": "dns.owner.dns114",
    "180.76.76.76": "dns.owner.baidu",
    "8.8.8.8": "dns.owner.google",
    "8.8.4.4": "dns.owner.google",
    "1.1.1.1": "dns.owner.cloudflare",
    "1.0.0.1": "dns.owner.cloudflare",
    "9.9.9.9": "dns.owner.quad9",
    "149.112.112.112": "dns.owner.quad9",
    "208.67.222.222": "dns.owner.opendns",
    "208.67.220.220": "dns.owner.opendns",
    "101.226.4.6": "dns.owner.chinatelecom",
    "218.30.118.6": "dns.owner.ct",
    "180.184.1.1": "dns.owner.bytedance",
    "180.184.2.2": "dns.owner.bytedance",
    "117.50.10.10": "dns.owner.onedns",
    "52.80.66.66": "dns.owner.onedns",
}

#: 自定义/运营商归属的 key，供「是否是已知公共 DNS」判定使用。
OWNER_CUSTOM = "dns.owner.custom"
OWNER_LOOPBACK = "dns.owner.loopback"

# 境外 DNS：国内直连时单次解析常在 100ms 以上，仅作提示不判故障。
OVERSEAS_DNS = {"8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1",
                "9.9.9.9", "149.112.112.112", "208.67.222.222", "208.67.220.220"}

# DNS 服务器数量：1 个没有冗余，>4 个多为软件乱写，都会降低排障效率。
DNS_COUNT_OK_MAX = 4
DNS_PROBE_TIMEOUT = 1.0


class DnsServerCheck:
    check_id = "dns_server"
    title = "check.dns_server.title"
    category = "check.dns_server.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        primary = ctx.primary
        metrics: list[Metric] = []
        problems: list[str] = []
        advice: list[str] = []
        actions: list[str] = []
        severity = Severity.OK

        adapters = ctx.adapters
        interface = primary.name if primary else t("value.no_primary_adapter")
        # Keep IPv6 evidence separate; it is not an input for choosing a repair target.
        ipv6_configured = _ipv6_configured([primary] if primary else [a for a in adapters if a.up])
        for item in ipv6_configured:
            metrics.append(Metric(
                "metric.dns_servers_ipv6",
                t("sep.summary").join(item["servers"]),
                t("check.dns_server.note.ipv6_unverified", interface=item["interface"]),
                ok=None,
            ))

        metrics.append(Metric("metric.interface", interface,
                              primary.description if primary else t("common.none")))
        if primary is None:
            # No repair target is not evidence of no configured DNS.
            key = "check.dns_server.summary_no_primary"
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP, summary=t(key), summary_key=key,
                metrics=metrics, evidence={"interface": interface, "servers": [],
                                           "ipv6_configured": ipv6_configured,
                                           "primary_identified": False},
            )

        # Prefer the CIM snapshot; netsh is a cross-check and identifies the source.
        netsh_map, netsh_static = _netsh_servers(ctx)
        cim_servers = list(primary.dns_v4)
        observed_netsh = netsh_map.get(interface, [])
        servers = cim_servers or observed_netsh
        # IPv4 DHCP origin is not DNS source. Disagreeing observers do not confirm it.
        static = (netsh_static.get(interface)
                  if not cim_servers or cim_servers == observed_netsh else None)
        # An empty list from absent or malformed input cannot justify a repair.
        # netsh remains a positive IPv4 fallback, not evidence about IPv6.
        v4_empty = not servers and getattr(primary, "dns_v4_confirmed_empty", False)
        v6_empty = not getattr(primary, "dns_v6", ()) and getattr(primary, "dns_v6_confirmed_empty", False)
        if servers or v4_empty:
            count_metric = "metric.dns_servers_ipv4_count" if ipv6_configured else "metric.dns_count"
            metrics.append(Metric(count_metric, str(len(servers)),
                                  t("sep.summary").join(servers) if servers else t("status.not_configured"),
                                  ok=None if not servers and (ipv6_configured or not v6_empty)
                                  else 0 < len(servers) <= DNS_COUNT_OK_MAX))
        if servers or (v4_empty and v6_empty):
            metrics.append(Metric("metric.config_mode",
                                  t(_dns_mode_key(static, manual_key="value.static_manual"))))
        # 主网卡是 VPN/虚拟网卡时，dns.restore_dhcp 在修复层会被跳过（改了会破坏
        # 隧道配置）。检测项就不该把它挂成"可执行动作"，否则用户点了得到一条
        # 注定被跳过的修复项。
        can_fix = not getattr(primary, "is_virtual", False)

        if not servers and (ipv6_configured or not (v4_empty and v6_empty)):
            if ipv6_configured:
                key = ("check.dns_server.summary_ipv6_unverified" if v4_empty
                       else "check.dns_server.summary_ipv4_unknown_ipv6_configured")
            else:
                key = ("check.dns_server.summary_ipv6_unknown" if v4_empty
                       else "check.dns_server.summary_configuration_unknown")
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP, summary=t(key), summary_key=key,
                metrics=metrics, evidence={"interface": interface, "servers": [],
                                           "ipv6_configured": ipv6_configured,
                                           "ipv4_confirmed_empty": bool(v4_empty),
                                           "ipv6_confirmed_empty": bool(v6_empty)},
            )

        # ---- 无 DNS ----
        if not servers:
            severity = Severity.CRITICAL
            problems.append(t("check.dns_server.problem.no_dns", interface=interface))
            advice.append(t("check.dns_server.advice.restore_dhcp"))
            if can_fix:
                actions.append("dns.restore_dhcp")
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=severity,
                summary=t("sep.summary").join(problems),
        summary_key="" if problems else "check.dns_server.summary_ok",
                detail="\n".join(
                    t("check.dns_server.detail.iface", name=a.name,
                      servers=_display_ipv4(a, servers if a is primary else a.dns_v4))
                    for a in adapters[:10]),
                metrics=metrics,
                advice=advice,
                action_ids=actions,
                evidence={"servers": [], "interface": interface,
                          "ipv4_confirmed_empty": bool(v4_empty),
                          "ipv6_confirmed_empty": bool(v6_empty),
                          "adapters": [a.to_dict() for a in adapters]},
            )

        # ---- 归属识别（存 key，渲染时翻译）----
        labeled: list[tuple[str, str]] = [(s, KNOWN_DNS.get(s) or _guess_owner_key(s))
                                          for s in servers]
        overseas_only = not ipv6_configured and all(s in OVERSEAS_DNS for s in servers)
        custom = [s for s, owner in labeled if owner == OWNER_CUSTOM]

        # ---- 回环 / 无效地址 ----
        for ip in servers:
            if ip in ("0.0.0.0", "::", "255.255.255.255"):
                severity = _worse(severity, Severity.WARN)
                problems.append(t("check.dns_server.problem.invalid_addr", ip=ip))
                advice.append(t("check.dns_server.advice.invalid_addr"))
                if can_fix:
                    actions.append("dns.restore_dhcp")
            elif _is_ipv4_loopback(ip):
                if not ctx.allow_probe:
                    metrics.append(Metric("metric.loopback_dns", t("status.not_run"),
                                          t("check.dns_server.note.loopback_skipped", ip=ip), ok=None))
                    continue
                listening = _loopback_dns_listening(ip)
                severity = _worse(severity, Severity.INFO)
                # A TCP connection (or its failure) does not test DNS responses
                # or UDP. Do not propose a configuration change from TCP alone.
                if not listening:
                    problems.append(t("check.dns_server.problem.loopback", ip=ip))
                note = ("check.dns_server.note.loopback_on" if listening
                        else "check.dns_server.note.loopback_off")
                metrics.append(Metric("metric.loopback_dns",
                                      t("status.yes" if listening else "status.no"),
                                      t(note, ip=ip), ok=True if listening else None))

        # ---- 数量 ----
        if len(servers) > DNS_COUNT_OK_MAX:
            severity = _worse(severity, Severity.INFO)
            problems.append(t("check.dns_server.problem.too_many", n=len(servers)))
            advice.append(t("check.dns_server.advice.too_many"))

        # ---- 只有境外 DNS ----
        if overseas_only:
            severity = _worse(severity, Severity.INFO)
            problems.append(t("check.dns_server.problem.overseas"))
            metrics.append(Metric("metric.dns_route", t("value.overseas_only"),
                                  t("check.dns_server.note.overseas"), ok=False))
            advice.append(t("check.dns_server.advice.overseas"))

        metrics.append(Metric(
            "metric.dns_owner",
            t("sep.summary").join(
                t("check.dns_server.owner_pair", ip=s, owner=t(owner))
                for s, owner in labeled),
            t("check.dns_server.note.owner_custom", n=len(custom)) if custom
            else t("check.dns_server.note.owner_known"),
            ok=True))
        if static is False:
            metrics.append(Metric("metric.dhcp_issued", t("status.yes"),
                                  t("check.dns_server.note.dhcp"), ok=True))

        detail_lines = [t("check.dns_server.detail.owner", ip=ip, owner=t(owner))
                        for ip, owner in labeled]
        detail_lines += [
            t("check.dns_server.detail.iface", name=a.name,
              servers=_display_ipv4(a, servers if a is primary else a.dns_v4))
            for a in adapters[:8]
        ]
        ok_key, ok_args = _ok_summary(labeled, static)
        summary_text = (t("sep.summary").join(problems) if problems
                        else t(ok_key, **_resolve_args(ok_args)))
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
            action_ids=actions,
            evidence={
                "interface": interface,
                "servers": servers,
                "ipv6_configured": ipv6_configured,
                "static": static,
                "labeled": [{"ip": s, "owner": o} for s, o in labeled],
                "netsh": {k: v for k, v in netsh_map.items()},
            },
        )


def _display_ipv4(adapter: pw.AdapterInfo, servers: list[str]) -> str:
    if servers:
        return ", ".join(servers)
    key = ("value.no_dns" if getattr(adapter, "dns_v4_confirmed_empty", False)
           else "check.dns_server.value_configuration_unknown")
    return t(key)


def _ipv6_configured(adapters: list[pw.AdapterInfo]) -> list[dict]:
    configured = []
    for adapter in adapters:
        servers = []
        for raw in getattr(adapter, "dns_v6", ()):
            if not isinstance(raw, str):
                continue
            try:
                address = ipaddress.IPv6Address(raw)
            except (TypeError, ValueError):
                continue
            if not (address.is_unspecified or address.is_multicast):
                servers.append(raw)
        if servers:
            configured.append({"interface": adapter.name, "servers": servers})
    return configured


def _netsh_servers(ctx: DiagnosticContext) -> tuple[dict[str, list[str]], dict[str, bool]]:
    """解析 `netsh interface ipv4 show dnsservers`（不带网卡名，一次看全部）。

    返回 (网卡名 → DNS 列表, 网卡名 → 是否静态)。命令失败时返回空表，由 CIM 数据兜底。
    """
    rc, out = ctx.cmd(("netsh", "interface", "ipv4", "show", "dnsservers"), timeout=15)
    if rc != 0 or not out:
        return {}, {}
    return parse_netsh_dnsservers(out)


def parse_netsh_dnsservers(text: str) -> tuple[dict[str, list[str]], dict[str, bool]]:
    """解析 netsh dnsservers 输出。中英文表头都兼容。

    实际排版（中文 Windows 10/11）：
        接口 "以太网" 的配置
            静态配置的 DNS 服务器:            223.5.5.5
                                                  223.6.6.6
    英文版：
        Configuration for interface "Ethernet"
            Statically Configured DNS Servers:    223.5.5.5

    注意网卡名本身可能含空格并带引号，因此用引号定位而不是按空格切分；
    续行是无表头的纯 IP 行，靠「缩进 + 全为 IP」识别。
    """
    servers: dict[str, list[str]] = {}
    static: dict[str, bool] = {}
    current: str | None = None
    collecting = False
    mode_observations: dict[str, set[bool | None]] = {}

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        head = line.strip()
        if not head:
            collecting = False
            continue
        if _is_interface_header(head):
            current = _interface_name(head)
            servers.setdefault(current, [])
            collecting = False
            continue
        if current is None:
            continue
        low = head.lower()
        if "dns" in low and ("服务器" in head or "server" in low):
            collecting = True
            label = head.replace("：", ":").partition(":")[0].strip().casefold()
            mode_observations.setdefault(current, set()).add(_dns_source_from_label(label))
            body = head.replace("：", ":").partition(":")[2].strip() if ":" in head or "：" in head else head
            if body.lower() in ("none", "无") or body.rstrip("。.") == "无":
                continue
            for ip in pw.IPV4_RE.findall(body):
                if pw.is_valid_ipv4(ip) and ip not in servers[current]:
                    servers[current].append(ip)
            continue
        if collecting and line.startswith((" ", "\t")):
            ips = [ip for ip in pw.IPV4_RE.findall(head) if pw.is_valid_ipv4(ip)]
            if ips:
                for ip in ips:
                    if ip not in servers[current]:
                        servers[current].append(ip)
                continue
            collecting = False
        else:
            collecting = False
    for name, modes in mode_observations.items():
        if modes == {True}:
            static[name] = True
        elif modes == {False}:
            static[name] = False
    return servers, static


def _dns_source_from_label(label: str) -> bool | None:
    if label in {"statically configured dns servers", "静态配置的 dns 服务器"}:
        return True
    if label in {"dns servers configured through dhcp", "通过 dhcp 配置的 dns 服务器"}:
        return False
    return None


def _is_interface_header(head: str) -> bool:
    low = head.lower()
    return (
        ('"' in head and ("的配置" in head or "configuration" in low))
        or low.startswith("configuration for interface")
        or (head.startswith("接口") and "配置" in head)
    )


def _interface_name(head: str) -> str:
    if '"' in head:
        parts = head.split('"')
        if len(parts) >= 3:
            return parts[1]
    return head.split(":", 1)[0].strip()


def _is_ipv4_loopback(host: str) -> bool:
    if not isinstance(host, str):
        return False
    try:
        return ipaddress.IPv4Address(host).is_loopback
    except (TypeError, ValueError):
        return False


def _loopback_dns_listening(host: str) -> bool:
    """Test a TCP connection to the configured IPv4 loopback; no DNS query."""
    if not _is_ipv4_loopback(host):
        return False
    try:
        with socket.create_connection((host, 53), timeout=DNS_PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def _guess_owner_key(ip: str) -> str:
    """未知地址的粗略归属，返回 i18n key：内网 → loopback，其余 → custom。"""
    parts = ip.split(".")
    if len(parts) == 4 and parts[0].isdigit():
        first = int(parts[0])
        second = int(parts[1])
        if first == 10 or (first == 172 and 16 <= second <= 31) or (first == 192 and second == 168):
            return OWNER_LOOPBACK
    return OWNER_CUSTOM


def _worse(current: Severity, candidate: Severity) -> Severity:
    return candidate if candidate.rank > current.rank else current


def _dns_mode_key(static: bool | None, *, manual_key: str = "value.manual_specified") -> str:
    if static is True:
        return manual_key
    if static is False:
        return "value.dhcp_issued"
    return "value.dns_source_unknown"


def _ok_summary(labeled: list[tuple[str, str]], static: bool | None) -> tuple[str, dict]:
    """返回 (key, args)。

    head 是"IP + 归属"的拼接串，其片段本身也要按语言生成，
    因此不在这里拼好——若在此拼成中文，英文界面会出现
    「DNS configuration is healthy (手动指定): 223.5.5.5（阿里公共 DNS）」这种混排。
    改为传出 (ip, owner_key)，由渲染层按当前语言拼。
    """
    mode_key = _dns_mode_key(static)
    return (
        "check.dns_server.summary_ok",
        {
            "mode": mode_key,
            "head_parts": [
                {"key": "check.dns_server.owner_pair_full",
                 "args": {"ip": ip, "owner": owner}}
                for ip, owner in labeled[:3]
            ],
        },
    )


__all__ = ["DnsServerCheck", "parse_netsh_dnsservers", "KNOWN_DNS"]
