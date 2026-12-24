"""Windows 原生能力适配层。

设计原则：
1. 只调用 Windows 自带能力（IP Helper API / WMI-CIM / netsh / ipconfig / 注册表），
   不依赖任何第三方系统组件，保证在 Windows 10/11 及 Server 2016+ 上可用。
2. 所有系统输出统一解码策略：先 UTF-8 严格解码，失败回退系统 ANSI 代码页（中文系统为 GBK）。
   这是中文 Windows 上混用 code page 的实际解法，不吞异常、不静默替换成乱码。
3. 所有子进程调用都带超时，超时视为该检测单元失败，由上层标记为 SKIP 而非崩溃。
"""
from __future__ import annotations

import ctypes
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Sequence

CREATE_NO_WINDOW = 0x08000000
IS_WINDOWS = sys.platform == "win32"


# --------------------------------------------------------------------------- #
# 进程与编码
# --------------------------------------------------------------------------- #
def decode_console(data: bytes) -> str:
    """解码控制台程序输出。UTF-8 优先，回退 OEM/ANSI 代码页。"""
    if not data:
        return ""
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    # 中文 Windows 上 netsh / ipconfig 实际输出为 GBK(936)
    for enc in ("gbk", "cp936", "mbcs"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def run_cmd(
    argv: Sequence[str],
    *,
    timeout: float = 20.0,
    cwd: str | None = None,
    merge_stderr: bool = True,
) -> tuple[int, str]:
    """执行命令，返回 (returncode, 解码后的输出)。不抛异常，用返回码表达失败。"""
    try:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0,
        )
    except subprocess.TimeoutExpired:
        return -1, f"[超时] 命令执行超过 {timeout:.0f} 秒: {' '.join(argv)}"
    except (OSError, ValueError) as exc:
        return -2, f"[无法执行] {' '.join(argv)}: {exc}"
    stdout_text = decode_console(proc.stdout)
    stderr_text = decode_console(proc.stderr)
    if merge_stderr:
        out = stdout_text + stderr_text
    else:
        out = stdout_text if (stdout_text.strip() or proc.returncode == 0) else stderr_text
    return proc.returncode, out.strip()


_PS_PREFIX = (
    "$ErrorActionPreference='SilentlyContinue';"
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
    "$OutputEncoding=[System.Text.Encoding]::UTF8;"
)


