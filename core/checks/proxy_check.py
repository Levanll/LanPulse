"""检测单元：系统代理设置。

只读记录 WinINET 配置与传统 WinHTTP 状态；在允许探测时，仅尝试已配置的数字回环端点。
TCP 连接成功或失败不能证明实际浏览器代理路径、代理程序状态或网络可达性。
"""
from __future__ import annotations

import ipaddress
import re
import socket
import sys
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from ..context import DiagnosticContext
from ..i18n import t
from ..models import CheckResult, Metric, Severity

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

# 本地代理探测超时：本机回环上端口要么立即拒绝，要么立即接受，1 秒足够。
LOCAL_PROBE_TIMEOUT = 1.0
# 自动配置脚本（PAC）可达性探测：跨网段时要给足时间，3 秒。
PAC_PROBE_TIMEOUT = 3.0

def is_numeric_loopback_endpoint(host, port) -> bool:
    """Only literal loopback addresses and valid ports, never resolve a hostname."""
    if type(host) is not str or type(port) is not int or not 1 <= port <= 65535 or "%" in host:
        return False
    try:
        address = ipaddress.ip_address(host)
        # Do not treat IPv4-mapped IPv6 syntax as a native loopback candidate.
        return address.is_loopback and getattr(address, "ipv4_mapped", None) is None
    except ValueError:
        return False


@dataclass
class ProxySettings:
    enable: int = 0
    server: str = ""
    override: str = ""
    auto_config_url: str = ""


