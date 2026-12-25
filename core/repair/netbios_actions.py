"""Historical NetBIOS action ID, deliberately unavailable until a scoped receipt exists."""
from __future__ import annotations

from typing import Any

from ..models import ActionResult, ChangePreview
from ..i18n import t
from .base import BaseAction, register_action

# Historical identifiers, not restoration authority.
NETBT_ROOT = r"SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces"
NETBIOS_DISABLED = 2


@register_action("netbios.disable_public")
class NetbiosDisablePublicAction(BaseAction):
    action_id = "netbios.disable_public"

    def available(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.netbios_pause.unavailable")

    def preview(self, ctx: Any) -> ChangePreview:
        return ChangePreview(
            target="NetBIOS over TCP/IP",
            before=t("repair.netbios_pause.record_only"),
            after=t("repair.netbios_pause.unavailable"),
            note=t("repair.netbios_pause.unavailable"),
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        raise ValueError(t("repair.netbios_pause.unavailable"))

    def apply(self, ctx: Any) -> ActionResult:
        raise ValueError(t("repair.netbios_pause.unavailable"))

    def verify(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.netbios_pause.unavailable")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="netbios",
                                      action_id=self.action_id)


__all__ = ["NETBIOS_DISABLED", "NETBT_ROOT", "NetbiosDisablePublicAction"]
