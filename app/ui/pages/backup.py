"""备份与回滚页。

这一页是整个软件“可信度”的证据：用户能在这里看到软件到底改过什么、
备份在哪、以及一键还原。因此它刻意做得像“系统还原点管理器”而不是设置页。
"""
from __future__ import annotations

import os
from html import escape
import time

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from core.backup import BackupSession, rollback_confirmation_fingerprint
from core.i18n import t
from core.repair.rollback import (is_mtu_item, is_stack_item, is_proxy_item, is_netbios_item,
                                  is_unconfirmed_registry_item, is_review_only_item)
from core.firewall_repair_evidence import FIREWALL_SNAPSHOT_KEY, PROFILE_IDS, snapshot_profiles
from app.ui.theme import T, mono_font, ui_font
from app.ui.widgets import Panel


_COLUMNS = ("backup.col_time", "backup.col_kind", "backup.col_summary")


class BackupPage(QWidget):
    request_rollback = Signal(str, str)  # session_id, transient confirmation fingerprint
    request_create = Signal()           # 手工创建备份

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._sessions: list[BackupSession] = []
        self._populated_once = False
        self._rollback_confirming = False
        self._build()
        self.state.backups_changed.connect(self.refresh)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setObjectName("Caption")
        head.addWidget(self.count_label)
        head.addStretch(1)

        self.btn_open = QPushButton(t("btn.open_backup_dir"))
        self.btn_open.setObjectName("Ghost")
        self.btn_open.clicked.connect(self._open_dir)
        head.addWidget(self.btn_open)

        self.btn_new = QPushButton(t("btn.manual_backup"))
        self.btn_new.setObjectName("Ghost")
        self.btn_new.setToolTip(t("backup.new_tip"))
        self.btn_new.clicked.connect(self.request_create)
        head.addWidget(self.btn_new)
        root.addLayout(head)

        split = QHBoxLayout()
        split.setSpacing(12)

        # ---- 左：会话列表 ----
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([t(key) for key in _COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_select)
        split.addWidget(self.table, 3)

        # ---- 右：详情 ----
        panel = Panel()
        panel.setMinimumWidth(330)
        self.detail_title = self._title(t("backup.pick_hint"))
        panel.body.addWidget(self.detail_title)
        self.detail = QTextBrowser()
        self.detail.setTextInteractionFlags(
            self.detail.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.detail.setStyleSheet(
            f"QTextBrowser{{background:rgba(9,14,23,0.65);border:1px solid {T.LINE_SOFT};"
            f"border-radius:8px;padding:10px;font-size:9.5pt;}}"
        )
        panel.body.addWidget(self.detail, 1)

        self.btn_rollback = QPushButton(t("backup.restore_default"))
        self.btn_rollback.setObjectName("Primary")
        self.btn_rollback.setEnabled(False)
        self.btn_rollback.clicked.connect(self._do_rollback)
        panel.body.addWidget(self.btn_rollback)

        warn = self.warn = QLabel(t("backup.rollback_hint"))
        warn.setObjectName("Caption")
        warn.setWordWrap(True)
        panel.body.addWidget(warn)
        split.addWidget(panel, 2)
        root.addLayout(split, 1)

        self._name_accessible_regions()
        self.refresh()

    @staticmethod
    def _title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(ui_font(10.5, QFont.Weight.DemiBold))
        lbl.setStyleSheet(f"color:{T.TEXT};")
        lbl.setWordWrap(True)
        return lbl

    # ------------------------------------------------------------------ #
    def refresh(self) -> None:
        selected = self._current_session()
        self._sessions = self.state.store.list_sessions()
        selection = None
        if selected is not None:
            selection = next((row for row, session in enumerate(self._sessions)
                              if session.session_id == selected.session_id), None)
        elif not self._populated_once and self._sessions:
            selection = 0
        if self._sessions:
            self._populated_once = True
        self._render_sessions(selection)

    def _name_accessible_regions(self) -> None:
        self.table.setAccessibleName(t("backup.accessible.sessions"))
        self.detail.setAccessibleName(t("backup.accessible.details"))

    def retranslate(self) -> None:
        self._name_accessible_regions()
        self.btn_open.setText(t("btn.open_backup_dir"))
        self.btn_new.setText(t("btn.manual_backup"))
        self.btn_new.setToolTip(t("backup.new_tip"))
        self.detail_title.setText(t("backup.pick_hint"))
        self.warn.setText(t("backup.rollback_hint"))
        self.table.setHorizontalHeaderLabels([t(key) for key in _COLUMNS])
        selected = self.table.selectionModel().selectedRows()
        self._render_sessions(selected[0].row() if selected else None)

    def _render_sessions(self, selection: int | None) -> None:
        # Only explicit refresh reloads stored backup data.
        self.count_label.setText(t("backup.count", n=len(self._sessions)))
        with QSignalBlocker(self.table):
            model = self.table.selectionModel()
            model.clear()
            self.table.setRowCount(len(self._sessions))

            for row, s in enumerate(self._sessions):
                ts = time.strftime("%m-%d %H:%M:%S", time.localtime(s.created_at))
                it = QTableWidgetItem(ts)
                it.setFont(mono_font(8.5))
                self.table.setItem(row, 0, it)

                history_key = ("backup.netbios_historical_suffix" if any(is_netbios_item(item, s) for item in s.items)
                               else "backup.proxy_historical_suffix" if any(is_proxy_item(item) for item in s.items)
                               else "backup.stack_historical_suffix" if any(is_stack_item(item) for item in s.items)
                               else "backup.proxy_historical_suffix" if any(is_unconfirmed_registry_item(item) for item in s.items)
                               else "backup.restored_suffix")
                kind = QTableWidgetItem(s.kind + (t(history_key) if s.restored_at else ""))
                kind.setForeground(QColor(T.WARN if s.restored_at else T.TEXT_DIM))
                self.table.setItem(row, 1, kind)

                summary = s.note or t("sep.summary").join(sorted({i.label for i in s.items}))
                cell = QTableWidgetItem((summary or t("backup.no_changes"))[:90])
                if not s.items:
                    cell.setToolTip(t("backup.not_restorable"))
                    cell.setForeground(QColor(T.TEXT_FAINT))
                elif all(is_review_only_item(item, s) for item in s.items):
                    warnings = []
                    if any(is_mtu_item(item) for item in s.items):
                        warnings.append(t("backup.mtu_record_only"))
                    if any(is_stack_item(item) for item in s.items):
                        warnings.append(t("repair.stack.record_only"))
                    if any(is_proxy_item(item) for item in s.items):
                        warnings.append(t("repair.proxy_pause.record_only"))
                    if any(is_netbios_item(item, s) for item in s.items):
                        warnings.append(t("repair.netbios_pause.record_only"))
                    if any(is_unconfirmed_registry_item(item) for item in s.items):
                        warnings.append(t("repair.registry.retired_unconfirmed"))
                    cell.setToolTip("\n".join(warnings))
                    cell.setForeground(QColor(T.TEXT_FAINT))
                self.table.setItem(row, 2, cell)
                self.table.setRowHeight(row, 34)
            # Resizing can move the current index to a different backup.
            model.clear()
            if selection is not None and 0 <= selection < len(self._sessions):
                self.table.selectRow(selection)
        self._on_select()

    def _current_session(self) -> BackupSession | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        idx = rows[0].row()
        if 0 <= idx < len(self._sessions):
            return self._sessions[idx]
        return None

    def _on_select(self) -> None:
        s = self._current_session()
        if s is None:
            self.btn_rollback.setEnabled(False)
            self.btn_rollback.setText(t("backup.restore_default"))
            if not self._sessions:
                self.detail.setHtml(
                    f"<p style='color:{T.TEXT_FAINT}'>{escape(t('backup.empty_title'))}</p>"
                    f"<p style='color:{T.TEXT_DIM}'>{escape(t('backup.empty_hint'))}</p>"
                )
            else:
                self.detail.setPlainText(t("backup.pick_hint"))
            return
        self._show(s)
        has_state = any(not is_review_only_item(item, s) for item in s.items)
        self.btn_rollback.setEnabled(has_state)
        if has_state:
            self.btn_rollback.setText(
                t("backup.restore_btn", ts=time.strftime("%m-%d %H:%M", time.localtime(s.created_at)))
            )
        else:
            self.btn_rollback.setText(t("backup.restore_unavailable"))

    def _show(self, s: BackupSession) -> None:
        parts = [
            f"<div style='color:{T.TEXT};font-weight:600;font-size:10.5pt'>{escape(str(s.kind))}</div>",
            f"<div style='color:{T.TEXT_FAINT};font-family:Consolas;font-size:8.5pt;"
            f"margin:4px 0 8px'>{escape(str(s.session_id))}</div>",
        ]
        if s.note:
            parts.append(f"<div style='color:{T.TEXT_DIM};margin-bottom:8px'>{escape(str(s.note))}</div>")
        parts.append(
            "<table width='100%' cellpadding='3'>"
            f"<tr><td style='color:{T.TEXT_DIM}'>{escape(t('backup.created'))}</td>"
            f"<td style='font-family:Consolas'>"
            f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(s.created_at))}</td></tr>"
            f"<tr><td style='color:{T.TEXT_DIM}'>{escape(t('backup.host'))}</td>"
            f"<td style='font-family:Consolas'>{escape(str(s.host))}</td></tr>"
            f"<tr><td style='color:{T.TEXT_DIM}'>{escape(t('backup.privilege'))}</td>"
            f"<td>{escape(t('backup.privilege_admin' if s.elevated else 'backup.privilege_user'))}</td></tr>"
            "</table>"
        )
        if s.restored_at:
            restored = time.strftime("%Y-%m-%d %H:%M", time.localtime(s.restored_at))
            history_key = ("backup.netbios_historical_timestamp" if any(is_netbios_item(item, s) for item in s.items)
                           else "backup.proxy_historical_timestamp" if any(is_proxy_item(item) for item in s.items)
                           else "backup.stack_historical_timestamp" if any(is_stack_item(item) for item in s.items)
                           else "backup.registry_historical_timestamp" if any(is_unconfirmed_registry_item(item) for item in s.items)
                           else "backup.restored_once")
            parts.append(f"<div style='color:{T.WARN};margin-top:8px'>"
                         f"{escape(t(history_key, time=restored))}</div>")
        parts.append(
            f"<div style='color:{T.TEXT_FAINT};margin-top:10px;font-size:8.5pt;"
            f"letter-spacing:1px'>{escape(t('backup.items', n=len(s.items)))}</div>"
        )
        if any(is_mtu_item(item) for item in s.items):
            parts.append(f"<div style='color:{T.WARN};margin-top:4px'>"
                         f"{escape(t('backup.mtu_record_only'))}</div>")
        if any(is_stack_item(item) for item in s.items):
            parts.append(f"<div style='color:{T.WARN};margin-top:4px'>"
                         f"{escape(t('repair.stack.record_only'))}</div>")
        if any(is_proxy_item(item) for item in s.items):
            parts.append(f"<div style='color:{T.WARN};margin-top:4px'>"
                         f"{escape(t('repair.proxy_pause.record_only'))}</div>")
        if any(is_netbios_item(item, s) for item in s.items):
            parts.append(f"<div style='color:{T.WARN};margin-top:4px'>"
                         f"{escape(t('repair.netbios_pause.record_only'))}</div>")
        if any(is_unconfirmed_registry_item(item) for item in s.items):
            parts.append(f"<div style='color:{T.WARN};margin-top:4px'>"
                         f"{escape(t('repair.registry.retired_unconfirmed'))}</div>")
        if s.items:
            parts.append("<ul style='margin:4px 0 0 16px'>")
            for item in s.items:
                parts.append(f"<li style='color:{T.TEXT_DIM};margin-bottom:2px'>{escape(str(item.label))}</li>")
            parts.append("</ul>")
        else:
            parts.append(
                f"<div style='color:{T.TEXT_DIM};margin-top:4px'>"
                f"{escape(t('backup.no_persist'))}</div>"
            )
        parts.append(
            f"<div style='color:{T.TEXT_FAINT};margin-top:10px;font-size:8.5pt;"
            f"word-break:break-all'>{escape(t('backup.dir', path=str(s.path)))}</div>"
        )
        self.detail.setHtml("".join(parts))

    # ------------------------------------------------------------------ #
    def _do_rollback(self) -> None:
        session = self._current_session()
        if (self._rollback_confirming or session is None
                or not any(not is_review_only_item(item, session) for item in session.items)):
            return
        try:
            _firewall_restore_warning(session)
        except (AttributeError, TypeError, ValueError, OverflowError):
            QMessageBox.warning(self, t("backup.confirm_title"), t("repair.firewall.snapshot_unconfirmed"))
            return
        try:
            fingerprint = rollback_confirmation_fingerprint(session)
        except (AttributeError, TypeError, ValueError, OverflowError):
            QMessageBox.warning(self, t("backup.confirm_title"), t("backup.confirm_changed"))
            return
        session_id = session.session_id
        self._rollback_confirming = True
        try:
            try:
                approved = _confirm_session_rollback(self, session)
            except (AttributeError, OSError, TypeError, ValueError, OverflowError):
                QMessageBox.warning(self, t("backup.confirm_title"), t("backup.confirm_changed"))
                return
            if not approved:
                return
            current = self._current_session()
            try:
                confirmed = (current is not None and current.session_id == session_id
                             and rollback_confirmation_fingerprint(current) == fingerprint)
            except (AttributeError, TypeError, ValueError, OverflowError):
                confirmed = False
            if not confirmed:
                QMessageBox.warning(self, t("backup.confirm_title"), t("backup.confirm_changed"))
                return
            self.request_rollback.emit(session_id, fingerprint)
        finally:
            self._rollback_confirming = False

    def _open_dir(self) -> None:
        path = self.state.store.root
        try:
            os.startfile(path)  # noqa: S606 - 用户显式点击打开本机目录
        except OSError as exc:
            QMessageBox.warning(self, t("backup.open_fail_title"), f"{path}\n\n{exc}")



