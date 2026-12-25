"""修复编排层。

这是全软件唯一被允许"动手改系统"的地方。执行流程是硬约束，任何绕过都会
让"可回滚"失效：

    1. store.begin(...)               建会话
    2. 逐个动作 backup()              任一失败 -> 整轮中止，不 apply 任何动作
    3. store.save(session)            备份落盘后才开始改
    4. 逐条 apply() + verify()        单条失败不中断后续（各动作彼此独立）
    5. rollback(session_id)           反序恢复，逐项容错

关于"备份失败即整轮中止"：这是刻意的。如果先改 A 再发现 B 备份不了，A 的
修改就处在"没有完整备份却已生效"的状态，用户按"回滚"也恢复不到原点。
宁可一条都不改，也不要制造半备份的现场。

参数化动作的传参方式见 plan() 的文档字符串。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from .. import platform_win as pw
from ..backup import BackupSession, BackupStore, rollback_confirmation_fingerprint, valid_rollback_fingerprint
from ..models import ActionState, ActionResult, ChangePreview
from ..action_ids import STACK_RESET_IDS, PROXY_PAUSED_IDS, NETBIOS_PAUSED_IDS, stack_restart_pending
from ..i18n import t
from ..dhcp_suggestions import DhcpTarget, dhcp_target_identity, can_suggest_ipv4_renew
from ..firewall_repair_evidence import FIREWALL_SNAPSHOT_KEY
from .base import REGISTRY, RepairAction, conflict_pairs, _order_key
from .rollback import (rollback_item, STACK_ROLLBACK_RESULT_IDS, PROXY_ROLLBACK_RESULT_IDS,
                       REGISTRY_ROLLBACK_RESULT_IDS, NETBIOS_ROLLBACK_RESULT_IDS, is_review_only_item)

ProgressCb = Callable[[int, int, str, str], None]

# plan() 接受的两种入参形式
ActionRef = str | tuple[str, dict[str, Any]]


# --------------------------------------------------------------------------- #
# 计划
# --------------------------------------------------------------------------- #
@dataclass
class RepairPlan:
    """一轮修复的待执行清单。"""

    action_ids: list[str] = field(default_factory=list)
    params: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    skipped_action_ids: list[str] = field(default_factory=list)
    # Runtime only; not included in to_dict, params or backups.
    dhcp_target: DhcpTarget | None = field(default=None, repr=False)

    def actions(self) -> list[RepairAction]:
        return [REGISTRY.get(aid, self.params.get(aid)) for aid in self.action_ids]

    def __len__(self) -> int:
        return len(self.action_ids)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_ids": list(self.action_ids),
            "params": {k: {name: val for name, val in v.items()
                           if not (k == "hosts.clean_bad_lines" and name == "reviewed_sha256")}
                       for k, v in self.params.items()},
            "notes": list(self.notes),
            "skipped_action_ids": list(self.skipped_action_ids),
        }


# --------------------------------------------------------------------------- #
# 报告
# --------------------------------------------------------------------------- #
@dataclass
class RepairReport:
    session_id: str = ""
    session_path: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    results: list[ActionResult] = field(default_factory=list)
    partial: bool = False
    rollback_hint: str = ""
    dry_run: bool = False
    aborted: bool = False
    abort_reason: str = ""
    note: str = ""
    planned_action_count: int | None = None

    @property
    def ok_count(self) -> int:
        """Legacy executed count (also used to invalidate a previous checkup)."""
        return sum(1 for r in self.results if r.state is ActionState.APPLIED)

    @property
    def pending_restart_count(self) -> int:
        return sum(1 for r in self.results if stack_restart_pending(r))

    @property
    def completed_count(self) -> int:
        """Preserve other actions' existing result semantics."""
        return self.ok_count - self.pending_restart_count

    @property
    def verified_count(self) -> int:
        """Existing per-action verification, not proof of Internet recovery."""
        return sum(1 for r in self.results if r.state is ActionState.APPLIED
                   and r.verified is True and r.action_id not in STACK_RESET_IDS)

    @property
    def fail_count(self) -> int:
        return sum(1 for r in self.results
                   if r.state in (ActionState.FAILED, ActionState.ROLLBACK_FAILED))

    @property
    def skipped_count(self) -> int:
        return sum(1 for r in self.results if r.state is ActionState.SKIPPED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "session_path": self.session_path,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "results": [r.to_dict() for r in self.results],
            "partial": self.partial,
            "rollback_hint": self.rollback_hint,
            "dry_run": self.dry_run,
            "aborted": self.aborted,
            "abort_reason": self.abort_reason,
            "note": self.note,
            "ok_count": self.ok_count,
            "fail_count": self.fail_count,
            "skipped_count": self.skipped_count,
        }