def run_ps(script: str, *, timeout: float = 30.0, merge_stderr: bool = True) -> tuple[int, str]:
    """执行 PowerShell 脚本。自动附加 UTF-8 输出与静默错误策略。"""
    exe = _powershell_exe()
    if not exe:
        return -3, "[环境不支持] 未找到 PowerShell"
    return run_cmd(
        [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", _PS_PREFIX + script],
        timeout=timeout,
        merge_stderr=merge_stderr,
    )


class PowerShellJSONError(RuntimeError):
    """A failed or unreadable PowerShell snapshot, without raw command output."""


def run_ps_json(script: str, *, timeout: float = 30.0, require_output: bool = False) -> Any:
    """执行 PowerShell 并把结果解析为 Python 对象。

    PowerShell 对单元素结果不输出数组，此处用 @() 包裹结果保证结构稳定；
    ConvertTo-Json 的深度固定为 6，避免默认深度 2 截断嵌套对象。
    require_output 区分脚本明确返回的 [] 和未读取到标准输出。
    """
    wrapped = f"$r = @({script}); if ($r.Count -eq 0) {{ '[]' }} else {{ $r | ConvertTo-Json -Depth 6 -Compress }}"
    rc, out = run_ps(wrapped, timeout=timeout, merge_stderr=False)
    if rc != 0:
        # Snapshot output can contain adapter names, IPs or other local data.
        # The error may be copied into the report and app log.
        hint = {-1: "执行超时", -2: "无法启动", -3: "未找到 PowerShell"}.get(rc, "读取失败")
        raise PowerShellJSONError(f"PowerShell 读取 JSON 失败(rc={rc}): {hint}")
    text = out.strip()
    if not text:
        if require_output:
            raise PowerShellJSONError("PowerShell 未返回 JSON 快照")
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PowerShellJSONError(
            f"PowerShell 输出无法解析为 JSON (line={exc.lineno}, column={exc.colno})") from None
    return data


_ps_exe_cache: str | None = None


def _powershell_exe() -> str | None:
    global _ps_exe_cache
    if _ps_exe_cache is not None:
        return _ps_exe_cache or None
    for name in ("powershell.exe", "pwsh.exe"):
        for base in (
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0"),
        ):
            cand = os.path.join(base, name)
            if os.path.isfile(cand):
                _ps_exe_cache = cand
                return cand
        found = _which(name)
        if found:
            _ps_exe_cache = found
            return found
    _ps_exe_cache = ""
    return None


def _which(name: str) -> str | None:
    for ext in ("", ".exe", ".cmd", ".bat"):
        for d in os.environ.get("PATH", "").split(os.pathsep):
            if not d:
                continue
            cand = os.path.join(d, name + ext)
            if os.path.isfile(cand):
                return cand
    return None


# --------------------------------------------------------------------------- #
# 提权状态
# --------------------------------------------------------------------------- #
def is_elevated() -> bool:
    """当前进程是否以管理员身份运行。失败时视为未提权（保守判断）。"""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def is_admin_account() -> bool:
    """当前登录账户是否属于 Administrators 组（决定能否通过 UAC 提权）。"""
    rc, out = run_cmd(["whoami", "/groups"], timeout=10)
    if rc != 0:
        return False
    return "S-1-5-32-544" in out


# --------------------------------------------------------------------------- #
# 系统信息
# --------------------------------------------------------------------------- #
def computer_name() -> str:
    return os.environ.get("COMPUTERNAME", "UNKNOWN-PC")


def os_display_name() -> str:
    try:
        import platform

        return f"{platform.system()} {platform.release()} {platform.version()}"
    except Exception:  # pragma: no cover - 平台信息不可用时仅影响展示
        return "Windows"


def windows_build() -> int:
    raw = os.environ.get("OS_BUILD")
    if raw:
        try:
            return int(raw)
        except ValueError:
            pass
    return _build_from_registry()


def _build_from_registry() -> int:
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        ) as key:
            return int(winreg.QueryValueEx(key, "CurrentBuildNumber")[0])
    except (OSError, ValueError, ImportError):
        return 0


def now() -> float:
    return time.time()


# --------------------------------------------------------------------------- #
# 网卡快照（一次采集，多处复用）
# --------------------------------------------------------------------------- #
@dataclass
class AdapterInfo:
    """一块网络适配器的静态+动态状态。"""

    name: str
    description: str = ""
    status: str = ""
    link_speed: str = ""
    mac: str = ""
    if_index: int = 0
    interface_guid: str = ""
    media_type: str = ""
    ipv4: list[str] = field(default_factory=list)
    ipv6: list[str] = field(default_factory=list)
    prefix_len: int = 0
    gateway: str = ""
    dns_v4: list[str] = field(default_factory=list)
    dns_v6: list[str] = field(default_factory=list)
    dhcp: bool = False
    #: IP 层 MTU（NlMtu）。这是 netsh 读写的那一个，也是决定"能不能过大包"的那一个。
    #: **所有修复动作、检测判定、备份与回滚都必须用它**，不能用 link_mtu。
    mtu: int = 0
    #: 链路层 MTU（NDIS MtuSize）。由驱动决定，通常 ≥ ip MTU，改不动也不该改。
    #: 仅用于诊断展示：两者不等说明上层做了封装（VPN/PPPoE/隧道）。
    link_mtu: int = 0
    is_virtual: bool = False
    route_metric: int = 999999
    # Configured interface state, distinct from DHCP address-prefix evidence.
    ipv4_dhcp_enabled: bool | None = None
    # A typed empty provider row is evidence; no/ambiguous provider row is not.
    dns_v4_confirmed_empty: bool = False
    dns_v6_confirmed_empty: bool = False
    # Strict state of first legacy-selected IPv4, not proof of actual egress.
    ipv4_primary_address_state: str | None = None
    # In-memory only: do not trust a normalized alias/index for DHCP writes.
    dhcp_renew_identity_valid: bool = False

    @property
    def up(self) -> bool:
        return self.status.lower() == "up"

    @property
    def primary_ipv4(self) -> str:
        return self.ipv4[0] if self.ipv4 else ""

    def to_dict(self) -> dict[str, Any]:
        state = self.ipv4_primary_address_state
        return {
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "link_speed": self.link_speed,
            "mac": self.mac,
            "if_index": self.if_index,
            "interface_guid": self.interface_guid,
            "ipv4": self.ipv4,
            "ipv6": self.ipv6,
            "prefix_len": self.prefix_len,
            "gateway": self.gateway,
            "dns_v4": self.dns_v4,
            "dns_v6": self.dns_v6,
            "dns_v4_confirmed_empty": self.dns_v4_confirmed_empty,
            "dns_v6_confirmed_empty": self.dns_v6_confirmed_empty,
            "dhcp": self.dhcp,
            "ipv4_dhcp_enabled": self.ipv4_dhcp_enabled,
            "ipv4_primary_address_state": state if type(state) is str and state in _ADDRESS_STATES else None,
            "mtu": self.mtu,
            "link_mtu": self.link_mtu,
            "is_virtual": self.is_virtual,
        }