class ProxyCheck:
    check_id = "proxy"
    title = "check.proxy.title"
    category = "check.proxy.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        metrics: list[Metric] = []
        problems: list[str] = []
        advice: list[str] = []
        severity = Severity.OK

        settings = _read_registry()
        if settings is None:
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=Severity.SKIP,
                summary=t("check.proxy.summary_skip"),
                summary_key="check.proxy.summary_skip",
                detail=t("check.proxy.detail_skip"),
                metrics=[Metric("metric.registry_path", REG_PATH, ok=False)],
                evidence={"registry": REG_PATH, "readable": False},
            )

        winhttp = _winhttp_proxy(ctx)
        endpoints = _parse_server(settings.server)

        metrics.append(Metric(
            "metric.proxy_enable",
            _manual_proxy_state(settings.enable),
            f"ProxyEnable={settings.enable}",
            ok=None))
        if settings.server:
            metrics.append(Metric("metric.proxy_server", settings.server,
                                  t("check.proxy.note.endpoints", n=len(endpoints))))
        if settings.override:
            metrics.append(Metric("metric.proxy_override", _shorten(settings.override, 60)))
        if settings.auto_config_url:
            metrics.append(Metric("metric.auto_config_url",
                                  _shorten(settings.auto_config_url, 60)))
        metrics.append(Metric("metric.winhttp_proxy", _display_winhttp(winhttp)))

        evidence: dict = {
            "proxy_enable": settings.enable,
            "proxy_server": settings.server,
            "proxy_override": settings.override,
            "auto_config_url": settings.auto_config_url,
            "winhttp": winhttp or "",
            "winhttp_observed": winhttp is not None,
            "endpoints": [{"host": h, "port": p} for h, p in endpoints],
        }

        # ---- 代理已关闭 ----
        if settings.enable == 0:
            if settings.auto_config_url:
                reachable, detail = _check_pac(
                    settings.auto_config_url, allow_probe=ctx.allow_probe
                )
                metrics.append(Metric(
                    "metric.pac_reachable",
                    t("status.not_run") if reachable is None
                    else (t("status.yes") if reachable else t("status.no")),
                    detail,
                    ok=reachable,
                ))
                evidence["pac_reachable"] = reachable
                if reachable is False:
                    severity = Severity.WARN
                    problems.append(t("check.proxy.problem.pac_fail",
                                      url=_shorten(settings.auto_config_url, 40)))
                    advice.append(t("check.proxy.advice.pac"))
            if severity is Severity.OK:
                if winhttp is None:
                    key = "check.proxy.summary_winhttp_unverified"
                    severity = Severity.INFO
                elif winhttp:
                    key = "check.proxy.summary_winhttp_configured"
                    severity = Severity.INFO
                else:
                    key = ("check.proxy.summary_direct"
                           if not settings.auto_config_url else "check.proxy.summary_auto_only")
                return CheckResult(
                    check_id=self.check_id,
                    title=self.title,
                    category=self.category,
                    severity=severity,
                    summary=t(key),
                    summary_key=key,
                    detail=_detail_lines(settings, endpoints, winhttp),
                    metrics=metrics,
                    evidence=evidence,
                )
            return CheckResult(
                check_id=self.check_id,
                title=self.title,
                category=self.category,
                severity=severity,
                summary=t("sep.summary").join(problems),
                detail=_detail_lines(settings, endpoints, winhttp),
                metrics=metrics,
                advice=advice,
                evidence=evidence,
            )

        # ---- 代理已启用 ----
        local_dead: list[tuple[str, int]] = []
        local_alive: list[tuple[str, int]] = []
        remote: list[tuple[str, int]] = []
        if settings.enable != 1:
            severity = Severity.INFO
            problems.append(t("check.proxy.problem.manual_unverified"))
        for host, port in endpoints:
            if settings.enable == 1 and is_numeric_loopback_endpoint(host, port):
                if not ctx.allow_probe:
                    metrics.append(Metric(
                        t("metric.local_proxy", host=host, port=port),
                        t("status.not_run"), t("check.proxy.note.remote"), ok=None))
                    continue
                if _port_listening(host, port):
                    local_alive.append((host, port))
                    metrics.append(Metric(
                        t("metric.local_proxy", host=host, port=port),
                        t("check.proxy.status.connected"), t("check.proxy.note.proxy_running"), ok=True))
                else:
                    local_dead.append((host, port))
                    metrics.append(Metric(
                        t("metric.local_proxy", host=host, port=port),
                        t("check.proxy.status.connect_failed"), t("check.proxy.note.proxy_dead"), ok=False))
            else:
                # Historical evidence key "remote" includes every untested endpoint.
                remote.append((host, port))
                metrics.append(Metric(
                    t("metric.remote_proxy", host=host, port=port),
                    t("check.proxy.status.manual_unverified"), t("check.proxy.note.remote")))

        evidence["local_alive"] = local_alive
        evidence["local_dead"] = local_dead
        evidence["remote"] = remote

        if local_dead:
            severity = Severity.WARN
            dead_text = t("sep.list").join(_endpoint_text(h, p) for h, p in local_dead)
            problems.append(t("check.proxy.problem.dead", addrs=dead_text))
            advice.append(t("check.proxy.advice.dead"))
        elif settings.enable == 1 and settings.server == "" and not settings.auto_config_url:
            # Only a verified empty setting is empty; failed parsing is not evidence.
            severity = Severity.WARN
            problems.append(t("check.proxy.problem.empty"))
            advice.append(t("check.proxy.advice.empty"))
        elif settings.enable == 1 and settings.server and not endpoints:
            severity = _worse(severity, Severity.INFO)
            problems.append(t("check.proxy.problem.manual_unverified"))
        elif local_alive:
            severity = _worse(severity, Severity.INFO)
            problems.append(t("check.proxy.problem.local_alive",
                              addrs=t("sep.list").join(_endpoint_text(h, p) for h, p in local_alive)))
        elif remote:
            severity = _worse(severity, Severity.INFO)
            problems.append(t("check.proxy.problem.remote",
                              addrs=t("sep.list").join(_endpoint_text(h, p) for h, p in remote)))

        # ---- PAC 优先级更高时也要查 ----
        if settings.auto_config_url:
            reachable, detail = _check_pac(
                settings.auto_config_url, allow_probe=ctx.allow_probe
            )
            metrics.append(Metric(
                "metric.pac_reachable",
                t("status.not_run") if reachable is None
                else (t("status.yes") if reachable else t("status.no")),
                detail,
                ok=reachable,
            ))
            evidence["pac_reachable"] = reachable
            if reachable is False:
                severity = _worse(severity, Severity.WARN)
                problems.append(t("check.proxy.problem.pac_lost"))
                advice.append(t("check.proxy.advice.pac"))

        # Strictly compare reported static settings only, not effective routes.
        if winhttp is None:
            severity = _worse(severity, Severity.INFO)
            metrics.append(Metric("metric.consistency", t("check.proxy.winhttp_unverified"), ok=None))
        elif not winhttp:
            metrics.append(Metric("metric.consistency", t("status.unset"), ok=None))
        else:
            state = _compare_static_proxy_maps(settings.server, winhttp) if settings.enable == 1 else "unknown"
            metrics.append(Metric("metric.consistency", t("check.proxy.static_maps."+state),
                                  t("check.proxy.static_maps.scope"), ok=None))
            if state == "different":
                severity = _worse(severity, Severity.INFO)
                advice.append(t("check.proxy.advice.consistency"))

        summary_key = ("check.proxy.summary_winhttp_status_unverified"
                       if winhttp is None else "check.proxy.summary_ok")
        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            # 问题态文案由多条具体事实拼接而成，不含固定模板，
            # 因此仅在正常态挂 key（切换语言时正常结论会跟随，问题详情保持原文）。
            summary_key=summary_key if not problems else "",
            summary=(t("sep.summary").join(problems) if problems else t(summary_key)),
            detail=_detail_lines(settings, endpoints, winhttp),
            metrics=metrics,
            advice=advice,
            evidence=evidence,
        )