@dataclass
class RollbackReport:
    session_id: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    results: list[ActionResult] = field(default_factory=list)
    marked_restored: bool = False
    error: str = ""

    @property
    def ok_count(self) -> int:
        return sum(1 for r in self.results if r.state is ActionState.ROLLED_BACK)

    @property
    def skipped_count(self) -> int:
        """未能/无需恢复的项（含因权限不足被拦下的）。

        与 fail_count 分开统计很重要：UI 需要能说"3 项因权限不足未还原"
        而不是"3 项失败"，后者会让用户以为备份损坏了。
        """
        return sum(1 for r in self.results if r.state is ActionState.SKIPPED)

    @property
    def fail_count(self) -> int:
        return sum(1 for r in self.results
                   if r.state in (ActionState.ROLLBACK_FAILED, ActionState.FAILED))

    def problems(self) -> list[ActionResult]:
        """未能还原的项，按失败在前、跳过在后。

        UI 需要把每一项的原因讲清楚：只报"失败 2 项"等于什么都没说，
        用户既不知道是哪两项，也不知道能不能补救。SKIPPED 也要列出来——
        非管理员整轮回滚时所有项都会被跳过，此时"成功 0 项、失败 0 项"
        会让界面看起来像什么都没发生。
        """
        failed = [r for r in self.results
                  if r.state in (ActionState.ROLLBACK_FAILED, ActionState.FAILED)]
        skipped = [r for r in self.results if r.state is ActionState.SKIPPED]
        return failed + skipped

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "results": [r.to_dict() for r in self.results],
            "ok_count": self.ok_count,
            "fail_count": self.fail_count,
            "skipped_count": self.skipped_count,
            "marked_restored": self.marked_restored,
            "error": self.error,
        }


def _dhcp_only_receipt(report: RepairReport) -> bool:
    ran = [result for result in report.results if result.state is not ActionState.SKIPPED]
    return bool(ran) and all(result.action_id == "adapter.renew_dhcp" for result in ran)


def _has_dhcp_receipt(report: RepairReport) -> bool:
    return any(result.action_id == "adapter.renew_dhcp" and result.state is not ActionState.SKIPPED
               for result in report.results)


_PROXY_HKCU_IDS = PROXY_PAUSED_IDS


def _has_proxy_failure(report: RepairReport) -> bool:
    return any(r.action_id in _PROXY_HKCU_IDS and r.state is ActionState.FAILED
               for r in report.results)


def _has_firewall_failure(report: RepairReport) -> bool:
    return any(r.action_id == "firewall.ensure_enabled" and r.state is ActionState.FAILED
               for r in report.results)


def _has_autotuning_failure(report: RepairReport) -> bool:
    return any(r.action_id == "tcp.autotuning" and r.state is ActionState.FAILED
               for r in report.results)


def _has_autotuning_receipt(report: RepairReport) -> bool:
    return any(r.action_id == "tcp.autotuning" and r.verified is True
               for r in report.results)


def _has_other_failure(report: RepairReport) -> bool:
    return any(r.action_id not in _PROXY_HKCU_IDS
               and r.state in (ActionState.FAILED, ActionState.ROLLBACK_FAILED)
               for r in report.results)


def repair_summary_lines(report: RepairReport) -> list[str]:
    """把修复结果组织成给人看的几行文字。

    与回滚汇总同源的问题：只报"成功 N 项"会让"全部动作都 SKIPPED"
    （系统不支持 / 已经是最优状态 / 无待修项）看起来像执行失败或什么都没发生。
    SKIPPED 必须单独计数并说明，它不是成功也不是失败。
    """
    if getattr(report, "aborted", False):
        lines = ["修复已中止（未对系统做任何修改）"]
        if getattr(report, "abort_reason", ""):
            lines.extend(["", report.abort_reason])
        if getattr(report, "session_id", ""):
            lines.extend(["", f"备份会话：{report.session_id}"])
        return lines

    pending = report.pending_restart_count
    lines = ([t("repair.stack.summary", completed=report.completed_count, pending=pending)]
             if pending else [f"执行完成：成功 {report.ok_count} 项"])
    if report.fail_count:
        lines.append(f"失败 {report.fail_count} 项")
    if report.skipped_count:
        lines.append(f"跳过 {report.skipped_count} 项")
        lines.extend(f"• {r.message}" for r in report.results
                     if r.state is ActionState.SKIPPED and r.message)
    if pending:
        lines.append(t("repair.stack.pending_detail"))
        lines.append(t("repair.stack.backup_caveat"))
    if any(r.action_id == "dns.flush_cache" and r.state is not ActionState.SKIPPED
           for r in report.results):
        # A cache-only session contains no restorable cache entries. For a
        # mixed session the engine's hint describes only recorded items.
        hint = report.rollback_hint or t("msg.dns_flush.summary_fallback")
        caveat = t("msg.renew.mixed_caveat")
        lines.extend(["", hint])
        if _has_dhcp_receipt(report) and caveat not in hint:
            lines.append(caveat)
        if _has_proxy_failure(report):
            proxy_caution = t("repair.proxy_scope.partial_backup_hint", session=report.session_id)
            if proxy_caution not in hint:
                lines.append(proxy_caution)
            if _has_other_failure(report):
                lines.append(t("repair.proxy_scope.mixed_other"))
        if _has_firewall_failure(report):
            caution = t("repair.firewall.partial_hint", session=report.session_id)
            if caution not in hint:
                lines.append(caution)
        if _has_autotuning_failure(report):
            caution = t("repair.autotuning.partial_hint", session=report.session_id)
            if caution not in hint:
                lines.append(caution)
        if _has_autotuning_receipt(report):
            lines.append(t("repair.autotuning.scope"))
        return lines
    if _dhcp_only_receipt(report):
        lines.extend(["", t("msg.renew.receipt", session=report.session_id)])
        return lines
    if report.partial:
        lines.append("")
        if pending:
            lines.append(t("repair.stack.partial_backup_hint", session=report.session_id))
        if _has_proxy_failure(report):
            lines.append(t("repair.proxy_scope.partial_backup_hint", session=report.session_id))
            if _has_other_failure(report):
                lines.append(t("repair.proxy_scope.mixed_other"))
        elif not pending and not _has_firewall_failure(report) and not _has_autotuning_failure(report):
            lines.append("⚠ 部分动作未成功，建议到「备份与回滚」回滚本次会话。")
        if _has_firewall_failure(report):
            lines.append(t("repair.firewall.partial_hint", session=report.session_id))
        if _has_autotuning_failure(report):
            lines.append(t("repair.autotuning.partial_hint", session=report.session_id))
    if _has_autotuning_receipt(report):
        lines.append(t("repair.autotuning.scope"))
    if _has_dhcp_receipt(report):
        lines.append(t("msg.renew.mixed_caveat"))
    lines.append("")
    lines.append(f"备份会话：{report.session_id}")
    return lines


