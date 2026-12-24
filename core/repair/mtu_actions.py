"""MTU compatibility entry point, paused until a recoverable persistent baseline exists.

The adapter collector reports IPv4 IP-layer MTU from the active policy store.
It does not capture the earlier persistent policy. A persistent setter would
overwrite an unrecorded state; a path sample cannot authorize that change.
Keep explicit parameter validation and historical receipts, but fail closed
at every write/verify entry. No network command is issued by this action.
"""
from __future__ import annotations

from typing import Any

from ..i18n import t
from ..models import ActionResult, ChangePreview
from .base import BaseAction, register_action

MTU_MIN = 1280
MTU_MAX = 1500
MTU_COMMON = (1500, 1492, 1480, 1472, 1460, 1400)  # Historical compatibility constant.


@register_action("mtu.optimize")
class MtuOptimizeAction(BaseAction):
    """Retain explicit advanced-call compatibility without persistent writes."""

    action_id = "mtu.optimize"

    def __init__(self, target_mtu: int | None) -> None:
        # 注意这里是**必填参数**（无默认值）：注册表据此把本动作标记为
        # "需要构造参数"，从而不会被 all_actions() 无参实例化，也就不会
        # 出现"用默认值偷偷改了 MTU"的可能。
        if target_mtu is None:
            raise ValueError(
                "mtu.optimize 需要 target_mtu 参数（1280-1500），当前为 None；"
                "调用方必须独立确认适用的网卡配置，不能从单个路径样本推断"
            )
        if isinstance(target_mtu, bool) or not isinstance(target_mtu, int):
            raise ValueError(
                f"mtu.optimize 的 target_mtu 必须是整数，收到 "
                f"{type(target_mtu).__name__}: {target_mtu!r}"
            )
        if not (MTU_MIN <= target_mtu <= MTU_MAX):
            raise ValueError(
                f"mtu.optimize 的 target_mtu 必须在 {MTU_MIN}-{MTU_MAX} 之间，"
                f"收到 {target_mtu}；超出该范围会破坏链路，拒绝执行（不做钳位）"
            )
        self.target_mtu = int(target_mtu)

    def available(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.mtu.persistent_baseline_unavailable")

    def preview(self, ctx: Any) -> ChangePreview:
        return ChangePreview(
            target=t("action.mtu.optimize.title"),
            before=t("common.unknown"),
            after=t("repair.mtu.requested_unavailable", value=self.target_mtu),
            note=t("preview.mtu.note"),
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        # The manual backup page retains a separate active observation only.
        raise ValueError(t("repair.mtu.persistent_baseline_unavailable"))

    def apply(self, ctx: Any) -> ActionResult:
        raise ValueError(t("repair.mtu.persistent_baseline_unavailable"))

    def verify(self, ctx: Any) -> tuple[bool, str]:
        # No current-primary/ifIndex fallback and no stale apply receipt.
        return False, t("repair.mtu.persistent_baseline_unavailable")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="mtu",
                                      action_id=self.action_id)


__all__ = ["MTU_MAX", "MTU_MIN", "MtuOptimizeAction"]