# --------------------------------------------------------------------------- #
# 读取与探测
# --------------------------------------------------------------------------- #
def _read_registry() -> ProxySettings | None:
    """Read the user's proxy settings; only confirmed missing values use defaults."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:
        return None
    try:
        key_handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    except OSError as exc:
        return ProxySettings() if _registry_missing(exc) else None
    try:
        with key_handle as key:
            return ProxySettings(
                enable=_reg_int(key, "ProxyEnable"),
                server=_reg_str(key, "ProxyServer"),
                override=_reg_str(key, "ProxyOverride"),
                auto_config_url=_reg_str(key, "AutoConfigURL"),
            )
    except (OSError, ValueError):
        return None


def _registry_missing(exc: OSError) -> bool:
    return isinstance(exc, FileNotFoundError) or getattr(exc, "winerror", None) == 2


def _optional_registry_value(key, name: str, default: int | str, default_type: int) -> tuple[object, int]:
    import winreg

    try:
        return winreg.QueryValueEx(key, name)
    except OSError as exc:
        if _registry_missing(exc):
            return default, default_type
        raise


def _reg_int(key, name: str) -> int:
    import winreg

    value, kind = _optional_registry_value(key, name, 0, winreg.REG_DWORD)
    if kind != winreg.REG_DWORD or type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
        raise ValueError("Unexpected proxy toggle format")
    return value


def _reg_str(key, name: str) -> str:
    import winreg

    value, kind = _optional_registry_value(key, name, "", winreg.REG_SZ)
    if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) or not isinstance(value, str):
        raise ValueError("Unexpected proxy text setting format")
    return value


def _parse_server(server: str) -> list[tuple[str, int]]:
    """解析 ProxyServer。支持主机、带方括号的 IPv6、以及按协议分隔的端点。"""
    if not server:
        return []
    out: list[tuple[str, int]] = []
    for chunk in server.replace(",", ";").split(";"):
        item = chunk.strip()
        if not item:
            continue
        if "=" in item:
            item = item.split("=", 1)[1].strip()
        # IPv6 中的冒号不是端口分隔符。只有方括号后的冒号可引入端口。
        if item.startswith("[") or item.count(":") > 1:
            literal = item
            port_text = "80"
            if item.startswith("["):
                match = re.fullmatch(r"\[([^\[\]]+)\](?::([0-9]{1,5}))?", item)
                if match is None:
                    out.append((item, 80))  # 保留已配置但不可探测的端点
                    continue
                literal, raw_port = match.groups()
                port_text = raw_port if raw_port is not None else "80"
            # 范围 ID 不用于新的本机回环探测。
            try:
                address = ipaddress.IPv6Address(literal) if "%" not in literal else None
            except ipaddress.AddressValueError:
                address = None
            port = int(port_text)
            if address is None or not 1 <= port <= 65535:
                out.append((item, 80))  # 不把无法解释的配置当成空配置
            else:
                out.append((address.compressed, port))
            continue
        host, _, port_text = item.rpartition(":")
        if not host:
            host, port_text = item, "80"
        try:
            port = int(port_text)
        except ValueError:
            host, port = item, 80
        if host:
            out.append((host, port))
    return out


def _port_listening(host: str, port: int) -> bool:
    """Only whether a bounded local TCP connection attempt succeeds."""
    if not is_numeric_loopback_endpoint(host, port):
        return False
    try:
        with socket.create_connection((host, port), timeout=LOCAL_PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def _local_pac_file_path(url: str) -> str | None:
    """Recognize absolute Windows drive paths without resolving a host."""
    if "\\" in url or any(ord(char) < 32 for char in url):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() != "file" or parts.query or parts.fragment:
            return None
        if re.search(r"%(?:2f|5c)|%(?![0-9a-f]{2})", parts.path, re.I):
            return None
        path = unquote(parts.path, errors="strict")
    except (ValueError, UnicodeError):
        return None
    if re.fullmatch(r"[A-Za-z]:", parts.netloc):
        # Legacy file://C:/path, accepted only for an exact drive authority.
        path = "/" + parts.netloc + path
    elif parts.netloc.lower() not in ("", "localhost"):
        return None
    if not re.fullmatch(r"/[A-Za-z]:/[^:\\\x00-\x1f]+", path):
        return None
    return path[1:].replace("/", "\\")


def _fixed_local_drive(root: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        # Drive type 3 is DRIVE_FIXED. Unknown/network/removable roots are skipped.
        return ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) == 3
    except (AttributeError, OSError):
        return False


def _check_pac(url: str, *, allow_probe: bool = True) -> tuple[bool | None, str]:
    """检查 PAC 地址是否可用：file:// 看文件存在，http(s) 看能否建立连接。"""
    # A file check may reach a mapped drive or network share on Windows.
    if not allow_probe:
        return None, t("check.proxy.note.pac_probe_disabled")
    low = url.lower()
    if low.startswith("file://"):
        path = _local_pac_file_path(url)
        if path is None or not _fixed_local_drive(path[:3]):
            return None, t("check.proxy.note.pac_file_unverified")
        import os

        exists = os.path.isfile(path)
        return exists, path if exists else t("err.file_missing", path=path)
    if low.startswith(("http://", "https://")):
        rest = url.split("://", 1)[1]
        host_port = rest.split("/", 1)[0]
        if host_port.startswith("["):
            end = host_port.find("]")
            host = host_port[:end + 1] if end > 0 else host_port
            port_part = host_port[end + 1:] if end > 0 else ""
            if port_part.startswith(":"):
                try:
                    port = int(port_part[1:])
                except ValueError:
                    port = 443 if low.startswith("https") else 80
            else:
                port = 443 if low.startswith("https") else 80
        else:
            host, _, port_text = host_port.rpartition(":")
            if not host:
                host, port = host_port, 443 if low.startswith("https") else 80
            else:
                try:
                    port = int(port_text)
                except ValueError:
                    host, port = host_port, 80
        bare_host = host.strip("[]").lower()
        try:
            with socket.create_connection((bare_host, port), timeout=PAC_PROBE_TIMEOUT):
                return True, f"{host}:{port} {t('status.connectable')}"
        except OSError as exc:
            return False, t("err.connect_failed", host=host, port=port,
                            err=type(exc).__name__)
    return False, t("err.unsupported_protocol", url=url[:40])


