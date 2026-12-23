"""系统代理（WinINET / WinHTTP）修复动作。

为什么用 winreg 而不是 `reg add`：
    Internet Settings 下的值是混合类型（ProxyEnable 是 DWORD，ProxyServer 是
    REG_SZ，ProxyOverride 是带分号的 REG_SZ）。走命令行要处理三层引号转义，
    在中文路径/含空格的值上极易写坏，而写坏代理键会直接让用户彻底无法上网。
    直接用 winreg 能精确控制类型，且删除/保留是显式操作。

两个动作的分工：
    proxy.reset        —— 关闭 WinINET 手动代理并删除服务器地址
    proxy.restore_auto —— 仅关闭 WinINET 静态代理，保留地址、PAC 和 WinHTTP
"""
from __future__ import annotations

import ctypes
from typing import Any

from .. import platform_win as pw
from ..i18n import t
from ..proxy_scope import ProxyScope, permits_hkcu, read_proxy_scope
from ..models import ActionState, ActionResult, ChangePreview
from .base import BaseAction, register_action

WININET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
WININET_KEY_FULL = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"

# INTERNET_OPTION_* 常量（WinINET API），让改动立即对其他进程生效
INTERNET_OPTION_REFRESH = 37
INTERNET_OPTION_SETTINGS_CHANGED = 39


# --------------------------------------------------------------------------- #
# 注册表读写
# --------------------------------------------------------------------------- #
def _open_wininet(write: bool):
    import winreg

    return winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        WININET_KEY,
        0,
        winreg.KEY_READ | (winreg.KEY_WRITE if write else 0),
    )


def read_proxy_state() -> dict[str, Any]:
    """读取当前 WinINET 代理状态。值不存在记为 None，不编造默认值。"""
    import winreg

    state: dict[str, Any] = {"ProxyEnable": None, "ProxyServer": None, "ProxyOverride": None}
    try:
        with _open_wininet(write=False) as key:
            for name in ("ProxyEnable", "ProxyServer", "ProxyOverride"):
                try:
                    value, _ = winreg.QueryValueEx(key, name)
                    state[name] = value
                except FileNotFoundError:
                    state[name] = None
                except OSError as exc:
                    raise RuntimeError(f"读取注册表项 {name} 失败：{exc}") from exc
    except FileNotFoundError:
        # 整个 Internet Settings 键都不存在（极精简系统），按"全未配置"处理
        return state
    return state


def _write_dword(name: str, value: int) -> None:
    import winreg

    with _open_wininet(write=True) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(value))


def _delete_value(name: str) -> bool:
    """删除值，返回是否真的存在并删除。不存在不算错误。"""
    import winreg

    try:
        with _open_wininet(write=True) as key:
            winreg.DeleteValue(key, name)
            return True
    except FileNotFoundError:
        return False


def notify_proxy_changed() -> tuple[bool, str]:
    """通知系统代理设置已变更。

    失败不算动作失败：注册表已经写对了，只是其它进程（浏览器）需要等下一次
    自己读取设置才会生效。但必须把失败原因写进 detail，不能让用户以为已生效。
    """
    try:
        wininet = ctypes.WinDLL("wininet.dll")
        internet_set_option = wininet.InternetSetOptionW
        internet_set_option.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                                        ctypes.c_void_p, ctypes.c_ulong]
        internet_set_option.restype = ctypes.c_bool
    except (OSError, AttributeError) as exc:
        return False, f"加载 wininet.dll 失败：{exc}"

    errors: list[str] = []
    for option, label in (
        (INTERNET_OPTION_SETTINGS_CHANGED, "SETTINGS_CHANGED"),
        (INTERNET_OPTION_REFRESH, "REFRESH"),
    ):
        try:
            if not internet_set_option(None, option, None, 0):
                errors.append(f"{label} 返回失败（GetLastError={ctypes.get_last_error()}）")
        except OSError as exc:
            errors.append(f"{label} 调用异常：{exc}")

    if errors:
        return False, "；".join(errors)
    return True, "已通知系统刷新代理设置"


def _describe(state: dict[str, Any]) -> str:
    enable = state.get("ProxyEnable")
    server = state.get("ProxyServer")
    if enable in (0, None) and not server:
        return "手动代理设置关闭或不存在"
    parts = [f"ProxyEnable={enable}"]
    if server:
        parts.append(f"ProxyServer={server}")
    return "手动代理设置：" + "、".join(parts)