def _firewall_restore_warning(session: BackupSession) -> str:
    off = set()
    for item in session.items:
        if is_review_only_item(item, session):
            continue  # Competing non-restorable records cannot restore any profile.
        if item.kind == "firewall" or item.key == FIREWALL_SNAPSHOT_KEY:
            profiles = snapshot_profiles(item.kind, item.key, item.payload)
            off.update(key for key, value in profiles.items() if value == "OFF")
    if not off:
        return ""
    labels = t("sep.list").join(t("profile." + key) for key in PROFILE_IDS if key in off)
    return t("backup.confirm_firewall_off", profiles=labels)


def _confirm_session_rollback(parent: QWidget, session: BackupSession) -> bool:
    mtu_count = sum(is_mtu_item(item) for item in session.items)
    stack_count = sum(is_stack_item(item) for item in session.items)
    proxy_count = sum(is_proxy_item(item) for item in session.items)
    registry_count = sum(is_unconfirmed_registry_item(item) for item in session.items)
    netbios_count = sum(is_netbios_item(item, session) for item in session.items)
    review_count = sum(is_review_only_item(item, session) for item in session.items)
    if review_count and review_count == len(session.items):
        return False
    firewall_warning = _firewall_restore_warning(session)
    dialog = QDialog(parent)
    dialog.setWindowTitle(t("backup.confirm_title"))
    layout = QVBoxLayout(dialog)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(session.created_at))
    summary = (t("backup.confirm_unconfirmed_registry_summary" if registry_count
                 else "backup.confirm_review_summary" if stack_count or proxy_count or netbios_count else "backup.confirm_mtu_summary",
                 n=len(session.items), skipped=review_count, time=f"{stamp} ({session.session_id})")
               if review_count else
               t("backup.confirm_summary", n=len(session.items), time=f"{stamp} ({session.session_id})"))
    header = QLabel(summary)
    header.setTextFormat(Qt.TextFormat.PlainText)
    header.setWordWrap(True)
    layout.addWidget(header)
    detail = QPlainTextEdit()
    detail.setReadOnly(True)
    detail.setTabChangesFocus(True)
    detail.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    detail.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    detail.setAccessibleName(t("backup.confirm_items_accessible"))
    # All labels are visible as plain text in the scrollable area, never HTML.
    detail.setPlainText("\n".join(f"{idx}. {item.label}" for idx, item in enumerate(session.items, 1)))
    layout.addWidget(detail, 1)
    warning = t("backup.confirm_tail")
    if mtu_count:
        warning = t("backup.mtu_record_only") + "\n" + warning
    if stack_count:
        warning = t("repair.stack.record_only") + "\n" + warning
    if proxy_count:
        warning = t("repair.proxy_pause.record_only") + "\n" + warning
    if netbios_count:
        warning = t("repair.netbios_pause.record_only") + "\n" + warning
    if registry_count:
        warning = t("repair.registry.retired_unconfirmed") + "\n" + warning
    if firewall_warning:
        warning = firewall_warning + "\n" + warning
    if any(i.kind == "dns" and not is_review_only_item(i, session) for i in session.items):
        warning = t("backup.confirm_dns_registration") + "\n" + warning
    if any(i.payload.get("created_file") for i in session.items if not is_review_only_item(i, session)):
        warning = t("backup.confirm_hosts_created") + "\n" + warning
    # Keep the complete warning independently scrollable; a long wrapped
    # QLabel can be clipped at the nominal dialog size with enlarged fonts.
    warning_heading = QLabel(t("backup.confirm_warning_accessible"))
    warning_heading.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(warning_heading)
    tail = QPlainTextEdit()
    tail.setReadOnly(True)
    tail.setTabChangesFocus(True)
    tail.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    tail.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    tail.setAccessibleName(t("backup.confirm_warning_accessible"))
    tail.setPlainText(warning)
    layout.addWidget(tail, 1)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    no = QPushButton(t("backup.confirm_cancel"))
    yes = QPushButton(t("backup.confirm_title"))
    yes.setAutoDefault(False)
    no.clicked.connect(dialog.reject)
    yes.clicked.connect(dialog.accept)
    buttons.addWidget(no)
    buttons.addWidget(yes)
    layout.addLayout(buttons)
    no.setDefault(True)
    no.setFocus()
    dialog.resize(620,420)
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()


__all__ = ["BackupPage"]
