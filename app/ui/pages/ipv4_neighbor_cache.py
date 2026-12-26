"""Explicit, local IPv4 neighbor-cache status for a private address and interface."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.widgets import Panel
from core.i18n import t
from core.ipv4_neighbor_cache import (
    IPv4NeighborSnapshot, normalize_index, normalize_private_ipv4, valid_result,
)


def status_key(value: IPv4NeighborSnapshot | None) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def _status_text(key: str) -> str:
    return {
        "reading": lambda: t("ipv4_neighbor.reading"),
        "stopping": lambda: t("ipv4_neighbor.stopping"),
        "cancelled": lambda: t("ipv4_neighbor.cancelled"),
        "invalid": lambda: t("ipv4_neighbor.invalid"),
        "none": lambda: t("ipv4_neighbor.none"),
        "multiple": lambda: t("ipv4_neighbor.multiple"),
        "unavailable": lambda: t("ipv4_neighbor.unavailable"),
        "malformed": lambda: t("ipv4_neighbor.malformed"),
        "result": lambda: t("ipv4_neighbor.result"),
    }[key]()


def display_lines(value: IPv4NeighborSnapshot) -> list[str]:
    key = status_key(value)
    lines = [_status_text(key)]
    if key == "result":
        lines.append({
            "unreachable": lambda: t("ipv4_neighbor.state_unreachable"),
            "incomplete": lambda: t("ipv4_neighbor.state_incomplete"),
            "probe": lambda: t("ipv4_neighbor.state_probe"),
            "delay": lambda: t("ipv4_neighbor.state_delay"),
            "stale": lambda: t("ipv4_neighbor.state_stale"),
            "reachable": lambda: t("ipv4_neighbor.state_reachable"),
            "permanent": lambda: t("ipv4_neighbor.state_permanent"),
            "unknown": lambda: t("ipv4_neighbor.state_unknown"),
        }[value.neighbor_state]())
    lines.extend((
        t("ipv4_neighbor.scope"),
        t("ipv4_neighbor.status_caution"),
        t("ipv4_neighbor.none_caution"),
        t("ipv4_neighbor.index_caution"),
        t("ipv4_neighbor.path_caution"),
        t("ipv4_neighbor.no_io"),
        t("ipv4_neighbor.audit"),
        t("ipv4_neighbor.stop_caution"),
    ))
    return lines


class _ExactInput(QPlainTextEdit):
    """Reject the entire invalid paste; never accept a valid prefix."""
    paste_rejected = Signal()
    paste_finished = Signal()

    def __init__(self, validate) -> None:
        super().__init__()
        self._validate = validate
        self._in_paste = False
        self.setTabChangesFocus(True)
        self.setUndoRedoEnabled(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(hint.width(), 2 * self.fontMetrics().lineSpacing() + 2 * self.frameWidth() + 12)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if self._in_paste:
            return
        self._in_paste = True
        try:
            text = source.text() if source.hasText() else ""
            if self._validate(text) is not None:
                self.setPlainText(text)
            else:
                self.clear()
                self.paste_rejected.emit()
        finally:
            self._in_paste = False
            self.paste_finished.emit()


class IPv4NeighborPanel(Panel):
    requested = Signal(str, str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._entry = self._index = None
        self._valid = False
        self._state = "idle"
        self._snapshot: IPv4NeighborSnapshot | None = None
        self._dialog = None
        self._invalid_target_paste = self._invalid_index_paste = False
        self._render_epoch = 0
        self._clearing = False
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.hint_entry = _GuideText()
        self.body.addWidget(self.hint_entry)
        self.entry_input = _ExactInput(normalize_private_ipv4)
        self.body.addWidget(self.entry_input)
        self.hint_index = _GuideText()
        self.body.addWidget(self.hint_index)
        self.index_input = _ExactInput(normalize_index)
        self.body.addWidget(self.index_input)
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
        self.entry_input.textChanged.connect(lambda: self._on_input_changed("target"))
        self.index_input.textChanged.connect(lambda: self._on_input_changed("index"))
        self.entry_input.paste_rejected.connect(lambda: self._on_paste_rejected("target"))
        self.index_input.paste_rejected.connect(lambda: self._on_paste_rejected("index"))
        self.entry_input.paste_finished.connect(self._render)
        self.index_input.paste_finished.connect(self._render)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        target, index = self.entry_input.toPlainText(), self.index_input.toPlainText()
        if self._owner is None and self._dialog is None and self._valid_inputs(target, index):
            self.requested.emit(target, index)

    def _valid_inputs(self, target: str, index: str) -> bool:
        return (not self._clearing and not self.entry_input._in_paste and not self.index_input._in_paste
                and not self._invalid_target_paste and not self._invalid_index_paste
                and normalize_private_ipv4(target) is not None and normalize_index(index) is not None)

    def _invalidate(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"

    def _on_input_changed(self, field: str) -> None:
        if field == "target":
            self._invalid_target_paste = False
        else:
            self._invalid_index_paste = False
        self._invalidate()
        self._render()

    def _on_paste_rejected(self, field: str) -> None:
        if field == "target":
            self._invalid_target_paste = True
        else:
            self._invalid_index_paste = True
        self._invalidate()
        self._render()

    def begin(self, owner: object, entry: str, index: str) -> bool:
        if (owner is None or self._owner is not None or self._dialog is not None
                or not self._valid_inputs(entry, index) or entry != self.entry_input.toPlainText()
                or index != self.index_input.toPlainText()):
            return False
        self._owner = owner
        self._entry, self._index = entry, index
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

    def finish(self, owner: object, result: IPv4NeighborSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._valid_inputs(self._entry, self._index)
                    and self._entry == self.entry_input.toPlainText() and self._index == self.index_input.toPlainText()
                    and result is not None)
        self._owner = self._entry = self._index = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else IPv4NeighborSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        self._invalidate()
        if self._clearing:
            return
        self._clearing = True
        try:
            self._invalid_target_paste = self._invalid_index_paste = False
            # No admission while either input is being cleared, including reentry.
            self.entry_input.clear()
            self.index_input.clear()
        finally:
            self._clearing = False
            self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        snapshot = self._snapshot
        epoch = self._render_epoch
        dialog = QDialog(self)
        self._dialog = dialog
        try:
            dialog.setWindowTitle(t("ipv4_neighbor.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("ipv4_neighbor.details"))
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
            # An edit or presentation change during construction must not open stale details.
            if (self._owner is None and self._snapshot is snapshot and self._dialog is dialog
                    and self._render_epoch == epoch):
                dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()

    def _render(self) -> None:
        # A synchronous UI callback can change text and recursively render.
        # A superseded rendering must not overwrite the fresh control state.
        self._render_epoch += 1
        epoch = self._render_epoch
        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.reject()
            if self._render_epoch != epoch:
                return
        busy = self._owner is not None
        target, index = self.entry_input.toPlainText(), self.index_input.toPlainText()
        valid = self._valid_inputs(target, index)
        for control, enabled in (
            (self.entry_input, not busy), (self.index_input, not busy), (self.btn_read, not busy and valid),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and self._snapshot is not None),
            (self.btn_clear, not busy and (bool(target) or bool(index) or self._invalid_target_paste or self._invalid_index_paste or self._state != "idle")),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if key == "idle" and (target or index or self._invalid_target_paste or self._invalid_index_paste) and not valid:
            key = "invalid"
        self.status.setText("" if key == "idle" else _status_text(key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        # Only presentation text; a genuine synchronous input change must
        # still traverse textChanged and invalidate results, even an ABA.
        self.hint.setText(t("ipv4_neighbor.hint"))
        self.hint_entry.setText(t("ipv4_neighbor.hint_entry"))
        self.entry_input.setAccessibleName(t("ipv4_neighbor.input"))
        self.entry_input.setPlaceholderText(t("ipv4_neighbor.input"))
        self.hint_index.setText(t("ipv4_neighbor.hint_index"))
        self.index_input.setAccessibleName(t("ipv4_neighbor.index_input"))
        self.index_input.setPlaceholderText(t("ipv4_neighbor.index_input"))
        self.btn_read.setText(t("ipv4_neighbor.read"))
        self.btn_stop.setText(t("ipv4_neighbor.stop"))
        self.btn_details.setText(t("ipv4_neighbor.details"))
        self.btn_clear.setText(t("ipv4_neighbor.clear"))
        self._render()