# 视为虚拟/隧道适配器的接口描述关键字。这些适配器不应参与 DNS 优化决策，
# 也不应被自动修改，避免破坏 VPN / 虚拟机的既定配置。
_VIRTUAL_HINTS = (
    "vmware", "virtualbox", "hyper-v", "vethernet", "tap-", "tun", "wintun",
    "loopback", "pseudo", "vpn", "wireguard", "zerotier", "docker", "wsl",
    "qmtap", "verykuai", "npcap", "bluetooth",
)


_ADAPTER_PS = r"""
# Distinguish a failed adapter enumeration from a successful empty inventory.
try {
    $adapters = Get-NetAdapter -ErrorAction Stop |
        Select-Object Name, InterfaceDescription, Status, LinkSpeed, MacAddress, ifIndex, InterfaceGuid, MtuSize, MediaType
} catch {
    exit 1
}
$addrs = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Select-Object InterfaceIndex, IPAddress, PrefixLength, PrefixOrigin, SuffixOrigin, AddressState
$addrs6 = Get-NetIPAddress -AddressFamily IPv6 -ErrorAction SilentlyContinue |
    Select-Object InterfaceIndex, IPAddress, PrefixOrigin, AddressState
$gws = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
    Select-Object InterfaceIndex, NextHop, RouteMetric, InterfaceMetric
$dns = Get-DnsClientServerAddress -ErrorAction SilentlyContinue |
    Select-Object InterfaceIndex, AddressFamily, ServerAddresses
# NlMtu 是 IP 层 MTU，正是 netsh interface ipv4 set subinterface mtu= 读写的那个。
# Get-NetAdapter 的 MtuSize 是 NDIS 链路层值，两者在有封装时并不相等
# （本机实测以太网 MtuSize=1500 / NlMtu=1492）。修复动作必须以 NlMtu 为准，
# 否则会出现"写入 1492 却读回 1500，verify 永久失败，回滚再把 1492 改成 1500"。
$nlmtu = Get-NetIPInterface -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Select-Object InterfaceIndex, NlMtu, InterfaceMetric, Dhcp
foreach ($a in $adapters) {
    $a | Add-Member -NotePropertyName Ips -NotePropertyValue @($addrs | Where-Object { $_.InterfaceIndex -eq $a.ifIndex } ) -Force
    $a | Add-Member -NotePropertyName Ips6 -NotePropertyValue @($addrs6 | Where-Object { $_.InterfaceIndex -eq $a.ifIndex } ) -Force
    $byIndex = @($nlmtu | Where-Object { $_.InterfaceIndex -eq $a.ifIndex })
    $nl = $byIndex | Select-Object -First 1
    $a | Add-Member -NotePropertyName IPv4Dhcp -NotePropertyValue $(if ($byIndex.Count -eq 1 -and $null -ne $nl.Dhcp) { [string]$nl.Dhcp } else { $null }) -Force
    $a | Add-Member -NotePropertyName NlMtu -NotePropertyValue $(if ($nl) { $nl.NlMtu } else { 0 }) -Force
    $a | Add-Member -NotePropertyName InterfaceMetric -NotePropertyValue $nl.InterfaceMetric -Force
    # 必须过滤掉 NextHop 为空 / 0.0.0.0 的 on-link 默认路由：这类路由的跃点
    # 常常比真实默认网关更低，排在第一位会把真实网关顶掉，最终 Gateway 为空、
    # route_metric 停在 999999，主网卡判定随之失真。
    $a | Add-Member -NotePropertyName Gateway -NotePropertyValue (@($gws | Where-Object { $_.InterfaceIndex -eq $a.ifIndex -and $_.NextHop -and $_.NextHop -ne '0.0.0.0' }) | Sort-Object { [int]$_.RouteMetric + [int]$_.InterfaceMetric } | Select-Object -First 1) -Force
    $a | Add-Member -NotePropertyName Dns -NotePropertyValue @($dns | Where-Object { $_.InterfaceIndex -eq $a.ifIndex }) -Force
}
$adapters
"""


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _parse_ipv4_dhcp_enabled(value: object) -> bool | None:
    """Parse the explicitly stringified NetTCPIP interface enum, not address origin."""
    if not isinstance(value, str):
        return None
    return {"enabled": True, "disabled": False}.get(value.strip().casefold())

