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


_DNS_RECEIVE_LIMIT = 2048


def _dns_name(data: bytes, offset: int,
              names: dict[int, tuple[bytes, ...]]) -> tuple[tuple[bytes, ...], int]:
    """Read a bounded DNS label sequence and remember confirmed label boundaries.

    Compression may refer only to an earlier, already decoded label boundary.
    This intentionally rejects unconfirmed pointers (including into opaque RDATA)
    rather than guessing names, following cycles or interpreting arbitrary bytes.
    """
    labels: list[bytes] = []
    positions: list[int] = []
    while offset < len(data):
        pos = offset
        length = data[offset]
        offset += 1
        if length == 0:
            suffix: tuple[bytes, ...] = ()
            break
        if length & 0xC0 == 0xC0:
            if offset >= len(data):
                raise ValueError("Incomplete DNS pointer")
            pointer = ((length & 0x3F) << 8) | data[offset]
            offset += 1
            if pointer >= pos or pointer not in names:
                raise ValueError("Unconfirmed DNS pointer")
            suffix = names[pointer]
            break
        if length > 63 or offset + length > len(data):
            raise ValueError("Incomplete DNS label")
        positions.append(pos)
        labels.append(data[offset:offset + length].lower())
        offset += length
    else:
        raise ValueError("Unterminated DNS name")
    result = tuple(labels) + suffix
    if 1 + sum(1 + len(label) for label in result) > 255:
        raise ValueError("Oversized DNS name")
    # Only publish boundaries after the whole name is confirmed.
    names[pos] = suffix
    for i, pos in enumerate(positions):
        names[pos] = result[i:]
    return result, offset


def _parse_answers(payload: bytes, query: bytes) -> list[str] | None:
    """Bound observations to the exact standard IN/A question and answer chain.

    None means unconfirmed/malformed/truncated data; [] is a confirmed response
    with no usable A records. Nothing here authenticates the server or DNS data.
    """
    # A full receive buffer may be the prefix of an oversized datagram.
    if (type(payload) is not bytes or len(payload) < 12
            or len(payload) >= _DNS_RECEIVE_LIMIT or type(query) is not bytes
            or not 17 <= len(query) <= 271):
        return None
    try:
        txid, flags, qd, an, ns, ar = struct.unpack_from(">HHHHHH", payload)
        expected_id, qflags, eqd, ean, ens, ear = struct.unpack_from(">HHHHHH", query)
        if (txid != expected_id or qflags != 0x0100 or (eqd, ean, ens, ear) != (1, 0, 0, 0)
                or not flags & 0x8000 or flags & 0x7A40 or qd != 1):
            return None
        expected, qend = _dns_name(query, 12, {})
        if not expected or qend + 4 != len(query) or query[qend:] != b"\x00\x01\x00\x01":
            return None
        names: dict[int, tuple[bytes, ...]] = {}
        question, offset = _dns_name(payload, 12, names)
        if (question != expected or offset + 4 > len(payload)
                or payload[offset:offset + 4] != query[qend:]):
            return None
        offset += 4
        # All declared resource records need at least root owner + 10-byte header.
        count = an + ns + ar
        if count > (len(payload) - offset) // 11:
            return None
        addresses: dict[tuple[bytes, ...], list[str]] = {}
        aliases: dict[tuple[bytes, ...], set[tuple[bytes, ...]]] = {}
        for index in range(count):
            owner, offset = _dns_name(payload, offset, names)
            if offset + 10 > len(payload):
                return None
            rtype, rclass, _ttl, rdlength = struct.unpack_from(">HHIH", payload, offset)
            offset += 10
            end = offset + rdlength
            if end > len(payload):
                return None
            # The existing query has no EDNS OPT; reject unexpected OPT rather
            # than overlooking its extended response-code semantics.
            if rtype == 41:
                return None
            if rtype == 5 and rclass == 1:  # CNAME, including name boundaries
                target, name_end = _dns_name(payload, offset, names)
                if not target or name_end != end:
                    return None
                if index < an:
                    aliases.setdefault(owner, set()).add(target)
            elif rtype == 1 and rclass == 1:
                if rdlength != 4:
                    return None
                if index < an:
                    addresses.setdefault(owner, []).append(".".join(str(b) for b in payload[offset:end]))
            offset = end
        # No trailing bytes outside the declared message framing are accepted.
        if offset != len(payload):
            return None
        if flags & 0x000F:
            return []
        # Only A records for the questioned owner or its single unambiguous
        # CNAME chain in the Answer section can contribute to the comparison.
        owner = expected
        seen: set[tuple[bytes, ...]] = set()
        while owner in aliases:
            if owner in seen or owner in addresses or len(aliases[owner]) != 1:
                return None
            seen.add(owner)
            owner = next(iter(aliases[owner]))
        return addresses.get(owner, [])
    except (ValueError, struct.error):
        return None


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
                data, addr = sock.recvfrom(_DNS_RECEIVE_LIMIT)
                received = time.perf_counter()
            except socket.timeout:
                return [], None
            if received > deadline:
                return [], None
            # Bind to the exact IPv4 source endpoint, then the sent question.
            # Unconfirmed datagrams never contribute evidence or cause retransmission.
            if (type(addr) is not tuple or len(addr) != 2
                    or type(addr[0]) is not str or type(addr[1]) is not int
                    or addr != (server, 53)):
                continue
            answers = _parse_answers(data, packet)
            if answers is not None:
                # Parser work must finish within the same total budget, but
                # must not inflate the observed receive RTT used by Bufferbloat.
                if time.perf_counter() > deadline:
                    return [], None
                return answers, (received - start) * 1000.0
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