def rollback_summary_lines(report: RollbackReport) -> list[str]:
    """把回滚结果组织成给人看的几行文字。

    独立成函数是为了可测：回滚失败提示是用户唯一的补救线索，
    它错了（例如只说"失败 2 项"、或把"权限不足"说成"备份损坏"）
    比不提示更糟——用户会朝错误方向排查。UI 只负责把它塞进对话框。
    """
    ok = report.ok_count
    fail = report.fail_count
    skipped = report.skipped_count

    head = f"回滚完成：成功 {ok} 项"
    if fail:
        head += f"，失败 {fail} 项"
    if skipped:
        head += f"，未还原 {skipped} 项"
    lines = [head]

    problems = report.problems()
    if problems:
        lines.append("")
        for r in problems:
            lines.append(f"• {r.action_id}")
            # message 与 error 都要给：前者通常点明是哪一项/哪种类型
            # （例如"未知的备份类型「xxx」"），后者是具体异常与路径。
            # 只取其一曾导致界面上看不出到底是哪种备份类型无法识别。
            if r.message:
                lines.append(f"  {r.message}")
            if r.error and r.error != r.message:
                lines.append(f"  {r.error}")
            if not r.message and not r.error:
                lines.append("  未提供原因")

    if report.error:
        lines.append("")
        lines.append(report.error)
    autotuning_failure = any(r.action_id == "rollback:tcp:autotuning"
                             and r.state is ActionState.ROLLBACK_FAILED for r in report.results)
    stack_result = any(r.action_id in STACK_ROLLBACK_RESULT_IDS for r in report.results)
    stack_failure = any(r.action_id in STACK_ROLLBACK_RESULT_IDS
                        and r.state is ActionState.ROLLBACK_FAILED for r in report.results)
    proxy_result = any(r.action_id in PROXY_ROLLBACK_RESULT_IDS for r in report.results)
    proxy_failure = any(r.action_id in PROXY_ROLLBACK_RESULT_IDS and r.state is ActionState.ROLLBACK_FAILED
                        for r in report.results)
    registry_failure = any(r.action_id in REGISTRY_ROLLBACK_RESULT_IDS and r.state is ActionState.ROLLBACK_FAILED
                           for r in report.results)
    netbios_result = any(r.action_id in NETBIOS_ROLLBACK_RESULT_IDS for r in report.results)
    netbios_failure = any(r.action_id in NETBIOS_ROLLBACK_RESULT_IDS and r.state is ActionState.ROLLBACK_FAILED for r in report.results)
    if netbios_result:
        lines.append(t("repair.netbios_pause.record_only"))
    if stack_result:
        lines.append(t("repair.stack.record_only"))
    if proxy_result:
        lines.append(t("repair.proxy_pause.record_only"))
    if registry_failure:
        lines.append(t("repair.registry.retired_unconfirmed"))
    if fail:
        lines.append("")
        firewall_result = any(r.action_id == f"rollback:{FIREWALL_SNAPSHOT_KEY}" for r in report.results)
        if firewall_result:
            lines.append(t("repair.firewall.rollback_hint"))
        if autotuning_failure:
            lines.append(t("repair.autotuning.rollback_hint"))
        elif not firewall_result and (not (stack_failure or proxy_failure or registry_failure or netbios_failure) or any(
                r.state is ActionState.ROLLBACK_FAILED
                and r.action_id not in STACK_ROLLBACK_RESULT_IDS | PROXY_ROLLBACK_RESULT_IDS | REGISTRY_ROLLBACK_RESULT_IDS | NETBIOS_ROLLBACK_RESULT_IDS
                for r in report.results)):
            lines.append("其他未还原项目请按各项说明核对后决定是否重试（备份文件未被改动）。" if stack_failure or proxy_failure or registry_failure or netbios_failure
                         else "部分项目未能还原，可直接重试（备份文件未被改动）。")
    if any(r.action_id == "rollback:tcp:autotuning" and r.state is ActionState.ROLLED_BACK
           for r in report.results):
        lines.append(t("repair.autotuning.scope"))
    return lines


