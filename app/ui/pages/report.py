"""诊断报告页：导出 + 审计流水。

把"软件对我电脑做了什么"变成可带走、可核对的证据链：
  * 上半区：导出本机体检报告（HTML / JSON / TXT）；
  * 下半区：操作审计流水（每次修复、回滚都有一条），支持按类型过滤。
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from core.models import DiagnosticReport
from core.settings import Settings
from core.checkup_comparison import ComparisonState, KNOWN_CHECK_IDS
from app.feedback_summary import build_feedback_summary
from app.logging_setup import read_audit
from core.i18n import t
from app.ui.theme import T, mono_font, ui_font
from app.ui.widgets import Card, Panel


_AUDIT_LIMIT = 300
_FILTERS = (
    ("report.filter.all", None),
    ("report.filter.repair", ("repair", "action")),
    ("report.filter.rollback", ("rollback",)),
    ("report.filter.backup", ("backup", "hosts_edit")),
)
_COLUMNS = ("report.col_time", "report.col_event", "report.col_target", "report.col_result")
_EXPORTS = (
    ("html", "btn.export_html", "report.tip_html"),
    ("json", "btn.export_json", "report.tip_json"),
    ("text", "btn.export_text", "report.tip_text"),
)


@dataclass(frozen=True)
class ReportExportRequest:
    owner: object
    report: DiagnosticReport
    historical: bool
    settings: Settings
    policy: bool
    fmt: str
    decision: str


def read_export_policy(settings: object) -> bool | None:
    # Settings.get supplies the normal default for a genuinely absent key.
    # Never coerce an explicitly malformed value into an inclusion decision.
    if type(settings) is not Settings:
        return None
    try:
        value = settings.get("report_include_evidence")
    except Exception:
        return None
    return value if type(value) is bool else None


def valid_export_request(request: object) -> bool:
    return (type(request) is ReportExportRequest and type(request.owner) is object
            and type(request.report) is DiagnosticReport
            and type(request.historical) is bool and type(request.settings) is Settings
            and type(request.policy) is bool
            and type(request.fmt) is str and request.fmt in ("html", "json", "text")
            and type(request.decision) is str
            and request.decision in ("include", "omit")
            and (request.decision != "include" or request.policy))


class ReportPage(QWidget):
    request_export = Signal(object)     # One owned ReportExportRequest

    def __init__(self, state, parent: QWidget | None = None, *, export_settings=None) -> None:
        super().__init__(parent)
        self.state = state
        self._export_settings = export_settings
        self._export_owner = None
        self._pending_export: ReportExportRequest | None = None
        self._audit: list[dict] = []
        self._audit_refresh_failed = False
        self._comparison_dialog: QDialog | None = None
        self._build()
        self.state.report_changed.connect(self.on_report)
        if hasattr(self.state, "report_invalidated"):
            self.state.report_invalidated.connect(self._close_comparison_dialog)
        self.refresh_audit()
        if self.state.report is not None:
            self.on_report(self.state.report)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("Caption")
        self.summary_label.setWordWrap(True)
        head.addWidget(self.summary_label, 1)
        root.addLayout(head)

        # ---- 报告导出 ----
        card = self.export_card = Card(t("report.export_title"), t("report.export_sub"))
        self.report_summary = QLabel(t("dashboard.not_scanned"))
        self.report_summary.setObjectName("Caption")
        self.report_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.report_summary.setWordWrap(True)
        card.body.addWidget(self.report_summary)
        self.comparison_summary = QLabel()
        self.comparison_summary.setObjectName("Caption")
        self.comparison_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.comparison_summary.setWordWrap(True)
        self.comparison_summary.hide()
        card.body.addWidget(self.comparison_summary)

        btns = self._export_button_row = QHBoxLayout()
        btns.setSpacing(9)
        self.export_buttons = {}
        for fmt, label, tip in _EXPORTS:
            b = QPushButton(t(label))
            self.export_buttons[fmt] = b
            b.setObjectName("Ghost")
            b.setToolTip(t(tip))
            b.setEnabled(self.state.report is not None)
            b.clicked.connect(lambda _=False, f=fmt: self._confirm_full_export(f))
            btns.addWidget(b)
        btns.addStretch(1)
        self.comparison_button = QPushButton(t("report.comparison_view"))
        self.comparison_button.setObjectName("Ghost")
        self.comparison_button.setAutoDefault(False)
        self.comparison_button.clicked.connect(self._view_comparison)
        self.comparison_button.hide()
        btns.addWidget(self.comparison_button)
        card.body.addLayout(btns)
        self.feedback_button = QPushButton(t("report.feedback.preview"))
        self.feedback_button.setObjectName("Ghost")
        self.feedback_button.setEnabled(self.state.report is not None)
        self.feedback_button.clicked.connect(self._preview_feedback)
        card.body.addWidget(self.feedback_button)
        self.refresh_export_format()
        root.addWidget(card)

        # ---- 审计流水 ----
        audit_card = Panel()
        top = QHBoxLayout()
        title = self.audit_title = QLabel(t("report.audit_title"))
        title.setFont(ui_font(11, QFont.Weight.DemiBold))
        title.setStyleSheet(f"color:{T.TEXT};")
        top.addWidget(title)
        self.audit_count = QLabel("")
        self.audit_count.setObjectName("Caption")
        self.audit_count.setWordWrap(True)
        top.addWidget(self.audit_count)
        top.addStretch(1)

        self.filter = QComboBox()
        self.filter.setAccessibleDescription(t("report.filter.accessible_description"))
        for key, events in _FILTERS:
            self.filter.addItem(t(key), events)
        self.filter.currentIndexChanged.connect(self._apply_filter)
        top.addWidget(self.filter)

        self.btn_refresh = QPushButton(t("btn.refresh"))
        self.btn_refresh.setObjectName("Ghost")
        self.btn_refresh.clicked.connect(self.refresh_audit)
        top.addWidget(self.btn_refresh)
        audit_card.body.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([t(key) for key in _COLUMNS])
        self.table.setAccessibleName(t("report.audit_title"))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_audit_select)
        audit_card.body.addWidget(self.table, 1)

        self.audit_detail = QTextBrowser()
        self.audit_detail.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.audit_detail.setAccessibleName(t("report.audit_detail_accessible_name"))
        self.audit_detail.setMaximumHeight(150)
        self.audit_detail.setStyleSheet(
            f"QTextBrowser{{background:rgba(9,14,23,0.65);border:1px solid {T.LINE_SOFT};"
            f"border-radius:8px;padding:8px;font-size:9pt;}}"
        )
        audit_card.body.addWidget(self.audit_detail)
        root.addWidget(audit_card, 1)

    # ------------------------------------------------------------------ #
    def _preview_feedback(self) -> None:
        report = self.state.report
        if report is None:
            return
        historical = getattr(self.state, "report_historical", False)
        summary = build_feedback_summary(report)
        dialog = QDialog(self)
        dialog.setWindowTitle(t("report.feedback.preview"))
        layout = QVBoxLayout(dialog)
        hint_text = t("report.feedback.hint") + "\n\n" + t("report.feedback.snapshot")
        if historical:
            hint_text += "\n\n" + t("report.feedback.historical")
        hint = QLabel(hint_text)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        preview = QPlainTextEdit()
        preview.setAccessibleName(t("report.feedback.summary_accessible_name"))
        preview.setReadOnly(True)
        preview.setPlainText(summary)
        layout.addWidget(preview)
        copy = QPushButton(t("report.feedback.copy"))
        cancel = QPushButton(t("report.feedback.cancel"))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(copy)
        layout.addLayout(buttons)
        cancel.setDefault(True)
        copy.setAutoDefault(False)
        cancel.clicked.connect(dialog.reject)

        def copy_text() -> None:
            QApplication.clipboard().setText(summary)
            dialog.accept()

        copy.clicked.connect(copy_text)
        dialog.resize(500, 340)
        dialog.exec()

    def on_report(self, report: DiagnosticReport) -> None:
        self._close_comparison_dialog()
        self.feedback_button.setEnabled(True)
        for button in self.export_buttons.values():
            button.setEnabled(True)
        problems = len(report.problems())
        ts = time.strftime("%Y-%m-%d %H:%M:%S",
                           time.localtime(report.finished_at or report.started_at))
        evaluated = report.evaluated_count
        unavailable = len(report.results) - evaluated
        if not evaluated:
            score_label = t("dashboard.status_no_score")
        else:
            key = "dashboard.status_partial_score" if unavailable else "dashboard.status_score"
            score_label = t(key, score=report.score)
        self.report_summary.setText(
            t("report.summary", time=ts, host=report.host, n=evaluated, un=unavailable,
              score_label=score_label, k=problems)
            + ("" if report.elevated else t("report.summary_unelevated"))
            + ("\n" + t("report.historical_hint") if getattr(self.state, "report_historical", False) else "")
        )
        comparison = (None if getattr(self.state, "report_historical", False)
                      else getattr(self.state, "checkup_comparison", None))
        self.comparison_button.setVisible(bool(comparison and comparison.comparable_scope and comparison.rows))
        self.comparison_summary.setVisible(comparison is not None)
        if comparison is None:
            self.comparison_summary.clear()
        elif not comparison.comparable_scope:
            if comparison.mismatches:
                reasons = t("sep.summary").join(
                    t(f"report.comparison_reason.{reason.value}") for reason in comparison.mismatches
                )
                self.comparison_summary.setText(t("report.comparison_scope_reasons", reasons=reasons))
            else:
                self.comparison_summary.setText(t("report.comparison_scope_differs"))
        else:
            if comparison.lower + comparison.higher + comparison.same == 0:
                summary = t("report.comparison_no_match")
                if comparison.excluded:
                    summary += " " + t("report.comparison_counts", lower=0, higher=0,
                                       same=0, excluded=comparison.excluded)
            else:
                summary = t("report.comparison_counts", lower=comparison.lower, higher=comparison.higher,
                            same=comparison.same, excluded=comparison.excluded)
            if comparison.unknown_records:
                summary += " " + t("report.comparison_unknown_records", n=comparison.unknown_records)
            self.comparison_summary.setText(summary + " " + t("report.comparison_caution"))

    def _close_comparison_dialog(self) -> None:
        dialog = self._comparison_dialog
        if dialog is not None:
            dialog.reject()

    def _view_comparison(self) -> None:
        comparison = getattr(self.state, "checkup_comparison", None)
        if (self._comparison_dialog is not None or self.state.report is None
                or getattr(self.state, "report_historical", False) or comparison is None
                or not comparison.comparable_scope or not comparison.rows):
            return

        def label(state: ComparisonState) -> str:
            if state in (ComparisonState.OK, ComparisonState.INFO, ComparisonState.WARN,
                         ComparisonState.CRITICAL, ComparisonState.SKIP):
                return t("sev." + state.value)
            return t("report.comparison_state." + state.value)

        lines = [
            t("report.comparison_row", name=t("check." + row.check_id + ".title"),
              before=label(row.before), after=label(row.after),
              change=t("report.comparison_change." + row.change.value))
            for row in comparison.rows if row.check_id in KNOWN_CHECK_IDS
        ]
        if not lines:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("report.comparison_details"))
        layout = QVBoxLayout(dialog)
        summary = QLabel(self.comparison_summary.text())
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName(t("report.comparison_details"))
        details.setPlainText("\n".join(lines))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._comparison_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._comparison_dialog is dialog:
                self._comparison_dialog = None
            dialog.deleteLater()

    def consume_export_request(self, request: object) -> bool:
        # An unrelated or replayed token must not erase a legitimate pending
        # request. Only consumption clears the token, not the operation owner.
        if (not valid_export_request(request) or self._pending_export is not request
                or self._export_owner is not request.owner):
            return False
        self._pending_export = None
        return True

    def _confirm_full_export(self, fmt: str) -> None:
        if self._export_owner is not None or self._pending_export is not None:
            return
        owner = object()
        self._export_owner = owner
        request = None
        try:
            report = self.state.report
            if report is None:
                return
            historical = getattr(self.state, "report_historical", None)
            settings = self._export_settings
            policy = read_export_policy(settings)
            if (type(report) is not DiagnosticReport or type(historical) is not bool
                    or type(fmt) is not str or fmt not in ("html", "json", "text")):
                QMessageBox.information(self, t("report.export_title"),
                                        t("report.export_confirm.changed"))
                return
            if policy is None:
                QMessageBox.information(self, t("report.export_title"),
                                        t("report.export_confirm.evidence_invalid"))
                return
            box = QMessageBox(self)
            try:
                box.setIcon(QMessageBox.Icon.Warning)
                box.setTextFormat(Qt.TextFormat.PlainText)
                box.setWindowTitle(t("report.export_confirm.title"))
                evidence_key = ("report.export_confirm.evidence_on" if policy
                                else "report.export_confirm.evidence_off")
                message = t("report.export_confirm.message") + "\n\n" + t(evidence_key)
                if historical:
                    message += "\n\n" + t("report.export_confirm.historical")
                    if fmt == "json":
                        message += "\n\n" + t("report.export_confirm.historical_json")
                box.setText(message)
                include = None
                if policy:
                    include = box.addButton(t("report.export_confirm.save"), QMessageBox.ButtonRole.AcceptRole)
                    include.setAutoDefault(False)
                omit = box.addButton(t("report.export_confirm.save_omit"), QMessageBox.ButtonRole.AcceptRole)
                omit.setAutoDefault(False)
                cancel = box.addButton(t("report.export_confirm.cancel"), QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(cancel)
                box.setEscapeButton(cancel)
                box.exec()
                clicked = box.clickedButton()
                if include is not None and clicked is include:
                    decision = "include"
                elif clicked is omit:
                    decision = "omit"
                else:
                    return
            finally:
                box.deleteLater()
            # A worker completion may replace or invalidate the report during exec().
            if (self.state.report is not report
                    or getattr(self.state, "report_historical", None) is not historical):
                QMessageBox.information(self, t("report.export_title"),
                                        t("report.export_confirm.changed"))
                return
            if self._export_settings is not settings or read_export_policy(settings) is not policy:
                QMessageBox.information(self, t("report.export_title"),
                                        t("report.export_confirm.evidence_changed"))
                return
            request = ReportExportRequest(owner, report, historical, settings, policy, fmt, decision)
            self._pending_export = request
            # The normal same-GUI-thread receiver runs synchronously, including
            # its result/error dialogs. The operation owner covers the whole call.
            self.request_export.emit(request)
        finally:
            if request is not None and self._pending_export is request:
                self._pending_export = None
            if self._export_owner is owner:
                self._export_owner = None

    def refresh_export_format(self) -> None:
        settings = getattr(self.state, "settings", None)
        preferred = settings.get("report_format", "html") if settings is not None else "html"
        if preferred not in ("html", "json", "text"):
            preferred = "html"
        order = [preferred, *(fmt for fmt, _, _ in _EXPORTS if fmt != preferred)]
        buttons = [self.export_buttons[fmt] for fmt in order]
        for index, button in enumerate(buttons):
            self._export_button_row.removeWidget(button)
            self._export_button_row.insertWidget(index, button)
            object_name = "Primary" if index == 0 else "Ghost"
            if button.objectName() != object_name:
                button.setObjectName(object_name)
                button.style().unpolish(button)
                button.style().polish(button)
        chain = [self.report_summary, *buttons, self.comparison_button, self.feedback_button]
        for first, second in zip(chain, chain[1:]):
            QWidget.setTabOrder(first, second)

    def retranslate(self) -> None:
        self.export_card.set_title(t("report.export_title"))
        if self.export_card.subtitle_label is not None:
            self.export_card.subtitle_label.setText(t("report.export_sub"))
        for fmt, label, tip in _EXPORTS:
            self.export_buttons[fmt].setText(t(label))
            self.export_buttons[fmt].setToolTip(t(tip))
        self.feedback_button.setText(t("report.feedback.preview"))
        self.audit_title.setText(t("report.audit_title"))
        self.table.setAccessibleName(t("report.audit_title"))
        self.comparison_button.setText(t("report.comparison_view"))
        self.audit_detail.setAccessibleName(t("report.audit_detail_accessible_name"))
        self.filter.setAccessibleDescription(t("report.filter.accessible_description"))
        self.btn_refresh.setText(t("btn.refresh"))
        for i, (key, _) in enumerate(_FILTERS):
            self.filter.setItemText(i, t(key))
        self.table.setHorizontalHeaderLabels([t(key) for key in _COLUMNS])
        self._set_audit_count(self.table.rowCount())
        # Change display text in place: do not reread the audit or reset selection.
        for row in range(self.table.rowCount()):
            rec = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.table.item(row, 3).setText(self._result_label(rec.get("ok")))
        if self.state.report is not None:
            self.on_report(self.state.report)
        else:
            self.report_summary.setText(t("dashboard.not_scanned"))
            self.comparison_summary.hide()
            self.comparison_summary.clear()
            self._close_comparison_dialog()
            self.comparison_button.hide()

    @staticmethod
    def _result_label(ok: object) -> str:
        return t("report.ok") if ok is True else (t("report.fail") if ok is False else "—")

    def _set_audit_count(self, count: int) -> None:
        if self._audit_refresh_failed:
            key = "report.audit_refresh_failed_cached" if self._audit else "report.audit_refresh_failed"
            self.audit_count.setText(t(key))
        elif len(self._audit) >= _AUDIT_LIMIT:
            self.audit_count.setText(t("report.count_recent", n=count, limit=_AUDIT_LIMIT))
        else:
            self.audit_count.setText(t("report.count", n=count))

    def refresh_audit(self) -> None:
        try:
            records = read_audit(_AUDIT_LIMIT)
        except OSError:
            self._audit_refresh_failed = True
            self._set_audit_count(self.table.rowCount())
            return
        self._audit = records
        self._audit_refresh_failed = False
        self._apply_filter()

    def _apply_filter(self) -> None:
        events = self.filter.currentData()
        data = self._audit if events is None else [r for r in self._audit if r.get("event") in events]

        # A filter or refresh changes row identities. Clear the keyboard's
        # current row as well as selection so the old index cannot carry over.
        self.table.selectionModel().clear()
        self.audit_detail.clear()
        self.table.setRowCount(len(data))
        self._set_audit_count(len(data))
        for row, rec in enumerate(data):
            stored_time = rec.get("ts_text")
            timestamp = stored_time if isinstance(stored_time, str) else ""
            # Include the stored year. Keep unusual legacy values from widening the column.
            shown_time = timestamp if len(timestamp) <= 32 else timestamp[:31] + "…"
            it = QTableWidgetItem(shown_time)
            it.setFont(mono_font(8))
            it.setData(Qt.ItemDataRole.UserRole, rec)
            self.table.setItem(row, 0, it)

            ev = QTableWidgetItem(str(rec.get("event", "")))
            ev.setForeground(QColor(T.CYAN))
            self.table.setItem(row, 1, ev)

            desc = rec.get("target") or rec.get("detail") or rec.get("action_id", "")
            self.table.setItem(row, 2, QTableWidgetItem(str(desc)[:120]))

            ok = rec.get("ok")
            res = QTableWidgetItem(self._result_label(ok))
            res.setForeground(QColor(T.ACCENT if ok is True
                                     else (T.DANGER if ok is False else T.TEXT_FAINT)))
            self.table.setItem(row, 3, res)
            self.table.setRowHeight(row, 28)

    def _on_audit_select(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self.audit_detail.clear()
            return
        item = self.table.item(rows[0].row(), 0)
        if item is None:
            return
        rec = item.data(Qt.ItemDataRole.UserRole)
        if not rec:
            return
        self.audit_detail.setPlainText(json.dumps(rec, ensure_ascii=False, indent=2))


__all__ = ["ReportPage"]