_ADDRESS_STATES = ("invalid", "tentative", "duplicate", "deprecated", "preferred")


def _bound_first_ipv4_state(rows: list[Any], adapter_index: object, selected: object) -> str | None:
    """Bind only to the same single canonical address record for the legacy selection."""
    if (type(adapter_index) is not int or not 1 <= adapter_index <= 0xFFFFFFFF
            or type(selected) is not str):
        return None
    try:
        if str(ipaddress.IPv4Address(selected)) != selected:
            return None
    except ValueError:
        return None
    matches = [row for row in rows if type(row) is dict and type(row.get("IPAddress")) is str
               and row["IPAddress"] == selected]
    if (len(matches) != 1 or type(matches[0].get("InterfaceIndex")) is not int
            or matches[0]["InterfaceIndex"] != adapter_index):
        return None
    raw = matches[0].get("AddressState")
    if type(raw) is int and 0 <= raw < len(_ADDRESS_STATES):
        return _ADDRESS_STATES[raw]
    if type(raw) is str and raw.casefold() in _ADDRESS_STATES:
        return raw.casefold()
    return None


def collect_adapters() -> list[AdapterInfo]:
    """通过 CIM 一次性采集全部适配器信息（含 IP / 网关 / DNS）。"""
    raw = run_ps_json(_ADAPTER_PS, timeout=40, require_output=True)
    items = raw if isinstance(raw, list) else [raw]
    if not all(isinstance(item, dict) and isinstance(item.get("Name"), str) and item["Name"].strip()
               for item in items):
        raise PowerShellJSONError("PowerShell 返回了无效的网卡快照")
    out: list[AdapterInfo] = []
    for it in items:
        desc = (it.get("InterfaceDescription") or "").strip()
        name = (it.get("Name") or "").strip()
        blob = f"{name} {desc}".lower()
        ips = _as_list(it.get("Ips"))
        ipv4 = [str(i.get("IPAddress")) for i in ips if isinstance(i, dict) and i.get("IPAddress")]
        prefix = int(ips[0].get("PrefixLength") or 0) if ips and isinstance(ips[0], dict) else 0
        # IPv6 地址只取"首选"状态（PS 5.1 枚举序列化为整数 4，PS 7+ 为 "Preferred"），
        # 排除 Invalid(0)/Tentative(1)/Duplicate(2)/Deprecated(3)。
        ipv6 = [
            str(i.get("IPAddress"))
            for i in _as_list(it.get("Ips6"))
            if isinstance(i, dict)
            and i.get("IPAddress")
            and str(i.get("AddressState") if i.get("AddressState") is not None else "4").strip().lower()
            in ("4", "preferred")
        ]
        gw_obj = it.get("Gateway")
        gateway = ""
        route_metric = 999999
        if isinstance(gw_obj, dict) and gw_obj.get("NextHop") not in (None, "0.0.0.0", ""):
            gateway = str(gw_obj.get("NextHop"))
            try:
                # 部分系统的 Get-NetRoute 不返回接口跃点数，改从 IP 接口读取。
                cost = gw_obj.get("InterfaceMetric")
                if cost is None:
                    cost = it.get("InterfaceMetric")
                route_metric = int(gw_obj["RouteMetric"]) + int(cost)
            except (KeyError, TypeError, ValueError):
                route_metric = 999999
        dns_v4: list[str] = []
        dns_v6: list[str] = []
        v4_rows: list[object] = []
        v6_rows: list[object] = []
        for d in _as_list(it.get("Dns")):
            if not isinstance(d, dict):
                continue
            fam = d.get("AddressFamily")
            servers = [str(s) for s in _as_list(d.get("ServerAddresses")) if s]
            if str(fam) in ("2", "IPv4", "InterNetwork"):
                dns_v4 = servers
                v4_rows.append(d.get("ServerAddresses"))
            elif str(fam) in ("23", "IPv6", "InterNetworkV6"):
                dns_v6 = servers
                v6_rows.append(d.get("ServerAddresses"))
        # NlMtu 优先；取不到时退回 MtuSize 并记 0，由调用方决定是否可信。
        # 不能把 MtuSize 当作 IP MTU 用——那正是本模块曾经的缺陷。
        nl_mtu = it.get("NlMtu")
        link_mtu = it.get("MtuSize")
        out.append(
            AdapterInfo(
                name=name,
                description=desc,
                status=(it.get("Status") or "").strip(),
                link_speed=(it.get("LinkSpeed") or "").strip(),
                mac=(it.get("MacAddress") or "").strip(),
                if_index=int(it.get("ifIndex") or 0),
                interface_guid=(it.get("InterfaceGuid") or "").strip(),
                media_type=str(it.get("MediaType") or ""),
                ipv4=ipv4,
                ipv6=ipv6,
                prefix_len=prefix,
                gateway=gateway,
                dns_v4=dns_v4,
                dns_v6=dns_v6,
                dns_v4_confirmed_empty=v4_rows == [[]],
                dns_v6_confirmed_empty=v6_rows == [[]],
                # PS 5.1 把 PrefixOrigin.Dhcp 序列化为整数 3，PS 7+ 为字符串 "Dhcp"
                dhcp=any(
                    str(i.get("PrefixOrigin") or "").strip().lower() in ("3", "dhcp")
                    for i in ips
                    if isinstance(i, dict)
                ),
                ipv4_dhcp_enabled=_parse_ipv4_dhcp_enabled(it.get("IPv4Dhcp")),
                dhcp_renew_identity_valid=(
                    type(it.get("Name")) is str and it["Name"] == name
                    and type(it.get("ifIndex")) is int and 1 <= it["ifIndex"] <= 0xFFFFFFFF
                    and type(it.get("InterfaceGuid")) is str
                    and it["InterfaceGuid"] == it["InterfaceGuid"].strip()),
                mtu=int(nl_mtu) if isinstance(nl_mtu, (int, str))
                and str(nl_mtu).isdigit() else 0,
                link_mtu=int(link_mtu) if isinstance(link_mtu, (int, str))
                and str(link_mtu).isdigit() else 0,
                is_virtual=any(h in blob for h in _VIRTUAL_HINTS),
                route_metric=route_metric,
                ipv4_primary_address_state=_bound_first_ipv4_state(ips,it.get("ifIndex"),ipv4[0] if ipv4 else None),
            )
        )
    # 低代价的默认路由优先，物理网卡仅在同代价下优先。
    out.sort(key=lambda a: (not a.up, not a.gateway, a.route_metric, a.is_virtual, a.if_index))
    return out