# --------------------------------------------------------------------------- #
# 引擎
# --------------------------------------------------------------------------- #
class RepairEngine:
    def __init__(self, store: BackupStore | None = None, dry_run: bool = False) -> None:
        self.store = store or BackupStore()
        self.dry_run = bool(dry_run)

    # ------------------------------------------------------------------ #
    # 规划
    # ------------------------------------------------------------------ #
    def plan(self, action_ids: Iterable[ActionRef], ctx: Any, *,
             servers: Sequence[str] | None = None) -> RepairPlan:
        """去重 -> 校验参数 -> 剔除冲突 -> 按依赖顺序排序。

        入参支持两种形式，可混用：
            plan(["dns.flush_cache", "tcp.autotuning"], ctx)
            plan([("mtu.optimize", {"target_mtu": 1400}), "dns.set_public"],
                 ctx, servers=["1.1.1.1", "1.0.0.0"])

        `servers` 是本函数专为 dns.set_public 提供的快捷通道（UI 的 DNS 方案选择
        走这里），等价于给 dns.set_public 传 params={"servers": [...]}。
        """
        refs = self._normalize_refs(action_ids)
        if {"hosts.clean_bad_lines", "hosts.restore_default"} <= {aid for aid, _ in refs}:
            raise ValueError(t("hosts.cleanup.conflict"))
        if servers is not None and any(aid == "dns.set_public" for aid, _ in refs):
            if not isinstance(servers, (list, tuple)):
                raise ValueError(f"servers 必须是列表，收到 {type(servers).__name__}")
            if not servers:
                raise ValueError("servers 不能为空列表：至少需要一个 DNS 服务器地址")

        plan = RepairPlan()
        seen: set[str] = set()

        for action_id, params in refs:
            if action_id in seen:
                plan.notes.append(f"「{action_id}」重复提交，已合并为一条")
                continue
            seen.add(action_id)

            merged = dict(params)
            if action_id == "dns.set_public" and servers is not None:
                if "servers" in merged and list(merged["servers"]) != list(servers):
                    plan.notes.append(
                        "dns.set_public 同时收到 params.servers 与 servers 参数，"
                        "以 servers 为准"
                    )
                merged["servers"] = list(servers)

            spec = REGISTRY.spec(action_id)
            if spec is None:
                plan.skipped_action_ids.append(action_id)
                plan.notes.append(f"「{action_id}」没有修复实现，已跳过")
                continue

            # 构造一次以尽早暴露参数错误。这里对**参数缺失**采取硬失败而不是跳过：
            # mtu.optimize 拿不到实测值就说明上游接线有 bug，静默跳过会掩盖它，
            # 而用猜的值改 MTU 会造成 PMTU 黑洞——两者都比直接报错危险。
            missing = [p for p in spec.required_params if p not in merged]
            if missing:
                if action_id == "mtu.optimize" and "target_mtu" in missing:
                    raise ValueError(
                        "mtu.optimize 需要 target_mtu 参数（1280-1500），当前为 None；"
                        "调用方必须独立确认适用的网卡配置，不能从单个路径样本推断"
                    )
                raise ValueError(
                    f"动作 {action_id} 缺少必需参数 {', '.join(missing)}；"
                    f"请以 ('{action_id}', {{...}}) 的形式传入"
                )
            try:
                action = REGISTRY.get(action_id, merged)
            except (ValueError, KeyError) as exc:
                # 参数存在但取值非法（如 DNS 地址写错、MTU 越界）：同样是硬失败，
                # 否则用户会以为动作执行了而实际什么都没做。
                raise ValueError(f"动作 {action_id} 的参数不合法：{exc}") from exc

            # 可用性探针：本机不支持或"改了也没意义"的动作在此剔除。
            # 必须放在 execute 之前——因为 execute 的规则是"任一备份失败即整轮中止"，
            # 留一个注定失败的动作会让整批修复停在原地。
            try:
                supported, reason = action.available(ctx)
            except Exception as exc:  # noqa: BLE001 - 探针自身异常不应中断规划
                supported, reason = False, f"可用性检测异常（{type(exc).__name__}: {exc}）"
            if not supported:
                plan.skipped_action_ids.append(action_id)
                plan.notes.append(f"「{action_id}」已跳过：{reason or '当前环境不支持'}")
                continue

            if action_id == "adapter.renew_dhcp":
                try:
                    _, target = action._target(ctx)
                except Exception:
                    plan.skipped_action_ids.append(action_id)
                    plan.notes.append(f"「{action_id}」{t('repair.dhcp.target_unconfirmed')}")
                    continue
                plan.dhcp_target = target
            plan.action_ids.append(action_id)
            if merged:
                plan.params[action_id] = merged

        # 冲突剔除：保留 ACTION_ORDER 里更靠前的那条，用户选择被完整解释
        for first, second, why in conflict_pairs(plan.action_ids):
            if first not in plan.action_ids or second not in plan.action_ids:
                continue
            keep, drop = sorted((first, second), key=_order_key)
            plan.action_ids.remove(drop)
            plan.params.pop(drop, None)
            plan.skipped_action_ids.append(drop)
            plan.notes.append(f"「{drop}」与「{keep}」冲突（{why}），已保留「{keep}」")

        plan.action_ids.sort(key=_order_key)

        if self.dry_run:
            plan.notes.append("演练模式：只做预览与备份，不会执行任何修改")
        return plan

    @staticmethod
    def _normalize_refs(action_ids: Iterable[ActionRef]) -> list[tuple[str, dict[str, Any]]]:
        if isinstance(action_ids, str):
            raise ValueError(
                "action_ids 必须是列表而不是单个字符串；"
                "传单个动作请写成 ['dns.flush_cache']"
            )
        out: list[tuple[str, dict[str, Any]]] = []
        for ref in action_ids:
            if isinstance(ref, str):
                out.append((ref, {}))
                continue
            if isinstance(ref, (tuple, list)) and len(ref) == 2:
                aid, params = ref
                if not isinstance(aid, str):
                    raise ValueError(f"动作 id 必须是字符串，收到 {aid!r}")
                if params is None:
                    out.append((aid, {}))
                elif isinstance(params, dict):
                    out.append((aid, dict(params)))
                else:
                    raise ValueError(
                        f"动作 {aid} 的参数必须是字典，收到 {type(params).__name__}"
                    )
                continue
            raise ValueError(
                f"无法识别的动作描述: {ref!r}；应为 'action_id' 或 ('action_id', {{...}})"
            )
        return out

    # ------------------------------------------------------------------ #
    # 预览
    # ------------------------------------------------------------------ #
    def preview_all(self, plan: RepairPlan, ctx: Any) -> list[ChangePreview]:
        """为每个动作生成"将要改什么"。

        单个动作的 preview 失败（网卡被拔、netsh 报错）不应拖垮整份清单：
        用一条说明性 ChangePreview 占位，并保留失败原因，让用户知道该项为何不可执行。
        """
        previews: list[ChangePreview] = []
        for action_id in plan.action_ids:
            try:
                action = REGISTRY.get(action_id, plan.params.get(action_id))
                previews.append(action.preview(ctx))
            except Exception as exc:  # noqa: BLE001 - 逐项隔离，UI 需要完整清单
                previews.append(ChangePreview(
                    target=action_id,
                    before="无法读取当前状态",
                    after="该项无法执行",
                    note=f"预览失败：{type(exc).__name__}: {exc}",
                ))
        return previews

    # ------------------------------------------------------------------ #
    # 执行
    # ------------------------------------------------------------------ #
    def execute(self, plan: RepairPlan, ctx: Any, *,
                progress: ProgressCb | None = None) -> RepairReport:
        report = RepairReport(
            started_at=pw.now(),
            dry_run=self.dry_run,
        )
        actions = plan.action_ids
        total = len(actions)
        report.planned_action_count = total
        paused_ids = set(actions) | set(plan.skipped_action_ids)
        if not NETBIOS_PAUSED_IDS.isdisjoint(paused_ids):
            reasons = []
            if not PROXY_PAUSED_IDS.isdisjoint(paused_ids):
                reasons.append(t("repair.proxy_pause.unavailable"))
            if not STACK_RESET_IDS.isdisjoint(paused_ids):
                reasons.append(t("repair.stack.paused"))
            reasons.append(t("repair.netbios_pause.unavailable"))
            report.aborted = True
            report.abort_reason = "\n\n".join(reasons)
            report.rollback_hint = report.abort_reason
            report.finished_at = pw.now()
            return report
        if (not PROXY_PAUSED_IDS.isdisjoint(paused_ids)
                and not STACK_RESET_IDS.isdisjoint(paused_ids)):
            report.aborted = True
            report.abort_reason = t("repair.proxy_pause.unavailable") + "\n\n" + t("repair.stack.paused")
            report.rollback_hint = report.abort_reason
            report.finished_at = pw.now()
            return report
        if {"hosts.clean_bad_lines", "hosts.restore_default"} <= set(actions):
            report.aborted = True
            report.abort_reason = t("hosts.cleanup.conflict")
            report.rollback_hint = t("hosts.cleanup.unchanged")
            report.finished_at = pw.now()
            return report

        # A directly constructed/legacy plan must not bypass availability.
        if "mtu.optimize" in actions:
            report.aborted = True
            report.abort_reason = t("repair.mtu.persistent_baseline_unavailable")
            report.rollback_hint = report.abort_reason
            report.finished_at = pw.now()
            return report

        if (not PROXY_PAUSED_IDS.isdisjoint(actions)
                or not PROXY_PAUSED_IDS.isdisjoint(plan.skipped_action_ids)):
            report.aborted = True
            report.abort_reason = t("repair.proxy_pause.unavailable")
            report.rollback_hint = report.abort_reason
            report.finished_at = pw.now()
            return report

        if not STACK_RESET_IDS.isdisjoint(actions):
            report.aborted = True
            report.abort_reason = t("repair.stack.paused")
            report.rollback_hint = report.abort_reason
            report.finished_at = pw.now()
            return report

        if "adapter.renew_dhcp" in actions:
            try:
                primary = getattr(ctx, "primary", None) if plan.dhcp_target is not None else None
                bound = (plan.dhcp_target is not None
                         and dhcp_target_identity(primary) == plan.dhcp_target
                         and can_suggest_ipv4_renew(primary))
            except Exception:
                bound = False
            if not bound:
                report.aborted = True
                report.abort_reason = t("repair.dhcp.target_unconfirmed")
                report.rollback_hint = t("repair.dhcp.no_change")
                report.finished_at = pw.now()
                return report

        # --- 1) 建会话 -------------------------------------------------
        note = "、".join(actions) if actions else "无动作"
        report.note = f"本次计划包含 {total} 个动作：{note}"
        session = self.store.begin(kind="修复前自动备份", note=report.note)
        report.session_id = session.session_id
        report.session_path = session.path

        # --- 2) 全部备份，任一失败即中止 --------------------------------
        # 备份前强制刷新网卡快照：备份的语义是"记录被修改那一刻的真实状态"。
        # ctx 的网卡缓存可能来自几分钟前的体检，用它备份会让回滚回到一个
        # 用户早已不处于的过去（mtu.optimize 的首次闭环实测就撞上了这一点）。
        #
        # 这里只容忍"没有这个方法"这一种情况，用 getattr 探测而不是
        # try/except AttributeError：后者会把 refresh_adapters() **内部**
        # 抛出的 AttributeError（例如采集链路里写错属性名）一起静默吞掉，
        # 备份便继续用陈旧快照，正好把这条不变量悄悄退回原状。
        # The singleton DNS cache action backs up no persistent state and
        # neither selects nor changes an adapter. It must not depend on a
        # working adapter inventory. Every other plan retains this invariant.
        if not (actions == ["dns.flush_cache"] and not plan.skipped_action_ids and not plan.params):
            invalidate = getattr(ctx, "invalidate_snapshot", None)
            if invalidate is not None:
                invalidate()
            refresh = getattr(ctx, "refresh_adapters", None)
            if refresh is not None:
                refresh()

        prepared = {}
        for index, action_id in enumerate(actions):
            self._emit(progress, index, total, action_id, "backup")
            try:
                action = REGISTRY.get(action_id, plan.params.get(action_id))
                prepared[action_id] = action
                if action_id == "adapter.renew_dhcp":
                    # Plan-time identity must still match the refreshed
                    # snapshot. Never prepare a different primary.
                    action.bind_plan_target(plan.dhcp_target)
                start = len(session.items)
                action.backup(self.store, session, ctx)
                for item in session.items[start:]:
                    item.action_id = action_id
            except Exception as exc:  # noqa: BLE001 - 备份失败必须整轮中止
                report.aborted = True
                report.abort_reason = (
                    f"动作「{action_id}」备份失败，因备份失败未做任何修改："
                    f"{type(exc).__name__}: {exc}"
                )
                report.rollback_hint = (
                    "没有任何动作被应用，系统未被修改，无需回滚。"
                    f"备份会话 {session.session_id} 已保留（仅含部分快照），"
                    f"建议排查失败原因后重试。"
                )
                report.finished_at = pw.now()
                return report

        # --- 3) 备份落盘 ------------------------------------------------
        self.store.save(session)

        for skipped_id in plan.skipped_action_ids:
            reason = next((n for n in plan.notes if f"「{skipped_id}」" in n), "当前计划未执行此动作")
            report.results.append(ActionResult(action_id=skipped_id, state=ActionState.SKIPPED,
                                               message=reason))
        if self.dry_run:
            report.finished_at = pw.now()
            report.rollback_hint = (
                f"演练模式：未执行任何修改。备份会话 {session.session_id} 已创建，"
                f"路径 {session.path}（可用于确认备份链路完整，但无需回滚）"
            )
            return report

        if not actions:
            report.finished_at = pw.now()
            report.rollback_hint = (
                f"本次没有可执行的动作，未做任何修改；"
                f"备份会话 {session.session_id} 仅作审计记录（无备份项）"
            )
            return report

        # --- 4) 逐条 apply + verify ------------------------------------
        failures = 0
        for index, action_id in enumerate(actions):
            action = prepared[action_id]
            result = ActionResult(action_id=action_id, started_at=pw.now())

            self._emit(progress, index, total, action_id, "apply")
            try:
                applied = action.apply(ctx)
            except Exception as exc:  # noqa: BLE001 - 单条失败不中断整轮
                result.state = ActionState.FAILED
                result.message = "执行失败"
                result.error = f"{type(exc).__name__}: {exc}"
                result.finished_at = pw.now()
                report.results.append(result)
                failures += 1
                continue

            # 部分动作会直接返回 SKIPPED，此时不再 verify（没有改动可校验）
            if applied.state is ActionState.SKIPPED:
                applied.action_id = action_id
                report.results.append(applied)
                continue

            # apply() 直接返回 FAILED 时必须累加 failures 并跳过 verify，
            # 否则“重置命令失败但读回命令仍通”会把 FAILED 伪装成 verified=True、partial=False。
            if applied.state is ActionState.FAILED:
                applied.action_id = action_id
                applied.verified = False
                if not applied.error:
                    applied.error = applied.message or "执行失败"
                report.results.append(applied)
                failures += 1
                continue

            self._emit(progress, index, total, action_id, "verify")
            applied.action_id = action_id
            try:
                verified, message = action.verify(ctx)
                # None is a supported receipt only for the two restart-bound
                # resets after both writes and the existing show succeeded.
                deferred = (action_id in STACK_RESET_IDS and verified is None
                            and applied.state is ActionState.APPLIED)
                applied.verified = None if deferred else bool(verified)
                applied.detail.append(f"校验：{message}")
                if not verified and not deferred:
                    # 命令成功了但读回不对：如实记为失败，不掩饰
                    applied.state = ActionState.FAILED
                    applied.error = f"校验未通过：{message}"
                    failures += 1
            except Exception as exc:  # noqa: BLE001 - 校验失败是失败，不是崩溃
                applied.verified = False
                applied.state = ActionState.FAILED
                applied.error = f"校验阶段异常：{type(exc).__name__}: {exc}"
                failures += 1
            report.results.append(applied)

        # --- 5) 收尾 ---------------------------------------------------
        report.finished_at = pw.now()
        report.partial = failures > 0
        if any(r.action_id == "dns.flush_cache" and r.state is not ActionState.SKIPPED
               for r in report.results):
            key = ("msg.dns_flush.summary_with_items" if session.items
                   else "msg.dns_flush.summary_no_items")
            report.rollback_hint = t(key, session=session.session_id)
        elif _dhcp_only_receipt(report):
            report.rollback_hint = t("msg.renew.receipt", session=session.session_id)
        elif report.partial and report.pending_restart_count:
            report.rollback_hint = t("repair.stack.partial_backup_hint", session=report.session_id)
        elif report.partial and _has_proxy_failure(report):
            report.rollback_hint = t("repair.proxy_scope.partial_backup_hint", session=report.session_id)
        elif report.partial and _has_firewall_failure(report):
            report.rollback_hint = t("repair.firewall.partial_hint", session=report.session_id)
        elif report.partial and _has_autotuning_failure(report):
            report.rollback_hint = t("repair.autotuning.partial_hint", session=report.session_id)
        elif report.partial:
            report.rollback_hint = (
                f"本轮有 {failures} 个动作未能完成或校验未通过，"
                f"建议回滚本次备份会话 {session.session_id} 以恢复原状。"
                f"备份路径：{session.path}"
            )
        elif report.pending_restart_count:
            report.rollback_hint = t("repair.stack.backup_hint", session=report.session_id)
        elif report.skipped_count:
            report.rollback_hint = f"成功 {report.ok_count} 项，跳过 {report.skipped_count} 项。备份会话 {session.session_id}"
        else:
            report.rollback_hint = (
                f"全部动作已完成并通过校验。若需撤销，可回滚备份会话 "
                f"{session.session_id}（路径：{session.path}）"
            )
        if _has_dhcp_receipt(report) and not _dhcp_only_receipt(report):
            report.rollback_hint += "\n" + t("msg.renew.mixed_caveat")
        if _has_proxy_failure(report):
            caution = t("repair.proxy_scope.partial_backup_hint", session=report.session_id)
            if caution not in report.rollback_hint:
                report.rollback_hint += "\n" + caution
        if _has_firewall_failure(report):
            caution = t("repair.firewall.partial_hint", session=report.session_id)
            if caution not in report.rollback_hint:
                report.rollback_hint += "\n" + caution
        if _has_autotuning_failure(report):
            caution = t("repair.autotuning.partial_hint", session=report.session_id)
            if caution not in report.rollback_hint:
                report.rollback_hint += "\n" + caution
        if _has_autotuning_receipt(report):
            report.rollback_hint += "\n" + t("repair.autotuning.scope")
        return report

    @staticmethod
    def _emit(progress: ProgressCb | None, index: int, total: int,
              action_id: str, phase: str) -> None:
        if progress is None:
            return
        progress(index, total, action_id, phase)

    # ------------------------------------------------------------------ #
    # 回滚
    # ------------------------------------------------------------------ #
    def rollback(self, session_id: str, ctx: Any, *, expected_fingerprint: str | None = None) -> RollbackReport:
        """反序恢复整个备份会话。

        反序的原因：后备份的状态是"最新被覆盖前"的状态，先恢复它才是正确顺序。
        例如先改 DNS（备份 A）再改 MTU（备份 B），恢复时必须先 B 再 A。

        单项失败不中断：恢复尽可能多的状态，优于因第一项失败而全部放弃。
        """
        report = RollbackReport(session_id=session_id, started_at=pw.now())
        if self.dry_run:
            report.error = "演练模式禁止执行回滚，未修改系统"
            report.finished_at = pw.now()
            return report
        try:
            session = self.store.load(session_id)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            report.error = str(exc)
            report.finished_at = pw.now()
            return report

        if expected_fingerprint is not None:
            try:
                confirmed = (valid_rollback_fingerprint(expected_fingerprint)
                             and rollback_confirmation_fingerprint(session) == expected_fingerprint)
            except (AttributeError, TypeError, ValueError, OverflowError):
                confirmed = False
            if not confirmed:
                report.error = t("backup.confirm_changed")
                report.finished_at = pw.now()
                return report

        if not session.items:
            report.finished_at = pw.now()
            report.error = "该会话没有备份项（可能只包含无状态动作），无可恢复内容"
            return report

        # 提权状态算一次即可：items 可能有十几项，每项都去问一次系统没必要。
        # 非管理员时会话里需要写 HKLM / 跑 netsh 的项会被标为 SKIPPED 并说明原因，
        # 而不是标成"失败"——后者会让用户以为备份文件坏了。
        elevated = pw.is_elevated() if any(not is_review_only_item(item, session) for item in session.items) else False
        for item in reversed(session.items):
            report.results.append(rollback_item(self.store, session, ctx, item,
                                                elevated=elevated))

        report.finished_at = pw.now()
        # 只有全部恢复成功才标记还原。部分失败或**有项被跳过**时都保持"未还原"，
        # 用户才能看到它还能在提权后重试一次，而不是被误标为已完成。
        #
        # skipped 必须参与判定：dhcp / winhttp 这类按设计不自动回滚的项会被标为
        # SKIPPED，而它们代表的配置**确实没有恢复**。只看 fail_count 会在
        # "什么都没还原"的会话上写入 restored_at——备份列表随即显示「（已还原）」，
        # 与同一份报告生成的「回滚完成：成功 0 项，未还原 N 项」直接矛盾，
        # 用户会以为 DHCP 地址已经还原而不去手工核对。
        if elevated and report.fail_count == 0 and report.skipped_count == 0:
            self.store.mark_restored(session)
            report.marked_restored = True
        return report


