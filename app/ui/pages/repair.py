"""一键修复页 —— 软件安全性的门面。

设计原则（必须体现在 UI 上，不是嘴上说说）：
  1. **不由软件替用户决定改什么**：列出每个动作的标题、风险等级、具体改动（before → after），
     用户逐项勾选。高危项默认不勾选。
  2. **执行前二次确认**：弹窗展示完整清单 + 备份说明，用户点“确认执行”才继续。
  3. **演练模式**：提供「先演练」按钮，完整走备份流程但不改系统。
  4. **执行中逐条可见**：每个动作显示 备份→执行→验证 三阶段状态。
  5. **事后可回滚**：报告页与备份页都能一键回到执行前状态。
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from core.action_ids import ACTIONS, ActionMeta, STACK_RESET_IDS, PROXY_PAUSED_IDS, NETBIOS_PAUSED_IDS, PAUSED_SELECTION_IDS, stack_restart_pending
from core.models import ActionResult, ActionState, ChangePreview, RiskLevel
from core.i18n import t
from app.ui.theme import T, mono_font, ui_font
from app.ui.widgets import Panel
from app.ui.i18n_ui import risk_label


RISK_COLOR = {
    RiskLevel.LOW: T.ACCENT,
    RiskLevel.MEDIUM: T.WARN,
    RiskLevel.HIGH: T.DANGER,
}


def action_meta_safe(action_id: str) -> ActionMeta:
    """取动作元数据。未登记的动作按高风险处理并显式暴露 id，便于定位版本不一致。"""
    meta = ACTIONS.get(action_id)
    if meta is not None:
        return meta
    return ActionMeta(
        action_id=action_id,
        title=f"未知动作（{action_id}）",
        risk=RiskLevel.HIGH,
        description="该动作未在 core/action_ids.py 中登记，可能为版本不一致，请勿执行。",
        default_selected=False,
    )


def extract_best_mtu(report: Any) -> int | None:
    """Legacy accessor for a sampled packet size, not an adapter recommendation."""
    if report is None:
        return None
    for r in getattr(report, "results", ()):
        if getattr(r, "check_id", None) != "mtu":
            continue
        evidence = getattr(r, "evidence", None) or {}
        for key in ("measured_mtu", "best_mtu", "probed_mtu", "path_mtu"):
            val = evidence.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and 1280 <= val <= 1500:
                return val
    return None


_STACK_RESET_IDS = STACK_RESET_IDS
_RECOVERY_IDS = _STACK_RESET_IDS | {"adapter.renew_dhcp"}


def requires_recovery_ack(ids: list[str]) -> bool:
    """UI-only readiness gate for the three existing disruptive actions."""
    return not _RECOVERY_IDS.isdisjoint(ids)


class _AckLabel(QLabel):
    """Wrapping visible text for a native, keyboard-accessible check box."""

    def __init__(self, text: str, checkbox: QCheckBox, parent: QWidget) -> None:
        super().__init__(text, parent)
        self._checkbox = checkbox
        self._left_pressed = False
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setBuddy(checkbox)

    def mousePressEvent(self, event) -> None:
        self._left_pressed = event.button() == Qt.MouseButton.LeftButton
        if self._left_pressed:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        pressed = self._left_pressed
        self._left_pressed = False
        if (pressed and event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())
                and self._checkbox.isEnabled()):
            self._checkbox.setFocus(Qt.FocusReason.MouseFocusReason)
            self._checkbox.click()
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class RepairConfirmationDialog(QDialog):
    """Scrollable confirmation with acknowledgement and Cancel always outside the body."""

    def __init__(self, parent: QWidget | None, text: str, *, recovery: bool, high_ack: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("page.repair.confirm_title"))
        self.setModal(True)
        layout = QVBoxLayout(self)
        self.body = QPlainTextEdit(self)
        self.body.setReadOnly(True)
        self.body.setTabChangesFocus(True)
        self.body.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.body.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.body.setPlainText(text)
        self.body.setAccessibleName(t("page.repair.confirm_title"))
        layout.addWidget(self.body, 1)
        self._ack_labels: dict[QCheckBox, QLabel] = {}
        self.recovery_ack = self._add_ack(layout, "page.repair.confirm_recovery_ack") if recovery else None
        self.high_ack = self._add_ack(layout, "page.repair.confirm_high_ack") if high_ack else None
        self._acks = tuple(cb for cb in (self.recovery_ack, self.high_ack) if cb is not None)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No, parent=self)
        self.yes_btn = buttons.button(QDialogButtonBox.StandardButton.Yes)
        self.no_btn = buttons.button(QDialogButtonBox.StandardButton.No)
        self.yes_btn.setText(t("btn.confirm_execute"))
        self.no_btn.setText(t("btn.no"))
        self.yes_btn.setAutoDefault(False)
        self.no_btn.setAutoDefault(True)
        self.no_btn.setDefault(True)
        self.yes_btn.clicked.connect(self._accept_if_ready)
        self.no_btn.clicked.connect(self.reject)
        for cb in self._acks:
            cb.toggled.connect(self._update_ready)
        self._update_ready()
        layout.addWidget(buttons)
        chain = (self.body, *self._acks, self.yes_btn, self.no_btn)
        for first, second in zip(chain, chain[1:]):
            self.setTabOrder(first, second)
        screen = parent.screen() if parent is not None else QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(min(700, max(300, available.width() - 64)),
                        min(620, max(260, available.height() - 80)))
        else:
            self.resize(700, 620)
        self.no_btn.setFocus()

    def _add_ack(self, layout: QVBoxLayout, key: str) -> QCheckBox:
        text = t(key)
        cb = QCheckBox(self)
        cb.setAccessibleName(text)
        cb.setChecked(False)
        label = _AckLabel(text, cb, self)
        row = QHBoxLayout()
        row.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(label, 1)
        layout.addLayout(row)
        self._ack_labels[cb] = label
        return cb

    def ready(self) -> bool:
        return all(cb.isChecked() for cb in self._acks)

    def _update_ready(self) -> None:
        self.yes_btn.setEnabled(self.ready())

    def _accept_if_ready(self) -> None:
        if self.ready():
            self.accept()


def proxy_pause_warning(ids: list[str]) -> str:
    """One warning for all paused families present in a submission."""
    reasons = []
    if not PROXY_PAUSED_IDS.isdisjoint(ids):
        reasons.append(t("repair.proxy_pause.unavailable"))
    if not STACK_RESET_IDS.isdisjoint(ids):
        reasons.append(t("page.repair.confirm_stack_reset"))
    if not NETBIOS_PAUSED_IDS.isdisjoint(ids):
        reasons.append(t("repair.netbios_pause.unavailable"))
    return "\n\n".join(reasons)


def confirm_repair_actions(
    parent: QWidget | None,
    ids: list[str],
    *,
    backup_root: str,
    extra_confirm_high_risk: bool = True,
    detail_note: str = "",
) -> bool:
    """统一的修复前二次确认对话框（含高危操作强制额外勾选）。"""
    if not (PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS).isdisjoint(ids):
        QMessageBox.warning(parent, t("page.repair.confirm_title"), proxy_pause_warning(ids))
        return False
    if not STACK_RESET_IDS.isdisjoint(ids):
        QMessageBox.warning(parent, t("page.repair.confirm_title"), t("page.repair.confirm_stack_reset"))
        return False
    high = [i for i in ids if action_meta_safe(i).risk is RiskLevel.HIGH]
    recovery = requires_recovery_ack(ids)
    lines = [t("page.repair.confirm_head", n=len(ids)), ""]
    for i in ids:
        m = localized_meta(action_meta_safe(i))
        lines.append(t("page.repair.confirm_item", risk=risk_label(m.risk.value), title=m.title))
    if "dns.flush_cache" in ids:
        lines.append(t("page.repair.confirm_dns_flush"))
    if "dns.set_public" in ids:
        lines.append(t("page.repair.confirm_public_dns"))
    if "dns.set_public" in ids or "dns.restore_dhcp" in ids:
        lines.append(t("page.repair.confirm_dns_fresh_snapshot"))
        lines.append(t("backup.confirm_dns_registration"))
    if "adapter.renew_dhcp" in ids:
        lines.append(localized_meta(action_meta_safe("adapter.renew_dhcp")).description)
    if recovery:
        lines.append("")
        lines.append(t("page.repair.confirm_recovery_access"))
    if detail_note:
        lines.append("")
        lines.append(detail_note)
    lines.append("")
    lines.append(t("page.repair.confirm_backup", path=backup_root))
    if high:
        lines.append("")
        lines.append(t("page.repair.confirm_high", n=len(high)))
    lines.append("")
    lines.append(t("page.repair.confirm_ask"))

    dialog = RepairConfirmationDialog(parent, "\n".join(lines), recovery=recovery,
                                      high_ack=bool(high and extra_confirm_high_risk))
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    return accepted and dialog.ready()


def localized_meta(meta: ActionMeta) -> ActionMeta:
    """返回标题与说明已按当前语言翻译的副本。

    `core/action_ids.py` 里的 title/description 是中文硬编码（供日志与
    非 UI 场景读取）；UI 展示必须走 t()，否则英文界面会出现中文动作名。
    语言包中每个动作都有 `action.<id>.title` 与 `.description`。
    """
    from core.i18n import t

    title_key = f"action.{meta.action_id}.title"
    desc_key = f"action.{meta.action_id}.description"
    title = t(title_key)
    desc = t(desc_key)
    if title.startswith("\u27e6"):      # 缺 key 时保留原文
        title = meta.title
    if desc.startswith("\u27e6"):
        desc = meta.description
    return ActionMeta(
        action_id=meta.action_id,
        title=title,
        risk=meta.risk,
        description=desc,
        requires_elevation=meta.requires_elevation,
        default_selected=meta.default_selected,
        conflicts_with=meta.conflicts_with,
        # 必须原样带过去：漏掉它会让「需要重启」的警告在翻译后的副本里消失，
        # 而那正是用户最需要看到的一条边界说明。
        needs_restart=meta.needs_restart,
    )


class _PausedProxyDescription(QLabel):
    """Keep complete paused proxy and NetBIOS guidance visible at the assigned width.

    As with the measured WLAN result label, own only the minimum height set
    here, not a caller's constraint. Defer measurement outside resize events.
    """

    def __init__(self, text: str) -> None:
        self._fit_revision = 0
        self._last_fit = None
        self._owned_minimum = 0
        super().__init__("")
        self._height_update = QTimer(self)
        self._height_update.setSingleShot(True)
        self._height_update.timeout.connect(self._fit_text_height)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._height_update.start(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._height_update.start(0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._height_update.start(0)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit_revision += 1
            if hasattr(self, "_height_update"):
                self._height_update.start(0)

    def _fit_text_height(self) -> None:
        width = self.width()
        previous = self.minimumHeight()
        if width <= 0 or previous != self._owned_minimum:
            return
        signature = (width, self.text(), self._fit_revision)
        if self._last_fit == signature:
            return
        # QLabel's heightForWidth includes minimumSize. Release our prior
        # height only synchronously and invalidate cached size hints without
        # changing the wrap setting or yielding to the event loop.
        required = -1
        try:
            if previous:
                self.setMinimumHeight(0)
                self.setWordWrap(self.wordWrap())
            required = self.heightForWidth(width)
        finally:
            self.setMinimumHeight(required if required > 0 else previous)
        if required > 0:
            self._owned_minimum = required
            self._last_fit = signature


class ActionRow(QWidget):
    """一个可勾选的修复动作。含风险、说明、改动预览与执行状态。"""

    def __init__(self, meta: ActionMeta, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # 展示用的标题与说明必须已按当前语言翻译；
        # 保留原始 action_id 用于派发，避免翻译后丢失定位能力。
        self.meta = meta = localized_meta(meta)
        self._preview: ChangePreview | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(10)

        self.check = QCheckBox()
        self.check.setChecked(meta.default_selected and meta.action_id not in PAUSED_SELECTION_IDS)
        self.check.setEnabled(meta.action_id not in PAUSED_SELECTION_IDS)
        self.check.setToolTip(meta.description)
        self.check.setAccessibleName(meta.title)
        lay.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)

        body = QVBoxLayout()
        body.setSpacing(3)

        title_row = QHBoxLayout()
        title_row.setSpacing(7)
        self.title = QLabel(meta.title)
        self.title.setFont(ui_font(10, QFont.Weight.DemiBold))
        self.title.setStyleSheet(f"color:{T.TEXT};")
        title_row.addWidget(self.title)

        self.risk = QLabel(risk_label(meta.risk.value))
        c = RISK_COLOR[meta.risk]
        self.risk.setStyleSheet(
            f"color:{c};border:1px solid {c};border-radius:8px;padding:0px 6px;font-size:8pt;"
        )
        self.risk.setFixedHeight(18)
        title_row.addWidget(self.risk)
        title_row.addStretch(1)
        self.state_label = QLabel("")
        self.state_label.setFont(mono_font(8))
        self.state_label.setStyleSheet(f"color:{T.TEXT_FAINT};")
        title_row.addWidget(self.state_label)
        body.addLayout(title_row)

        self.desc = (_PausedProxyDescription(meta.description) if meta.action_id in (PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS)
                     else QLabel(meta.description))
        self.desc.setObjectName("Caption")
        self.desc.setWordWrap(True)
        body.addWidget(self.desc)

        # Preserve the restart flag for historical receipts, but never imply
        # that a partial stack registry backup can restore the original state.
        if meta.needs_restart:
            self.restart_warn = QLabel(t("action.needs_restart"))
            self.restart_warn.setStyleSheet(f"color:{T.DANGER};")
            self.restart_warn.setFont(ui_font(8))
            self.restart_warn.setWordWrap(True)
            body.addWidget(self.restart_warn)

        self.preview_label = QLabel("")
        self.preview_label.setFont(mono_font(8))
        self.preview_label.setStyleSheet(f"color:{T.CYAN};")
        self.preview_label.setWordWrap(True)
        self.preview_label.setVisible(False)
        body.addWidget(self.preview_label)

        lay.addLayout(body, 1)

    # ---- 状态 ----
    def set_preview(self, p: ChangePreview) -> None:
        self._preview = p
        if not p.before and not p.after:
            self.preview_label.setVisible(False)
            return
        self.preview_label.setText(f"{p.target}：{p.before or '—'}  →  {p.after or '—'}")
        self.preview_label.setVisible(True)

    def set_state(self, action: ActionResult) -> None:
        mapping = {
            ActionState.PENDING: ("待执行", T.TEXT_FAINT),
            ActionState.APPLIED: ("✓ 已生效", T.ACCENT),
            ActionState.SKIPPED: ("已跳过", T.TEXT_DIM),
            ActionState.FAILED: ("✗ 失败", T.DANGER),
            ActionState.ROLLED_BACK: ("已回滚", T.WARN),
            ActionState.ROLLBACK_FAILED: ("回滚失败", T.DANGER),
        }
        text, color = mapping.get(action.state, ("", T.TEXT_FAINT))
        if action.state == ActionState.APPLIED and action.verified is False:
            text, color = "已执行（校验未通过）", T.WARN
        if stack_restart_pending(action):
            text, color = t("repair.stack.pending_row"), T.WARN
        elif (action.action_id == "dns.flush_cache" and action.state is ActionState.APPLIED
                and action.verified is not False):
            # A successful command return does not establish an empty cache.
            text = action.message or t("msg.dns_flush.done")
        elif action.message:
            text = f"{text}｜{action.message}"
        self.state_label.setText(text)
        self.state_label.setStyleSheet(f"color:{color};")
        self.state_label.setToolTip(t("repair.stack.pending_detail") if stack_restart_pending(action)
                                    else action.error or action.message)

    def selected(self) -> bool:
        return self.meta.action_id not in PAUSED_SELECTION_IDS and self.check.isChecked()

    def set_selected(self, on: bool) -> None:
        self.check.setChecked(on and self.meta.action_id not in PAUSED_SELECTION_IDS)

    def set_enabled_row(self, on: bool) -> None:
        self.check.setEnabled(on and self.meta.action_id not in PAUSED_SELECTION_IDS)


class RepairPage(QWidget):
    request_execute = Signal(list, bool, dict)    # action_ids, dry_run, params
    request_rescan = Signal()

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._running = False
        self._receipt_only = False
        self._rows: dict[str, ActionRow] = {}
        self._row_params: dict[str, dict] = {}
        self._plan_revision = 0
        self._empty_plan_hint: QLabel | None = None
        self._build()
        self.state.report_changed.connect(self.on_report)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.sub = QLabel(t("repair.subtitle"))
        self.sub.setObjectName("Caption")
        self.sub.setWordWrap(True)
        head.addWidget(self.sub, 1)
        root.addLayout(head)

        # 安全承诺条
        self.pledge = QLabel(t("page.repair.pledge"))
        self.pledge.setWordWrap(True)
        self.pledge.setStyleSheet(
            f"background:rgba(0,229,160,0.08);border:1px solid rgba(0,229,160,0.3);"
            f"border-radius:9px;padding:10px 13px;color:{T.ACCENT};font-size:9pt;"
        )
        root.addWidget(self.pledge)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.list_host = QWidget()
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(2, 2, 10, 10)
        self.list_lay.setSpacing(8)
        scroll.setWidget(self.list_host)
        root.addWidget(scroll, 1)

        self.empty_hint = QLabel(t("repair.empty_hint"))
        self.empty_hint.setObjectName("Caption")
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setMinimumHeight(60)
        self.list_lay.addWidget(self.empty_hint)
        self.list_lay.addStretch(1)

        # 底部执行区
        bar = Panel()
        self.phase_label = QLabel("")
        self.phase_label.setObjectName("Caption")
        self.phase_label.setWordWrap(True)
        bar.body.addWidget(self.phase_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        bar.body.addWidget(self.progress)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.info_label = QLabel("")
        self.info_label.setObjectName("Caption")
        self.info_label.setWordWrap(True)
        row.addWidget(self.info_label, 1)

        self.btn_select_none = QPushButton(t("btn.select_none"))
        self.btn_select_none.setObjectName("Ghost")
        self.btn_select_none.clicked.connect(lambda: self._select_all(False))
        row.addWidget(self.btn_select_none)

        self.btn_select_safe = QPushButton(t("btn.select_safe"))
        self.btn_select_safe.setObjectName("Ghost")
        self.btn_select_safe.clicked.connect(self._select_safe)
        row.addWidget(self.btn_select_safe)

        self.btn_dry = QPushButton(t("btn.dry_run"))
        self.btn_dry.setObjectName("Ghost")
        self.btn_dry.setToolTip("完整走一遍备份与预览流程，但不会修改任何系统设置")
        self.btn_dry.clicked.connect(lambda: self._emit(True))
        row.addWidget(self.btn_dry)

        self.btn_run = QPushButton(t("btn.execute_repair"))
        self.btn_run.setObjectName("Primary")
        self.btn_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run.clicked.connect(lambda: self._emit(False))
        row.addWidget(self.btn_run)
        self.btn_rescan = QPushButton(t("btn.scan_again"))
        self.btn_rescan.setObjectName("Primary")
        self.btn_rescan.clicked.connect(self.request_rescan)
        row.addWidget(self.btn_rescan)
        bar.body.addLayout(row)
        root.addWidget(bar)

        self._refresh_info()

    # ------------------------------------------------------------------ #
    def _select_all(self, on: bool) -> None:
        if self._receipt_only:
            return
        for row in self._rows.values():
            # The historical NetBIOS action is paused even for explicit selection.
            row.set_selected(on and row.meta.action_id != "netbios.disable_public")
        self._refresh_info()

    def _select_safe(self) -> None:
        if self._receipt_only:
            return
        for row in self._rows.values():
            row.set_selected(row.meta.risk is not RiskLevel.HIGH
                             and row.meta.action_id not in ("hosts.clean_bad_lines", "dns.set_public", "netbios.disable_public"))
        self._refresh_info()

    def selected_ids(self) -> list[str]:
        return [aid for aid, row in self._rows.items() if row.selected()]

    def refresh_plan_availability(self) -> None:
        self._refresh_info()

    def retranslate(self) -> None:
        self.pledge.setText(t("page.repair.pledge"))
        self.btn_rescan.setText(t("btn.scan_again"))
        if self._empty_plan_hint is not None:
            self._empty_plan_hint.setText(t("repair.nothing_to_fix"))
        if self._receipt_only or getattr(self.state, "report_historical", False):
            self._refresh_info()

    def _refresh_info(self) -> None:
        historical = getattr(self.state, "report_historical", False)
        self.btn_rescan.setVisible(historical)
        self.btn_rescan.setEnabled(historical and not self._running)
        self.btn_select_none.setEnabled(not self._running and not self._receipt_only)
        self.btn_select_safe.setEnabled(not self._running and not self._receipt_only)
        if self._receipt_only:
            self.info_label.setText(t("dns.flush_receipt_only"))
            self.btn_run.setEnabled(False)
            self.btn_dry.setEnabled(False)
            return
        if historical:
            self.info_label.setText(t("report.historical_hint"))
            self.btn_run.setEnabled(False)
            self.btn_dry.setEnabled(False)
            return
        ids = self.selected_ids()
        if not ids:
            self.info_label.setText("尚未选择任何修复项")
            self.btn_run.setEnabled(False)
            self.btn_dry.setEnabled(False)
            return
        high = [i for i in ids if action_meta_safe(i).risk is RiskLevel.HIGH]
        txt = f"已选 {len(ids)} 项"
        if high:
            txt += f"，其中 {len(high)} 项为高风险"
        self.info_label.setText(txt)
        self.btn_run.setEnabled(True)
        self.btn_dry.setEnabled(True)
        self.btn_run.setText("执行修复" if not high else f"执行修复（含 {len(high)} 项高风险）")

    def _selection_changed(self, _state: int) -> None:
        self._plan_revision += 1
        self._refresh_info()

    def _selected_params(self, ids: list[str]) -> dict[str, dict]:
        return {aid: dict(self._row_params[aid]) for aid in ids if aid in self._row_params}

    def _emit(self, dry: bool) -> None:
        ids = self.selected_ids()
        if not ids or self._running or self._receipt_only or getattr(self.state, "report_historical", False):
            return
        revision = self._plan_revision
        selected_params = self._selected_params(ids)
        if not dry:
            if not self._confirm(ids):
                return
            # The confirmation dialog may run a nested event loop while a new
            # report replaces the original action list or its parameters.
            if (
                self._running
                or getattr(self.state, "report_historical", False)
                or self._plan_revision != revision
                or self.selected_ids() != ids
                or self._selected_params(ids) != selected_params
            ):
                QMessageBox.information(self, t("repair.plan_changed_title"), t("repair.plan_changed"))
                return
        self.request_execute.emit(ids, dry, selected_params)

    def _confirm(self, ids: list[str]) -> bool:
        """二次确认：把将要做什么、备份到哪、怎么还原，一次讲清。"""
        settings = getattr(self.state, "settings", None)
        extra_high = settings.get_bool("extra_confirm_high_risk") if settings is not None else True
        return confirm_repair_actions(
            self,
            ids,
            backup_root=str(self.state.store.root),
            extra_confirm_high_risk=extra_high,
        )

    # ------------------------------------------------------------------ #
    def on_report(self, report) -> None:
        """体检后重建动作列表，默认勾选检测结果建议的动作。"""
        # Report-derived plans must not offer advanced persistent changes.
        self._rebuild([aid for aid in self.state.suggested_actions()
                       if aid not in ("mtu.optimize", "hosts.clean_bad_lines", "netbios.disable_public")
                       and aid not in PAUSED_SELECTION_IDS])

    def _rebuild(self, action_ids: list[str], params: dict[str, dict] | None = None,
                 *, receipt_only: bool = False) -> None:
        self._receipt_only = receipt_only
        self._plan_revision += 1
        self._row_params = {aid: dict(p) for aid, p in (params or {}).items()}
        while self.list_lay.count():
            item = self.list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rows.clear()
        self._empty_plan_hint = None

        if not action_ids:
            hint = QLabel(t("repair.nothing_to_fix"))
            hint.setStyleSheet(f"color:{T.TEXT_DIM};")
            hint.setWordWrap(True)
            self._empty_plan_hint = hint
            self.list_lay.addWidget(hint)
            self.list_lay.addStretch(1)
            self._refresh_info()
            return

        for aid in action_ids:
            row = ActionRow(action_meta_safe(aid))
            if self._receipt_only:
                row.set_selected(False)
                row.set_enabled_row(False)
                row.check.hide()
            row.check.stateChanged.connect(self._selection_changed)
            self._rows[aid] = row
            self.list_lay.addWidget(row)
        self.list_lay.addStretch(1)
        self._refresh_info()

    def show_actions(self, action_ids: list[str], params: dict[str, dict] | None = None) -> None:
        """供主窗口在用户点「一键修复」时按体检建议重建列表。"""
        self._rebuild(action_ids, params)

    def show_dns_flush_receipt(self) -> None:
        """Show the single independently confirmed action, never a new plan."""
        self._rebuild(["dns.flush_cache"], receipt_only=True)

    def set_previews(self, previews: list[ChangePreview]) -> None:
        """把引擎算出的 before/after 回填到对应行。preview.target 形如 "action_id:对象"。"""
        by_id = {p.target.split(":")[0]: p for p in previews}
        for aid, row in self._rows.items():
            p = by_id.get(aid)
            if p is not None:
                row.set_preview(p)

    def set_running(self, running: bool, label: str = "") -> None:
        if running != self._running:
            self._plan_revision += 1
        self._running = running
        self.btn_rescan.setEnabled(not running and getattr(self.state, "report_historical", False))
        self.btn_run.setEnabled(not running)
        self.btn_dry.setEnabled(not running)
        self.btn_select_none.setEnabled(not running)
        self.btn_select_safe.setEnabled(not running)
        for row in self._rows.values():
            row.set_enabled_row(not running and not self._receipt_only)
        self.progress.setVisible(running)
        if running:
            self.progress.setValue(0)
        self.phase_label.setText(label)
        if not running:
            self._refresh_info()

    def set_progress(self, done: int, total: int, text: str) -> None:
        if total > 0:
            self.progress.setValue(int(done * 100 / total))
        self.phase_label.setText(text)

    def update_result(self, action: ActionResult) -> None:
        row = self._rows.get(action.action_id)
        if row is not None:
            row.set_state(action)


__all__ = [
    "RepairPage",
    "ActionRow",
    "action_meta_safe",
    "confirm_repair_actions",
    "extract_best_mtu",
]
