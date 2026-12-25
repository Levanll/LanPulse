"""WinINET proxy compatibility actions; scoped write and automatic restore paused.

Historical reg:wininet receipts export the whole Internet Settings subtree and
cannot establish same-user, exact changed-value restoration. No new capture,
write, notification or verification is attempted while this is unresolved.
The independent read-only proxy diagnosis and Settings navigation are unchanged.
"""
from __future__ import annotations

from typing import Any

from ..i18n import t
from ..models import ActionResult, ChangePreview
from .base import BaseAction, register_action

WININET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
WININET_KEY_FULL = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"


class _PausedProxyAction(BaseAction):
    def available(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.proxy_pause.unavailable")

    def preview(self, ctx: Any) -> ChangePreview:
        return ChangePreview(target=t("action." + self.action_id + ".title"),
                             before=t("repair.proxy_pause.record_only"),
                             after=t("repair.proxy_pause.unavailable"),
                             note=t("repair.proxy_pause.record_only"))

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        raise ValueError(t("repair.proxy_pause.unavailable"))

    def apply(self, ctx: Any) -> ActionResult:
        raise ValueError(t("repair.proxy_pause.unavailable"))

    def verify(self, ctx: Any) -> tuple[bool, str]:
        return False, t("repair.proxy_pause.unavailable")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind
        return rollback_items_of_kind(store, session, ctx, kind="registry",
                                      action_id=self.action_id)


@register_action("proxy.reset")
class ProxyResetAction(_PausedProxyAction):
    """Compatibility registration; manual WinINET write and rollback paused."""
    action_id = "proxy.reset"


@register_action("proxy.restore_auto")
class ProxyRestoreAutoAction(_PausedProxyAction):
    """Compatibility registration; manual WinINET write and rollback paused."""
    action_id = "proxy.restore_auto"


__all__ = ["ProxyResetAction", "ProxyRestoreAutoAction", "WININET_KEY", "WININET_KEY_FULL"]
