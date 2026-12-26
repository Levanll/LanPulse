"""Explicit, local, exact DNS cache-entry status observation."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.widgets import Panel
from core.i18n import t
from core.dns_cache_observation import (
    DnsCacheSnapshot, display_lines, normalize_cache_entry, status_key, valid_result,
)


class _CacheEntryInput(QPlainTextEdit):
    """Reject the entire invalid paste; never accept a valid prefix."""
    paste_rejected = Signal()

    def __init__(self) -> None:
        super().__init__()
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
        text = source.text() if source.hasText() else ""
        if normalize_cache_entry(text) is not None:
            self.setPlainText(text)
        else:
            self.clear()
            self.paste_rejected.emit()


class DnsCachePanel(Panel):
    requested = Signal(str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._entry = None
        self._valid = False
        self._state = "idle"
        self._snapshot: DnsCacheSnapshot | None = None
        self._dialog = None
        self._invalid_paste = False
        self._render_epoch = 0
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.hint_entry = _GuideText()
        self.body.addWidget(self.hint_entry)
        self.entry_input = _CacheEntryInput()
        self.body.addWidget(self.entry_input)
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
        self.entry_input.textChanged.connect(self._on_input_changed)
        self.entry_input.paste_rejected.connect(self._on_paste_rejected)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        text = self.entry_input.toPlainText()
        if (self._owner is None and self._dialog is None and not self._invalid_paste
                and normalize_cache_entry(text) is not None):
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

    def begin(self, owner: object, entry: str) -> bool:
        if (owner is None or self._owner is not None or self._dialog is not None
                or self._invalid_paste or normalize_cache_entry(entry) is None or entry != self.entry_input.toPlainText()):
            return False
        self._owner = owner
        self._entry = entry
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

    def finish(self, owner: object, result: DnsCacheSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and not self._invalid_paste and self._entry == self.entry_input.toPlainText()
                    and result is not None)
        self._owner = self._entry = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else DnsCacheSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        self._invalidate()
        self._invalid_paste = False
        # Do not suppress input signals; synchronous callbacks can edit or
        # reenter. Do not resurrect a previously valid result.
        self.entry_input.clear()
        self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        snapshot = self._snapshot
        epoch = self._render_epoch
        dialog = QDialog(self)
        self._dialog = dialog
        try:
            dialog.setWindowTitle(t("dns_cache.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("dns_cache.details"))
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
        text = self.entry_input.toPlainText()
        valid = not self._invalid_paste and normalize_cache_entry(text) is not None
        for control, enabled in (
            (self.entry_input, not busy), (self.btn_read, not busy and valid),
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
        self.status.setText("" if key == "idle" else t("dns_cache." + key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        # Only presentation text; a genuine synchronous input change must
        # still traverse textChanged and invalidate results, even an ABA.
        self.hint.setText(t("dns_cache.hint"))
        self.hint_entry.setText(t("dns_cache.hint_entry"))
        self.entry_input.setAccessibleName(t("dns_cache.input"))
        self.entry_input.setPlaceholderText(t("dns_cache.input"))
        self.btn_read.setText(t("dns_cache.read"))
        self.btn_stop.setText(t("dns_cache.stop"))
        self.btn_details.setText(t("dns_cache.details"))
        self.btn_clear.setText(t("dns_cache.clear"))
        self._render()
