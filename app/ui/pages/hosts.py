"""HOSTS 管理页。

HOSTS 是本软件里“最容易改坏”的文件，所以此页采取**只读优先**的设计：
  * 默认只展示解析后的记录表与风险标注，不进入编辑态；
  * 只有用户主动点「高级编辑」才切换到原始文本编辑，且编辑框上方常驻警告；
  * 无论通过哪种方式保存，都必须先经过一次完整备份（由修复引擎负责）。

这样普通用户不会因为手滑把 hosts 改坏，而排障的人仍然有原始编辑能力。
"""
from __future__ import annotations

import hashlib

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import platform_win as pw
from core.models import DiagnosticReport
from core.i18n import t
from core.hosts_lookup import HostLookup, lookup_saved_hosts
from core.checks.hosts_check import parse_hosts
from core.hosts_cleanup import LEGACY_PAGE_CRITICAL_DOMAINS, CleanupPlan, plan_cleanup
from app.ui.theme import T, mono_font, sev_color, ui_font
from app.ui.widgets import Panel, SeverityBadge
from app.ui.i18n_ui import tr_result_summary

# Compatibility export; the table uses the canonical parser.
CRITICAL_DOMAINS = LEGACY_PAGE_CRITICAL_DOMAINS


def classify_hosts(text: str) -> list[dict]:
    return [dict(line=e.line_no, ip=e.ip, domains=e.hostnames.copy(), raw=e.raw,
                 risk=e.kind, note=e.reason) for e in parse_hosts(text).entries]