def primary_adapter(adapters: list[AdapterInfo] | None = None) -> AdapterInfo | None:
    """挑选“当前正在承载上网流量”的网卡：已连接 + 有默认网关 + 总跃点数最低（同分时物理优先）。"""
    adapters = adapters if adapters is not None else collect_adapters()
    candidates = [a for a in adapters if a.up and a.gateway]
    if not candidates:
        candidates = [a for a in adapters if a.up and a.ipv4]
    if not candidates:
        return None
    return min(candidates, key=lambda a: (a.route_metric, a.is_virtual, a.if_index))


# --------------------------------------------------------------------------- #
# 文件与注册表辅助
# --------------------------------------------------------------------------- #
HOSTS_PATH = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          "System32", "drivers", "etc", "hosts")


def read_text_file(path: str, *, encoding: str = "utf-8") -> str:
    with open(path, "r", encoding=encoding, errors="surrogateescape", newline="") as fh:
        return fh.read()


def atomic_write(path: str, text: str, *, encoding: str = "utf-8") -> None:
    """完整写入同目录的新文件后再替换。失败保留旧文件，不回退到截断覆盖。"""
    directory = os.path.dirname(path) or "."
    tmp = os.path.join(directory, f".{os.path.basename(path)}.{uuid.uuid4().hex}.tmp")
    fh = open(tmp, "x", encoding=encoding, errors="surrogateescape", newline="")
    try:
        with fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


