"""诊断详情页：完整检测项列表 + 单行展开查看证据。

交互设计：表格只显示“结论级”信息（检测项 / 状态 / 说明 / 耗时），
点击任意一行在右侧展开该检测项的指标、建议与原始证据。
普通用户看左表就够，排障的人看右侧证据。
"""
from __future__ import annotations

import html
from collections import Counter
import json
import os
import time

from PySide6.QtCore import QEvent, QRect, QSignalBlocker, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTextBrowser, QVBoxLayout, QStyle, QStyleOptionButton, QStylePainter, QWidget,
)

from core.models import CheckResult, DiagnosticReport, Metric, Severity
from core.i18n import t
from app.ui.theme import T, mono_font, sev_color, ui_font
from app.ui.widgets import Panel, SeverityBadge
from app.ui.i18n_ui import (
    tr_metric, tr_metric_value, tr_result_advice,
    tr_result_detail, tr_result_summary, tr_result_title,
)


_COLUMNS = ("diagnose.col_check", "diagnose.col_state", "diagnose.col_result", "diagnose.col_time")
_RESULT_STATUSES = ("ok", "info", "warn", "critical", "skip", "failed")
_FILTER_KEYS = ("all", "attention", "incomplete", *_RESULT_STATUSES)


def _result_status(result: CheckResult) -> str:
    return "failed" if result.failed else result.severity.value


def _filter_key(value: object) -> str:
    return value if type(value) is str and value in _FILTER_KEYS else "all"


def _matches_filter(result: CheckResult, key: object) -> bool:
    key = _filter_key(key)
    status = _result_status(result)
    if key == "all":
        return True
    if key == "attention":
        return status in ("warn", "critical")
    if key == "incomplete":
        return status in ("skip", "failed")
    return status == key


