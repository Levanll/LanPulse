"""场景选择页 —— 用户旅程的起点。

设计动机：普通用户不知道"我该跑哪几项检测"。他们只知道症状。
这一页把症状翻译成检测计划，是参考项目里最有价值的一个设计。

交互：
  * 7 张卡片，每张一个场景（图标 + 场景名 + 一句话描述 + 检测项数）
  * 点击卡片立即开始对应体检
  * 底部保留"完整体检"作为兜底
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core.i18n import t
from core.wlan_history import display_lines, validate_result
from core.scenarios import all_scenarios, get_scenario
from app.ui.theme import T, ui_font
from app.ui.widgets import Panel


class ScenarioCard(QPushButton):
    """一张场景卡。"""

    chosen = Signal(str)

    def __init__(self, scenario, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scenario = scenario
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(104)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAutoDefault(False)
        self.clicked.connect(lambda _checked: self.chosen.emit(self.scenario.scenario_id))

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        icon = QLabel(scenario.icon)
        icon.setFixedSize(42, 42)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(
            f"font-size:19pt; color:{T.ACCENT};"
            f"background:rgba(0,229,160,0.07); border:1px solid {T.LINE};"
            f"border-radius:11px;"
        )
        lay.addWidget(icon)

        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.title = QLabel(t(scenario.name_key))
        self.title.setFont(ui_font(11, QFont.Weight.DemiBold))
        self.title.setStyleSheet(f"color:{T.TEXT};")
        self.desc = QLabel(t(scenario.desc_key))
        self.desc.setObjectName("Caption")
        self.desc.setWordWrap(True)
        self.count = QLabel(t("scenario.checks_count", n=len(scenario.checks)))
        self.count.setStyleSheet(f"color:{T.TEXT_FAINT}; font-size:8.5pt;")
        texts.addWidget(self.title)
        texts.addWidget(self.desc)
        texts.addWidget(self.count)
        lay.addLayout(texts, 1)

        arrow = QLabel("›")
        arrow.setStyleSheet(f"color:{T.TEXT_FAINT}; font-size:15pt;")
        lay.addWidget(arrow)

        for label in (icon, self.title, self.desc, self.count, arrow):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.retranslate()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.layout().totalSizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().totalMinimumSize()

    def retranslate(self) -> None:
        self.title.setText(t(self.scenario.name_key))
        self.desc.setText(t(self.scenario.desc_key))
        self.count.setText(t("scenario.checks_count", n=len(self.scenario.checks)))
        self.setAccessibleName(self.title.text())
        self.setAccessibleDescription(self.desc.text())


class ScenarioPage(QWidget):
    """场景选择页。"""

    scenario_chosen = Signal(str)
    diagnostics_requested = Signal()
    wlan_history_requested = Signal()

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._cards: list[ScenarioCard] = []
        self._wlan_history = None
        self._wlan_history_loading = False
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        lay = QVBoxLayout(inner)
        lay.setContentsMargins(2, 2, 10, 10)
        lay.setSpacing(13)

        # 引导语
        self.intro = QLabel("")
        self.intro.setWordWrap(True)
        self.intro.setStyleSheet(
            f"color:{T.TEXT_DIM}; font-size:10pt; padding:2px 0 6px 0;"
        )
        lay.addWidget(self.intro)

        # 场景网格（前 6 个，最后一个是"完整体检"单独放底部）
        grid = QGridLayout()
        grid.setSpacing(11)
        regular = [s for s in all_scenarios() if s.scenario_id != "full"]
        for i, sc in enumerate(regular):
            card = ScenarioCard(sc)
            card.chosen.connect(self.scenario_chosen)
            self._cards.append(card)
            grid.addWidget(card, i // 2, i % 2)
        lay.addLayout(grid)

        history = Panel()
        self.wlan_history_hint = QLabel("")
        self.wlan_history_hint.setWordWrap(True)
        history.body.addWidget(self.wlan_history_hint)
        self.btn_wlan_history = QPushButton("")
        self.btn_wlan_history.setObjectName("Ghost")
        self.btn_wlan_history.clicked.connect(self.wlan_history_requested.emit)
        history.body.addWidget(self.btn_wlan_history)
        self.wlan_history_result = QLabel("")
        self.wlan_history_result.setWordWrap(True)
        self.wlan_history_result.setTextFormat(Qt.TextFormat.PlainText)
        history.body.addWidget(self.wlan_history_result)
        lay.addWidget(history)

        # 完整体检单独一条，视觉上区分
        full = get_scenario("full")
        full_card = ScenarioCard(full)
        full_card.chosen.connect(self.scenario_chosen)
        self._cards.append(full_card)
        lay.addWidget(full_card)

        # 高级入口：直接看全部检测项
        adv = Panel()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.adv_label = QLabel("")
        self.adv_label.setObjectName("Caption")
        self.adv_label.setWordWrap(True)
        row.addWidget(self.adv_label, 1)
        self.btn_diagnostics = QPushButton("")
        self.btn_diagnostics.setObjectName("Ghost")
        self.btn_diagnostics.clicked.connect(self.diagnostics_requested.emit)
        row.addWidget(self.btn_diagnostics)
        adv.body.addLayout(row)
        lay.addWidget(adv)
        lay.addStretch(1)

        self.retranslate()

    def begin_wlan_history(self) -> None:
        self._wlan_history = None
        self._wlan_history_loading = True
        self.btn_wlan_history.setEnabled(False)
        self._render_wlan_history()

    def finish_wlan_history(self, result) -> None:
        self._wlan_history = validate_result(result) if result is not None else None
        self._wlan_history_loading = False
        self.btn_wlan_history.setEnabled(True)
        self._render_wlan_history()

    def _render_wlan_history(self) -> None:
        if self._wlan_history_loading:
            text = t("wlan_history.reading")
        elif self._wlan_history is None:
            text = ""
        else:
            text = "\n".join(display_lines(self._wlan_history))
        self.wlan_history_result.setText(text)
        self.wlan_history_result.setVisible(bool(text))

    def retranslate(self) -> None:
        self.wlan_history_hint.setText(t("wlan_history.hint"))
        self.btn_wlan_history.setText(t("wlan_history.button"))
        self._render_wlan_history()
        self.intro.setText(t("scenario.intro"))
        self.adv_label.setText(t("scenario.advanced_hint"))
        self.btn_diagnostics.setText(t("nav.diagnose"))
        for card in self._cards:
            card.retranslate()


__all__ = ["ScenarioPage", "ScenarioCard"]
