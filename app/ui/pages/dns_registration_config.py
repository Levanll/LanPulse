"""Explicit, local DNS registration settings observation."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from app.ui.widgets import Panel
from core.i18n import t
from core.dns_registration_config import (
    DnsRegistrationSnapshot, display_lines, normalize_index, status_key, valid_result,
)


class _GuideBaseLabel(QLabel):
    """Keep full wrapped guidance visible at the assigned width.

    Measure the assigned width.
    """

    def __init__(self) -> None:
        super().__init__("")
        self._height_update = QTimer(self)
        self._height_update.setSingleShot(True)
        self._height_update.timeout.connect(self._fit_text_height)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _fit_text_height(self) -> None:
        # The scroll content can be wider than the bounded, left-aligned
        # panel. Use the label's actual width, not the outer layout's hint.
        if self.width() > 0:
            required = self.heightForWidth(self.width())
            if required > 0 and self.minimumHeight() != required:
                self.setMinimumHeight(required)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._height_update.start(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            # Defer geometry changes outside resizeEvent; the owned timer
            # coalesces changes and is destroyed with the label.
            self._height_update.start(0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._height_update.start(0)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if (event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange)
                and hasattr(self, "_height_update")):
            self._height_update.start(0)


class _GuideText(_GuideBaseLabel):
    """Measure guide text without retaining the previous owned minimum."""

    def __init__(self) -> None:
        self._fit_revision = 0
        self._last_fit = None
        self._owned_minimum = 0
        super().__init__()

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit_revision += 1
        super().changeEvent(event)

    def _fit_text_height(self) -> None:
        width = self.width()
        previous = self.minimumHeight()
        if width <= 0 or previous != self._owned_minimum:
            return
        signature = (width, self.text(), self._fit_revision)
        if self._last_fit == signature:
            return
        # QLabel::heightForWidth expands its result to minimumSize().
        # Drop only our own old height synchronously; no event processing
        # occurs between clearing it, measuring, and setting the new height.
        required = -1
        try:
            if previous:
                self.setMinimumHeight(0)
                # Invalidate QLabel's cached size/minimum hints as well;
                # setting the same wrap flag keeps text/layout semantics.
                self.setWordWrap(self.wordWrap())
            required = self.heightForWidth(width)
        finally:
            self.setMinimumHeight(required if required > 0 else previous)
        if required > 0:
            self._owned_minimum = required
            self._last_fit = signature


class _IndexInput(QPlainTextEdit):
    """Reject the entire invalid paste; never accept a valid prefix."""
    paste_rejected = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(hint.width(), 2 * self.fontMetrics().lineSpacing() + 2 * self.frameWidth() + 12)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        text = source.text() if source.hasText() else ""
        if normalize_index(text) is not None:
            self.setPlainText(text)
        else:
            self.clear()
            self.paste_rejected.emit()


class DnsRegistrationPanel(Panel):
    requested = Signal(str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._index = None
        self._valid = False
        self._state = "idle"
        self._snapshot: DnsRegistrationSnapshot | None = None
        self._dialog = None
        self._invalid_paste = False
        self._render_epoch = 0
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.hint_index = _GuideText()
        self.body.addWidget(self.hint_index)
        self.index_input = _IndexInput()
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
        self.index_input.textChanged.connect(self._on_input_changed)
        self.index_input.paste_rejected.connect(self._on_paste_rejected)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        text = self.index_input.toPlainText()
        if (self._owner is None and self._dialog is None and not self._invalid_paste
                and normalize_index(text) is not None):
            self.requested.emit(text)

    def _invalidate(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"

    def _on_input_changed(self, *_args) -> None:
        self._invalid_paste = False
        self._invalidate()
        self._render()

    def _on_paste_rejected(self) -> None:
        self._invalid_paste = True
        self._invalidate()
        self._render()

    def begin(self, owner: object, index: str) -> bool:
        if (owner is None or self._owner is not None or self._dialog is not None
                or self._invalid_paste or normalize_index(index) is None or index != self.index_input.toPlainText()):
            return False
        self._owner = owner
        self._index = index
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

    def finish(self, owner: object, result: DnsRegistrationSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and not self._invalid_paste and self._index == self.index_input.toPlainText()
                    and result is not None)
        self._owner = self._index = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else DnsRegistrationSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        self._invalidate()
        self._invalid_paste = False
        # Do not suppress input signals; synchronous callbacks can edit or
        # reenter. Do not resurrect a previously valid result.
        self.index_input.clear()
        self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        snapshot = self._snapshot
        epoch = self._render_epoch
        dialog = QDialog(self)
        self._dialog = dialog
        try:
            dialog.setWindowTitle(t("dns_reg.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("dns_reg.details"))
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
        text = self.index_input.toPlainText()
        valid = not self._invalid_paste and normalize_index(text) is not None
        for control, enabled in (
            (self.index_input, not busy), (self.btn_read, not busy and valid),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and self._snapshot is not None),
            (self.btn_clear, not busy and (bool(text) or self._invalid_paste or self._state != "idle")),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if key == "idle" and (text or self._invalid_paste) and not valid:
            key = "invalid"
        self.status.setText("" if key == "idle" else t("dns_reg." + key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        # Only presentation text; a genuine synchronous input change must
        # still traverse textChanged and invalidate results, even an ABA.
        self.hint.setText(t("dns_reg.hint"))
        self.hint_index.setText(t("dns_reg.hint_index"))
        self.index_input.setAccessibleName(t("dns_reg.input"))
        self.index_input.setPlaceholderText(t("dns_reg.input"))
        self.btn_read.setText(t("dns_reg.read"))
        self.btn_stop.setText(t("dns_reg.stop"))
        self.btn_details.setText(t("dns_reg.details"))
        self.btn_clear.setText(t("dns_reg.clear"))
        self._render()
