"""修复动作 id 与元数据的单一来源。

检测单元只输出 action_id，UI 只按 id 查元数据，修复引擎只按 id 派发实现。
三方解耦，新增修复能力只需在此登记 + 在 core/repair/actions 里实现。
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import ActionResult, ActionState, RiskLevel


STACK_RESET_IDS = frozenset(("tcp.reset_stack", "adapter.reset_stack"))
PROXY_PAUSED_IDS = frozenset(("proxy.reset", "proxy.restore_auto"))
NETBIOS_PAUSED_IDS = frozenset(("netbios.disable_public",))
PAUSED_SELECTION_IDS = STACK_RESET_IDS | PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS


def stack_restart_pending(result: ActionResult) -> bool:
    """A successful reset command receipt is not an observed effect."""
    return (result.action_id in STACK_RESET_IDS
            and result.state is ActionState.APPLIED and result.verified is None)


@dataclass(frozen=True)
class ActionMeta:
    action_id: str
    title: str
    risk: RiskLevel
    description: str
    requires_elevation: bool = True
    default_selected: bool = True
    # 同一秒级事务内互相冲突的动作（例如同时改 DNS 到两个不同方案）
    conflicts_with: tuple[str, ...] = ()
    #: 该动作需要重启才能完全生效。
    #:
    #: 保留历史重置协议栈的待重启标记。当前完整重置及自动回滚已暂停；
    #: 部分注册表备份在重启前后都不能证明恢复原状态。
    needs_restart: bool = False


ACTIONS: dict[str, ActionMeta] = {
    # ---------------- DNS ----------------
    "dns.flush_cache": ActionMeta(
        action_id="dns.flush_cache",
        title="清空 DNS 解析缓存",
        risk=RiskLevel.LOW,
        description="清除 Windows DNS 客户端的动态缓存（包括失败查询），可能帮助排查过期解析。"
                    "不修改 DNS 设置或 HOSTS 文件，旧缓存不可恢复，不保证网站恢复访问。",
        requires_elevation=False,
    ),
    "dns.set_public": ActionMeta(
        action_id="dns.set_public",
        title="切换至公共 DNS 服务器",
        risk=RiskLevel.MEDIUM,
        description="将当前上网网卡的 DNS 改为公共 DNS（默认阿里 223.5.5.5 / 腾讯 119.29.29.29）。"
                    "备份 IPv4 DNS 来源、服务器和注册模式；并非完整 DNS 设置备份。",
        default_selected=False,
    ),
    "dns.restore_dhcp": ActionMeta(
        action_id="dns.restore_dhcp",
        title="DNS 恢复为自动获取",
        risk=RiskLevel.LOW,
        description="把网卡 DNS 改回由路由器 / DHCP 自动下发，仅当 DHCP 是所需 DNS 来源时使用，受管理网络请咨询 IT。",
    ),
    # ---------------- HOSTS ----------------
    "hosts.clean_bad_lines": ActionMeta(
        action_id="hosts.clean_bad_lines",
        title="清理 HOSTS 中的异常记录",
        risk=RiskLevel.MEDIUM,
        description="完整备份后，仅移除符合条件的可疑单域名整行；混合域名、行内注释或不明确格式会阻止全部清理。"
                    "请先核对是否为有意设置。",
        default_selected=False,
    ),
    "hosts.restore_default": ActionMeta(
        action_id="hosts.restore_default",
        title="HOSTS 恢复为系统默认模板",
        risk=RiskLevel.HIGH,
        description="用 Windows 原始默认 hosts 覆盖当前文件。会丢失用户自己添加的全部自定义记录，"
                    "因此默认不勾选，且执行前强制二次确认。",
        default_selected=False,
    ),
    # ---------------- TCP/IP 参数 ----------------
    "tcp.autotuning": ActionMeta(
        action_id="tcp.autotuning",
        title="恢复 TCP 接收窗口自动调节",
        risk=RiskLevel.MEDIUM,
        description="把 TCP autotuning 级别恢复为 normal。被手动关掉会导致高延迟链路吞吐骤降。",
    ),
    "tcp.heuristics": ActionMeta(
        action_id="tcp.heuristics",
        title="关闭启发式窗口缩放限制",
        risk=RiskLevel.MEDIUM,
        description="窗口缩放启发式在 Windows 10 1803 之后已被系统废弃，修改不会产生实际效果。"
                    "保留此项仅为兼容旧系统；在现行 Windows 上执行会被自动跳过。",
        default_selected=False,
    ),
    "tcp.reset_stack": ActionMeta(
        action_id="tcp.reset_stack",
        title="重置 TCP/IP 协议栈（暂不可执行）",
        risk=RiskLevel.HIGH,
        description="暂停完整协议栈重置及自动回滚。旧备份仅含部分注册表参数，重启前后均不能证明恢复原状态；"
                    "保留历史需重启标记与高级调用 ID，不自动推荐。",
        default_selected=False,
        needs_restart=True,
    ),
    # ---------------- 代理 ----------------
    "proxy.reset": ActionMeta(
        action_id="proxy.reset",
        title="关闭 WinINET 手动代理并删除服务器地址（暂不可用）",
        risk=RiskLevel.MEDIUM,
        default_selected=False,
        description="暂停 WinINET 手动代理写入及自动回滚；旧整项注册表快照无法确认同一用户或仅恢复所改值。可核对 Windows 代理设置，受管理环境咨询 IT。",
    ),
    "proxy.restore_auto": ActionMeta(
        action_id="proxy.restore_auto",
        title="关闭静态代理并保留地址（暂不可用）",
        risk=RiskLevel.LOW,
        default_selected=False,
        description="暂停 WinINET 静态代理写入及自动回滚；旧整项注册表快照无法确认同一用户或仅恢复所改值。可核对 Windows 代理设置，受管理环境咨询 IT。",
    ),
    # ---------------- 网卡 / IP ----------------
    "adapter.renew_dhcp": ActionMeta(
        action_id="adapter.renew_dhcp",
        title="重新获取 IP 地址（DHCP 续租）",
        risk=RiskLevel.HIGH,
        default_selected=False,
        description="使用计划准备时的当前合格网卡（此对话框不选择具体网卡）。仅限明确启用 IPv4 DHCP、已有 DHCP 地址来源证据且身份唯一的网卡。释放前及续租前均重新核对身份与模式；这些检查仅反映当时观测，并非原子操作。若第二次核对失败，不下发续租，可能仍然断网。备份记录原地址与网关，但无法自动恢复租约。地址层校验不验证互联网可达。",
    ),
    "adapter.reset_stack": ActionMeta(
        action_id="adapter.reset_stack",
        title="重置 Winsock 目录与 TCP/IP 协议栈（暂不可执行）",
        risk=RiskLevel.HIGH,
        description="暂停完整协议栈重置及自动回滚。旧备份仅含部分注册表参数，重启前后均不能证明恢复原状态；"
                    "保留历史需重启标记与高级调用 ID，不自动推荐。",
        default_selected=False,
        needs_restart=True,
    ),
    # ---------------- MTU ----------------
    "mtu.optimize": ActionMeta(
        action_id="mtu.optimize",
        title="持久修改网卡 MTU（暂不可执行）",
        risk=RiskLevel.MEDIUM,
        description="保留高级调用的参数兼容，但当前暂停持久写入与自动回滚。备份只记录当时活动 MTU，无法确认原持久策略。单目标探测不足以推荐此动作。",
        default_selected=False,
    ),
    # ---------------- 其它 ----------------
    "firewall.ensure_enabled": ActionMeta(
        action_id="firewall.ensure_enabled",
        title="重新启用 Windows 防火墙",
        risk=RiskLevel.MEDIUM,
        description="当检测到防火墙域配置被意外关闭时，恢复为开启状态。",
    ),
    "netbios.disable_public": ActionMeta(
        action_id="netbios.disable_public",
        title="持久禁用 NetBIOS over TCP/IP（高级动作已暂停）",
        risk=RiskLevel.MEDIUM,
        description="NetBIOS 写入及自动回滚暂停。旧备份不能证明实际写入或可靠还原，仅供核对；受管理网络请咨询 IT。",
        default_selected=False,
    ),
}


def meta(action_id: str) -> ActionMeta | None:
    return ACTIONS.get(action_id)


def describe(action_id: str) -> str:
    m = ACTIONS.get(action_id)
    return m.title if m else action_id


__all__ = ["ActionMeta", "ACTIONS", "meta", "describe", "STACK_RESET_IDS", "PROXY_PAUSED_IDS", "NETBIOS_PAUSED_IDS", "PAUSED_SELECTION_IDS", "stack_restart_pending"]
