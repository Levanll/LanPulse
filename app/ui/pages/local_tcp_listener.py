"""Explicit local TCP listener observation panel; all values session-only."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout

from app.ui.widgets import Panel
from core.i18n import t
from core.local_tcp_listener import ListenerSnapshot, display_lines, normalize_port, status_key, valid_result


class _PortInput(QPlainTextEdit):
    """Preserve invalid multiline input; never truncate or sanitize a paste."""
    def __init__(self) -> None:
        super().__init__()
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(hint.width(), 2 * self.fontMetrics().lineSpacing() + 2 * self.frameWidth() + 12)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        # Replace the entire field only with a canonical port. An invalid
        # paste must not leave an old accepted port or insert a valid prefix.
        text = source.text() if source.hasText() else ""
        self.setPlainText(text if normalize_port(text) is not None else "")


class _WrappedLabel(QLabel):
    """Measure the actual assigned width of the viewport-bounded panel."""
    def __init__(self) -> None:
        super().__init__("")
        self._height_update = QTimer(self)
        self._height_update.setSingleShot(True)
        self._height_update.timeout.connect(self._fit)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def _fit(self) -> None:
        if self.width() > 0:
            required = self.heightForWidth(self.width())
            if required > 0 and required != self.minimumHeight():
                self.setMinimumHeight(required)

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
        if (event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange)
                and hasattr(self, "_height_update")):
            self._height_update.start(0)


class LocalListenerPanel(Panel):
    requested = Signal(str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._port = None
        self._valid = False
        self._state = "idle"
        self._snapshot: ListenerSnapshot | None = None
        self._dialog = None
        self.hint = _WrappedLabel()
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
        self.status = _WrappedLabel()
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

    def finish(self, owner: object, result: ListenerSnapshot | None) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._port == self.port_input.toPlainText()
                    and result is not None)
        self._owner = self._port = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else ListenerSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        self._render()

    def clear(self) -> None:
        self._snapshot = None
        self._valid = False
        self.port_input.clear()
        self._state = "idle" if self._owner is None else "stopping"
        self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("local_listener.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("local_listener.details"))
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
        if self._dialog is not None:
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
        self.status.setText("" if key == "idle" else t("local_listener." + key))
        self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("local_listener.hint"))
        self.port_input.setAccessibleName(t("local_listener.input"))
        self.port_input.setPlaceholderText(t("local_listener.input"))
        self.btn_read.setText(t("local_listener.read"))
        self.btn_stop.setText(t("local_listener.stop"))
        self.btn_details.setText(t("local_listener.details"))
        self.btn_clear.setText(t("local_listener.clear"))
        self._render()