class _ScopedProxyAction(BaseAction):
    """Guard HKCU-only repairs with a fresh local scope observation per attempt."""

    def __init__(self) -> None:
        self._bound_scope: ProxyScope | None = None
        self._receipt_ready = False

    @staticmethod
    def _blocked_reason(scope: object) -> str:
        return t("repair.proxy_scope.machine" if scope is ProxyScope.PER_MACHINE
                 else "repair.proxy_scope.unknown")

    def available(self, ctx: Any) -> tuple[bool, str]:
        scope = read_proxy_scope()
        return (True, "") if permits_hkcu(scope) else (False, self._blocked_reason(scope))

    def _blocked_preview(self, target: str) -> ChangePreview | None:
        scope = read_proxy_scope()
        if permits_hkcu(scope):
            return None
        return ChangePreview(target=target, before=self._blocked_reason(scope),
                             after=t("repair.proxy_scope.no_change"),
                             note=t("repair.proxy_scope.caution"))

    def _start_attempt(self, result: ActionResult) -> bool:
        self._bound_scope = None
        self._receipt_ready = False
        scope = read_proxy_scope()
        if not permits_hkcu(scope):
            self._skip(result, self._blocked_reason(scope))
            return False
        self._bound_scope = scope
        return True

    def _scope_is_current(self) -> bool:
        return permits_hkcu(self._bound_scope) and read_proxy_scope() is self._bound_scope

    def _skip(self, result: ActionResult, message: str) -> ActionResult:
        self._bound_scope = None
        self._receipt_ready = False
        result.state = ActionState.SKIPPED
        result.message = message
        result.finished_at = pw.now()
        return result

    def _drift(self, result: ActionResult) -> ActionResult:
        # A prior HKCU write may have committed. Never compensate, continue
        # mutation or notify after detecting drift; retain the old backup.
        self._bound_scope = None
        self._receipt_ready = False
        result.state = ActionState.FAILED
        result.verified = False
        result.message = result.error = t("repair.proxy_scope.drift_after")
        result.finished_at = pw.now()
        return result

    def _verify_state(self) -> dict[str, Any] | None:
        # A successful apply binds the exact observed mode; not an atomic
        # lock on Windows policy. Consume it so an old receipt can't be reused.
        try:
            if not self._receipt_ready or not self._scope_is_current():
                return None
            state = read_proxy_state()
            return state if self._scope_is_current() else None
        finally:
            self._bound_scope = None
            self._receipt_ready = False


