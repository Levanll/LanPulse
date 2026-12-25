"""回滚分派层。

为什么独立成模块而不是塞进 engine：
    每个修复动作的 `rollback()` 方法和 `engine.rollback()` 必须走**同一套**
    恢复逻辑。如果各写一遍，必然出现"单条回滚能修复、整轮回滚反而漏掉某项"
    的诡异 bug。这里提供唯一的按 kind 分派的实现，两边都调它。

容错原则（有意为之）：
    单个备份项恢复失败**不中断**后续项。恢复尽可能多的状态，比因为第一项失败
    就全部放弃更有价值。但每一次失败都必须被记录成 ActionResult.FAILED 并带
    原始异常文本，绝不静默跳过。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from .. import platform_win as pw
from ..backup import BackupItem
from ..models import ActionState, ActionResult
from ..i18n import t
from ..action_ids import STACK_RESET_IDS, PROXY_PAUSED_IDS, NETBIOS_PAUSED_IDS
from ..dhcp_suggestions import canonical_dhcp_guid, safe_dhcp_alias
from ..firewall_repair_evidence import FIREWALL_SNAPSHOT_KEY, snapshot_profiles
from .base import (
    AutotuningReceiptError,
    confirm_autotuning_snapshot,
    is_autotuning_item,
    read_tcp_autotuning,
    validate_autotuning_output,
    netsh_dns_dhcp,
    netsh_dns_static,
    netsh_firewall_set,
    read_firewall_profiles,
    netsh_tcp_set,
    reg_import,
    run_or_raise,
)

# 回滚项的 kind 常量，与各动作 backup() 里写入的值保持一致
KIND_HOSTS = "hosts"
KIND_DNS = "dns"
KIND_REGISTRY = "registry"
KIND_MTU = "mtu"
KIND_FIREWALL = "firewall"
KIND_TCP = "tcp"
KIND_DHCP = "dhcp"
KIND_WINHTTP = "winhttp"
KIND_NETBIOS = "netbios"

STACK_ROLLBACK_RESULT_IDS = frozenset(("rollback:reg:tcpip", "rollback:reg:winsock2", "rollback:stack"))
PROXY_ROLLBACK_RESULT_IDS = frozenset(("rollback:reg:wininet", "rollback:proxy"))
REGISTRY_ROLLBACK_RESULT_IDS = frozenset(("rollback:registry",))
NETBIOS_ROLLBACK_RESULT_IDS = frozenset(("rollback:reg:netbt.snapshot", "rollback:netbios"))
NETBIOS_SNAPSHOT_KEY = "reg:netbt.snapshot"


def is_mtu_item(item: BackupItem) -> bool:
    """Identify every MTU-labelled record, including conflicting type/key/owner."""
    return (item.kind == KIND_MTU or item.action_id == "mtu.optimize"
            or (isinstance(item.key, str) and item.key.startswith("mtu:")))


def _stack_hives() -> dict[str, str]:
    from .tcp_actions import TCPIP_PARAMS, WINSOCK_PARAMS
    return {"reg:tcpip": TCPIP_PARAMS, "reg:winsock2": WINSOCK_PARAMS}


def is_stack_item(item: BackupItem) -> bool:
    """Identify paused stack records even if their key, owner or hive disagree."""
    key = item.key.strip().casefold() if type(item.key) is str else ""
    owner = item.action_id.strip().casefold() if type(item.action_id) is str else ""
    if key in _stack_hives() or owner in STACK_RESET_IDS:
        return True
    raw = item.payload.get("hive_path") if type(item.payload) is dict else None
    if type(raw) is not str:
        return False
    # The current-control-set link is not the only spelling of this
    # registry scope. Classify competing aliases/ancestors before any restore;
    # this is only a conservative match, never authorization to import.
    parts = [part for part in raw.strip().replace("/", "\\").casefold().split("\\") if part]
    if parts and parts[0] == "computer":
        parts = parts[1:]
    if parts and parts[0] in ("hkey_local_machine", "hklm:", "registry::hkey_local_machine"):
        parts[0] = "hklm"
    elif parts[:2] == ["registry", "machine"]:
        parts = ["hklm", *parts[2:]]
    if parts and parts[0] == "system":
        parts.insert(0, "hklm")
    if not parts:
        return False
    if (len(parts) >= 3 and parts[:2] == ["hklm", "system"]
            and re.fullmatch(r"controlset[0-9]{3}", parts[2])):
        parts[2] = "currentcontrolset"
    path = "\\".join(parts)
    # Microsoft documents TCP/IP reset touching DHCP and NetBT as well as
    # TCP/IP; WinSock2 is the other legacy exported scope.
    roots = (*_stack_hives().values(),
             r"HKLM\SYSTEM\CurrentControlSet\Services\DHCP\Parameters",
             r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\Parameters")
    return any(path == root.casefold() or path.startswith(root.casefold() + "\\")
               or root.casefold().startswith(path + "\\") for root in roots)


def is_proxy_item(item: BackupItem) -> bool:
    """Conservative competing receipt recognition; never authorize a restore."""
    key = item.key.strip().casefold() if type(item.key) is str else ""
    owner = item.action_id.strip().casefold() if type(item.action_id) is str else ""
    if key == "reg:wininet" or owner in PROXY_PAUSED_IDS:
        return True
    raw = item.payload.get("hive_path") if type(item.payload) is dict else None
    if type(raw) is not str:
        return False
    parts = [p for p in raw.strip().replace("/", "\\").casefold().split("\\") if p]
    if parts and parts[0] == "computer":
        parts = parts[1:]
    if not parts:
        return False
    if parts[0] in ("hkcu", "hkcu:", "hkey_current_user", "registry::hkey_current_user", "registry::hkcu", "registry::hkcu:"):
        tail = parts[1:]
    elif (parts[0] in ("hku", "hku:", "hkey_users", "registry::hkey_users", "registry::hku", "registry::hku:")
          or parts[:2] == ["registry", "user"]):
        rest = parts[2:] if parts[:2] == ["registry", "user"] else parts[1:]
        # Recognize a SID-shaped component, not its owner or current identity.
        if rest and not re.fullmatch(r"s-[0-9]+(?:-[0-9]+){1,15}", rest[0]):
            return False
        tail = rest[1:]
    else:
        return False
    from .proxy_actions import WININET_KEY
    root = WININET_KEY.casefold().split("\\")
    return tail[:len(root)] == root or root[:len(tail)] == tail


def _netbios_norm(value: object) -> str:
    return value.strip().casefold() if type(value) is str else ""


def _netbios_label_marker(item: BackupItem) -> bool:
    # Finite historical aliases recognize a competing record, not authority.
    return (_netbios_norm(item.kind) in (KIND_NETBIOS, "netbt")
            or _netbios_norm(item.key) in (NETBIOS_SNAPSHOT_KEY, "reg:netbios.snapshot", "reg:netbt", "reg:netbios", "netbt.snapshot", "netbios.snapshot")
            or _netbios_norm(item.action_id) in NETBIOS_PAUSED_IDS)


def _netbios_scope_marker(item: BackupItem) -> bool:
    # Explicit registry scope only. Recognize exact finite aliases and
    # component ancestors/descendants, never unrelated generic payload keys.
    raw = item.payload.get("hive_path") if type(item.payload) is dict else None
    if type(raw) is not str:
        return False
    parts = [part for part in raw.strip().replace("/", "\\").casefold().split("\\") if part]
    if parts and parts[0] == "computer":
        parts = parts[1:]
    if not parts:
        return False
    if parts[:2] == ["registry", "machine"]:
        parts = ["hklm", *parts[2:]]
    elif parts[0] in ("hkey_local_machine", "hklm:", "registry::hkey_local_machine", "registry::hklm", "registry::hklm:"):
        parts[0] = "hklm"
    elif parts[0] == "system":
        parts = ["hklm", *parts]
    if len(parts) >= 3 and parts[:2] == ["hklm", "system"] and re.fullmatch(r"controlset[0-9]{3}", parts[2]):
        parts[2] = "currentcontrolset"
    root = ["hklm", "system", "currentcontrolset", "services", "netbt", "parameters"]
    return parts[:len(root)] == root or root[:len(parts)] == parts


def _netbios_marker(item: BackupItem) -> bool:
    return _netbios_label_marker(item) or _netbios_scope_marker(item)


def _netbios_component(session: Any) -> tuple[set[str], set[str], set[int]]:
    """Finite key/owner collision closure, not a payload or native lookup.

    Each position and each nonempty key/owner bucket is expanded at most once.
    Keep key and owner namespaces separate and count positions, including
    duplicate references to the exact same record object.
    """
    if session is None:
        return set(), set(), set()
    items = session.items
    by_key: dict[str, list[int]] = {}
    by_owner: dict[str, list[int]] = {}
    pending: list[int] = []
    for index, item in enumerate(items):
        key, owner = _netbios_norm(item.key), _netbios_norm(item.action_id)
        if key:
            by_key.setdefault(key, []).append(index)
        if owner:
            by_owner.setdefault(owner, []).append(index)
        if _netbios_marker(item):
            pending.append(index)
    keys: set[str] = set()
    owners: set[str] = set()
    reached: set[int] = set()
    while pending:
        index = pending.pop()
        if index in reached:
            continue
        reached.add(index)
        item = items[index]
        key, owner = _netbios_norm(item.key), _netbios_norm(item.action_id)
        if key and key not in keys:
            keys.add(key)
            pending.extend(by_key[key])
        if owner and owner not in owners:
            owners.add(owner)
            pending.extend(by_owner[owner])
    return keys, owners, reached


def is_netbios_item(item: BackupItem, session: Any = None) -> bool:
    if _netbios_marker(item):
        return True
    keys, owners, _ = _netbios_component(session)
    # A detached competing item also cannot enter an active restore path.
    return _netbios_norm(item.key) in keys or _netbios_norm(item.action_id) in owners


def _netbios_receipt_only(session: Any, item: BackupItem, result: ActionResult) -> str:
    # The only accepted legacy shape is the exact app-produced metadata. A
    # valid record does NOT establish that a write actually occurred, nor
    # whether a missing value was due to a missing registry key.
    # A scope-only or indirectly connected record overlapping the earlier
    # proxy/stack classifiers retains their prior failure reason. It cannot
    # become a valid review-only skip through either old direct dispatcher.
    if not _netbios_label_marker(item) and (is_proxy_item(item) or is_stack_item(item)):
        key = "repair.proxy_pause.snapshot_unconfirmed" if is_proxy_item(item) else "repair.stack.snapshot_unconfirmed"
        result.state = ActionState.ROLLBACK_FAILED
        result.verified = False
        result.message = result.error = t(key)
        result.detail.append(t("repair.netbios_pause.record_only"))
        return ""
    payload = item.payload
    _, _, reached = _netbios_component(session)
    guid = payload.get("interface_guid") if type(payload) is dict else None
    guid_pattern = r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}"
    valid_guid = (type(guid) is str
                  and re.fullmatch(r"(?:\{" + guid_pattern + r"\}|" + guid_pattern + r")", guid) is not None
                  and any(c in "123456789abcdefABCDEF" for c in guid))
    if (is_stack_item(item) or is_proxy_item(item) or is_mtu_item(item) or is_autotuning_item(item)
            or item.kind != KIND_NETBIOS or type(item.kind) is not str
            or type(item.key) is not str or item.key != NETBIOS_SNAPSHOT_KEY
            or type(item.action_id) is not str or item.action_id not in ("", *NETBIOS_PAUSED_IDS)
            or type(payload) is not dict or set(payload) != {"interface_guid", "existed", "original"}
            or not valid_guid or type(payload["existed"]) is not bool
            or not ((payload["existed"] and type(payload["original"]) is int and payload["original"] in (0, 1, 2))
                    or (not payload["existed"] and payload["original"] is None))
            or (session is not None and (len(reached) != 1
                                         or not any(session.items[index] is item for index in reached)))):
        result.state = ActionState.ROLLBACK_FAILED
        result.verified = False
        result.message = result.error = t("repair.netbios_pause.snapshot_unconfirmed")
        return ""
    result.state = ActionState.SKIPPED
    result.verified = False
    result.message = t("repair.netbios_pause.record_only")
    return ""


def _registry_kind(item: BackupItem) -> bool:
    # Conservative case/whitespace variants are unconfirmed, never restore authority.
    return type(item.kind) is str and item.kind.strip().casefold() == KIND_REGISTRY


def is_unconfirmed_registry_item(item: BackupItem) -> bool:
    """Retired generic registry records, not validated proxy/stack metadata."""
    return _registry_kind(item) and not is_proxy_item(item) and not is_stack_item(item) and not is_netbios_item(item)


def is_review_only_item(item: BackupItem, session: Any = None) -> bool:
    # Includes unconfirmed retired records for UI and elevation gating; those
    # records fail rather than being reported as valid review-only skips.
    return (is_mtu_item(item) or is_stack_item(item) or is_proxy_item(item)
            or is_netbios_item(item, session) or _registry_kind(item))


def _reject_retired_registry(result: ActionResult) -> str:
    result.state = ActionState.ROLLBACK_FAILED
    result.verified = False
    result.message = result.error = t("repair.registry.retired_unconfirmed")
    return ""


def _proxy_receipt_only(item: BackupItem, result: ActionResult) -> str:
    from .proxy_actions import WININET_KEY_FULL
    if (is_stack_item(item) or is_mtu_item(item) or is_autotuning_item(item)
            or type(item.kind) is not str or item.kind != KIND_REGISTRY or item.key != "reg:wininet"
            or type(item.key) is not str or type(item.action_id) is not str
            or item.action_id not in ("", *PROXY_PAUSED_IDS)
            or type(item.payload) is not dict
            or type(item.payload.get("hive_path")) is not str
            or item.payload.get("hive_path") != WININET_KEY_FULL):
        raise ValueError(t("repair.proxy_pause.snapshot_unconfirmed"))
    result.state = ActionState.SKIPPED
    result.verified = False
    result.message = t("repair.proxy_pause.record_only")
    return ""


def _stack_receipt_only(item: BackupItem, result: ActionResult) -> str:
    # Metadata validation is not file integrity or a restoration guarantee.
    # Both old and newer matching records are retained only for local review.
    if (item.kind != KIND_REGISTRY or type(item.key) is not str
            or item.key not in _stack_hives() or type(item.action_id) is not str
            or item.action_id not in ("", *STACK_RESET_IDS)
            or type(item.payload) is not dict
            or item.payload.get("hive_path") != _stack_hives()[item.key]):
        raise ValueError(t("repair.stack.snapshot_unconfirmed"))
    result.state = ActionState.SKIPPED
    result.verified = False
    result.message = t("repair.stack.record_only")
    return ""


def rollback_item(store: Any, session: Any, ctx: Any, item: BackupItem,
                  *, elevated: bool | None = None) -> ActionResult:
    """恢复单个备份项。失败返回 FAILED，不抛异常（由调用方汇总）。

    elevated 由调用方一次性算出后传入，避免每一项都去问系统一次；
    非管理员时对需要提权的项直接标 SKIPPED 而非 FAILED——"权限不够"和
    "备份坏了"是两件事，混在一起会误导用户。
    """
    firewall_item = item.kind == KIND_FIREWALL or item.key == FIREWALL_SNAPSHOT_KEY
    autotuning_item = is_autotuning_item(item)
    mtu_item = is_mtu_item(item)
    stack_item = is_stack_item(item)
    proxy_item = is_proxy_item(item)
    registry_item = _registry_kind(item)
    netbios_item = is_netbios_item(item, session)
    netbios_result_key = netbios_item and (_netbios_label_marker(item) or not (proxy_item or stack_item))
    rollback_key = ((NETBIOS_SNAPSHOT_KEY if item.key == NETBIOS_SNAPSHOT_KEY else "netbios") if netbios_result_key else (("reg:wininet" if item.key == "reg:wininet" else "proxy")
                    if proxy_item else (item.key if type(item.key) is str and item.key in _stack_hives() else "stack")
                    if stack_item else "tcp:autotuning" if autotuning_item else
                    FIREWALL_SNAPSHOT_KEY if firewall_item else "registry" if registry_item else item.key))
    result = ActionResult(action_id=f"rollback:{rollback_key}",
                          started_at=pw.now())
    if elevated is None and not is_review_only_item(item, session):
        elevated = pw.is_elevated()
    try:
        if netbios_item:
            _netbios_receipt_only(session, item, result)
            result.finished_at = pw.now()
            return result
        if proxy_item:
            _proxy_receipt_only(item, result)
            result.finished_at = pw.now()
            return result
        if stack_item:
            _stack_receipt_only(item, result)
            result.finished_at = pw.now()
            return result
        if mtu_item and (item.kind != KIND_MTU or item.action_id not in ("", "mtu.optimize")):
            raise ValueError(t("repair.mtu.snapshot_unconfirmed"))
        if autotuning_item and (item.kind != KIND_TCP or item.key != "tcp:autotuning"
                               or item.action_id not in ("", "tcp.autotuning")):
            raise ValueError(t("repair.autotuning.snapshot_unconfirmed"))
        if registry_item and firewall_item:
            raise ValueError(t("repair.firewall.snapshot_unconfirmed"))
        if registry_item:
            _reject_retired_registry(result)
            result.finished_at = pw.now()
            return result
        skipped_reason = _elevation_gate(item, elevated)
        if skipped_reason:
            result.state = ActionState.SKIPPED
            if autotuning_item:
                result.verified = False
            result.message = skipped_reason
            result.finished_at = pw.now()
            return result
        if firewall_item and item.kind != KIND_FIREWALL:
            raise ValueError(t("repair.firewall.snapshot_unconfirmed"))
        detail = _dispatch(store, session, ctx, item, result)
    except Exception as exc:  # noqa: BLE001 - 逐项容错是刻意设计，但必须记录
        result.state = ActionState.ROLLBACK_FAILED
        if autotuning_item or firewall_item or mtu_item or stack_item or proxy_item or netbios_item or item.kind in (KIND_HOSTS, KIND_DNS, KIND_REGISTRY):
            result.verified = False
        result.message = f"恢复「{item.label}」失败"
        result.error = f"{type(exc).__name__}: {exc}"
        result.finished_at = pw.now()
        return result

    result.finished_at = pw.now()
    # _dispatch 有权直接判定结果：SKIPPED（按设计不自动回滚）与
    # ROLLBACK_FAILED（备份类型无法识别）都在它内部写好文案。
    # 这里必须尊重它已定的状态——曾经只判了 SKIPPED，导致未知 kind 的
    # FAILED 被下面两行覆盖成 ROLLED_BACK，回滚在"什么都没恢复"的情况下
    # 上报成功并把会话标记为已还原。
    if result.state in (ActionState.SKIPPED, ActionState.ROLLBACK_FAILED):
        return result
    result.state = ActionState.ROLLED_BACK
    result.message = detail or f"已恢复「{item.label}」"
    result.verified = True
    return result


# 哪些 kind 的恢复动作必须以管理员身份运行
_NEEDS_ELEVATION = {
    KIND_DNS,       # netsh set dnsservers
    KIND_FIREWALL,  # netsh advfirewall
    KIND_TCP,       # netsh int tcp set global
    KIND_HOSTS,     # hosts 位于 C:\Windows\System32\drivers\etc，普通用户不可写
}


def _elevation_gate(item: BackupItem, elevated: bool) -> str:
    """非管理员且受支持的恢复项需要提权时，返回跳过原因。
    Retired registry records are already rejected before this gate.
    """
    if elevated or item.kind not in _NEEDS_ELEVATION:
        return ""
    return (
        f"「{item.label}」需要管理员权限才能还原，当前以普通用户身份运行。"
        f"请核对该项目的恢复条件；可在本机查看备份或咨询 IT。"
    )


def _dispatch(store: Any, session: Any, ctx: Any, item: BackupItem,
              result: ActionResult) -> str:
    if is_netbios_item(item, session):
        return _netbios_receipt_only(session, item, result)
    if is_proxy_item(item):
        return _proxy_receipt_only(item, result)
    if is_stack_item(item):
        return _stack_receipt_only(item, result)
    kind = item.kind
    if kind == KIND_HOSTS:
        return _rollback_hosts(store, session, item, result)
    if kind == KIND_DNS:
        return _rollback_dns(store, session, ctx, item, result)
    if _registry_kind(item):
        return _rollback_registry(store, session, item, result)
    if kind == KIND_MTU:
        return _rollback_mtu(ctx, item, result)
    if kind == KIND_FIREWALL:
        return _rollback_firewall(item, result)
    if kind == KIND_TCP:
        return _rollback_tcp(store, session, item, result)
    if kind == KIND_DHCP:
        result.state = ActionState.SKIPPED
        result.message = (
            f"「{item.label}」不自动回滚：DHCP 续租会再次断开网络。"
            f"备份记录的原地址为 {item.payload.get('ipv4') or '无'}，"
            f"网关 {item.payload.get('gateway') or '无'}，请手工核对是否需要还原"
        )
        result.detail.append("如需恢复地址，请在网卡属性中改为静态 IP 并填入上述值")
        return ""
    if kind == KIND_WINHTTP:
        result.state = ActionState.SKIPPED
        result.message = (
            f"「{item.label}」仅记录了展示文本，未导出可导入的注册表快照；"
            f"请使用备份目录中的原始输出人工核对 WinHTTP 代理"
        )
        return ""
    # 未知 kind 必须显式暴露：说明备份格式与回滚实现不匹配，属于缺陷而非正常情况
    result.state = ActionState.ROLLBACK_FAILED
    result.message = f"未知的备份类型「{kind}」（key={item.key}）"
    result.error = "备份项类型与回滚实现不匹配，拒绝猜测恢复方式"
    return ""


# --------------------------------------------------------------------------- #
# 各类恢复
# --------------------------------------------------------------------------- #
def _verified_snapshot(store, session, item, folder):
    path = Path(store.snapshot_path(session, item.file_name, folder))
    if not path.is_file():
        raise FileNotFoundError(f"备份文件不存在：{item.file_name}")
    raw = path.read_bytes()
    expected = item.payload.get("sha256")
    if not expected:
        raise ValueError("此备份缺少 sha256，无法自动验证，请保留原件并人工核对")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"备份文件已损坏，sha256 不匹配，拒绝恢复：{item.file_name}")
    return str(path), raw


def _hosts_path_stat(path: Path, *, allow_missing: bool = False) -> os.stat_result | None:
    """Point-in-time non-following stat checks on the direct parent and leaf."""
    parent = path.parent.stat(follow_symlinks=False)
    if not stat.S_ISDIR(parent.st_mode) or getattr(parent, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(t("msg.hosts_rollback.unsafe_path"))
    try:
        info = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        if allow_missing:
            return None
        raise
    if (not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or getattr(info, "st_nlink", 0) != 1):
        raise ValueError(t("msg.hosts_rollback.unsafe_path"))
    return info


def _hosts_identity(info: os.stat_result) -> tuple[int, int, int]:
    return info.st_dev, info.st_ino, info.st_mtime_ns


def _hosts_read_regular(path: Path) -> tuple[bytes, os.stat_result]:
    before = _hosts_path_stat(path)
    raw = path.read_bytes()
    after = _hosts_path_stat(path)
    if (before is None or after is None or _hosts_identity(before) != _hosts_identity(after)
            or before.st_size != len(raw) or after.st_size != len(raw)):
        raise RuntimeError(t("msg.hosts_rollback.readback_failed"))
    return raw, after


def _rollback_hosts(store, session, item, result: ActionResult) -> str:
    source_path = pw.HOSTS_PATH
    origin = item.payload.get("source_path", source_path)
    if os.path.normcase(origin) != os.path.normcase(source_path):
        raise ValueError("HOSTS 恢复目标与系统路径不符")
    target = Path(source_path)
    if item.key == "hosts" and item.payload.get("originally_missing") is True:
        from .hosts_actions import DEFAULT_HOSTS_TEXT
        if item.action_id != "hosts.restore_default" or item.file_name != os.path.join("state", "hosts.json"):
            raise ValueError("无法确认此会话创建过 HOSTS")
        import json
        marker = Path(store.snapshot_path(session, item.file_name, "state"))
        marker_bytes, _ = _hosts_read_regular(marker)
        if json.loads(marker_bytes.decode("utf-8")) != item.payload:
            raise ValueError("HOSTS 缺失记录不一致")
        if _hosts_path_stat(target, allow_missing=True) is None:
            result.state = ActionState.SKIPPED
            result.message = "HOSTS 原本不存在，当前无需恢复"
            return ""
        actual, info = _hosts_read_regular(target)
        if (item.payload.get("created_file") != list(_hosts_identity(info))
                or actual != DEFAULT_HOSTS_TEXT.encode("utf-8")):
            raise ValueError("重建后的 HOSTS 已被修改，保留当前文件")
        # Existing Windows rename semantics are unchanged; never retry or compensate.
        archive = Path(store.snapshot_path(session, os.path.join("files", "created-hosts.bak"), "files"))
        if _hosts_path_stat(archive, allow_missing=True) is not None:
            raise FileExistsError("已有撤销记录，拒绝覆盖")
        if _hosts_identity(_hosts_path_stat(target)) != _hosts_identity(info):
            raise RuntimeError(t("msg.hosts_rollback.readback_failed"))
        target.rename(archive)
        archived, archived_info = _hosts_read_regular(archive)
        if (archived != actual or _hosts_identity(archived_info) != _hosts_identity(info)
                or _hosts_path_stat(target, allow_missing=True) is not None):
            raise RuntimeError(t("msg.hosts_rollback.readback_failed"))
        return t("msg.hosts_rollback.created_verified")
    backup_path = Path(store.snapshot_path(session, item.file_name, "files"))
    try:
        raw, _ = _hosts_read_regular(backup_path)
    except FileNotFoundError:
        # Preserve the actionable relative filename rather than an escaped OS path.
        raise FileNotFoundError(f"备份文件不存在：{item.file_name}") from None
    expected = item.payload.get("sha256")
    if not expected or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("HOSTS 备份 sha256 无法确认，拒绝恢复")
    _hosts_path_stat(target, allow_missing=True)
    # Existing writing channel, followed by a fresh exact byte observation.
    pw.write_hosts_file(source_path, raw.decode("utf-8", errors="surrogateescape"))
    observed, _ = _hosts_read_regular(target)
    if observed != raw:
        raise RuntimeError(t("msg.hosts_rollback.readback_failed"))
    result.detail.append(t("msg.hosts_rollback.bytes_verified"))
    return t("msg.hosts_rollback.restored", n=len(raw))


def _check_dns_backup_copy(store, session, item: BackupItem, result: ActionResult) -> None:
    """Compare explicitly referenced structured backup copies, not authentication."""
    if type(item.file_name) is not str:
        raise ValueError(t("msg.dns_rollback.copy_unconfirmed"))
    if item.file_name == "":
        # Old inline-only records remain supported; do not claim a second copy.
        result.detail.append(t("msg.dns_rollback.copy_legacy"))
        return

    def unique_pairs(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError("duplicate backup JSON key")
            data[key] = value
        return data

    def reject_constant(_):
        raise ValueError("non-finite backup JSON value")

    try:
        path = Path(store.snapshot_path(session, item.file_name, "state"))
        raw, _ = _hosts_read_regular(path)
        snapshot = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                              parse_constant=reject_constant)
        if type(snapshot) is not dict:
            raise ValueError("invalid state object")
        # Python equality conflates bool/int and int/float; compare typed JSON.
        def canonical(value):
            return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if canonical(snapshot) != canonical(item.payload):
            raise ValueError("state and manifest differ")
    except Exception:
        raise ValueError(t("msg.dns_rollback.copy_unconfirmed")) from None
    result.detail.append(t("msg.dns_rollback.copy_confirmed"))


def _rollback_dns(store, session, ctx: Any, item: BackupItem, result: ActionResult) -> str:
    from .dns_actions import _resolve_dns_backup_target, _read_bound_registration, _verify_dns_target

    payload = item.payload
    if type(payload) is not dict:
        raise ValueError(t("msg.dns_rollback.invalid_backup"))
    servers = payload.get("servers")
    was_dhcp = payload.get("was_dhcp")
    guid = payload.get("interface_guid")
    if (type(guid) is not str or not guid.strip() or type(was_dhcp) is not bool
            or type(servers) is not list
            or any(type(ip) is not str or not pw.is_valid_ipv4(ip) for ip in servers)
            or len(set(servers)) != len(servers) or (not was_dhcp and not servers)):
        raise ValueError(t("msg.dns_rollback.invalid_backup"))

    from .base import _DNS_REGISTRATION_MODES
    has_mode = "registration_mode" in payload
    saved_mode = payload.get("registration_mode")
    if has_mode and (type(saved_mode) is not str or saved_mode not in _DNS_REGISTRATION_MODES):
        raise ValueError(t("msg.dns_rollback.invalid_backup"))
    _check_dns_backup_copy(store, session, item, result)

    # Current alias/index can differ from the historical snapshot. Use a unique
    # current match of the saved GUID immediately before the existing setter.
    target = _resolve_dns_backup_target(guid)
    mode = _read_bound_registration(target)
    if has_mode and mode != saved_mode:
        raise RuntimeError(t("msg.dns_config.changed_since_backup"))
    if was_dhcp:
        netsh_dns_dhcp(target.alias, registration_mode=mode)
        expected = None
    else:
        netsh_dns_static(target.alias, servers, registration_mode=mode)
        expected = servers
    verified, message = _verify_dns_target(target, expected, mode)
    if not verified:
        raise RuntimeError(message)
    result.detail.append(message)
    if not has_mode:
        result.detail.append(t("msg.dns_rollback.registration_legacy"))
    return t("msg.dns_rollback.verified")


def _current_alias(guid: str, ctx: Any) -> str | None:
    if not guid:
        return None
    for adapter in pw.collect_adapters():
        if adapter.interface_guid.casefold() == guid.casefold() and not adapter.is_virtual:
            return adapter.name
    return None


def _rollback_registry(store, session, item, result: ActionResult) -> str:
    # No broad registry import is an authorized restoration path.
    if is_netbios_item(item, session):
        return _netbios_receipt_only(session, item, result)
    if is_proxy_item(item):
        return _proxy_receipt_only(item, result)
    if is_stack_item(item):
        return _stack_receipt_only(item, result)
    return _reject_retired_registry(result)


def _rollback_mtu(ctx: Any, item: BackupItem, result: ActionResult) -> str:
    # Legacy and new receipts only record the active policy MTU. Never write
    # the saved active value into the persistent policy or label it restored.
    payload = item.payload
    if type(payload) is not dict:
        raise ValueError(t("repair.mtu.snapshot_unconfirmed"))
    target = payload.get("mtu")
    guid = canonical_dhcp_guid(payload.get("interface_guid"))
    key_guid = (canonical_dhcp_guid(item.key[4:])
                if type(item.key) is str and item.key.startswith("mtu:") else None)
    index = payload.get("interface_index")
    alias = payload.get("alias")
    requested = payload.get("target_mtu")
    if (guid is None or key_guid != guid or type(index) is not int
            or not 1 <= index <= 0xFFFFFFFF or not safe_dhcp_alias(alias)
            or type(target) is not int or not 68 <= target <= 65535
            or ("target_mtu" in payload
                and (type(requested) is not int or not 1280 <= requested <= 1500))):
        raise ValueError(t("repair.mtu.snapshot_unconfirmed"))
    result.state = ActionState.SKIPPED
    result.verified = False
    result.message = t("repair.mtu.receipt_only", value=target)
    return ""


def _rollback_firewall(item: BackupItem, result: ActionResult) -> str:
    try:
        profiles = snapshot_profiles(item.kind, item.key, item.payload)
    except ValueError:
        raise ValueError(t("repair.firewall.snapshot_unconfirmed")) from None
    # Refuse to start restoration unless all three current states are readable.
    read_firewall_profiles()
    for profile, state in profiles.items():
        try:
            netsh_firewall_set(profile, state == "ON")
        except (RuntimeError, OSError):
            raise RuntimeError(t("repair.firewall.write_unconfirmed", profile=t("profile." + profile))) from None
    try:
        current = read_firewall_profiles()
    except (RuntimeError, OSError):
        raise RuntimeError(t("repair.firewall.restore_unconfirmed")) from None
    if current != profiles:
        raise RuntimeError(t("repair.firewall.restore_unconfirmed"))
    return t("repair.firewall.restore_readback")


def _rollback_tcp(store: Any, session: Any, item: BackupItem, result: ActionResult) -> str:
    if item.key == "tcp:autotuning":
        level, _fingerprint = confirm_autotuning_snapshot(store, session, item)
        # The explicitly requested restore still requires a current, unique
        # active value. A different valid current value is not a mismatch
        # with the saved level: reverting to that level is the requested action.
        read_tcp_autotuning()
        try:
            output = netsh_tcp_set("autotuninglevel", level)
            validate_autotuning_output(output)
        except AutotuningReceiptError as exc:
            raise AutotuningReceiptError(f"{t('repair.autotuning.write_unconfirmed')} {exc}") from None
        except Exception:
            raise AutotuningReceiptError(t("repair.autotuning.write_unconfirmed")) from None
        try:
            current = read_tcp_autotuning()
        except AutotuningReceiptError as exc:
            raise AutotuningReceiptError(f"{t('repair.autotuning.readback_unconfirmed')} {exc}") from None
        if current != level:
            raise RuntimeError(t("msg.autotuning_verify_fail", value=current, expected=level))
        return t("msg.autotuning_restored", level=level)

    # Legacy heuristics restore remains unchanged.
    payload = item.payload or {}
    level = (payload.get("level") or "").strip()
    if not level:
        raise RuntimeError(f"备份中没有 TCP 参数原值（{item.key}）")
    if item.key == "tcp:heuristics":
        run_or_raise(["netsh", "int", "tcp", "set", "heuristics", f"wsh={level}"],
                     timeout=25, what=f"恢复窗口缩放启发式为 {level}")
        return f"TCP 窗口缩放启发式已恢复为 {level}"
    raise RuntimeError(f"无法从备份 key 判断 TCP 参数名：{item.key}")


# --------------------------------------------------------------------------- #
# 给单个动作用的便利入口
# --------------------------------------------------------------------------- #
def _belongs_to(item: BackupItem, kind: str, action_id: str, session: Any = None) -> bool:
    """新会话按动作归属匹配。旧快照仅允许无歧义的类型或精确键。"""
    if kind == KIND_TCP and action_id == "tcp.autotuning":
        # Include every competing key OR owner (including malformed matches)
        # so single-action rollback cannot bypass whole-session uniqueness.
        return is_autotuning_item(item)
    if action_id in NETBIOS_PAUSED_IDS:
        return is_netbios_item(item, session)
    if action_id in PROXY_PAUSED_IDS:
        return is_proxy_item(item)
    if kind == KIND_REGISTRY and action_id in STACK_RESET_IDS:
        return is_stack_item(item)
    if kind == KIND_MTU and action_id == "mtu.optimize":
        # Direct action rollback must not silently drop competing/malformed
        # MTU type, key or owner records. Every such record stays non-mutating.
        return is_mtu_item(item)
    if item.action_id:
        return item.action_id == action_id and (item.kind == kind
                or (kind == KIND_REGISTRY and _registry_kind(item)))
    if item.kind != kind:
        return False
    if kind == KIND_TCP:
        return (action_id, item.key) in {
            ("tcp.autotuning", "tcp:autotuning"), ("tcp.heuristics", "tcp:heuristics")}
    # 多个动作共享这些类型，旧清单无法可靠区分，仍可走整轮回滚。
    if kind in (KIND_REGISTRY, KIND_DNS, KIND_HOSTS):
        return False
    return {KIND_DHCP: "adapter.renew_dhcp", KIND_NETBIOS: "netbios.disable_public",
            KIND_MTU: "mtu.optimize", KIND_FIREWALL: "firewall.ensure_enabled"}.get(kind) == action_id


def rollback_items_of_kind(store: Any, session: Any, ctx: Any, *, kind: str,
                           action_id: str) -> ActionResult:
    """恢复本会话中指定 kind 的全部备份项，聚合成单个 ActionResult。

    动作自己的 `rollback()` 用它，保证"单条回滚"与"整轮回滚"行为一致。

    状态判定与 `rollback_item()` 同一原则：**没恢复的不能算成功**。
    SKIPPED（按设计不自动回滚 / 权限不足）必须如实上报，不能并进
    "已恢复 N 项"——否则单条回滚通道会在什么都没做的情况下返回
    ROLLED_BACK + verified=True，与非管理员整轮回滚造假成功是同一个缺陷。
    """
    items = [item for item in session.items if _belongs_to(item, kind, action_id, session)]
    result = ActionResult(action_id=action_id, started_at=pw.now())
    if not items:
        result.state = ActionState.SKIPPED
        result.message = "本次备份会话中没有该动作产生的备份项，无可回滚内容"
        if _netbios_norm(action_id) in NETBIOS_PAUSED_IDS or _netbios_norm(kind) in (KIND_NETBIOS, "netbt"):
            result.state = ActionState.ROLLBACK_FAILED
            result.verified = False
            result.message = result.error = t("repair.netbios_pause.snapshot_unconfirmed")
        elif action_id in PROXY_PAUSED_IDS:
            result.verified = False
            result.message = t("repair.proxy_pause.record_only")
        elif kind == KIND_REGISTRY:
            result.verified = False
            result.message = t("repair.registry.retired_unconfirmed")
        result.finished_at = pw.now()
        return result

    elevated = pw.is_elevated() if any(not is_review_only_item(item, session) for item in items) else False
    failures: list[str] = []
    restored = 0
    skipped: list[str] = []
    for item in reversed(items):
        sub = rollback_item(store, session, ctx, item, elevated=elevated)
        if sub.state is ActionState.ROLLED_BACK:
            restored += 1
            result.detail.append(f"[{sub.state.value}] {sub.message}")
        elif sub.state is ActionState.SKIPPED:
            skipped.append(sub.message)
            result.detail.append(f"[{sub.state.value}] {sub.message}")
        else:
            failures.append(f"{item.key}: {sub.error or sub.message}")

    result.finished_at = pw.now()

    if failures:
        # 失败与跳过可能同时出现；例如冲突的旧记录失败、有效的历史记录仅供核对。
        # 不能只报失败，未恢复项的原因也必须保留。
        result.state = ActionState.ROLLBACK_FAILED
        head = f"部分备份项恢复失败（成功 {restored} 项"
        if skipped:
            head += f"，跳过 {len(skipped)} 项"
        result.message = head + "）"
        parts = [f"[失败] {f}" for f in failures]
        parts += [f"[跳过] {s}" for s in skipped]
        result.error = "\n".join(parts)
        result.verified = False
        return result

    if skipped and not restored:
        # 一项都没恢复：既不是失败（备份可能完好，只是当前权限或设计不允许），
        # 也绝不是成功。
        result.state = ActionState.SKIPPED
        result.message = f"未恢复任何备份项（{len(skipped)} 项被跳过）"
        result.error = "\n".join(skipped)
        result.verified = False
        return result

    if skipped:
        # 部分恢复、部分跳过：如实标为部分未完成，不能假装全部复原。
        result.state = ActionState.ROLLBACK_FAILED
        result.message = f"部分备份项未恢复（成功 {restored} 项，跳过 {len(skipped)} 项）"
        result.error = "\n".join(skipped)
        result.verified = False
        return result

    result.state = ActionState.ROLLED_BACK
    result.message = f"已恢复 {restored} 项备份"
    result.verified = True
    return result


__all__ = [
    "KIND_DHCP",
    "KIND_DNS",
    "KIND_FIREWALL",
    "KIND_HOSTS",
    "KIND_MTU",
    "KIND_NETBIOS",
    "KIND_REGISTRY",
    "KIND_TCP",
    "KIND_WINHTTP",
    "is_mtu_item",
    "is_stack_item",
    "is_proxy_item",
    "is_netbios_item",
    "NETBIOS_ROLLBACK_RESULT_IDS",
    "is_unconfirmed_registry_item",
    "is_review_only_item",
    "PROXY_ROLLBACK_RESULT_IDS",
    "REGISTRY_ROLLBACK_RESULT_IDS",
    "rollback_item",
    "rollback_items_of_kind",
]