class _DateTimeSettingsButton(QPushButton):
    """Keep the complete translated label accessible; wrap only its display."""

    def __init__(self) -> None:
        super().__init__()
        self._last_display: str | None = None
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._refresh_display)

    def _wrapped_text(self) -> str:
        # Both current translations have a natural break after Windows.
        # The canonical QPushButton text and accessible name are not changed.
        before, separator, after = self.text().partition("Windows ")
        return before + "Windows\n" + after if separator and after else self.text()

    def _available_width(self) -> int:
        panel = self.parentWidget()
        if isinstance(panel, Panel):
            margins = panel.body.contentsMargins()
            available = max(0, panel.contentsRect().width() - margins.left() - margins.right())
            if self.isVisible() and self.width() > 0:
                available = min(available, self.width())
            return available
        return self.width()

    def _display_text(self) -> str:
        text = self.text()
        if super().sizeHint().width() > self._available_width():
            return self._wrapped_text()
        return text

    def _display_option(self, text: str | None = None) -> QStyleOptionButton:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self._display_text() if text is None else text
        return option

    def _native_wrapped_size(self, text: str) -> QSize:
        option = self._display_option(text)
        size = self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value, text)
        option.rect = QRect(0, 0, size.width(), size.height())
        return self.style().sizeFromContents(QStyle.ContentsType.CT_PushButton, option, size, self)

    def sizeHint(self) -> QSize:  # noqa: N802
        text = self._display_text()
        return super().sizeHint() if text == self.text() else self._native_wrapped_size(text)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        text = self._wrapped_text()
        # Permit the details splitter to shrink to the natural wrapped size
        # rather than forcing the unwrapped label's width onto the page.
        if text == self.text():
            return super().minimumSizeHint()
        wrapped = self._native_wrapped_size(text)
        return QSize(wrapped.width(), self.sizeHint().height())

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._display_text() == self.text():
            super().paintEvent(event)
            return
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, self._display_option())
        painter.end()

    def _refresh_display(self) -> None:
        display = self._display_text()
        if display != self._last_display:
            self._last_display = display
            self.updateGeometry()
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_fit_timer") and event.oldSize().width() != event.size().width():
            # Let the layout finish assigning width before updating geometry.
            self._fit_timer.start(0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_timer.start(0)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if hasattr(self, "_fit_timer") and event.type() in (
                QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit_timer.start(0)


class DiagnosePage(QWidget):
    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._results: list[CheckResult] = []
        self._report: DiagnosticReport | None = None
        self._detail_result: CheckResult | None = None
        self._rendered_results: tuple[CheckResult, ...] = ()
        self._filter = "all"
        self._build()
        self.state.report_changed.connect(self.on_report)
        if self.state.report is not None:
            self.on_report(self.state.report)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.meta = QLabel("")
        self.meta.setObjectName("Caption")
        self.meta.setTextFormat(Qt.TextFormat.PlainText)
        self.meta.setWordWrap(True)
        head.addWidget(self.meta)
        head.addStretch(1)
        self.summary_chips = QHBoxLayout()
        self.summary_chips.setSpacing(6)
        head.addLayout(self.summary_chips)
        root.addLayout(head)

        # View-only status filter: original table rows and full report stay intact.
        filter_row = QHBoxLayout()
        self.filter_label = QLabel()
        self.filter_label.setObjectName("DiagnosisFilterLabel")
        self.filter_label.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_combo = QComboBox()
        self.filter_combo.setObjectName("DiagnosisFilter")
        self.filter_combo.setEditable(False)
        self.filter_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.filter_label.setBuddy(self.filter_combo)
        self.filter_count = QLabel()
        self.filter_count.setObjectName("DiagnosisFilterCount")
        self.filter_count.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_count.setWordWrap(True)
        filter_row.addWidget(self.filter_label)
        filter_row.addWidget(self.filter_combo)
        filter_row.addWidget(self.filter_count, 1)
        root.addLayout(filter_row)
        self.filter_combo.setEnabled(False)
        self.filter_combo.currentIndexChanged.connect(self._on_filter_changed)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        # ---- 左：检测项表格 ----
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([t(k) for k in _COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 70)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 66)
        self.table.itemSelectionChanged.connect(self._on_select)
        split.addWidget(self.table)

        # ---- 右：详情 ----
        detail_panel = Panel()
        detail_panel.setMinimumWidth(380)
        self.detail_title = QLabel(t("diagnose.pick_one"))
        self.detail_title.setFont(ui_font(11, QFont.Weight.DemiBold))
        self.detail_title.setStyleSheet(f"color:{T.TEXT};")
        self.detail_title.setWordWrap(True)
        self.detail_title.setTextFormat(Qt.TextFormat.PlainText)
        detail_panel.body.addWidget(self.detail_title)

        self.detail_badge_row = QHBoxLayout()
        self.detail_badge = SeverityBadge("skip")
        self.detail_badge.hide()
        self.detail_badge_row.addWidget(self.detail_badge)
        self.detail_badge_row.addStretch(1)
        detail_panel.body.addLayout(self.detail_badge_row)

        self.detail_view = QTextBrowser()
        self.detail_view.setOpenExternalLinks(False)
        self.detail_view.setTextInteractionFlags(
            self.detail_view.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.detail_view.setStyleSheet(
            f"QTextBrowser{{background:rgba(9,14,23,0.65);border:1px solid {T.LINE_SOFT};"
            f"border-radius:8px;padding:10px;font-size:9.5pt;}}"
        )
        detail_panel.body.addWidget(self.detail_view, 1)
        self.btn_proxy_settings = QPushButton()
        self.btn_proxy_settings.setObjectName("Ghost")
        self.btn_proxy_settings.setAutoDefault(False)
        self.btn_proxy_settings.hide()
        self.btn_proxy_settings.clicked.connect(self._open_proxy_settings)
        detail_panel.body.addWidget(self.btn_proxy_settings)
        self.btn_datetime_settings = _DateTimeSettingsButton()
        self.btn_datetime_settings.setObjectName("Ghost")
        self.btn_datetime_settings.setAutoDefault(False)
        self.btn_datetime_settings.hide()
        self.btn_datetime_settings.clicked.connect(self._open_datetime_settings)
        detail_panel.body.addWidget(self.btn_datetime_settings)
        split.addWidget(detail_panel)
        split.setSizes([620, 440])
        root.addWidget(split, 1)
        self._retranslate_accessibility()
        self._populate_filter()
        self._set_filter_count(t("diagnose.filter.no_report"))

    # ------------------------------------------------------------------ #
    def on_report(self, report: DiagnosticReport) -> None:
        # Ignore a late report signal before replacing the current view owner.
        if report is not self.state.report or report is None:
            if not self._rendered_current():
                self._clear_report_view()
            return
        self._report = report
        self._results = report.results
        self._filter = "all"
        self._populate_filter()
        self._render_report(report, 0 if report.results else None)

    def _retranslate_accessibility(self) -> None:
        self.table.setAccessibleName(t("diagnose.accessible.results"))
        self.detail_view.setAccessibleName(t("diagnose.accessible.details"))
        self.btn_proxy_settings.setText(t("diagnose.proxy_settings.open"))
        self.btn_proxy_settings.setToolTip(t("diagnose.proxy_settings.tip"))
        self.btn_datetime_settings.setText(t("diagnose.datetime_settings.open"))
        self.btn_datetime_settings.setToolTip(t("diagnose.datetime_settings.tip"))
        self.btn_datetime_settings.setAccessibleName(self.btn_datetime_settings.text())
        self.btn_datetime_settings.setAccessibleDescription(self.btn_datetime_settings.toolTip())

    def _populate_filter(self) -> None:
        self._filter = _filter_key(self._filter)
        label = t("diagnose.filter.label")
        self.filter_label.setText(label)
        self.filter_combo.setAccessibleName(label)
        with QSignalBlocker(self.filter_combo):
            self.filter_combo.clear()
            for key in _FILTER_KEYS:
                if key == "incomplete":
                    text = t("diagnose.filter.incomplete")
                else:
                    text = t(f"diagnose.filter.{key}") if key in ("all", "attention") else t(f"sev.{key}")
                self.filter_combo.addItem(text, key)
            self.filter_combo.setCurrentIndex(_FILTER_KEYS.index(self._filter))

    def _current_report(self) -> DiagnosticReport | None:
        report = self._report
        if report is not None and self.state.report is report and self._results is report.results:
            return report
        return None

    def _rendered_current(self) -> bool:
        report = self._current_report()
        return (report is not None and self.table.rowCount() == len(report.results)
                and len(self._rendered_results) == len(report.results)
                and all(a is b for a, b in zip(self._rendered_results, report.results)))

    def _visible_row(self, row: int) -> bool:
        if (not self._rendered_current() or not 0 <= row < len(self._results)
                or self.table.isRowHidden(row) or not _matches_filter(self._results[row], self._filter)):
            return False
        item = self.table.item(row, 0)
        source = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return type(source) is int and source == row

    def _selected_visible_row(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        return rows[0].row() if len(rows) == 1 and self._visible_row(rows[0].row()) else None

    def _clear_selection(self) -> None:
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.table.selectionModel().clearCurrentIndex()

    def retranslate(self) -> None:
        selected = self._selected_visible_row()
        self._retranslate_accessibility()
        self._populate_filter()
        self.table.setHorizontalHeaderLabels([t(k) for k in _COLUMNS])
        report = self._current_report()
        if report is None:
            self._clear_report_view()
            return
        self._render_report(report, selected)

    def _render_report(self, report: DiagnosticReport, selected: int | None) -> None:
        if self._current_report() is not report:
            self._clear_report_view()
            return
        with QSignalBlocker(self.table):
            self._clear_selection()
            self._fill_table(report)
            self._rendered_results = tuple(report.results)
            self._apply_filter_rows()
            # Row hiding/repopulation must not implicitly select a different row.
            self._clear_selection()
            if selected is not None and self._visible_row(selected):
                self.table.selectRow(selected)
        self._fill_chips(report)
        self._on_select()

    def _apply_filter_rows(self) -> None:
        # Caller owns the table's signal blocker. Only view visibility changes.
        shown = 0
        for row, result in enumerate(self._results):
            visible = _matches_filter(result, self._filter)
            self.table.setRowHidden(row, not visible)
            shown += int(visible)
        total = len(self._results)
        self.filter_combo.setEnabled(total > 0)
        count = t("diagnose.filter.count", shown=shown, total=total)
        if not total:
            count += "\n" + t("diagnose.filter.empty_report")
        elif not shown:
            count += "\n" + t("diagnose.filter.no_match")
        if total and self._filter == "incomplete":
            count += "\n" + t("diagnose.filter.incomplete_note")
        self._set_filter_count(count)

    def _set_filter_count(self, text: str) -> None:
        # Expose the same current view-only count and caveat to accessibility.
        self.filter_count.setText(text)
        self.filter_count.setAccessibleName(text)

    def _on_filter_changed(self, _index: int) -> None:
        # Capture the previous visible source row before changing any flags.
        selected = self._selected_visible_row()
        value = self.filter_combo.currentData()
        self._filter = _filter_key(value)
        if type(value) is not str or value not in _FILTER_KEYS:
            self._populate_filter()
        if not self._rendered_current():
            self._clear_report_view()
            return
        with QSignalBlocker(self.table):
            self._clear_selection()
            self._apply_filter_rows()
            # Row hiding/repopulation must not implicitly select a different row.
            self._clear_selection()
            if selected is not None and self._visible_row(selected):
                self.table.selectRow(selected)
        self._on_select()

    def _clear_chips(self) -> None:
        while self.summary_chips.count():
            item = self.summary_chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _clear_report_view(self) -> None:
        with QSignalBlocker(self.table):
            self._clear_selection()
            self.table.setRowCount(0)
        self._rendered_results = ()
        self.filter_combo.setEnabled(False)
        self._set_filter_count(t("diagnose.filter.no_report"))
        self._clear_chips()
        self.meta.clear()
        self._clear_detail()

    def _fill_chips(self, report: DiagnosticReport) -> None:
        self._clear_chips()
        counts = Counter(_result_status(result) for result in report.results)
        for status in _RESULT_STATUSES:
            n = counts[status]
            if n == 0:
                continue
            chip = SeverityBadge(status)
            description = t("page.diagnose.chip_tip", label=t(f"sev.{status}"), n=n)
            chip.setToolTip(description)
            lbl = QLabel(f"×{n}")
            lbl.setAccessibleName(description)
            lbl.setStyleSheet(f"color:{sev_color(status)};font-size:9pt;")
            self.summary_chips.addWidget(chip)
            self.summary_chips.addWidget(lbl)
        ts = ""
        if report.finished_at:
            ts = time.strftime("%H:%M:%S", time.localtime(report.finished_at))
        meta = t("diagnose.meta", n=len(report.results), host=report.host, ts=ts)
        if getattr(self.state, "report_historical", False):
            meta = t("report.historical_short") + "\n" + meta
        self.meta.setText(meta)

    def _fill_table(self, report: DiagnosticReport) -> None:
        self.table.setRowCount(len(report.results))
        badge_width = 70
        for row, r in enumerate(report.results):
            name = QTableWidgetItem(tr_result_title(r))
            name.setFont(ui_font(9.5))
            name.setData(Qt.ItemDataRole.UserRole, row)
            self.table.setItem(row, 0, name)

            # Keep the colored badge visual, but expose its label to the
            # table accessibility interface as well.
            severity_item = QTableWidgetItem()
            severity_item.setData(Qt.ItemDataRole.AccessibleTextRole, t(f"sev.{_result_status(r)}"))
            self.table.setItem(row, 1, severity_item)
            cell = self._badge_cell(_result_status(r))
            badge_width = max(badge_width, cell.layout().itemAt(0).widget().width() + 10)
            self.table.setCellWidget(row, 1, cell)

            summ = QTableWidgetItem(tr_result_summary(r) or "—")
            summ.setForeground(QColor(T.TEXT_DIM))
            self.table.setItem(row, 2, summ)

            dur = QTableWidgetItem(f"{r.duration_ms} ms")
            dur.setFont(mono_font(8))
            dur.setForeground(QColor(T.TEXT_FAINT))
            dur.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 3, dur)
            self.table.setRowHeight(row, 44)
        self.table.setColumnWidth(1, badge_width)

    @staticmethod
    def _badge_cell(sev: str) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.addWidget(SeverityBadge(sev))
        lay.addStretch(1)
        return w

    # ------------------------------------------------------------------ #
    def _on_select(self) -> None:
        row = self._selected_visible_row()
        if row is None:
            self._clear_selection()
            self._clear_detail()
            return
        self._show_detail(self._results[row])

    def _clear_detail(self) -> None:
        self._detail_result = None
        self.btn_proxy_settings.hide()
        self.btn_datetime_settings.hide()
        self.detail_title.setText(t("diagnose.pick_one"))
        self.detail_badge.hide()
        self.detail_view.clear()

    def _show_detail(self, r: CheckResult) -> None:
        self._detail_result = r
        self.btn_proxy_settings.setVisible(self._proxy_settings_relevant())
        self.btn_datetime_settings.setVisible(self._datetime_settings_relevant())
        self.detail_title.setText(tr_result_title(r))
        self.detail_badge.set_severity(_result_status(r))
        self.detail_badge.show()
        self.detail_view.setHtml(self._render_html(r))

    def _proxy_settings_relevant(self) -> bool:
        r = self._detail_result
        report = self._current_report()
        if (r is None or report is None or getattr(self.state, "report_historical", False)):
            return False
        row = self._selected_visible_row()
        return bool(row is not None and report.results[row] is r and r.check_id == "proxy"
                    and not r.failed and r.severity in (Severity.WARN, Severity.CRITICAL)
                    and r.advice)

    def _open_proxy_settings(self) -> None:
        # Never interpret links or addresses from diagnostic evidence.
        if not self._proxy_settings_relevant():
            if self._current_report() is None or not self._rendered_current():
                self._clear_report_view()
            elif self._selected_visible_row() is None:
                self._clear_selection()
                self._clear_detail()
            else:
                self.btn_proxy_settings.hide()
            return
        try:
            startfile = getattr(os, "startfile", None)
            if not callable(startfile):
                raise NotImplementedError
            startfile("ms-settings:network-proxy")  # noqa: S606 - fixed OS page, explicit click
        except (OSError, NotImplementedError):
            QMessageBox.warning(self, t("err.open_failed"), t("diagnose.proxy_settings.unavailable"))

    def _datetime_settings_relevant(self) -> bool:
        # Use exactly the current checker-generated neutral validity note,
        # not translated strings, certificate subjects, URLs or error text.
        r = self._detail_result
        report = self._current_report()
        if (r is None or report is None or getattr(self.state, "report_historical", False)):
            return False
        row = self._selected_visible_row()
        if (row is None or report.results[row] is not r or type(r) is not CheckResult
                or type(r.check_id) is not str or r.check_id != "web_timing"
                or r.failed or type(r.severity) is not Severity
                or r.severity not in (Severity.WARN, Severity.CRITICAL)
                or type(r.metrics) is not list or type(r.advice) is not list or not r.advice):
            return False
        # A malformed metric cannot establish a current validity observation.
        if any(type(metric) is not Metric for metric in r.metrics):
            return False
        return any(type(metric.name) is str and metric.name == "metric.web_tls_verification"
                   and type(metric.note) is str and metric.note in (
                       "check.web_timing.cert_not_yet_valid", "check.web_timing.cert_expired")
                   and metric.ok is None and type(metric.value) is str and bool(metric.value.strip())
                   for metric in r.metrics)

    def _open_datetime_settings(self) -> None:
        # Never interpret links or diagnostics as launch targets. A current
        # visible selection is required even for this no-settings-write action.
        if (not self.isVisible() or not self.btn_datetime_settings.isVisible()
                or not self.btn_datetime_settings.isEnabled()):
            return
        if not self._datetime_settings_relevant():
            if self._current_report() is None or not self._rendered_current():
                self._clear_report_view()
            elif self._selected_visible_row() is None:
                self._clear_selection()
                self._clear_detail()
            else:
                self.btn_datetime_settings.hide()
            return
        try:
            startfile = getattr(os, "startfile", None)
            if not callable(startfile):
                raise NotImplementedError
            startfile("ms-settings:dateandtime")  # noqa: S606 - fixed OS page, explicit click
        except (OSError, NotImplementedError):
            QMessageBox.warning(self, t("err.open_failed"), t("diagnose.datetime_settings.unavailable"))

    def _render_html(self, r: CheckResult) -> str:
        c = sev_color(_result_status(r))
        parts: list[str] = []
        parts.append(
            f"<div style='color:{c};font-weight:600;font-size:10.5pt;margin-bottom:6px'>"
            f"{html.escape(tr_result_summary(r) or '—')}</div>"
        )
        if r.detail:
            parts.append(
                f"<div style='color:{T.TEXT_DIM};white-space:pre-wrap;line-height:1.6'>"
                f"{html.escape(tr_result_detail(r))}</div>"
            )
        if r.metrics:
            parts.append(f"<div style='margin-top:10px;color:{T.TEXT_FAINT};"
                         f"font-size:8.5pt;letter-spacing:1px'>{html.escape(t('diagnose.metrics'))}</div>")
            parts.append("<table width='100%' cellspacing='0' cellpadding='4'>")
            for m in r.metrics:
                col = T.ACCENT if m.ok is True else (T.DANGER if m.ok is False else T.TEXT)
                metric_name, metric_note = tr_metric(m)
                assessment = ""
                if m.ok is True:
                    assessment = t("diagnose.metric_indicator.expected")
                elif m.ok is False:
                    assessment = t("diagnose.metric_indicator.attention")
                status_text = f"&nbsp;({html.escape(assessment)})" if assessment else ""
                note = (f"<span style='color:{T.TEXT_FAINT}'>{html.escape(metric_note)}</span>"
                        if metric_note else "")
                parts.append(
                    f"<tr><td style='color:{T.TEXT_DIM};width:42%'>{html.escape(metric_name)}</td>"
                    f"<td style='color:{col};font-family:Consolas'>{html.escape(tr_metric_value(m))}{status_text}"
                    f"&nbsp;&nbsp;{note}</td></tr>"
                )
            parts.append("</table>")
        if r.advice:
            parts.append(f"<div style='margin-top:10px;color:{T.TEXT_FAINT};"
                         f"font-size:8.5pt;letter-spacing:1px'>{html.escape(t('diagnose.advice'))}</div>"
                         f"<ul style='margin:4px 0 0 16px'>")
            for a in tr_result_advice(r):
                parts.append(f"<li style='color:{T.TEXT_DIM};margin-bottom:3px'>"
                             f"{html.escape(a)}</li>")
            parts.append("</ul>")
        if r.evidence:
            raw = json.dumps(r.evidence, ensure_ascii=False, indent=2)
            if len(raw) > 4000:
                raw = raw[:4000] + "\n" + t("diagnose.evidence_truncated")
            parts.append(f"<div style='margin-top:10px;color:{T.TEXT_FAINT};"
                         f"font-size:8.5pt;letter-spacing:1px'>{html.escape(t('diagnose.evidence'))}</div>")
            parts.append(
                f"<pre style='background:rgba(0,0,0,0.35);color:{T.TEXT_DIM};"
                f"font-family:Consolas;font-size:8.5pt;padding:8px;border-radius:6px;"
                f"white-space:pre-wrap'>{html.escape(raw)}</pre>"
            )
        if r.error:
            failure = t("page.diagnose.error", err=r.error[:600])
            parts.append(f"<div style='margin-top:8px;color:{T.DANGER}'>"
                         f"{html.escape(failure)}</div>")
        return "".join(parts)


__all__ = ["DiagnosePage"]
