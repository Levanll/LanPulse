"""网卡 / IP 层修复动作。

两条动作都会短暂或显著影响网络，因此都排在执行顺序的后段：
    adapter.renew_dhcp  —— 可能暂时断网，验收仅涉及地址状态
    adapter.reset_stack —— 历史需重启动作，当前完整重置与自动回滚暂停

为什么要备份"看起来幂等"的 renew：renew 有可能拿到与原来不同的地址（路由器
租约表被刷新、DHCP 服务器换了），用户的端口转发、共享打印、静态映射会全部
失效。备份记录原配置供核对，不会自动恢复 DHCP 租约。
"""
from __future__ import annotations

import time
import ipaddress
from typing import Any

from .. import platform_win as pw
from ..models import ActionState, ActionResult, ChangePreview
from ..i18n import t
from ..dhcp_suggestions import (
    DhcpTarget, can_suggest_ipv4_renew, canonical_dhcp_guid,
    dhcp_target_identity, resolve_dhcp_target,
)
from .base import (
    BaseAction,
    register_action,
    virtual_primary_blocked,
)
from .tcp_actions import TCPIP_PARAMS, WINSOCK_PARAMS

_RESTART_NOTE = "该操作需要重启计算机才能完全生效"


def _dhcp_status_hint(rc: int) -> str:
    # run_cmd uses these fixed sentinels for timeout and execution failure;
    # do not parse localized command output or infer the network's condition.
    if rc == -1:
        return t("repair.dhcp.command_timeout")
    if rc == -2:
        return t("repair.dhcp.command_launch_failed")
    return ""


def _dhcp_command_receipt(command: str, alias: str, rc: int) -> list[str]:
    # Only fixed release/renew phases, selected target and numeric return codes
    # are retained; stdout/stderr and exception text may contain local data.
    lines = [t("detail.ipconfig_rc", command=command, alias=alias, rc=rc),
             t("repair.dhcp.output_omitted")]
    hint = _dhcp_status_hint(rc)
    if hint:
        lines.append(hint)
    return lines


def _dhcp_failure_next(message: str) -> str:
    return message + "\n" + t("repair.dhcp.failure_next")