def _winhttp_proxy(ctx: DiagnosticContext) -> str | None:
    rc, out = ctx.cmd(("netsh", "winhttp", "show", "proxy"), timeout=15)
    return _parse_winhttp_state(out) if rc == 0 else None


def _valid_winhttp_field(value: str) -> bool:
    """Validate a classic proxy endpoint list without resolving any host."""
    for entry in value.split(";"):
        endpoint = entry.strip()
        if "=" in endpoint:
            scheme, endpoint = (part.strip() for part in endpoint.split("=", 1))
            if scheme.casefold() not in {"http", "https", "ftp", "socks"}:
                return False
        if not endpoint or any(c.isspace() for c in endpoint):
            return False
        port = None
        if endpoint.startswith("["):
            m = re.fullmatch(r"\[([^\]]+)\](?::([0-9]{1,5}))?", endpoint)
            if not m:
                return False
            host, port = m.groups()
            try:
                ipaddress.IPv6Address(host)
            except ValueError:
                return False
        elif endpoint.count(":") > 1:
            try:
                ipaddress.IPv6Address(endpoint)
            except ValueError:
                return False
        else:
            host, delimiter, suffix = endpoint.partition(":")
            if delimiter:
                port = suffix
            if host.casefold() in {"none", "null", "unknown", "unset"}:
                return False
            if "." in host and re.fullmatch(r"[0-9.]+", host):
                try:
                    ipaddress.IPv4Address(host.removesuffix("."))
                except ValueError:
                    return False
            labels = host.removesuffix(".").split(".")
            if len(host) > 254 or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label, re.I | re.ASCII)
                for label in labels
            ):
                return False
        if port is not None and not (re.fullmatch(r"[0-9]{1,5}", port) and 1 <= int(port) <= 65535):
            return False
    return True


def _parse_winhttp_state(text: str) -> str | None:
    """Classic WinHTTP: None = unverified; "" = explicitly reported direct."""
    observed: dict[str, str] = {}
    for line in text.splitlines():
        value_line = line.strip()
        if re.fullmatch(r"(?:direct access(?:\s*\(no proxy server\))?|直接访问(?:\s*[（(]无代理服务器[）)])?)[.。]?",
                        value_line, re.I):
            observed[""] = ""
            continue
        field = re.fullmatch(r"(?:proxy server(?:\(s\))?|代理服务器)\s*[:：]\s*(.*)",
                             value_line, re.I)
        if field:
            value = field.group(1).strip()
            if not _valid_winhttp_field(value):
                return None
            observed.setdefault(_normalize_winhttp(value), value)
    return next(iter(observed.values())) if len(observed) == 1 else None


