"""检测单元：DNS 劫持 / 污染检测。

分区 CDN 可能返回完全不同的公网地址，地址不相交不能证明劫持。
只有本机仅返回非公网地址且有两个独立公共对照时，才提醒用户核实过滤策略。

实现：自构造 DNS 报文，用 UDP 直连指定 DNS 服务器查询。
不走系统解析器——那样无法指定"问谁"，也就无法对比。
零第三方依赖，只用 socket + struct。
"""
from __future__ import annotations

from ipaddress import IPv4Address
import random
import socket
import struct
import time

from .. import platform_win as pw
from ..context import DiagnosticContext
from ..i18n import t
from ..models import CheckResult, Metric, Severity

#: 查询超时（秒）
QUERY_TIMEOUT = 2.5


def _classify(local: list[str], answers: list[list[str]]) -> str:
    """不同公网地址常见于 CDN。两组有效对照缺一时不判异常。"""
    try:
        mine = {IPv4Address(ip) for ip in local}
        refs = [{IPv4Address(ip) for ip in group} for group in answers]
    except ValueError:
        return "unknown"
    if not mine or len(refs) < 2 or not all(refs):
        return "unknown"
    if any(mine & ref for ref in refs):
        return "consistent"

    def public(ip: IPv4Address) -> bool:
        return ip.is_global and not ip.is_multicast

    if not any(map(public, mine)):
        if all(public(ip) for ref in refs for ip in ref):
            return "suspicious"
        return "unknown"
    return "different"


def _references(profile, target: str) -> list[str]:
    """按区域计划选取不同服务商，排除当前解析器及其同厂备用地址。"""
    seen = {profile.vendor_key(target) or target}
    servers = []
    for plan in profile.dns_plans:
        for ip in plan.servers:
            vendor = profile.vendor_key(ip) or ip
            if vendor not in seen:
                servers.append(ip)
                seen.add(vendor)
                if len(servers) == 2:
                    return servers
    return servers


def _build_query(domain: str, txid: int) -> bytes:
    """构造 A 记录查询报文。"""
    header = struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0)  # RD=1
    qname = b""
    for label in domain.split("."):
        raw = label.encode("ascii")
        qname += bytes([len(raw)]) + raw
    qname += b"\x00"
    question = qname + struct.pack(">HH", 1, 1)  # QTYPE=A, QCLASS=IN
    return header + question


def _parse_answers(payload: bytes) -> list[str]:
    """从响应里提取 A 记录 IP。解析失败返回空列表（不抛异常）。"""
    if len(payload) < 12:
        return []
    try:
        _txid, flags, qdcount, ancount, _nscount, _arcount = struct.unpack(
            ">HHHHHH", payload[:12]
        )
    except struct.error:
        return []
    # 只接受真正的「响应且成功」：QR 必须为 1，RCODE 必须为 NOERROR。
    # 否则错误响应里可能带着无关记录，或被伪造的查询回包会被当成解析结果。
    if not flags & 0x8000 or (flags & 0x000F) != 0:
        return []
    if ancount == 0:
        return []

    offset = 12
    # 跳过问题段
    for _ in range(qdcount):
        while offset < len(payload):
            length = payload[offset]
            if length == 0:
                offset += 1
                break
            if length & 0xC0 == 0xC0:      # 压缩指针
                offset += 2
                break
            offset += 1 + length
        offset += 4                          # QTYPE + QCLASS

    ips: list[str] = []
    for _ in range(ancount):
        if offset >= len(payload):
            break
        # 跳过 name。真实响应里常见的形态是「若干标签 + 压缩指针」混合
        # （例如 www.example.com 之后跟 C0 0C），只判断首字节是不是指针会
        # 把后面的标签当成记录内容，跳过错误字节后 A 记录全部丢失。
        # 因此复用与问题段完全相同的循环：遇到 0 结束，遇到指针走 2 字节。
        while offset < len(payload):
            length = payload[offset]
            if length == 0:
                offset += 1
                break
            if length & 0xC0 == 0xC0:
                offset += 2
                break
            offset += 1 + length
        if offset + 10 > len(payload):
            break
        try:
            rtype, rclass, _ttl, rdlength = struct.unpack(">HHIH", payload[offset:offset + 10])
        except struct.error:
            break
        offset += 10
        # 只要 IN 类的 A 记录；CH/HS 类记录里的 4 字节不是 IPv4 地址。
        if rtype == 1 and rclass == 1 and rdlength == 4 and offset + 4 <= len(payload):
            ips.append(".".join(str(b) for b in payload[offset:offset + 4]))
        offset += rdlength
    return ips