# --------------------------------------------------------------------------- #
# adapter.renew_dhcp
# --------------------------------------------------------------------------- #
@register_action("adapter.renew_dhcp")
class AdapterRenewDhcpAction(BaseAction):
    """对主网卡执行 release + renew。

    用于修复 169.254 开头的 APIPA 地址、以及租约到期后没能续上的情况。
    执行期间网络会中断，这是预期行为而非故障。
    """

    action_id = "adapter.renew_dhcp"
    # release/renew 的等待时间。renew 在弱信号 Wi-Fi 上可能超过 10 秒，
    # 超时设得太短会把正常过程误判成失败。
    release_timeout = 30.0
    renew_timeout = 60.0
    settle_seconds = 1.0

    def __init__(self) -> None:
        self._planned_target: DhcpTarget | None = None
        self._prepared_target: DhcpTarget | None = None

    def bind_plan_target(self, target: DhcpTarget) -> None:
        """Engine-only, in-memory binding; never included in persisted plan data."""
        self._planned_target = target
        self._prepared_target = None

    def available(self, ctx: Any) -> tuple[bool, str]:
        supported, reason = virtual_primary_blocked(ctx)
        if not supported:
            return supported, reason
        try:
            self._target(ctx)
        except Exception:
            return False, t("repair.dhcp.target_unconfirmed")
        return True, ""

    def preview(self, ctx: Any) -> ChangePreview:
        primary, _ = self._target(ctx)
        current = primary.primary_ipv4 or "无 IP"
        flag = "（APIPA 无效地址）" if current.startswith("169.254.") else ""
        return ChangePreview(
            target=f"{primary.name} / IPv4 地址与租约",
            before=f"{current}{flag}，地址来源={'DHCP' if primary.dhcp else '静态或未知'}",
            after="重新向 DHCP 服务器申请地址；成功后可能得到与当前不同的 IP",
            note=t("preview.adapter_renew.note"),
        )

    @staticmethod
    def _target(ctx):
        primary = getattr(ctx, "primary", None)
        target = dhcp_target_identity(primary)
        if (target is None or not can_suggest_ipv4_renew(primary)
                or resolve_dhcp_target(getattr(ctx, "adapters", None), target,
                                       require_origin=True) is not primary):
            raise ValueError(t("repair.dhcp.target_unconfirmed"))
        return primary, target

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        self._prepared_target = None
        primary, target = self._target(ctx)
        if self._planned_target is not None and target != self._planned_target:
            raise ValueError(t("repair.dhcp.target_unconfirmed"))
        key = f"ipconfig:{primary.interface_guid}"
        store.capture_state(
            session,
            key=key,
            kind="dhcp",
            label=f"{primary.name} 的 IP 租约信息",
            payload={
                "interface_guid": primary.interface_guid,
                "interface_index": primary.if_index,
                "alias": primary.name,
                "ipv4": list(primary.ipv4),
                "prefix_len": primary.prefix_len,
                "gateway": primary.gateway,
                "dhcp": primary.dhcp,
                "dns": list(primary.dns_v4),
                "mtu": primary.mtu,
            },
        )
        if self._planned_target == target:
            self._prepared_target = target
        return [key]

    def apply(self, ctx: Any) -> ActionResult:
        target = self._prepared_target
        self._prepared_target = None
        self._planned_target = None
        if target is None:
            raise ValueError(t("repair.dhcp.target_unconfirmed"))
        try:
            rows = pw.collect_adapters()
            primary = resolve_dhcp_target(rows, target, require_origin=True)
            if primary is None or pw.primary_adapter(rows) is not primary:
                raise ValueError(t("repair.dhcp.target_unconfirmed"))
        except Exception:
            raise ValueError(t("repair.dhcp.target_unconfirmed")) from None
        alias = target[2]
        # Point-in-time check, not an atomic binding of ipconfig to a GUID.
        remember_target_guid(ctx, self.action_id, primary.interface_guid)
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        original_ip = primary.primary_ipv4
        before_ip = original_ip or t("common.none")

        try:
            rc_rel, _output = pw.run_cmd(["ipconfig", "/release", alias],
                                         timeout=self.release_timeout)
            if type(rc_rel) is not int:
                raise ValueError("invalid release command status")
        except Exception:
            # Preserve the engine's existing exception/failure path, but
            # never pass the provider's exception text to the receipt.
            raise ValueError(t("repair.dhcp.release_status_unconfirmed")) from None
        result.detail.extend(_dhcp_command_receipt("release", alias, rc_rel))

        # release 失败不直接中止：某些网卡（尤其 USB 网卡 / 虚拟机）不支持 release，
        # 但 renew 仍然有效。真正决定成败的是 renew 之后有没有拿到可用地址。
        if rc_rel != 0:
            result.detail.append(t("repair.dhcp.release_uncertain", rc=rc_rel))

        try:
            time.sleep(self.settle_seconds)
            # Release may remove all addresses: only fresh explicit DHCP
            # mode/identity/link are required here, not DHCP prefix origin.
            if resolve_dhcp_target(pw.collect_adapters(), target, require_origin=False) is None:
                raise ValueError(t("repair.dhcp.target_unconfirmed"))
        except Exception:
            result.state = ActionState.FAILED
            result.verified = False
            result.message = t("repair.dhcp.post_release_stop")
            result.error = t("repair.dhcp.post_release_stop")
            result.finished_at = pw.now()
            return result

        try:
            rc_new, _output = pw.run_cmd(["ipconfig", "/renew", alias],
                                         timeout=self.renew_timeout)
            if type(rc_new) is not int:
                raise ValueError("invalid renew command status")
        except Exception:
            raise ValueError(_dhcp_failure_next(t("repair.dhcp.renew_status_unconfirmed"))) from None
        result.detail.extend(_dhcp_command_receipt("renew", alias, rc_new))
        result.finished_at = pw.now()

        if rc_new != 0:
            result.state = ActionState.FAILED
            result.message = t("msg.renew_failed")
            status = t("err.renew_failed", rc=rc_new, out=t("repair.dhcp.output_omitted"),
                       ip=before_ip)
            hint = _dhcp_status_hint(rc_new)
            result.error = _dhcp_failure_next(status + ("\n" + hint if hint else ""))
            return result

        # 现采集一次，用真实结果说话（renew 返回 0 也可能拿到 APIPA）
        try:
            latest = _unique_adapter_by_guid(primary.interface_guid)
        except Exception:
            latest = None
        if latest is None:
            result.state = ActionState.FAILED
            result.message = t("msg.renew_adapter_missing")
            result.error = _dhcp_failure_next(t("repair.dhcp.readback_target_unconfirmed",
                                               guid=primary.interface_guid, alias=alias))
            return result

        new_ip = latest.primary_ipv4
        if not new_ip:
            result.state = ActionState.FAILED
            result.message = t("msg.renew_no_ip")
            result.error = _dhcp_failure_next(t("err.renew_no_ip"))
            return result
        if new_ip.startswith("169.254."):
            result.state = ActionState.FAILED
            result.message = t("msg.renew_apipa")
            result.error = _dhcp_failure_next(t("err.renew_apipa", ip=new_ip))
            return result

        result.message = t("msg.renew_done", old=before_ip, new=new_ip)
        result.detail.append(t("detail.new_ip", ip=new_ip, prefix=latest.prefix_len,
                               gateway=latest.gateway or t("common.none")))
        if original_ip and original_ip != new_ip:
            result.detail.append(t("detail.ip_changed", old=original_ip))
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        # verify 是对 apply 结果的独立复核，必须重新采集而不是读 ctx 缓存
        try:
            latest = _unique_adapter_by_guid(_remembered_guid(ctx, self.action_id))
        except Exception:
            # Keep the existing failed verification semantics without raw provider errors.
            return False, t("repair.dhcp.verify_read_unconfirmed")
        if latest is None:
            return False, t("msg.verify_no_adapter")
        if latest.ipv4_dhcp_enabled is not True:
            return False, t("repair.dhcp.verify_mode_unconfirmed")
        ip = latest.primary_ipv4
        if not ip:
            return False, t("msg.verify_no_ip", name=latest.name)
        address = _canonical_ipv4(ip)
        if address is None:
            return False, t("msg.renew_verify_invalid_ipv4")
        if address.is_link_local:
            return False, t("msg.verify_apipa", name=latest.name, ip=ip)
        if address.packed[0] in (0, 127) or address.packed[0] >= 224:
            return False, t("msg.renew_verify_invalid_ipv4")
        state = getattr(latest, "ipv4_primary_address_state", None)
        if type(state) is not str or state not in ("invalid", "tentative", "duplicate", "deprecated", "preferred"):
            return False, t("msg.renew_verify_state_unknown")
        if state == "tentative":
            return False, t("msg.renew_verify_tentative")
        if state != "preferred":
            label = {"invalid": t("check.ip.state.invalid"), "duplicate": t("check.ip.state.duplicate"),
                     "deprecated": t("check.ip.state.deprecated")}[state]
            return False, t("msg.renew_verify_nonpreferred", state=label)
        return True, t("msg.verify_ip_ok", name=latest.name, ip=ip)

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="dhcp",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# adapter.reset_stack
# --------------------------------------------------------------------------- #
@register_action("adapter.reset_stack")
class AdapterResetStackAction(BaseAction):
    """Compatibility registration: full-stack reset and automatic restore paused."""

    action_id = "adapter.reset_stack"

    def available(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.stack.paused")

    def preview(self, ctx: Any) -> ChangePreview:
        return ChangePreview(target=t("action.adapter.reset_stack.title"),
                             before=t("repair.stack.record_only"),
                             after=t("repair.stack.paused"),
                             note=t("repair.stack.record_only"))

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        raise ValueError(t("repair.stack.paused"))

    def apply(self, ctx: Any) -> ActionResult:
        raise ValueError(t("repair.stack.paused"))

    def verify(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.stack.paused")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind
        return rollback_items_of_kind(store, session, ctx, kind="registry",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# 辅助
# --------------------------------------------------------------------------- #
def _canonical_ipv4(raw: object) -> ipaddress.IPv4Address | None:
    if type(raw) is not str:
        return None
    try:
        address = ipaddress.IPv4Address(raw)
    except ValueError:
        return None
    return address if str(address) == raw else None


def _unique_adapter_by_guid(guid: str) -> pw.AdapterInfo | None:
    """One fresh verify read; ambiguity is not evidence of successful renewal."""
    canonical = canonical_dhcp_guid(guid)
    if canonical is None:
        return None
    matches = [adapter for adapter in pw.collect_adapters()
               if canonical_dhcp_guid(getattr(adapter, "interface_guid", None)) == canonical]
    # Count the projected matching rows first, even if a raw identity was
    # normalized or invalid. An invalid duplicate cannot be filtered away.
    return (matches[0] if len(matches) == 1
            and getattr(matches[0], "dhcp_renew_identity_valid", None) is True else None)


def _remembered_guid(ctx: Any, key: str) -> str:
    """apply 阶段把目标 GUID 记在 ctx 缓存里，供 verify 精确定位同一块网卡。

    为什么不在 verify 里再调 ctx.primary：renew 之后 primary 可能已经换了
    （比如原先主网卡暂时掉线），那会变成"校验了另一块网卡"。
    """
    store = getattr(ctx, "_cache", None)
    if isinstance(store, dict):
        return str(store.get(f"repair:target_guid:{key}") or "")
    return ""


def remember_target_guid(ctx: Any, key: str, guid: str) -> None:
    store = getattr(ctx, "_cache", None)
    if isinstance(store, dict):
        store[f"repair:target_guid:{key}"] = guid


__all__ = ["AdapterRenewDhcpAction", "AdapterResetStackAction", "remember_target_guid"]