# --------------------------------------------------------------------------- #
# proxy.reset
# --------------------------------------------------------------------------- #
@register_action("proxy.reset")
class ProxyResetAction(_ScopedProxyAction):
    """关闭 WinINET 手动代理并删除服务器地址，不判断实际浏览器代理路径。"""

    action_id = "proxy.reset"

    def preview(self, ctx: Any) -> ChangePreview:
        blocked = self._blocked_preview("WinINET 手动代理（HKCU Internet Settings）")
        if blocked is not None:
            return blocked
        state = read_proxy_state()
        keep = state.get("ProxyOverride")
        return ChangePreview(
            target="WinINET 手动代理（HKCU Internet Settings）",
            before=_describe(state),
            after="关闭手动代理（ProxyEnable=0，ProxyServer 删除）"
                  + (f"；保留例外列表 {keep}" if keep else ""),
            note="保留 PAC、自动检测和 WinHTTP；备份原注册表配置，但未验证浏览器路径或互联网连通性。"
                 + t("repair.proxy_scope.caution"),
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        key = "reg:wininet"
        # reg export 会连 ProxyOverride 等所有值一起带走，回滚时 reg import 即可整项还原。
        # 这比逐个值记录更可靠：我们改的是"一项配置"，就该整项备份。
        store.capture_registry(session, WININET_KEY_FULL, key=key,
                               label="系统代理设置（Internet Settings）")
        return [key]

    def apply(self, ctx: Any) -> ActionResult:
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        if not self._start_attempt(result):
            return result
        before = read_proxy_state()
        if not self._scope_is_current():
            return self._skip(result, t("repair.proxy_scope.drift_before"))

        # 先写 ProxyEnable=0 再删 ProxyServer：顺序反过来的话，中间那一瞬
        # 可能出现"代理启用但服务器为空"，某些客户端会直接判定网络不可用。
        _write_dword("ProxyEnable", 0)
        result.detail.append(f"ProxyEnable: {before.get('ProxyEnable')} -> 0")
        if not self._scope_is_current():
            return self._drift(result)
        deleted = _delete_value("ProxyServer")
        if not self._scope_is_current():
            return self._drift(result)
        after = read_proxy_state()
        if not self._scope_is_current():
            return self._drift(result)
        result.finished_at = pw.now()

        result.detail.append(
            f"ProxyServer: {before.get('ProxyServer')} -> 已删除" if deleted
            else "ProxyServer: 原本就不存在"
        )
        if before.get("ProxyOverride"):
            result.detail.append(f"保留 ProxyOverride={before.get('ProxyOverride')}")

        if not self._scope_is_current():
            return self._drift(result)
        ok, message = notify_proxy_changed()
        result.detail.append(("代理设置刷新：" if ok else "代理设置刷新失败（不影响本次修改）：") + message)
        if not self._scope_is_current():
            return self._drift(result)

        if after.get("ProxyEnable") != 0:
            self._bound_scope = None
            result.state = ActionState.FAILED
            result.message = "写入 ProxyEnable=0 后读回仍不为 0"
            result.error = f"读回 ProxyEnable={after.get('ProxyEnable')}"
            return result

        result.message = "HKCU 手动代理配置已关闭；已尝试删除服务器地址，未验证浏览器路径或互联网连通性"
        self._receipt_ready = True
        result.verified = None  # 由 engine 在 verify 阶段回填
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        state = self._verify_state()
        if state is None:
            return False, t("repair.proxy_scope.verify_unconfirmed")
        if state.get("ProxyEnable") != 0:
            return False, f"ProxyEnable 读回为 {state.get('ProxyEnable')}，期望 0"
        if state.get("ProxyServer"):
            return False, f"ProxyServer 仍存在：{state.get('ProxyServer')}"
        return True, "ProxyEnable=0 且 ProxyServer 已清除"

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="registry",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# proxy.restore_auto
# --------------------------------------------------------------------------- #
@register_action("proxy.restore_auto")
class ProxyRestoreAutoAction(_ScopedProxyAction):
    """保留历史动作 ID。WinHTTP 无可靠回滚时不修改它。"""

    action_id = "proxy.restore_auto"

    def preview(self, ctx: Any) -> ChangePreview:
        blocked = self._blocked_preview("WinINET 静态代理（HKCU Internet Settings）")
        if blocked is not None:
            return blocked
        return ChangePreview(target="WinINET 静态代理", before=_describe(read_proxy_state()),
                             after="关闭静态代理并保留服务器地址",
                             note="不更改 WinHTTP、PAC 或自动检测开关。" + t("repair.proxy_scope.caution"))

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        store.capture_registry(session, WININET_KEY_FULL, key="reg:wininet",
                               label="系统代理设置（Internet Settings）")
        return ["reg:wininet"]

    def apply(self, ctx: Any) -> ActionResult:
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        if not self._start_attempt(result):
            return result
        before = read_proxy_state()
        if not self._scope_is_current():
            return self._skip(result, t("repair.proxy_scope.drift_before"))
        if before.get("ProxyEnable") in (0, None):
            return self._skip(result, "静态代理未开启，未修改任何配置")
        _write_dword("ProxyEnable", 0)
        if not self._scope_is_current():
            return self._drift(result)
        _, message = notify_proxy_changed()
        result.detail.append(message)
        if not self._scope_is_current():
            return self._drift(result)
        result.message = "已关闭 HKCU 静态代理配置，保留服务器地址、WinHTTP、PAC 和自动检测设置"
        result.finished_at = pw.now()
        self._receipt_ready = True
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        state = self._verify_state()
        if state is None:
            return False, t("repair.proxy_scope.verify_unconfirmed")
        value = state.get("ProxyEnable")
        return value == 0, f"ProxyEnable={value}"

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="registry",
                                      action_id=self.action_id)


__all__ = [
    "INTERNET_OPTION_REFRESH",
    "INTERNET_OPTION_SETTINGS_CHANGED",
    "ProxyResetAction",
    "ProxyRestoreAutoAction",
    "WININET_KEY",
    "WININET_KEY_FULL",
    "notify_proxy_changed",
    "read_proxy_state",
]
