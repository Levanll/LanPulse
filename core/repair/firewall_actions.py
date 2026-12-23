"""防火墙开关修复动作。

现实场景：装了某个"安全优化"工具或游戏加速器后，Windows 防火墙的三个 profile
被静默关掉，用户既没察觉也没有提示。这条动作把被关掉的 profile 全部打开。

只做开启方向，不做"按检测结果随意开关"：把防火墙关掉永远不该是本软件的建议，
哪怕用户觉得它挡了某个程序。
"""
from __future__ import annotations

from typing import Any

from .. import platform_win as pw
from ..models import ActionState, ActionResult, ChangePreview
from ..i18n import t
from .base import (
    BaseAction,
    FIREWALL_PROFILES,
    netsh_firewall_set,
    read_firewall_profiles,
    register_action,
)

_PROFILE_LABEL = {key: zh for key, zh, _ in FIREWALL_PROFILES}


def _label(profile: str) -> str:
    return _PROFILE_LABEL.get(profile, profile)


@register_action("firewall.ensure_enabled")
class FirewallEnsureEnabledAction(BaseAction):
    """把三个防火墙配置文件全部置为开启。"""

    action_id = "firewall.ensure_enabled"

    def preview(self, ctx: Any) -> ChangePreview:
        profiles = read_firewall_profiles()
        off = [p for p, state in profiles.items() if state != "ON"]
        before = "；".join(f"{_label(p)}={profiles[p]}" for p in profiles)
        if not off:
            return ChangePreview(
                target="Windows 防火墙（域 / 专用 / 公用）",
                before=before,
                after="保持全部开启，无需修改",
                note="三个配置文件都已开启时不会执行任何命令",
            )
        return ChangePreview(
            target="Windows 防火墙（域 / 专用 / 公用）",
            before=before,
            after="；".join(f"{_label(p)}=ON" for p in profiles),
            note=f"当前关闭的是 {'、'.join(_label(p) for p in off)}；"
                 f"开启后可能需要在防火墙里为特定程序放行",
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        profiles = read_firewall_profiles()
        key = "firewall:profiles"
        store.capture_state(
            session,
            key=key,
            kind="firewall",
            label="防火墙配置文件开关状态",
            payload={"profiles": profiles},
        )
        return [key]

    def apply(self, ctx: Any) -> ActionResult:
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        try:
            before = read_firewall_profiles()
        except (RuntimeError, OSError):
            result.state = ActionState.FAILED
            result.verified = False
            result.message = t("repair.firewall.read_unconfirmed")
            result.finished_at = pw.now()
            return result
        already_on = [p for p, state in before.items() if state == "ON"]

        if len(already_on) == len(before):
            result.state = ActionState.SKIPPED
            result.message = "三个防火墙配置文件均已开启，无需修改"
            result.finished_at = pw.now()
            return result

        # 逐个 profile 设置，遇失败停止；先前成功返回的命令可能已改变状态。
        for profile in before:
            if before[profile] == "ON":
                continue
            try:
                netsh_firewall_set(profile, True)
            except (RuntimeError, OSError):
                result.state = ActionState.FAILED
                result.verified = False
                result.message = t("repair.firewall.write_unconfirmed", profile=t("profile." + profile))
                result.finished_at = pw.now()
                return result
            result.detail.append(t("repair.firewall.command_returned", profile=t("profile." + profile)))
        result.finished_at = pw.now()
        result.message = t("repair.firewall.commands_done")
        result.detail.append("提示：如有程序被防火墙拦下，可在「允许应用通过防火墙」中放行")
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        try:
            profiles = read_firewall_profiles()
        except (RuntimeError, OSError):
            return False, t("repair.firewall.read_unconfirmed")
        off = [p for p, state in profiles.items() if state != "ON"]
        if off:
            return False, f"仍有配置文件未开启：{'、'.join(_label(p) for p in off)}"
        return True, t("repair.firewall.readback_on")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="firewall",
                                      action_id=self.action_id)


__all__ = ["FirewallEnsureEnabledAction"]