#: HOSTS 写入的原子替换重试节奏（秒）。首次立即尝试，失败后两次短暂退避。
#: 间隔刻意压得很短：DNS Client 的读句柄通常只是"抢占一瞬间"，
#: 但也不能在这里长时间阻塞 UI 线程。
HOSTS_WRITE_RETRY_DELAYS = (0.0, 0.05, 0.15)


def write_hosts_file(path: str, text: str, *, encoding: str = "utf-8") -> None:
    """写 HOSTS：先按严格原子语义替换，被读取锁挡住时回退为原地覆写。

    为什么 HOSTS 需要一条独立通道，而不是放宽 atomic_write：
        settings.json / 备份清单依赖"替换失败就整份留下旧文件"的语义，
        一旦回退成截断覆盖，磁盘满或断电会留下半截 JSON。
        而 HOSTS 的现场正好相反——Windows 11 上 DNS Client（dnscache）
        与安全软件常年持读句柄，os.replace(tmp, hosts) 稳定返回
        WinError 5，整条原子路径几乎不可用，清理与回滚都会红着脸失败。
        两者的取舍不同，所以分成两个函数，而不是给 atomic_write 加开关。

    安全边界（任何一条被破坏都会把"修 hosts"变成"写坏任意系统文件"）：
        * 符号链接一律拒绝：否则一次写入会被重定向到链接目标；
        * 编码先在内存里完成（raw）：保证 open(path, "wb") 之后不会再因
          编码异常抛错，留下被截断一半的文件；
        * 原地覆写只在"目标已存在且是常规文件"时启用。目标不存在时不得
          新建——那等于把 atomic_write 的失败伪装成成功，还会绕过
          hosts.restore_default 的"临时文件落盘 + rename"创建前校验；
        * 没有管理员权限时 open(path, "wb") 同样抛 PermissionError，
          不会被吞成"写入成功"。
    """
    if os.path.islink(path):
        raise ValueError(f"拒绝写入符号链接目标: {path}")
    # 先编码：这一步抛异常时文件还没被打开，原文件完好无损。
    raw = text.encode(encoding, errors="surrogateescape")

    last_exc: PermissionError | None = None
    for delay in HOSTS_WRITE_RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            atomic_write(path, text, encoding=encoding)
            return
        except PermissionError as exc:
            last_exc = exc

    # 走到这里说明每一次原子替换都被拒绝。只有"锁而不是权限"的情形才允许
    # 回退：WinError 5（拒绝访问）/32（共享冲突）/None（非 Windows 或包装过的
    # PermissionError）。若是 EPERM 之类明确的无权限，回退也只会再抛一次。
    if (getattr(last_exc, "winerror", None) in (None, 5, 32)
            and os.path.isfile(path) and not os.path.islink(path)):
        with open(path, "wb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        return
    raise last_exc


def flush_dns_cache() -> tuple[int, str]:
    return run_cmd(["ipconfig", "/flushdns"], timeout=15)


def app_data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "LanPulse")
    os.makedirs(path, exist_ok=True)
    return path


IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def is_valid_ipv4(text: str) -> bool:
    parts = text.split(".")
    if len(parts) != 4:
        return False
    try:
        return all(0 <= int(p) <= 255 and p.isdigit() for p in parts)
    except ValueError:
        return False


__all__ = [
    "CREATE_NO_WINDOW",
    "IS_WINDOWS",
    "HOSTS_PATH",
    "HOSTS_WRITE_RETRY_DELAYS",
    "AdapterInfo",
    "app_data_dir",
    "atomic_write",
    "collect_adapters",
    "computer_name",
    "decode_console",
    "flush_dns_cache",
    "is_admin_account",
    "is_elevated",
    "is_valid_ipv4",
    "now",
    "os_display_name",
    "primary_adapter",
    "read_text_file",
    "run_cmd",
    "run_ps",
    "run_ps_json",
    "windows_build",
    "write_hosts_file",
]
