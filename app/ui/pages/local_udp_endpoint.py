"""Explicit local UDP endpoint observation panel; all values session-only."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout

from app.ui.widgets import Panel
from core.i18n import t
from core.local_udp_endpoint import UdpEndpointSnapshot, display_lines, normalize_port, status_key, valid_result
from app.ui.pages.local_tcp_listener import _PortInput


class _UdpBaseLabel(QLabel):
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


class _UdpResultLabel(_UdpBaseLabel):
    """Measure UDP text without retaining the previous owned minimum."""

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


class LocalUdpEndpointPanel(Panel):
    requested = Signal(str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._port = None
        self._valid = False
        self._state = "idle"
        self._snapshot: UdpEndpointSnapshot | None = None
        self._dialog = None
        self.hint = _UdpResultLabel()
        self.body.addWidget(self.hint)
        self.port_input = _PortInput()
        self.body.addWidget(self.port_input)
        self.btn_read = QPushButton("")
        self.btn_stop = QPushButton("")
        self.btn_details = QPushButton("")
        self.btn_clear = QPushButton("")
        for control in (self.btn_read, self.btn_stop, self.btn_details, self.btn_clear):
            control.setObjectName("Ghost")
            control.setAutoDefault(False)
            self.body.addWidget(control)
        self.status = _UdpResultLabel()
        self.body.addWidget(self.status)
        self.port_input.textChanged.connect(self._on_input_changed)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        text = self.port_input.toPlainText()
        if self._owner is None and normalize_port(text) is not None:
            self.requested.emit(text)

    def _on_input_changed(self) -> None:
        self._snapshot = None
        self._valid = False  # sticky until a new read, including A -> B -> A
        if self._owner is None:
            self._state = "idle"
        else:
            self._state = "stopping"
        self._render()

    def begin(self, owner: object, port: str) -> bool:
        if (owner is None or self._owner is not None or normalize_port(port) is None
                or port != self.port_input.toPlainText()):
            return False
        self._owner = owner
        self._port = port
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

    def finish(self, owner: object, result: UdpEndpointSnapshot | None) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._port == self.port_input.toPlainText()
                    and result is not None)
        self._owner = self._port = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else UdpEndpointSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        self._render()

    def clear(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"
        # textChanged owns rendering when a nonempty field is cleared.
        # Do not overwrite a new owner/result after synchronous reentry.
        if self.port_input.toPlainText():
            self.port_input.clear()
        else:
            self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("local_udp.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("local_udp.details"))
        details.setPlainText("\n".join(display_lines(self._snapshot)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()

    def _render(self) -> None:
        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.reject()
        busy = self._owner is not None
        text = self.port_input.toPlainText()
        valid = normalize_port(text) is not None
        self.port_input.setEnabled(not busy)
        self.btn_read.setEnabled(not busy and valid)
        self.btn_stop.setEnabled(busy and self._state == "reading")
        self.btn_details.setEnabled(not busy and self._snapshot is not None)
        self.btn_clear.setEnabled(not busy and (bool(text) or self._state != "idle"))
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if key == "idle" and text and not valid:
            key = "invalid"
        self.status.setText("" if key == "idle" else t("local_udp." + key))
        self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("local_udp.hint"))
        self.port_input.setAccessibleName(t("local_udp.input"))
        self.port_input.setPlaceholderText(t("local_udp.input"))
        self.btn_read.setText(t("local_udp.read"))
        self.btn_stop.setText(t("local_udp.stop"))
        self.btn_details.setText(t("local_udp.details"))
        self.btn_clear.setText(t("local_udp.clear"))
        self._render()
