"""仪表盘：软件的默认首页，一眼看到"电脑现在网络怎么样"。

布局（上→下 / 左→右）：
  左侧  健康度环形仪表 + 总体结论 + 两个主按钮（立即体检 / 一键修复）
  右侧  关键指标卡（网卡 / IP / 网关 / DNS / 延迟）与问题清单
  窄窗口时上述两部分纵向排列，底部入口也自适应列数。
  底部  功能入口卡（DNS 优化、HOSTS 管理、备份回滚、诊断报告）
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QBoxLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core.i18n import t
from core.models import DiagnosticReport, Severity
from app.ui.theme import T, sev_color, ui_font
from app.ui.widgets import Card, HealthGauge, ModuleCard, Panel, SeverityBadge, kv_row
from app.ui.i18n_ui import tr_metric, tr_result_summary, tr_result_title


class DashboardPage(QWidget):
    request_scan = Signal()
    request_repair = Signal()
    goto_dns = Signal()
    goto_hosts = Signal()
    goto_backup = Signal()
    goto_report = Signal()

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._last_report: DiagnosticReport | None = None
        self._busy = False
        self._build()
        self.state.report_changed.connect(self.on_report)

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        lay = QVBoxLayout(inner)
        lay.setContentsMargins(2, 2, 10, 10)
        lay.setSpacing(14)

        # ---------------- 顶部：仪表 + 结论 ----------------
        top = QHBoxLayout()
        top.setSpacing(14)

        left_panel = Panel()
        self._health_panel = left_panel
        self.gauge = HealthGauge()
        self._sync_gauge_accessibility()
        left_panel.body.addWidget(self.gauge, 0, Qt.AlignmentFlag.AlignHCenter)
        self.headline = QLabel(t("dashboard.not_scanned"))
        self.headline.setFont(ui_font(11, QFont.Weight.DemiBold))
        self.headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.headline.setWordWrap(True)
        self.headline.setStyleSheet(f"color:{T.TEXT_DIM};")
        left_panel.body.addWidget(self.headline)

        self.btn_scan = QPushButton(t("btn.scan"))
        self.btn_scan.setObjectName("Primary")
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan.clicked.connect(self.request_scan)
        left_panel.body.addWidget(self.btn_scan)

        self.btn_fix = QPushButton(t("btn.one_click_fix"))
        self.btn_fix.setObjectName("Ghost")
        self.btn_fix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix.setToolTip("根据体检结果执行修复；执行前会展示完整改动清单并自动备份")
        self.btn_fix.clicked.connect(self.request_repair)
        self.btn_fix.setEnabled(False)
        left_panel.body.addWidget(self.btn_fix)
        top.addWidget(left_panel)

        # 右侧关键指标
        right = QVBoxLayout()
        right.setSpacing(14)
        self.metrics_card = Card(t("dashboard.metrics_title"), t("dashboard.metrics_desc"))
        self.metrics_body = self.metrics_card.body
        right.addWidget(self.metrics_card)

        self.problems_card = Card(t("dashboard.problems_title"))
        self.problems_card.body.addWidget(self._empty_hint("体检后这里会列出需要处理的项"))
        right.addWidget(self.problems_card, 1)
        top.addLayout(right, 1)
        self._top_layout = top
        self._details_layout = right
        lay.addLayout(top)

        # ---------------- 功能入口 ----------------
        entry_title = QLabel(t("dashboard.entries_title"))
        entry_title.setObjectName("SectionLabel")
        lay.addWidget(entry_title)

        grid = QGridLayout()
        grid.setSpacing(11)
        entries = [
            ("dashboard.entry_dns",
             "◈", T.CYAN, self.goto_dns),
            ("dashboard.entry_hosts",
             "☰", T.INFO, self.goto_hosts),
            ("dashboard.entry_backup",
             "⏱", T.WARN, self.goto_backup),
            ("dashboard.entry_report",
             "◧", T.ACCENT, self.goto_report),
        ]
        self._entry_cards: list[tuple[str, ModuleCard]] = []
        for i, (key, icon, accent, sig) in enumerate(entries):
            card = ModuleCard(t(key), t(f"{key}_desc"), icon, accent)
            self._entry_cards.append((key, card))
            card.clicked.connect(sig)
            grid.addWidget(card, i // 2, i % 2)
        self._entry_grid = grid
        lay.addLayout(grid)

        # ---------------- 底部提示 ----------------
        foot = QLabel(
            t("dashboard.footer")
        )
        foot.setObjectName("Caption")
        foot.setWordWrap(True)
        lay.addWidget(foot)
        lay.addStretch(1)
        self._viewport = scroll.viewport()
        self._inner_layout = lay
        self._stacked: bool | None = None
        self._entry_columns = 0
        # Coalesce resize and child layout invalidations. A font change can
        # invalidate the same-width viewport without a Resize event.
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._sync_layout)
        self._viewport.installEventFilter(self)
        self._layout_request_widgets = (inner, left_panel, self.metrics_card,
                                        self.problems_card, *(card for _, card in self._entry_cards))
        for widget in self._layout_request_widgets:
            widget.installEventFilter(self)
        self._sync_layout()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt naming
        resize = watched is getattr(self, "_viewport", None) and event.type() == QEvent.Type.Resize
        layout = (event.type() == QEvent.Type.LayoutRequest
                  and any(watched is w for w in getattr(self, "_layout_request_widgets", ())))
        if (resize or layout) and not self._layout_timer.isActive():
            self._layout_timer.start(0)
        return super().eventFilter(watched, event)

    def _sync_layout(self) -> None:
        # The actual content viewport, rather than the outer window, determines
        # how much room remains after the navigation and vertical scroll bar.
        margins = self._inner_layout.contentsMargins()
        width = self._viewport.width() - margins.left() - margins.right()
        health_width = max(292, self._health_panel.minimumSizeHint().width())
        details_width = self._details_layout.minimumSize().width()
        stacked = width < max(820, health_width + self._top_layout.spacing() + details_width)
        if stacked != self._stacked:
            self._stacked = stacked
            if stacked:
                self._health_panel.setMinimumWidth(0)
                self._health_panel.setMaximumWidth(16777215)
                self._top_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            else:
                self._top_layout.setDirection(QBoxLayout.Direction.LeftToRight)
        # A second wide layout may have different effective font metrics.
        # Refresh the fixed column width even when direction does not change;
        # no-op when unchanged to avoid generating further LayoutRequests.
        if not stacked and (self._health_panel.minimumWidth() != health_width
                            or self._health_panel.maximumWidth() != health_width):
            self._health_panel.setFixedWidth(health_width)
        # Keep original module widgets and all connected signals; only move
        # them between grid cells when the available column count changes.
        cards = [card for _, card in self._entry_cards]
        pair_width = max(cards[i].minimumSizeHint().width() + cards[i + 1].minimumSizeHint().width()
                         for i in range(0, len(cards), 2))
        columns = 2 if width >= max(640, pair_width + self._entry_grid.spacing()) else 1
        if columns != self._entry_columns:
            self._entry_columns = columns
            for card in cards:
                self._entry_grid.removeWidget(card)
            for i, card in enumerate(cards):
                self._entry_grid.addWidget(card, i // columns, i % columns)

    @staticmethod
    def _empty_hint(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("Caption")
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        lbl.setMinimumHeight(48)
        return lbl

    # ------------------------------------------------------------------ #
    def set_busy(self, busy: bool) -> None:
        self.btn_scan.setEnabled(not busy)
        self.btn_scan.setText(t("dashboard.scanning") if busy else t("btn.scan"))
        self._busy = busy
        self._sync_fix_availability()

    def _sync_fix_availability(self) -> None:
        self.btn_fix.setEnabled(not self._busy and bool(self.state.suggested_actions()))

    # ------------------------------------------------------------------ #
    def retranslate(self) -> None:
        for key, card in self._entry_cards:
            card.set_labels(t(key), t(f"{key}_desc"))
        if self._last_report is not None:
            self._render_report(self._last_report)
        else:
            self.headline.setText(t("dashboard.not_scanned"))
            self._sync_gauge_accessibility()
        self._layout_timer.start(0)

    def _sync_gauge_accessibility(self, report: DiagnosticReport | None = None) -> None:
        self.gauge.setAccessibleName(t("gauge.accessible_name"))
        if report is None:
            description = t("page.dashboard.gauge.waiting")
        else:
            evaluated = report.evaluated_count
            key = ("dashboard.status_no_score" if not evaluated else
                   "dashboard.status_partial_score" if evaluated < len(report.results) else
                   "dashboard.status_score")
            description = t(key, score=report.score)
            if getattr(self.state, "report_historical", False):
                description = t("report.historical_short") + "\n" + description
        self.gauge.setAccessibleDescription(description)

    def on_report(self, report: DiagnosticReport) -> None:
        self._last_report = report
        self._render_report(report)
        self._sync_fix_availability()
        self._layout_timer.start(0)

    def _render_report(self, report: DiagnosticReport) -> None:
        sev = report.overall
        captions = {
            Severity.OK: t("dashboard.severity_ok"),
            Severity.INFO: t("dashboard.severity_info"),
            Severity.WARN: t("dashboard.severity_warn"),
            Severity.CRITICAL: t("dashboard.severity_critical"),
            Severity.SKIP: t("dashboard.severity_skip"),
        }
        evaluated = report.evaluated_count
        unavailable = len(report.results) - evaluated
        problems = report.problems()
        caption = captions.get(sev, "—")
        if not evaluated:
            self.headline.setText(t("dashboard.coverage_unavailable", n=unavailable))
            color = T.TEXT_DIM
        elif unavailable:
            self.headline.setText(t("dashboard.coverage_partial", n=evaluated, k=unavailable, m=len(problems)))
            caption = t("dashboard.assessed_score")
            color = sev_color(sev.value) if problems else T.TEXT_DIM
        elif problems:
            self.headline.setText(t("dashboard.with_problems", n=evaluated, m=len(problems)))
            color = sev_color(sev.value)
        else:
            self.headline.setText(t("dashboard.coverage_full", n=evaluated))
            color = T.ACCENT
        if getattr(self.state, "report_historical", False):
            self.headline.setText(self.headline.text() + "\n" + t("report.historical_hint"))
            color = T.WARN
        self.gauge.set_result(report.score, caption, sev.value)
        self._sync_gauge_accessibility(report)
        self.headline.setStyleSheet(f"color:{color};")
        self._render_metrics(report)
        self._render_problems(report)

    # ------------------------------------------------------------------ #
    def _render_metrics(self, report: DiagnosticReport) -> None:
        while self.metrics_body.count():
            item = self.metrics_body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.metrics_body.addWidget(kv_row(t("dashboard.hostname"), report.host or "—", plain_text=True))
        self.metrics_body.addWidget(
            kv_row(t("dashboard.privilege"),
                   t("dashboard.elevated_yes") if report.elevated else t("dashboard.elevated_no"),
                   ok=report.elevated)
        )

        # 从检测项里抽取关键指标，保持与检测引擎解耦：只按 check_id 取。
        # adapter 只取链路速率与适配器总数——IP / 网关 / DNS 各有独立检测项，
        # 重复展示会让用户看到两遍同样的值。
        wanted = {"adapter": 2, "dns_server": 2, "connectivity": 2}
        for r in report.results:
            limit = wanted.get(r.check_id)
            if not limit:
                continue
            for m in r.metrics[:limit]:
                name_text, note_text = tr_metric(m)
                self.metrics_body.addWidget(kv_row(name_text, m.value, ok=m.ok, plain_text=True))
        self.metrics_body.addStretch(1)

    def _render_problems(self, report: DiagnosticReport) -> None:
        """渲染根因结论。

        为什么不直接列「哪几项异常」：用户看到"网关异常 + DNS 慢 + MTU 不对"
        并不知道该先修哪个、它们是不是同一个原因。根因分析把 N 个异常
        收敛为 1-3 条可执行结论，这才是普通用户需要的东西。
        未被任何规则解释的异常仍单独列出（不臆测原因）。
        """
        while self.problems_card.body.count():
            item = self.problems_card.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        analysis = getattr(self.state, "analysis", None)
        causes = analysis.root_causes if analysis is not None else []

        if not causes and not report.problems():
            evaluated = report.evaluated_count
            key = ("dashboard.coverage_none_found" if evaluated else "dashboard.coverage_unavailable_hint")
            lbl = self._empty_hint(t(key))
            lbl.setStyleSheet(f"color:{T.TEXT_DIM};")
            self.problems_card.body.addWidget(lbl)
            self.problems_card.body.addStretch(1)
            return

        # ---- 根因卡片 ----
        for rc in causes[:4]:
            self.problems_card.body.addWidget(self._root_cause_row(rc))

        # ---- 未被解释的异常 ----
        unexplained = analysis.unexplained if analysis is not None else report.problems()
        if unexplained:
            hdr = QLabel(t("dashboard.other_issues", n=len(unexplained)))
            hdr.setStyleSheet(f"color:{T.TEXT_FAINT}; font-size:8.5pt; margin-top:6px;")
            self.problems_card.body.addWidget(hdr)
            for r in unexplained[:3]:
                row = QWidget()
                h = QHBoxLayout(row)
                h.setContentsMargins(0, 2, 0, 2)
                h.setSpacing(9)
                h.addWidget(SeverityBadge(r.severity.value), 0, Qt.AlignmentFlag.AlignTop)
                txt = QVBoxLayout()
                txt.setSpacing(1)
                tt = QLabel(tr_result_title(r))
                tt.setFont(ui_font(9.5))
                tt.setStyleSheet(f"color:{T.TEXT};")
                dd = QLabel(tr_result_summary(r))
                dd.setObjectName("Caption")
                dd.setWordWrap(True)
                txt.addWidget(tt)
                txt.addWidget(dd)
                h.addLayout(txt, 1)
                self.problems_card.body.addWidget(row)

        self.problems_card.body.addStretch(1)

    def _root_cause_row(self, rc) -> QWidget:
        """一条根因：标题 + 置信度 + 影响 + 建议。"""
        from core.rootcause import Confidence

        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 5, 0, 5)
        v.setSpacing(2)

        head = QHBoxLayout()
        head.setSpacing(7)
        title = QLabel(t(rc.title_key))
        title.setFont(ui_font(10, QFont.Weight.DemiBold))
        title.setStyleSheet(f"color:{T.TEXT};")
        title.setWordWrap(True)
        head.addWidget(title, 1)

        conf = QLabel(t("dashboard.confidence",
                        level=t(f"rootcause.confidence.{rc.confidence}")))
        color = {"high": T.DANGER, "medium": T.WARN, "low": T.TEXT_DIM}.get(
            rc.confidence, T.TEXT_DIM)
        conf.setStyleSheet(
            f"color:{color}; border:1px solid {color}; border-radius:8px;"
            f"padding:0 6px; font-size:8pt;"
        )
        conf.setFixedHeight(18)
        head.addWidget(conf, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(head)

        impact = QLabel(t(rc.impact_key))
        impact.setObjectName("Caption")
        impact.setWordWrap(True)
        v.addWidget(impact)

        advice = QLabel("→ " + t(rc.advice_key))
        advice.setWordWrap(True)
        advice.setStyleSheet(f"color:{T.CYAN}; font-size:9pt;")
        v.addWidget(advice)

        return wrap


__all__ = ["DashboardPage"]