def query_dns(server: str, domain: str, timeout: float = QUERY_TIMEOUT) -> tuple[list[str], float | None]:
    """向指定 DNS 服务器查询 A 记录，返回 (IP 列表, 耗时毫秒)。"""
    txid = random.randint(0, 0xFFFF)
    packet = _build_query(domain, txid)
    start = time.perf_counter()
    # 总超时必须由 deadline 兜住：每次 recvfrom 都重置一次超时会变成
    # 「每来一个包就再等 timeout 秒」，串包场景下可以无限拖长体检。
    deadline = start + timeout
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(packet, (server, 53))
        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return [], None
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                return [], None
            # 只接受来自被查询服务器的回包：UDP 没有连接状态，局域网里
            # 任何主机（或伪造源地址的包）都可能抢先回一个"答案"。
            if isinstance(addr, tuple) and addr and addr[0] != server:
                continue
            if len(data) >= 2 and struct.unpack(">H", data[:2])[0] == txid:
                elapsed = (time.perf_counter() - start) * 1000.0
                return _parse_answers(data), elapsed
    except OSError:
        return [], None
    finally:
        sock.close()


class DnsHijackCheck:
    check_id = "dns_hijack"
    title = "check.dns_hijack.title"
    category = "check.dns_hijack.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        if not ctx.allow_probe:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=t("check.dns_hijack.summary_skipped"),
                summary_key="check.dns_hijack.summary_skipped",
            )

        # 当前系统 DNS 作为"被检对象"
        primary = ctx.primary
        # 回环地址不参与对比（本机有 DNS 转发器时无法区分）。
        # 但**首个生效 DNS** 是回环时必须整体跳过，而不是"跳过它去测备用"：
        # 系统实际走的是本地转发器，拿备用公网 DNS 的答案做对比得出的结论
        # 与用户的真实解析路径无关，属于用错对象取证。
        raw_dns = [d.strip() for d in (primary.dns_v4 if primary else []) if d and d.strip()]
        if raw_dns and (raw_dns[0].startswith("127.") or raw_dns[0] == "::1"):
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=t("check.dns_hijack.summary_no_dns"),
                summary_key="check.dns_hijack.summary_no_dns",
            )

        system_dns = [d for d in raw_dns
                      if pw.is_valid_ipv4(d)
                      and d not in ("0.0.0.0", "255.255.255.255")
                      and not d.startswith("127.")]

        if not system_dns:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=t("check.dns_hijack.summary_no_dns"),
                summary_key="check.dns_hijack.summary_no_dns",
            )

        target = system_dns[0]
        profile = ctx.profile
        domains = profile.resolve_domains[:2]
        references = _references(profile, target)
        metrics: list[Metric] = []
        findings = {}
        for domain in domains:
            mine, _ = query_dns(target, domain)
            answers = [query_dns(ip, domain)[0] for ip in references] if mine else []
            status = _classify(mine, answers)
            findings[domain] = status
            note = t("check.dns_hijack." + status)
            ok = {"consistent": True, "suspicious": False}.get(status)
            metrics.append(Metric("metric.hijack_query", domain, note, ok=ok))

        compared = sum(status != "unknown" for status in findings.values())
        suspect = [name for name, status in findings.items() if status == "suspicious"]
        if suspect:
            severity, key = Severity.WARN, "check.dns_hijack.summary_warn"
        elif compared:
            severity, key = Severity.OK, "check.dns_hijack.summary_ok"
        else:
            severity, key = Severity.SKIP, "check.dns_hijack.summary_unknown"
        args = {"n": len(suspect) or compared} if compared else {}
        return CheckResult(
            check_id=self.check_id, title=self.title, category=self.category,
            severity=severity, summary=t(key, **args), summary_key=key, summary_args=args,
            detail="\n".join(f"{m.value} · {m.note}" for m in metrics),
            metrics=metrics,
            advice=[t("check.dns_hijack.advice")] if suspect else [],
            evidence={"system_dns": target, "reference_dns": references,
                      "domains": list(domains), "mismatches": suspect,
                      "findings": findings, "compared": compared},
        )


__all__ = ["DnsHijackCheck", "query_dns", "_build_query", "_parse_answers"]