class HostsPage(QWidget):
    request_clean = Signal()
    request_restore = Signal()
    request_save_text = Signal(str)

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._records: list[dict] = []
        self._cleanup_plan: CleanupPlan | None = None
        self._cleanup_requires_reload = False
        self._raw = ""
        self._edit_mode = False
        self._lookup_snapshot_ok = False
        self._lookup_mutating = False
        self._lookup_result: HostLookup | None = None
        self._lookup_invalid = False
        self._build()
        self.state.report_changed.connect(self.on_report)
        self.reload()

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.path_label = QLabel(pw.HOSTS_PATH)
        self.path_label.setFont(mono_font(8))
        self.path_label.setStyleSheet(f"color:{T.TEXT_FAINT};")
        head.addWidget(self.path_label)
        head.addStretch(1)

        self.btn_reload = QPushButton(t("btn.reload"))
        self.btn_reload.setObjectName("Ghost")
        self.btn_reload.clicked.connect(self.reload)
        head.addWidget(self.btn_reload)

        self.btn_edit = QPushButton(t("btn.advanced_edit"))
        self.btn_edit.setObjectName("Ghost")
        self.btn_edit.setCheckable(True)
        self.btn_edit.toggled.connect(self._toggle_edit)
        head.addWidget(self.btn_edit)
        root.addLayout(head)

        # ---- 状态条 ----
        self.status_row = QHBoxLayout()
        self.status_row.setSpacing(8)
        self.sev_badge = SeverityBadge("skip")
        self.status_row.addWidget(self.sev_badge)
        self.status_label = QLabel("")
        self.status_label.setObjectName("Caption")
        self.status_label.setWordWrap(True)
        self.status_row.addWidget(self.status_label, 1)
        root.addLayout(self.status_row)

        lookup_panel = Panel()
        self.lookup_panel = lookup_panel
        self.lookup_heading = QLabel()
        self.lookup_heading.setObjectName("Caption")
        lookup_panel.body.addWidget(self.lookup_heading)
        lookup_row = QHBoxLayout()
        self.lookup_input = QLineEdit()
        self.lookup_heading.setBuddy(self.lookup_input)
        lookup_row.addWidget(self.lookup_input, 1)
        self.lookup_button = QPushButton()
        self.lookup_button.setObjectName("Ghost")
        lookup_row.addWidget(self.lookup_button)
        lookup_panel.body.addLayout(lookup_row)
        self.lookup_scope = QLabel()
        self.lookup_scope.setTextFormat(Qt.TextFormat.PlainText)
        self.lookup_scope.setWordWrap(True)
        lookup_panel.body.addWidget(self.lookup_scope)
        self.lookup_result_text = QPlainTextEdit()
        self.lookup_result_text.setReadOnly(True)
        self.lookup_result_text.setMaximumHeight(96)
        lookup_panel.body.addWidget(self.lookup_result_text)
        self.lookup_input.textChanged.connect(self._lookup_input_changed)
        self.lookup_input.returnPressed.connect(self._run_lookup)
        self.lookup_button.clicked.connect(self._run_lookup)
        root.addWidget(lookup_panel)

        # ---- 主体 ----
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([t("hosts.col_line"), t("hosts.col_ip"),
                                              t("hosts.col_domains"), t("hosts.col_verdict")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 52)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.splitter.addWidget(self.table)

        # 编辑器（默认隐藏）
        editor_panel = Panel()
        self.edit_warning = QLabel(t("hosts.warn"))
        self.edit_warning.setWordWrap(True)
        self.edit_warning.setStyleSheet(f"color:{T.WARN};font-size:9pt;")
        editor_panel.body.addWidget(self.edit_warning)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("Editor")
        editor_panel.body.addWidget(self.editor, 1)
        erow = QHBoxLayout()
        erow.addStretch(1)
        self.btn_cancel_edit = QPushButton(t("btn.discard"))
        self.btn_cancel_edit.setObjectName("Ghost")
        self.btn_cancel_edit.clicked.connect(lambda: self.btn_edit.setChecked(False))
        erow.addWidget(self.btn_cancel_edit)
        self.btn_save = QPushButton(t("btn.save_hosts"))
        self.btn_save.setObjectName("Primary")
        self.btn_save.clicked.connect(self._emit_save)
        erow.addWidget(self.btn_save)
        editor_panel.body.addLayout(erow)
        editor_panel.setVisible(False)
        self.editor_panel = editor_panel
        self.splitter.addWidget(editor_panel)
        root.addWidget(self.splitter, 1)

        # ---- 底部操作 ----
        bar = Panel()
        brow = QHBoxLayout()
        brow.setSpacing(10)
        self.action_warning = QLabel(t("hosts.tip"))
        self.action_warning.setObjectName("Caption")
        self.action_warning.setWordWrap(True)
        brow.addWidget(self.action_warning, 1)
        self.btn_clean = QPushButton(t("btn.clean_hosts"))
        self.btn_clean.setObjectName("Ghost")
        self.btn_clean.clicked.connect(self.request_clean)
        brow.addWidget(self.btn_clean)
        self.btn_restore = QPushButton(t("btn.restore_hosts"))
        self.btn_restore.setObjectName("Danger")
        self.btn_restore.clicked.connect(self.request_restore)
        brow.addWidget(self.btn_restore)
        bar.body.addLayout(brow)
        root.addWidget(bar)
        self._retranslate_lookup()

    # ------------------------------------------------------------------ #
    def retranslate(self) -> None:
        self.edit_warning.setText(t("hosts.warn"))
        self.action_warning.setText(t("hosts.tip"))
        self._retranslate_lookup()
        self.table.setHorizontalHeaderLabels([t("hosts.col_line"), t("hosts.col_ip"),
                                              t("hosts.col_domains"), t("hosts.col_verdict")])
        self._render_cleanup_status()

    def _retranslate_lookup(self) -> None:
        self.lookup_heading.setText(t("hosts.lookup.title"))
        self.lookup_input.setAccessibleName(t("hosts.lookup.title"))
        self.lookup_input.setPlaceholderText(t("hosts.lookup.placeholder"))
        self.lookup_button.setText(t("hosts.lookup.find"))
        self.lookup_scope.setText(t("hosts.lookup.scope"))
        self.lookup_result_text.setAccessibleName(t("hosts.lookup.result"))
        self._render_lookup()

    def _lookup_ready(self) -> bool:
        return self._lookup_snapshot_ok and not self._lookup_mutating and not self._edit_mode

    def _lookup_input_changed(self, _value: str) -> None:
        self._lookup_result = None
        self._lookup_invalid = False
        self._render_lookup()

    def _clear_lookup(self) -> None:
        self._lookup_result = None
        self._lookup_invalid = False
        self.lookup_input.clear()
        self._render_lookup()

    def begin_lookup_mutation(self) -> None:
        # Invalidate saved-snapshot lookup and cleanup eligibility, not the old table or draft.
        self._lookup_mutating = True
        self._cleanup_requires_reload = True
        self._lookup_snapshot_ok = False
        self._cleanup_plan = None
        self._render_cleanup_status()
        self._clear_lookup()

    def finish_lookup_mutation(self) -> None:
        if self._lookup_mutating:
            self._lookup_mutating = False
            self._cleanup_requires_reload = True
            self._lookup_snapshot_ok = False
            self._cleanup_plan = None
            self._render_cleanup_status()
            self._clear_lookup()

    def _run_lookup(self) -> None:
        if not self._lookup_ready():
            return
        self._lookup_result = lookup_saved_hosts(self._raw, self.lookup_input.text())
        self._lookup_invalid = self._lookup_result is None
        self._render_lookup()

    def _render_lookup(self) -> None:
        ready = self._lookup_ready()
        self.lookup_input.setEnabled(ready)
        self.lookup_button.setEnabled(ready and bool(self.lookup_input.text()))
        result = self._lookup_result
        if self._lookup_mutating:
            lines = [t("hosts.lookup.mutating")]
        elif self._edit_mode:
            lines = [t("hosts.lookup.editing")]
        elif not ready:
            lines = [t("hosts.lookup.unavailable")]
        elif self._lookup_invalid:
            lines = [t("hosts.lookup.invalid")]
        elif result is None:
            lines = [t("hosts.lookup.idle")]
        elif result.total == 0:
            lines = [t("hosts.lookup.zero")]
        else:
            lines = [t("hosts.lookup.matches", n=result.total)]
            lines.extend(t("hosts.lookup.row", n=row.line,
                           category=t("hosts.lookup.kind." + row.kind.value))
                         for row in result.rows)
            if result.total > len(result.rows):
                lines.append(t("hosts.lookup.omitted", n=result.total - len(result.rows)))
        self.lookup_result_text.setPlainText("\n".join(lines))

    def reload(self) -> None:
        self._lookup_snapshot_ok = False
        self._cleanup_requires_reload = self._lookup_mutating
        self._cleanup_plan = None
        self._render_cleanup_status()
        self._clear_lookup()
        try:
            self._raw = pw.read_text_file(pw.HOSTS_PATH)
        except OSError as exc:
            self._raw = ""
            self._records.clear()
            self.btn_clean.setEnabled(False)
            self.btn_clean.setText(t("btn.clean_hosts"))
            self.sev_badge.set_severity("critical")
            self.status_label.setText(f"无法读取 HOSTS 文件：{exc}")
            self.status_label.setStyleSheet(f"color:{T.DANGER};")
            self.table.setRowCount(0)
            return
        self.editor.setPlainText(self._raw)
        self._render(self._raw)
        self._lookup_snapshot_ok = not self._lookup_mutating
        self._render_lookup()

    def reviewed_cleanup(self) -> tuple[str, tuple[int, ...]] | None:
        """Transient digest and line numbers of the visible saved snapshot only."""
        plan = self._cleanup_plan
        if not self._lookup_ready() or plan is None or plan.state != "ready":
            return None
        return hashlib.sha256(self._raw.encode("utf-8", errors="surrogateescape")).hexdigest(), plan.line_numbers

    def _render_cleanup_status(self) -> None:
        plan = self._cleanup_plan
        ready = (plan is not None and plan.state == "ready"
                 and not self._lookup_mutating and not self._edit_mode)
        self.btn_clean.setEnabled(ready)
        self.btn_clean.setText(t("hosts.cleanup.ready", n=len(plan.line_numbers))
                               if ready else t("btn.clean_hosts"))
        # All eligible lines are marked explicitly. Invalidation removes the
        # markers without filtering or replacing the saved table.
        eligible = set(plan.line_numbers) if ready else set()
        for row, rec in enumerate(self._records):
            number, verdict = self.table.item(row, 0), self.table.item(row, 3)
            if number is not None and verdict is not None and number.text() == str(rec["line"]):
                verdict.setText(self._verdict_text(rec, rec["line"] in eligible))
        if plan is None:
            # Keep the existing read error or table visible, but never offer a
            # stale cleanup. A fresh explicit Reload is needed after mutation.
            if self._cleanup_requires_reload:
                self.status_label.setText(t("hosts.cleanup.reload"))
                self.status_label.setStyleSheet(f"color:{T.WARN};")
            return
        n = len(self._records)
        blocked = sum(r["risk"] == "blocked" for r in self._records)
        watched = sum(r["risk"] == "hijacked" for r in self._records)
        if watched or blocked:
            msg = t("hosts.cleanup.status_review", n=n, blocked=blocked, watched=watched)
            color = T.DANGER if watched else T.WARN
        else:
            msg = t("hosts.cleanup.status_normal", n=n)
            color = T.ACCENT
        if plan.state == "blocked":
            msg += "\n" + t("hosts.cleanup.reason." + plan.reason)
        self.status_label.setText(msg)
        self.status_label.setStyleSheet(f"color:{color};")

    @staticmethod
    def _verdict_text(rec: dict, eligible: bool) -> str:
        label = t("hosts.risk." + rec["risk"])
        if eligible:
            label += "｜" + t("hosts.cleanup.eligible_row")
        return label + (f"｜{rec['note']}" if rec["note"] else "")

    def _render(self, text: str) -> None:
        self._records = classify_hosts(text)
        self._cleanup_plan = None if self._lookup_mutating else plan_cleanup(text)
        blocked = [r for r in self._records if r["risk"] == "blocked"]
        hijacked = [r for r in self._records if r["risk"] == "hijacked"]

        if hijacked:
            sev = "critical"
        elif blocked:
            sev = "warn"
        else:
            sev = "ok"
        self.sev_badge.set_severity(sev)

        self._render_cleanup_status()

        self.table.clearSpans()
        self.table.setRowCount(len(self._records))
        for row, rec in enumerate(self._records):
            no = QTableWidgetItem(str(rec["line"]))
            no.setFont(mono_font(8))
            no.setForeground(QColor(T.TEXT_FAINT))
            self.table.setItem(row, 0, no)

            ip = QTableWidgetItem(rec["ip"])
            ip.setFont(mono_font(9))
            ip.setForeground(QColor(T.TEXT))
            self.table.setItem(row, 1, ip)

            dom = QTableWidgetItem("  ".join(rec["domains"]))
            color = sev_color("critical" if rec["risk"] == "hijacked"
                              else ("warn" if rec["risk"] == "blocked" else "ok"))
            dom.setForeground(QColor(color if rec["risk"] != "normal" else T.TEXT))
            self.table.setItem(row, 2, dom)

            judge = QTableWidgetItem(self._verdict_text(rec, False))
            judge.setForeground(QColor(color))
            self.table.setItem(row, 3, judge)
            self.table.setRowHeight(row, 32)

        # 空文件时表格区会是一大片空白，补一行说明，避免用户以为界面坏了
        if not self._records:
            from PySide6.QtWidgets import QTableWidgetItem as _Item

            self.table.setRowCount(1)
            hint = _Item("此 HOSTS 文件没有任何自定义映射（仅含注释与空行），"
                         "这通常是正常的默认状态。")
            hint.setForeground(QColor(T.TEXT_FAINT))
            self.table.setItem(0, 0, hint)
            self.table.setSpan(0, 0, 1, 4)
            self.table.setRowHeight(0, 44)
        self._render_cleanup_status()

    # ------------------------------------------------------------------ #
    def on_report(self, report: DiagnosticReport) -> None:
        # 体检结果可能比本地解析更权威（例如文件被外部占用），错误时优先展示它
        result = next((r for r in report.results if r.check_id == "hosts"), None)
        if result is not None and (result.error or (isinstance(result.evidence, dict)
                                                   and result.evidence.get("error"))):
            self._cleanup_requires_reload = False
            self._cleanup_plan = None
            self._render_cleanup_status()
            self.sev_badge.set_severity(result.severity.value)
            self.status_label.setText(tr_result_summary(result))
            self.status_label.setStyleSheet(f"color:{sev_color(result.severity.value)};")

    def _toggle_edit(self, on: bool) -> None:
        self._edit_mode = on
        self._render_cleanup_status()
        self._clear_lookup()
        self.lookup_panel.setVisible(not on)
        self.editor_panel.setVisible(on)
        self.btn_edit.setText(t("btn.exit_edit" if on else "btn.advanced_edit"))
        self.btn_save.setEnabled(on)
        self.btn_reload.setEnabled(not on)
        if on:
            self.editor.setPlainText(self._raw)
            self.splitter.setSizes([240, 380])
        else:
            self.splitter.setSizes([600, 0])

    def _emit_save(self) -> None:
        text = self.editor.toPlainText()
        if text == self._raw:
            self.status_label.setText(t("hosts.no_change"))
            return
        self.request_save_text.emit(text)


__all__ = ["HostsPage", "classify_hosts", "CRITICAL_DOMAINS"]
