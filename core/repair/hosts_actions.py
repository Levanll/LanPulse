"""HOSTS 文件修复动作。

为什么这里对"字节级保留"要求这么高：
    HOSTS 是用户唯一能手工维护的解析入口。清一条广告屏蔽记录却顺手把用户
    手动排版的注释、空行、BOM 或 CRLF 改掉，会被当成"软件乱改我文件"，而且
    用户很难复原。所以本模块只做一件事：删掉指定行号，其余字节原样拼回。

检测及显示复用 core/checks/hosts_check.parse_hosts；清理另需通过保守计划，
不把疑似记录直接等同于可删除记录。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any

from .. import platform_win as pw
from ..models import ActionState, ActionResult, ChangePreview
from ..hosts_cleanup import plan_cleanup
from ..i18n import t
from .base import BaseAction, register_action

# Windows 默认 hosts 模板。行尾必须是 CRLF、编码为 UTF-8 无 BOM：
# 部分老旧网络组件（以及不少用户常用的记事本）对 LF-only 的 hosts 会有兼容性问题。
DEFAULT_HOSTS_TEXT = (
    "# Copyright (c) 1993-2009 Microsoft Corp.\r\n"
    "#\r\n"
    "# This is a sample HOSTS file used by Microsoft TCP/IP for Windows.\r\n"
    "#\r\n"
    "# This file contains the mappings of IP addresses to host names. Each\r\n"
    "# entry should be kept on an individual line. The IP address should\r\n"
    "# be placed in the first column followed by the corresponding host name.\r\n"
    "# The IP address and the host name should be separated by at least one\r\n"
    "# space.\r\n"
    "#\r\n"
    "# Additionally, comments (such as these) may be inserted on individual\r\n"
    "# lines or following the machine name denoted by a '#' symbol.\r\n"
    "#\r\n"
    "# For example:\r\n"
    "#\r\n"
    "#      102.54.94.97     rhino.acme.com          # source server\r\n"
    "#       38.25.63.10     x.acme.com              # x client host\r\n"
    "\r\n"
    "# localhost name resolution is handled within DNS itself.\r\n"
    "#\t127.0.0.1       localhost\r\n"
    "#\t::1             localhost\r\n"
)


def _parse(text: str):
    """统一入口，避免各处 import 路径写法不一致。"""
    from ..checks.hosts_check import parse_hosts

    return parse_hosts(text)


def _read_hosts() -> str:
    return pw.read_text_file(pw.HOSTS_PATH)


def _cleanup_regular_bytes(target: Path) -> bytes:
    # Point-in-time checks only; the existing writer is unchanged.
    for path, predicate in ((target.parent, stat.S_ISDIR), (target, stat.S_ISREG)):
        info = path.stat(follow_symlinks=False)
        if (not predicate(info.st_mode) or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (path == target and getattr(info, "st_nlink", 1) != 1)):
            raise ValueError(t("hosts.cleanup.reason.format"))
    return target.read_bytes()


def _cleanup_target_bytes() -> bytes:
    return _cleanup_regular_bytes(Path(pw.HOSTS_PATH))


def _cleanup_plan_from_bytes(raw: bytes):
    return plan_cleanup(raw.decode("utf-8", errors="surrogateescape"))


# --------------------------------------------------------------------------- #
# hosts.clean_bad_lines
# --------------------------------------------------------------------------- #
@register_action("hosts.clean_bad_lines")
class HostsCleanBadLinesAction(BaseAction):
    """Conservatively clean only eligible whole singleton lines."""

    action_id = "hosts.clean_bad_lines"

    def __init__(self, reviewed_sha256: str | None = None) -> None:
        if reviewed_sha256 is not None and (not isinstance(reviewed_sha256, str)
                or not re.fullmatch(r"[0-9a-f]{64}", reviewed_sha256)):
            raise ValueError(t("hosts.cleanup.review_required"))
        self._reviewed_sha256 = reviewed_sha256

    def preview(self, ctx: Any) -> ChangePreview:
        plan = _cleanup_plan_from_bytes(_cleanup_target_bytes())
        if plan.state != "ready":
            return ChangePreview(target=pw.HOSTS_PATH,
                                 before=t("hosts.cleanup.nothing" if plan.state == "nothing" else "hosts.cleanup.blocked"),
                                 after=t("hosts.cleanup.unchanged"),
                                 note=t("hosts.cleanup.reason." + plan.reason) if plan.reason else "")
        return ChangePreview(target=pw.HOSTS_PATH,
                             before=t("hosts.cleanup.ready", n=len(plan.line_numbers)),
                             after=t("hosts.cleanup.preview_remove", n=len(plan.line_numbers)),
                             note=t("hosts.cleanup.preview_note"))

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        self._original_hash = None
        self._expected_hash = None
        self._snapshot_ref = None
        raw = _cleanup_target_bytes()
        plan = _cleanup_plan_from_bytes(raw)
        if plan.state == "blocked":
            raise ValueError(t("hosts.cleanup.reason." + plan.reason))
        digest = hashlib.sha256(raw).hexdigest()
        if plan.state == "ready" and self._reviewed_sha256 is None:
            raise ValueError(t("hosts.cleanup.review_required"))
        if self._reviewed_sha256 is not None and self._reviewed_sha256 != digest:
            raise RuntimeError(t("hosts.cleanup.changed"))
        item = store.capture_file(session, pw.HOSTS_PATH, key="hosts", label="HOSTS 文件原文")
        snapshot = _cleanup_regular_bytes(Path(store.snapshot_path(session, item.file_name, "files")))
        if (snapshot != raw or item.payload.get("sha256") != digest
                or item.payload.get("size") != len(raw)):
            raise RuntimeError(t("hosts.cleanup.changed"))
        item.action_id = self.action_id
        store.save(session)
        self._original_hash = digest
        self._snapshot_ref = (store, session, item.file_name)
        return ["hosts"]

    def apply(self, ctx: Any) -> ActionResult:
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        self._expected_hash = None
        ref = getattr(self, "_snapshot_ref", None)
        original = getattr(self, "_original_hash", None)
        if not ref or not original:
            raise RuntimeError(t("hosts.cleanup.changed"))
        store, session, name = ref
        # Rollback reads the durable manifest, not the in-memory session.
        saved = store.load(session.session_id)
        matches = [item for item in saved.items if item.file_name == name]
        if (len(matches) != 1 or saved.restored_at is not None
                or sum(i.kind == "hosts" for i in saved.items) != 1):
            raise RuntimeError(t("hosts.cleanup.changed"))
        item = matches[0]
        snapshot = _cleanup_regular_bytes(Path(store.snapshot_path(saved, name, "files")))
        raw = _cleanup_target_bytes()
        if (item.action_id != self.action_id or item.key != "hosts" or item.kind != "hosts"
                or item.payload.get("source_path") != pw.HOSTS_PATH
                or item.payload.get("sha256") != original
                or item.payload.get("size") != len(raw)
                or snapshot != raw or hashlib.sha256(raw).hexdigest() != original):
            raise RuntimeError(t("hosts.cleanup.changed"))
        plan = _cleanup_plan_from_bytes(raw)
        if plan.state == "nothing":
            result.state = ActionState.SKIPPED
            result.message = t("hosts.cleanup.nothing")
            result.finished_at = pw.now()
            return result
        if plan.state != "ready" or plan.output is None:
            raise ValueError(t("hosts.cleanup.reason." + (plan.reason or "format")))
        expected = hashlib.sha256(plan.output.encode("utf-8")).hexdigest()
        # Refuse if the target changed again during planning. Neither this nor
        # the backup check is an atomic compare-and-replace guarantee.
        if (self._reviewed_sha256 != original
                or _cleanup_regular_bytes(Path(store.snapshot_path(saved, name, "files"))) != raw
                or _cleanup_target_bytes() != raw):
            raise RuntimeError(t("hosts.cleanup.changed"))
        pw.write_hosts_file(pw.HOSTS_PATH, plan.output)
        self._expected_hash = expected
        result.finished_at = pw.now()
        result.message = t("hosts.cleanup.removed", n=len(plan.line_numbers))
        result.detail.append(t("hosts.cleanup.preview_note"))
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        expected = getattr(self, "_expected_hash", None)
        if not expected or hashlib.sha256(_cleanup_target_bytes()).hexdigest() != expected:
            return False, t("hosts.cleanup.verify_failed")
        return True, t("hosts.cleanup.verified")

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="hosts",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# hosts.restore_default
# --------------------------------------------------------------------------- #
@register_action("hosts.restore_default")
class HostsRestoreDefaultAction(BaseAction):
    """用系统默认模板整份覆盖。

    高风险：用户自定义的内网映射会全部消失。因此默认不勾选，preview 必须把
    "会丢什么"说清楚，且 note 里要说明只能从备份页回滚（撤销栈里没有它）。
    """

    action_id = "hosts.restore_default"

    def preview(self, ctx: Any) -> ChangePreview:
        try:
            analysis = _parse(_read_hosts())
        except FileNotFoundError:
            return ChangePreview(target=pw.HOSTS_PATH, before="文件不存在", after="创建默认 HOSTS",
                                 note="仅在文件未再修改时可以撤销创建")
        detail = "、".join(
            f"{e.ip} {' '.join(e.hostnames[:2])}" for e in analysis.entries[:5]
        )
        if len(analysis.entries) > 5:
            detail += f" 等 {len(analysis.entries)} 条"
        return ChangePreview(
            target=f"HOSTS 文件（{pw.HOSTS_PATH}）",
            before=f"当前 {len(analysis.entries)} 条有效映射"
                   + (f"：{detail}" if detail else ""),
            after="仅系统默认模板（全部为注释，无任何映射），用户自定义记录全部丢失",
            note="此操作不可通过撤销恢复，但可在备份页回滚。"
                 "执行前会把当前文件整份备份。",
        )

    def backup(self, store: Any, session: Any, ctx: Any) -> list[str]:
        target = Path(pw.HOSTS_PATH)
        if target.is_symlink():
            raise ValueError("拒绝修改重定向的 HOSTS")
        try:
            target.stat()
        except FileNotFoundError:
            self._missing = True
            self._store, self._session = store, session
            self._marker = store.capture_state(
                session, key="hosts", kind="hosts", label="HOSTS 原本不存在",
                payload={"originally_missing": True, "source_path": pw.HOSTS_PATH})
        else:
            self._missing = False
            item = store.capture_file(session, pw.HOSTS_PATH, key="hosts", label="HOSTS 文件原文")
            self._original_hash = item.payload["sha256"]
        return ["hosts"]

    def apply(self, ctx: Any) -> ActionResult:
        result = ActionResult(action_id=self.action_id, state=ActionState.APPLIED,
                              started_at=pw.now())
        target = Path(pw.HOSTS_PATH)
        if self._missing:
            before = _parse("")
            # 先将模板和撤销所需的文件标识持久化，最后一步才创建目标。
            # 快照落盘失败时，真实 HOSTS 仍保持缺失。
            if target.parent.stat().st_dev != Path(self._session.path).stat().st_dev:
                raise RuntimeError("HOSTS 与备份目录跨卷，无法安全撤销创建")
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                staged = Path(tmp, "hosts")
                with staged.open("xb") as fh:
                    fh.write(DEFAULT_HOSTS_TEXT.encode("utf-8"))
                    fh.flush()
                    os.fsync(fh.fileno())
                stat = staged.stat()
                self._marker.payload["created_file"] = [stat.st_dev, stat.st_ino, stat.st_mtime_ns]
                marker = self._store.snapshot_path(self._session, self._marker.file_name, "state")
                pw.atomic_write(marker, json.dumps(self._marker.payload))
                self._store.save(self._session)
                # Windows 上 rename 拒绝覆盖期间出现的文件。
                if os.path.lexists(target):
                    raise FileExistsError("备份后 HOSTS 已出现，拒绝覆盖")
                staged.rename(target)
        else:
            raw = target.read_bytes()
            if hashlib.sha256(raw).hexdigest() != self._original_hash:
                raise RuntimeError("备份后 HOSTS 已改变，拒绝覆盖")
            before = _parse(raw.decode("utf-8", errors="surrogateescape"))
            pw.write_hosts_file(pw.HOSTS_PATH, DEFAULT_HOSTS_TEXT)
        result.finished_at = pw.now()
        result.message = f"HOSTS 已恢复为系统默认模板（清除 {len(before.entries)} 条映射）"
        result.detail.append("已写入 Windows 默认模板（CRLF 行尾，UTF-8 无 BOM）")
        result.detail.append("用户自定义映射已清除；如需找回请在备份页回滚本次会话")
        return result

    def verify(self, ctx: Any) -> tuple[bool, str]:
        analysis = _parse(_read_hosts())
        if analysis.entries:
            return False, f"模板中仍解析出 {len(analysis.entries)} 条有效映射，写入可能未生效"
        if analysis.total_lines <= 0:
            return False, "HOSTS 为空文件，默认模板未写入"
        return True, f"已确认为系统默认模板（{analysis.total_lines} 行，0 条映射）"

    def rollback(self, store: Any, session: Any, ctx: Any) -> ActionResult:
        from .rollback import rollback_items_of_kind

        return rollback_items_of_kind(store, session, ctx, kind="hosts",
                                      action_id=self.action_id)


# --------------------------------------------------------------------------- #
# 外部调用入口（UI 直接使用）
# --------------------------------------------------------------------------- #
def save_hosts_text(store: Any, new_text: str):
    """备份现有 hosts → 用 new_text 覆盖写入 → 返回 (会话, 结果)。

    UI 的"手工编辑 hosts"功能走这里，是为了保证它和自动修复共用同一条
    备份链路：任何写入之前，原文一定已经被整份快照保存。

    写入前必须能正常解析 new_text：解析出 0 行说明内容为空或全是噪声，
    此时覆盖会毁掉用户的 hosts，所以直接拒绝。
    """
    from ..models import ActionState as _State

    if not isinstance(new_text, str):
        raise ValueError(f"new_text 必须是字符串，收到 {type(new_text).__name__}")
    analysis = _parse(new_text)
    if analysis.total_lines <= 0:
        raise ValueError(
            "拒绝写入：新内容为空文件。覆盖后 HOSTS 将不含任何行，"
            "这通常意味着输入被截断或编码错误"
        )
    if analysis.byte_size <= 0:
        raise ValueError("拒绝写入：新内容字节数为 0")
    # 只有空白/换行的内容能通过上面的行数检查（有行、但没有任何映射或注释），
    # 覆盖上去等于把用户的 hosts 变成一堆空行。这里再拦一次。
    if not new_text.strip():
        raise ValueError("拒绝写入：新内容只包含空白字符，没有可保留的内容")

    session = store.begin(kind="手工编辑 HOSTS", note="写入前自动备份 HOSTS 原文")
    try:
        store.capture_file(session, pw.HOSTS_PATH, key="hosts", label="HOSTS 文件原文")
    except Exception:
        # 备份失败就绝不能写：会话目录保留，便于用户看到"备份到哪一步失败"
        raise
    store.save(session)

    before = _parse(_read_hosts())
    pw.write_hosts_file(pw.HOSTS_PATH, new_text)
    result = ActionResult(
        action_id="hosts.save_text",
        state=_State.APPLIED,
        message=f"HOSTS 已写入（{analysis.total_lines} 行，{len(analysis.entries)} 条映射）",
        started_at=pw.now(),
        finished_at=pw.now(),
    )
    result.detail.append(f"写入前有 {len(before.entries)} 条有效映射")
    if analysis.suspicious:
        result.detail.append(f"注意：新内容里仍有 {len(analysis.suspicious)} 条可疑记录")
    return session, result


__all__ = [
    "DEFAULT_HOSTS_TEXT",
    "HostsCleanBadLinesAction",
    "HostsRestoreDefaultAction",
    "save_hosts_text",
]