def parse_winhttp_proxy(text: str) -> str:
    """Compatibility helper returning a proxy string when one was observed."""
    return _parse_winhttp_state(text) or ""


def _display_winhttp(winhttp: str | None) -> str:
    if winhttp is None:
        return t("check.proxy.winhttp_unverified")
    return winhttp or t("status.direct_access")


def _normalize_winhttp(value: str) -> str:
    return value.strip().lower().replace(" ", "")


def _static_endpoint(value: str) -> tuple[str, str, int] | None:
    """Strict explicit endpoint subset; never resolve or infer default ports."""
    if value.startswith("["):
        match = re.fullmatch(r"\[([0-9A-Fa-f:.]+)\]:([1-9][0-9]{0,4})", value, re.ASCII)
        if match is None:
            return None
        host, port = match.groups()
        try:
            literal = ipaddress.IPv6Address(host)
        except ValueError:
            return None
        return ("ipv6", literal.compressed, int(port)) if int(port) <= 65535 else None
    match = re.fullmatch(r"([A-Za-z0-9.-]+):([1-9][0-9]{0,4})", value, re.ASCII)
    if match is None:
        return None
    host, port = match.groups()
    if int(port) > 65535:
        return None
    try:
        literal4 = ipaddress.IPv4Address(host)
    except ValueError:
        literal4 = None
    if literal4 is not None:
        return ("ipv4", literal4.compressed, int(port))
    labels = host.removesuffix(".").split(".")
    if (len(host.removesuffix(".")) > 253
            or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label, re.ASCII) for label in labels)
            or all(re.fullmatch(r"(?:[0-9]+|0[xX][0-9A-Fa-f]+)", label, re.ASCII) for label in labels)
            or host.removesuffix(".").lower() in {"none", "null", "unknown", "unset"}):
        return None
    return ("dns", host.lower(), int(port))  # Keep trailing dot; no DNS equivalence inferred.


def _static_proxy_map(value: object) -> tuple[tuple[str, tuple[str, str, int]], ...] | None:
    if type(value) is not str or not 0 < len(value) <= 2048 or any(not 32 <= ord(ch) <= 126 for ch in value):
        return None
    entries = value.split(";")
    out = {}
    for text in entries:
        text = text.strip(" ")
        if "=" in text:
            scheme, endpoint = (part.strip(" ") for part in text.split("=", 1))
            scheme = scheme.lower()
            if scheme not in {"http", "https"} or scheme in out:
                return None
        else:
            if len(entries) != 1:
                return None
            scheme, endpoint = "*", text
        parsed = _static_endpoint(endpoint)
        if parsed is None:
            return None
        out[scheme] = parsed
    return tuple(sorted(out.items()))


def _compare_static_proxy_maps(wininet: object, winhttp: object) -> str:
    left, right = _static_proxy_map(wininet), _static_proxy_map(winhttp)
    if left is None or right is None or (left[0][0] == "*") != (right[0][0] == "*"):
        return "unknown"
    return "match" if left == right else "different"


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _endpoint_text(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def _manual_proxy_state(value: int) -> str:
    if value == 1:
        return t("status.enabled")
    if value == 0:
        return t("status.disabled")
    return t("check.proxy.status.manual_unverified")


def _detail_lines(settings: ProxySettings, endpoints: list[tuple[str, int]],
                  winhttp: str | None) -> str:
    lines = [
        t("check.proxy.detail.enable",
          value=_manual_proxy_state(settings.enable)),
        t("check.proxy.detail.server", value=settings.server or t("status.empty_paren")),
        t("check.proxy.detail.override",
          value=settings.override or t("status.empty_all_proxy")),
        t("check.proxy.detail.pac",
          value=settings.auto_config_url or t("status.empty_paren")),
        t("check.proxy.detail.winhttp", value=_display_winhttp(winhttp)),
    ]
    if endpoints:
        lines.append(t("check.proxy.detail.endpoints",
                       list=t("sep.list").join(_endpoint_text(h, p) for h, p in endpoints)))
    return "\n".join(lines)


def _worse(current: Severity, candidate: Severity) -> Severity:
    return candidate if candidate.rank > current.rank else current


__all__ = ["ProxyCheck", "ProxySettings", "parse_winhttp_proxy"]