# --------------------------------------------------------------------------- #
# 手工备份
# --------------------------------------------------------------------------- #
def create_manual_backup(store: BackupStore, ctx: Any) -> BackupSession:
    """不执行任何修改，只把"当前可修复项涉及的状态"全部抓一份快照。

    手工记录可取得的配置供核对，不是完整系统备份。
    MTU 仅记录活动值；暂停完整协议栈重置相关的部分注册表快照采集。

    单项采集失败不中止整体：手工备份的价值在于"尽量多存一点"，
    但每个失败都必须写进会话 note，让用户知道哪一项没存下来。
    """
    invalidate = getattr(ctx, "invalidate_snapshot", None)
    if invalidate is not None:
        invalidate()
    session = store.begin(kind="手工备份", note="用户主动创建的系统状态快照")
    failures: list[str] = []
    captured: list[str] = []
    # 不同动作可能备份同一个底层对象（如 hosts 两个动作）。手工备份去重，
    # 避免同一底层状态被采集成多个条目、回滚重复执行。
    seen_keys: set[str] = set()

    for action_id in REGISTRY.ids():
        if action_id in STACK_RESET_IDS or action_id in PROXY_PAUSED_IDS or action_id in NETBIOS_PAUSED_IDS:
            continue  # Broad historical registry exports are review-only.
        spec = REGISTRY.spec(action_id)
        if spec is None or spec.parameterized:
            # 需要参数的动作（mtu.optimize）无法在不知道目标值的情况下构造；
            # 但 MTU 的当前值本身就是需要备份的状态，这里单独处理。
            continue
        try:
            action = REGISTRY.get(action_id)
            before_count = len(session.items)
            keys = action.backup(store, session, ctx)
            # backup() 内部已经把条目追加进 session.items，因此去重必须在事后修剪。
            # 只修剪「本次调用新追加的那一段」，否则会把早先动作合法的同类条目一起删掉。
            newly_added = session.items[before_count:]
            kept: list[Any] = []
            for item in newly_added:
                if item.key in seen_keys:
                    continue  # 与更早的动作重复，丢弃这一份
                seen_keys.add(item.key)
                item.action_id = action_id
                kept.append(item)
                if item.key not in captured:
                    captured.append(item.key)
            session.items = session.items[:before_count] + kept
        except Exception as exc:  # noqa: BLE001 - 手工备份要尽力而为，逐项记录
            failures.append(f"{action_id}: {type(exc).__name__}: {exc}")

    store.save(session)

    # mtu.optimize 无参构造会拒绝执行（刻意的），所以它的"当前 MTU"备份在此单独做：
    # 手工备份的目的不是改 MTU，而是记录当前值以便将来核对。
    try:
        primary = ctx.primary
        # Active observation only. This does not capture prior persistent
        # policy and cannot authorize an automatic MTU rollback.
        if primary is not None and primary.is_virtual is False and primary.mtu:
            if (dhcp_target_identity(primary) is None or type(primary.mtu) is not int
                    or not 68 <= primary.mtu <= 65535):
                raise ValueError(t("repair.mtu.snapshot_unconfirmed"))
            store.capture_state(
                session,
                key=f"mtu:{primary.interface_guid}",
                kind="mtu",
                label=t("repair.mtu.manual_record", name=primary.name),
                payload={
                    "interface_guid": primary.interface_guid,
                    "interface_index": primary.if_index,
                    "alias": primary.name,
                    "mtu": primary.mtu,
                },
            )
            captured.append(f"mtu:{primary.interface_guid}")
    except Exception as exc:  # noqa: BLE001
        failures.append(f"mtu.snapshot: {type(exc).__name__}: {exc}")

    if failures:
        session.note = (
            f"手工备份（部分项目未成功，共 {len(captured)} 项）：\n" + "\n".join(failures)
        )
    else:
        session.note = f"手工备份成功，共 {len(captured)} 项状态快照"

    session.note += "\n" + t("repair.stack.manual_omitted") + "\n" + t("repair.proxy_pause.manual_omitted") + "\n" + t("repair.netbios_pause.manual_omitted")
    store.save(session)
    return session


__all__ = [
    "ActionRef",
    "ProgressCb",
    "RepairEngine",
    "RepairPlan",
    "RepairReport",
    "RollbackReport",
    "create_manual_backup",
    "repair_summary_lines",
    "rollback_summary_lines",
]
