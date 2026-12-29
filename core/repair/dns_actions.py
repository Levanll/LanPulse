"""DNS 相关修复动作。

三条动作覆盖了现实里最常见的 DNS 故障：
    * 缓存记录过期          -> 清缓存（不改持久配置，旧缓存不可恢复）
    * 路由器下发的 DNS 有问题 -> 换公共 DNS（要备份原配置）
    * 用户手工设过静态 DNS     -> 退回 DHCP 自动获取（要备份原配置）

换 DNS 和退回 DHCP 是互斥的两条路，冲突在 base.CONFLICTS 里声明，由 plan() 剔除。
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any, Sequence

from .. import platform_win as pw
from ..models import ActionState, ActionResult, ChangePreview
from ..i18n import t
from .base import (
    BaseAction,
    _DNS_REGISTRATION_MODES,
    _DnsWriteProgress,
    netsh_dns_dhcp,
    netsh_dns_static,
    read_dns_config,
    register_action,
    require_primary,
    virtual_primary_blocked,
)

# 默认方案：阿里 + 腾讯。国内可达性最好，且两家互为备份（单家故障时仍有解析）。
DEFAULT_PUBLIC_DNS: tuple[str, ...] = ("223.5.5.5", "119.29.29.29")


def _validate_servers(servers: Sequence[str]) -> list[str]:
    """逐个校验并规范化 DNS 地址。

    必须在构造期就拒绝非法值：netsh 对非法地址的行为是按参数错误整体失败，
    用户会看到"修复失败"却不知道是 DNS 地址写错了。
    """
    if not servers:
        raise ValueError("DNS 服务器列表为空：至少需要一个 IPv4 地址")
    cleaned: list[str] = []
    for raw in servers:
        text = (raw or "").strip()
        if not pw.is_valid_ipv4(text):
            raise ValueError(f"非法的 DNS 服务器地址: {raw!r}，只接受 IPv4 点分十进制")
        if text not in cleaned:
            cleaned.append(text)
    return cleaned



def _format_servers(servers: Sequence[str], was_dhcp: bool) -> str:
    if not servers:
        return "自动获取（DHCP 下发的服务器未记录）" if was_dhcp else "未配置"
    text = "、".join(servers)
    return f"{text}（由 DHCP 自动下发）" if was_dhcp else f"{text}（手动配置）"


@dataclass(frozen=True)
class _DnsTarget:
    guid: str
    index: int
    alias: str

    @classmethod
    def from_adapter(cls, adapter: pw.AdapterInfo) -> "_DnsTarget":
        if (type(adapter.interface_guid) is not str or not adapter.interface_guid.strip()
                or type(adapter.if_index) is not int or not 0 < adapter.if_index <= 0xffffffff
                or type(adapter.name) is not str or not adapter.name.strip()
                or any(c in adapter.name for c in ('"', "\r", "\n"))
                or adapter.is_virtual is not False):
            raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
        return cls(adapter.interface_guid.casefold(), adapter.if_index, adapter.name)


def _unique_target(target: _DnsTarget, adapters: list[pw.AdapterInfo]) -> bool:
    matches = [ad for ad in adapters if
               (type(ad.interface_guid) is str and ad.interface_guid.casefold() == target.guid)
               or ad.if_index == target.index
               or (type(ad.name) is str and ad.name.casefold() == target.alias.casefold())]
    return len(matches) == 1 and _DnsTarget.from_adapter(matches[0]) == target


def _confirm_current_target(target: _DnsTarget) -> bool:
    """Local point-in-time identity check, not an atomic compare-and-write."""
    try:
        return _unique_target(target, pw.collect_adapters())
    except Exception:
        return False


def _resolve_dns_backup_target(guid: str) -> _DnsTarget:
    """Resolve a historical GUID once to its current, unambiguous identifiers."""
    try:
        if type(guid) is not str or not guid.strip():
            raise ValueError("missing backup GUID")
        adapters = pw.collect_adapters()
        matches = [ad for ad in adapters if type(ad.interface_guid) is str
                   and ad.interface_guid.casefold() == guid.casefold()]
        if len(matches) != 1:
            raise ValueError("ambiguous or absent backup GUID")
        target = _DnsTarget.from_adapter(matches[0])
        if not _unique_target(target, adapters):
            raise ValueError("ambiguous current identifiers")
        return target
    except Exception:
        raise RuntimeError(t("msg.dns_config.target_unconfirmed")) from None


_REGISTRATION_PS = r"""
function Project-DnsRegistration($rows,$index,$alias) {
    if ($rows.Count -ne 1) { throw 'Unconfirmed DNS registration' }
    $row=$rows[0]
    if ($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
        $row.CimSystemProperties.ClassName -ine 'MSFT_DNSClient' -or
        ([string]$row.CimSystemProperties.Namespace).Replace('\','/') -ine 'root/StandardCimv2') {
        throw 'Unconfirmed DNS registration'
    }
    $i=$row.CimInstanceProperties['InterfaceIndex']
    $a=$row.CimInstanceProperties['InterfaceAlias']
    $r=$row.CimInstanceProperties['RegisterThisConnectionsAddress']
    $s=$row.CimInstanceProperties['UseSuffixWhenRegistering']
    if ($null -eq $i -or $i.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
        $i.Value -isnot [uint32] -or $i.Value -ne $index -or
        $null -eq $a -or $a.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
        $a.Value -isnot [string] -or $a.Value -cne $alias -or
        $null -eq $r -or $r.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
        $r.Value -isnot [bool] -or
        $null -eq $s -or $s.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
        $s.Value -isnot [bool]) { throw 'Unconfirmed DNS registration' }
    # An independent suffix flag enabled while registration is disabled cannot
    # be represented without changing a flag by the three netsh modes.
    if (-not $r.Value -and $s.Value) { throw 'Unrepresentable DNS registration' }
    $mode=if (-not $r.Value) { 'none' } elseif ($s.Value) { 'both' } else { 'primary' }
    [pscustomobject]@{mode=$mode}
}
"""


def _read_registration_mode(target: _DnsTarget) -> str:
    if type(target.index) is not int or not 0 < target.index <= 0xffffffff:
        raise RuntimeError(t("msg.dns_config.registration_unconfirmed"))
    try:
        encoded = base64.b64encode(target.alias.encode("utf-8")).decode("ascii")
        script = ("& { $ErrorActionPreference='Stop'\n" + _REGISTRATION_PS
                  + f"\n$index=[uint32]{target.index};"
                  + f"$alias=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}'));"
                  + "$rows=@(Get-DnsClient -InterfaceIndex $index -ErrorAction Stop | Select-Object -First 2);"
                  + "Project-DnsRegistration $rows $index $alias }")
        raw = pw.run_ps_json(script, timeout=5.0, require_output=True)
        if (type(raw) is dict and set(raw) == {"mode"}
                and type(raw["mode"]) is str and raw["mode"] in _DNS_REGISTRATION_MODES):
            return raw["mode"]
    except Exception:
        pass
    raise RuntimeError(t("msg.dns_config.registration_unconfirmed"))


def _read_bound_registration(target: _DnsTarget) -> str:
    if not _confirm_current_target(target):
        raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
    mode = _read_registration_mode(target)
    if not _confirm_current_target(target):
        raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
    return mode


@dataclass(frozen=True)
class _DnsSnapshot:
    servers: tuple[str, ...]
    dhcp: bool
    registration_mode: str


def _read_bound_dns_snapshot(target: _DnsTarget) -> _DnsSnapshot:
    if not _confirm_current_target(target):
        raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
    servers, dhcp = read_dns_config(target.alias, strict_source=True, reject_duplicates=True)
    if (type(servers) is not list or any(type(v) is not str or not pw.is_valid_ipv4(v) for v in servers)
            or len(set(servers)) != len(servers) or type(dhcp) is not bool or (not dhcp and not servers)):
        raise RuntimeError(t("msg.dns_config.verify_unconfirmed"))
    mode = _read_registration_mode(target)
    if not _confirm_current_target(target):
        raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
    return _DnsSnapshot(tuple(servers), dhcp, mode)


class _TargetedDnsAction(BaseAction):
    def __init__(self) -> None:
        self._backup_target: _DnsTarget | None = None
        self._backup_snapshot: _DnsSnapshot | None = None
        self._command_succeeded = False

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        self._backup_target = None
        self._backup_snapshot = None
        self._command_succeeded = False
        primary = require_primary(ctx)
        target = _DnsTarget.from_adapter(primary)
        snap = _read_bound_dns_snapshot(target)
        key = f"dns:{primary.interface_guid}"
        store.capture_state(
            session, key=key, kind="dns", label=f"{primary.name} 的 DNS 配置",
            payload={"interface_guid": primary.interface_guid,
                     "interface_index": primary.if_index, "alias": primary.name,
                     "servers": list(snap.servers), "was_dhcp": snap.dhcp,
                     "registration_mode": snap.registration_mode},
        )
        self._backup_target = target
        self._backup_snapshot = snap
        return [key]

    def _prepare_apply(self, ctx: Any) -> tuple[_DnsTarget, str]:
        self._command_succeeded = False
        target = self._backup_target
        snap = self._backup_snapshot
        if target is None or snap is None or _DnsTarget.from_adapter(require_primary(ctx)) != target:
            raise RuntimeError(t("msg.dns_config.target_unconfirmed"))
        # Re-read all captured fields directly, never from a cached preview.
        try:
            current = _read_bound_dns_snapshot(target)
        except Exception:
            # A failed pre-write read does not authorize any DNS setter,
            # and raw provider output is not part of a forward receipt.
            raise RuntimeError(t("repair.dns_write.prepare_unconfirmed")) from None
        if current != snap:
            raise RuntimeError(t("msg.dns_config.changed_since_backup"))
        return target, snap.registration_mode

    def _verify_config(self, expected: list[str] | None) -> tuple[bool, str]:
        target = self._backup_target
        snapshot = self._backup_snapshot
        if target is None or snapshot is None or not self._command_succeeded:
            return False, t("msg.dns_config.verify_unconfirmed")
        return _verify_dns_target(target, expected, snapshot.registration_mode)


def _dns_write_failure(progress: _DnsWriteProgress, total: int, *, automatic: bool) -> str:
    if progress.attempted == 0:
        stage = t("repair.dns_write.stage_before")
    elif progress.attempted > progress.returned:
        if automatic:
            stage = t("repair.dns_write.stage_auto")
        elif progress.attempted == 1:
            stage = t("repair.dns_write.stage_set")
        else:
            stage = t("repair.dns_write.stage_add", index=progress.attempted)
    else:
        stage = t("repair.dns_write.stage_sequence")
    return (t("repair.dns_write.failed", stage=stage, returned=progress.returned,
              total=total, remaining=total - progress.attempted)
            + "\n" + t("repair.dns_write.failure_next"))


def _dns_write_receipt(result: ActionResult, progress: _DnsWriteProgress, total: int) -> None:
    result.message = t("repair.dns_write.returned", completed=progress.returned, total=total)
    result.detail.append(t("repair.dns_write.output_omitted"))


def _verify_dns_target(target: _DnsTarget, expected: list[str] | None, registration_mode: str) -> tuple[bool, str]:
    """Single point-in-time local readback; never repair or retry a mismatch."""
    try:
        snap = _read_bound_dns_snapshot(target)
    except Exception:
        return False, t("msg.dns_config.verify_unconfirmed")
    if snap.registration_mode != registration_mode:
        return False, t("msg.dns_config.registration_mismatch")
    matched = snap.dhcp is True if expected is None else snap.dhcp is False and snap.servers == tuple(expected)
    if not matched:
        return False, t("msg.dns_config.mismatch")
    if expected is None:
        return True, t("msg.dns_config.auto_confirmed" if snap.servers else "msg.dns_config.auto_empty")
    return True, t("msg.dns_config.static_confirmed")


# --------------------------------------------------------------------------- #
# dns.flush_cache
# --------------------------------------------------------------------------- #
@register_action("dns.flush_cache")
class DnsFlushCacheAction(BaseAction):
    """Flush dynamic DNS client cache entries without collecting their contents.

    The command is not a persistent configuration change. Prior cache contents
    cannot be restored, and successful return doesn't establish reachability.
    """
    action_id = "dns.flush_cache"

    def __init__(self) -> None:
        self._command_succeeded = False

    def preview(self, ctx: Any) -> ChangePreview:
        # Do not read /displaydns: it can contain recently visited hostnames.
        return ChangePreview(
            target=t("preview.dns_flush.target"),
            before=t("preview.dns_flush.before_unknown"),
            after=t("preview.dns_flush.after"),
            note=t("preview.dns_flush.note"),
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        return []  # No persistent configuration item to store.

    def apply(self, ctx: Any) -> ActionResult:
        self._command_succeeded = False
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        try:
            rc, _output = pw.flush_dns_cache()
            if type(rc) is not int:
                raise ValueError("invalid command status")
        except Exception:
            # Neither raw command output nor exception text belongs in receipts.
            result.state = ActionState.FAILED
            result.message = t("msg.dns_flush.failed")
            result.error = t("msg.dns_flush.exception")
        else:
            if rc != 0:
                result.state = ActionState.FAILED
                result.message = t("msg.dns_flush.failed")
                result.error = t("err.dns_flush_rc", rc=rc)
            else:
                self._command_succeeded = True
                result.message = t("msg.dns_flush.done")
        result.finished_at = pw.now()
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        # The engine calls verify on the very same prepared instance. No
        # independent observation can establish that the cache stays empty.
        if self._command_succeeded:
            return True, t("msg.dns_cache_read_ok")
        return False, t("msg.dns_flush.verify_failed")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        return ActionResult(
            action_id=self.action_id,
            state=ActionState.SKIPPED,
            message=t("msg.no_rollback_needed"),
            started_at=pw.now(),
            finished_at=pw.now(),
        )


# --------------------------------------------------------------------------- #
# dns.set_public
# --------------------------------------------------------------------------- #
@register_action("dns.set_public")
class DnsSetPublicAction(_TargetedDnsAction):
    """把当前上网网卡的 DNS 切成公共 DNS。

    servers 必须可由调用方覆盖：不同地区、不同运营商对公共 DNS 的连通性差异很大，
    用户可能指定 114 或 Cloudflare。默认值只是"开箱可用"的保守选择。
    """

    action_id = "dns.set_public"

    def __init__(self, servers: Sequence[str] | None = None) -> None:
        super().__init__()
        self.servers = _validate_servers(list(servers) if servers else list(DEFAULT_PUBLIC_DNS))

    def available(self, ctx: Any) -> tuple[bool, str]:
        # 主网卡是 VPN/虚拟网卡时不改它的 DNS：plan() 提前跳过这一项，
        # 而不是让 backup() 抛异常把整批修复（含 dns.flush_cache）一起中止。
        return virtual_primary_blocked(ctx)

    def preview(self, ctx: Any) -> ChangePreview:
        primary = require_primary(ctx)
        snap = _read_bound_dns_snapshot(_DnsTarget.from_adapter(primary))
        current, was_dhcp = snap.servers, snap.dhcp
        return ChangePreview(
            target=f"{primary.name} / DNS 服务器",
            before=_format_servers(current, was_dhcp),
            after="、".join(self.servers) + "（手动配置，静态）",
            note=t("preview.dns_config.registration_preserved"),
        )

    def apply(self, ctx: Any) -> ActionResult:
        target, mode = self._prepare_apply(ctx)
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        progress = _DnsWriteProgress()
        total = len(self.servers)
        try:
            netsh_dns_static(target.alias, self.servers, registration_mode=mode, progress=progress)
            if progress.attempted != total or progress.returned != total:
                raise RuntimeError("unconfirmed DNS command sequence")
        except Exception:
            # Preserve the engine's exception/failure path: no verify after
            # a command failure and no automatic retry or compensation.
            raise RuntimeError(_dns_write_failure(progress, total, automatic=False)) from None
        self._command_succeeded = True
        result.finished_at = pw.now()
        _dns_write_receipt(result, progress, total)
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        return self._verify_config(self.servers)

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="dns",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# dns.restore_dhcp
# --------------------------------------------------------------------------- #
@register_action("dns.restore_dhcp")
class DnsRestoreDhcpAction(_TargetedDnsAction):
    """把 DNS 退回 DHCP 自动下发。

    公司 / 校园网常要求使用内网 DNS，此时手工设的公共 DNS 会导致内网域名解析失败，
    这条动作就是给那种场景的退路。
    """

    action_id = "dns.restore_dhcp"

    def available(self, ctx: Any) -> tuple[bool, str]:
        return virtual_primary_blocked(ctx)

    def preview(self, ctx: Any) -> ChangePreview:
        primary = require_primary(ctx)
        snap = _read_bound_dns_snapshot(_DnsTarget.from_adapter(primary))
        current, was_dhcp = snap.servers, snap.dhcp
        after = "自动获取（沿用 DHCP 下发的 DNS）" if was_dhcp else "自动获取（改为由 DHCP 下发）"
        return ChangePreview(
            target=f"{primary.name} / DNS 服务器",
            before=_format_servers(current, was_dhcp),
            after=after,
            note=t("preview.dns_config.registration_preserved"),
        )

    def apply(self, ctx: Any) -> ActionResult:
        target, mode = self._prepare_apply(ctx)
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        progress = _DnsWriteProgress()
        try:
            netsh_dns_dhcp(target.alias, registration_mode=mode, progress=progress)
            if progress.attempted != 1 or progress.returned != 1:
                raise RuntimeError("unconfirmed DNS command sequence")
        except Exception:
            raise RuntimeError(_dns_write_failure(progress, 1, automatic=True)) from None
        self._command_succeeded = True
        result.finished_at = pw.now()
        _dns_write_receipt(result, progress, 1)
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        return self._verify_config(None)

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="dns",
                                      action_id=self.action_id)


__all__ = ["DEFAULT_PUBLIC_DNS", "DnsFlushCacheAction", "DnsRestoreDhcpAction",
           "DnsSetPublicAction"]
