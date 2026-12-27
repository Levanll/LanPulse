"""Explicit comparison of two fixed local reported prefix precedence values."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.widgets import Panel
from core.i18n import t
from core.prefix_precedence import PrefixPrecedenceSnapshot, valid_result


def status_key(value: PrefixPrecedenceSnapshot | None) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def _status_text(key: str) -> str:
    return {
        "reading": lambda: t("prefix_precedence.reading"),
        "stopping": lambda: t("prefix_precedence.stopping"),
        "cancelled": lambda: t("prefix_precedence.cancelled"),
        "none": lambda: t("prefix_precedence.none"),
        "missing": lambda: t("prefix_precedence.missing"),
        "duplicate": lambda: t("prefix_precedence.duplicate"),
        "unknown": lambda: t("prefix_precedence.unknown"),
        "capped": lambda: t("prefix_precedence.capped"),
        "unavailable": lambda: t("prefix_precedence.unavailable"),
        "incompatible": lambda: t("prefix_precedence.incompatible"),
        "malformed": lambda: t("prefix_precedence.malformed"),
        "result": lambda: t("prefix_precedence.result"),
    }[key]()


def display_lines(value: PrefixPrecedenceSnapshot) -> list[str]:
    key = status_key(value)
    lines = [_status_text(key)]
    if key == "result":
        lines.extend((
            t("prefix_precedence.ipv4_value", precedence=value.ipv4_mapped),
            t("prefix_precedence.ipv6_value", precedence=value.ipv6_default),
            {
                "ipv4_mapped_higher": lambda: t("prefix_precedence.ipv4_higher"),
                "ipv6_default_higher": lambda: t("prefix_precedence.ipv6_higher"),
                "equal": lambda: t("prefix_precedence.equal"),
            }[value.relation](),
        ))
    lines.extend((
        t("prefix_precedence.scope"),
        t("prefix_precedence.selection_caution"),
        t("prefix_precedence.path_caution"),
        t("prefix_precedence.store_caution"),
        t("prefix_precedence.none_caution"),
        t("prefix_precedence.compatibility"),
        t("prefix_precedence.no_io"),
        t("prefix_precedence.stop_caution"),
    ))
    return lines


class PrefixPrecedencePanel(Panel):
    requested = Signal()
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._valid = False
        self._state = "idle"
        self._snapshot: PrefixPrecedenceSnapshot | None = None
        self._dialog = None
        self._render_epoch = 0
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.btn_read = QPushButton("")
        self.btn_stop = QPushButton("")
        self.btn_details = QPushButton("")
        self.btn_clear = QPushButton("")
        for control in (self.btn_read, self.btn_stop, self.btn_details, self.btn_clear):
            control.setObjectName("Ghost")
            control.setAutoDefault(False)
            self.body.addWidget(control)
        self.status = _GuideText()
        self.body.addWidget(self.status)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        if self._owner is None and self._dialog is None:
            self.requested.emit()

    def begin(self, owner: object) -> bool:
        if owner is None or self._owner is not None or self._dialog is not None:
            return False
        self._owner = owner
        self._valid = True
        self._snapshot = None
        self._state = "reading"
        self._render()
        return True

    def stop(self, owner: object) -> None:
        if owner is not None and owner is self._owner:
            self._valid = False
            self._state = "stopping"
            self._render()

    def finish(self, owner: object, result: PrefixPrecedenceSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = self._valid and result is not None
        self._owner = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else PrefixPrecedenceSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        # If called synchronously while a task is draining, invalidate its
        # result but retain ownership; only the actual finish releases it.
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"
        self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        snapshot = self._snapshot
        epoch = self._render_epoch
        dialog = QDialog(self)
        self._dialog = dialog
        try:
            dialog.setWindowTitle(t("prefix_precedence.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("prefix_precedence.details"))
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(8, 8, 8, 8)
            content_layout.setSpacing(8)
            for text in display_lines(snapshot):
                label = _GuideText()
                label.setText(text)
                content_layout.addWidget(label)
            content_layout.addStretch()
            scroll.setWidget(content)
            layout.addWidget(scroll, 1)
            close = QPushButton(t("btn.close"))
            close.setAutoDefault(False)
            close.clicked.connect(dialog.reject)
            layout.addWidget(close)
            dialog.resize(570, 460)
            if (self._owner is None and self._snapshot is snapshot and self._dialog is dialog
                    and self._render_epoch == epoch):
                dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()

    def _render(self) -> None:
        self._render_epoch += 1
        epoch = self._render_epoch
        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.reject()
            if self._render_epoch != epoch:
                return
        busy = self._owner is not None
        for control, enabled in (
            (self.btn_read, not busy),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and self._snapshot is not None),
            (self.btn_clear, not busy and self._state != "idle"),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        self.status.setText("" if key == "idle" else _status_text(key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("prefix_precedence.hint"))
        self.btn_read.setText(t("prefix_precedence.read"))
        self.btn_stop.setText(t("prefix_precedence.stop"))
        self.btn_details.setText(t("prefix_precedence.details"))
        self.btn_clear.setText(t("prefix_precedence.clear"))
        self._render()
