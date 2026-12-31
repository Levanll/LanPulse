"""Static network-printer manual guidance; no print or network access."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.ui.pages.wifi_manual_guide import _GuideText
from core.i18n import t

_GUIDE_KEYS = tuple("lan_route.printer_" + key for key in (
    "symptoms", "owner", "path", "queue", "boundary", "safety",
))


class _PrinterGuideDialog(QDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 8, 8, 8)
        content_layout.setSpacing(8)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll, 1)
        self.labels = {}
        for key in _GUIDE_KEYS:
            label = _GuideText()
            label.setObjectName(key.replace(".", "_"))
            self.labels[key] = label
            content_layout.addWidget(label)
        content_layout.addStretch()
        self.close_button = QPushButton()
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button)
        self.retranslate()
        self.resize(570, 460)
        self.scroll.setFocus()

    def retranslate(self) -> None:
        self.setWindowTitle(t("lan_route.printer_title"))
        self.scroll.setAccessibleName(t("lan_route.printer_title"))
        for key, label in self.labels.items():
            label.setText(t(key))
        self.close_button.setText(t("btn.close"))


class PrinterManualGuideButton(QPushButton):
    """Open only local static guidance, independent of route evidence."""

    def __init__(self) -> None:
        super().__init__()
        self._dialog: _PrinterGuideDialog | None = None
        self.setObjectName("Ghost")
        # This short entry needs only its native style size hint, not the
        # full width of an unbounded scenario panel. Never clip or elide it.
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self._view)
        self.retranslate()

    def _view(self) -> None:
        if self._dialog is not None:
            return
        dialog = _PrinterGuideDialog(self)
        self._dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()
            if self.isVisible() and self.isEnabled():
                self.setFocus(Qt.FocusReason.OtherFocusReason)

    def retranslate(self) -> None:
        self.setText(t("lan_route.printer_open"))
        self.setAccessibleName(self.text())
        self.setAccessibleDescription(t("lan_route.printer_description"))
        if self._dialog is not None:
            self._dialog.retranslate()
