r"""NetBIOS over TCP/IP 修复动作。

历史动作 ID 保留为显式高级兼容调用，不由 IP 地址或体检推断配置适用性。
旧式名称解析及共享访问可能依赖 NBT，受管理环境应由 IT 核实。
写的是 `NetbiosOptions` DWORD：
    0 = 由 DHCP 决定（默认）
    1 = 启用
    2 = 禁用   <- 本动作
注册表路径是 `NetBT\Parameters\Interfaces\Tcpip_{GUID}`。注意大小写不敏感，
但 `{GUID}` 必须与网卡 InterfaceGuid 完全一致（含花括号）。
"""
from __future__ import annotations

from typing import Any

from .. import platform_win as pw
from ..models import ActionState, ActionResult, ChangePreview
from ..i18n import t
from .base import BaseAction, register_action, require_primary, virtual_primary_blocked

NETBT_ROOT = r"SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces"
# 写注册表用 HKLM 缩写形式；读用 winreg 常量。
NETBIOS_DISABLED = 2


def _canonical_guid(raw: object) -> str | None:
    """Normalize only a parseable adapter GUID, never invent an identity."""
    from uuid import UUID

    if type(raw) is not str or not raw.strip():
        return None
    try:
        value = UUID(raw.strip())
        return str(value) if value.int else None
    except ValueError:
        return None


def _interface_key(guid: str) -> str:
    """NetBT 下的子键名形如 Tcpip_{BCA1...}。

    网卡 InterfaceGuid 通常自带花括号；这里统一补齐，避免出现 Tcpip_{BCA1..}
    与 Tcpip_BCA1.. 两种拼法导致"写了但没生效"。
    """
    from uuid import UUID
    core = str(UUID(guid.strip()))
    return f"Tcpip_{{{core.upper()}}}"


def _full_path(guid: str) -> str:
    return f"{NETBT_ROOT}\\{_interface_key(guid)}"


def _read_options(guid: str) -> int | None:
    """读取当前 NetbiosOptions，键或值不存在返回 None（不编造默认值 0）。"""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _full_path(guid)) as key:
            value, kind = winreg.QueryValueEx(key, "NetbiosOptions")
            if kind != winreg.REG_DWORD or value not in (0, 1, 2):
                raise ValueError("NetbiosOptions 类型或值异常，拒绝修改")
            return int(value)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"读取 NetBIOS 配置失败（{_full_path(guid)}）：{exc}") from exc


def _write_options(guid: str, value: int) -> None:
    import winreg

    path = _full_path(guid)
    # 子键可能尚未创建（网卡刚装上、NetBT 还没写自己的配置）。这是 Windows
    # 约定的标准位置，创建它并写入是正确的做法；备份里已记录"原本不存在"。
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "NetbiosOptions", 0, winreg.REG_DWORD, int(value))


@register_action("netbios.disable_public")
class NetbiosDisablePublicAction(BaseAction):
    """持久设置 NetbiosOptions；不判断 Windows 网络类别或实际生效状态。"""

    action_id = "netbios.disable_public"

    def __init__(self) -> None:
        # Prepared backup and applied identity are per attempt on the existing
        # action instance. No new provider query, persisted state or schema.
        self._backup_attempted = False
        self._prepared_guid: str | None = None
        self._applied_guid: str | None = None

    def available(self, ctx: Any) -> tuple[bool, str]:
        # NetBIOS 是网卡级配置；往 VPN / 虚拟机网卡上写会破坏其名字解析配置。
        return virtual_primary_blocked(ctx)

    def preview(self, ctx: Any) -> ChangePreview:
        primary = require_primary(ctx)
        current = _read_options(primary.interface_guid)
        if current is None:
            before = t("preview.netbios.before_unset")
        else:
            before = {0: t("preview.netbios.value_dhcp"), 1: t("preview.netbios.value_on"),
                      2: t("preview.netbios.value_off")}.get(current, str(current))
        return ChangePreview(
            target=f"{primary.name} / NetBIOS over TCP/IP",
            before=before,
            after=t("preview.netbios.after", value=NETBIOS_DISABLED),
            note=t("preview.netbios.note"),
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        self._backup_attempted = True
        self._prepared_guid = None
        self._applied_guid = None
        primary = require_primary(ctx)
        guid = primary.interface_guid
        canonical = _canonical_guid(guid)
        if canonical is None:
            raise ValueError(t("err.netbios_guid_empty"))
        original = _read_options(guid)
        key = "reg:netbt.snapshot"
        store.capture_state(session, key=key, kind="netbios", label="NetBIOS 网卡配置",
                            payload={"interface_guid": guid, "existed": original is not None,
                                     "original": original})
        self._prepared_guid = canonical
        return [key]

    def apply(self, ctx: Any) -> ActionResult:
        # Consume the prepared attempt before any read/write. An explicit
        # legacy direct apply may have no backup, but a failed or stale
        # prepared attempt cannot silently fall back to that path.
        prepared = self._prepared_guid
        self._prepared_guid = None
        self._applied_guid = None
        primary = require_primary(ctx)
        guid = primary.interface_guid
        canonical = _canonical_guid(guid)
        if canonical is None:
            raise ValueError(t("err.netbios_guid_empty"))
        if self._backup_attempted and prepared != canonical:
            raise RuntimeError(t("err.netbios_target_changed"))
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        before = _read_options(guid)
        if before == NETBIOS_DISABLED:
            result.state = ActionState.SKIPPED
            result.message = t("msg.netbios_already")
            result.finished_at = pw.now()
            return result

        _write_options(guid, NETBIOS_DISABLED)
        self._applied_guid = canonical
        result.finished_at = pw.now()
        result.message = t("msg.netbios_done", adapter=primary.name)
        result.detail.append(
            t("detail.netbios_value", before=before if before is not None else t("preview.netbios.before_unset"),
              after=NETBIOS_DISABLED)
        )
        result.detail.append(t("detail.netbios_path", path=_full_path(guid)))
        result.detail.append(t("detail.netbios_takes_effect"))
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        if self._applied_guid is None:
            return False, t("msg.netbios_verify_target")
        try:
            primary = require_primary(ctx)
            guid = primary.interface_guid
        except (RuntimeError, AttributeError):
            return False, t("msg.netbios_verify_target")
        if _canonical_guid(guid) != self._applied_guid:
            return False, t("msg.netbios_verify_target")
        current = _read_options(guid)
        if current == NETBIOS_DISABLED:
            return True, t("msg.netbios_verify_ok", value=current)
        if current is None:
            return False, t("msg.netbios_verify_missing")
        return False, t("msg.netbios_verify_fail", value=current, expected=NETBIOS_DISABLED)

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="netbios",
                                      action_id=self.action_id)


__all__ = ["NETBIOS_DISABLED", "NETBT_ROOT", "NetbiosDisablePublicAction"]
