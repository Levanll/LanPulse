"""Static manual Wi-Fi visibility checklist; no system or network access."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.i18n import t


_GUIDE_KEYS = (
    "scope",
    "scope_control",
    "scope_manual",
    "no_read",
    "no_change",
    "no_disrupt",
    "physical",
    "physical_detail",
    "physical_variation",
    "wifi",
    "wifi_control",
    "airplane",
    "airplane_remember",
    "airplane_limit",
    "compare",
    "compare_expected",
    "compare_limit",
    "compare_scope",
    "compare_cause",
    "band",
    "band_docs",
    "band_example",
    "band_limit",
    "band_protect",
    "managed",
    "managed_admin",
    "managed_limit",
    "managed_bypass",
    "next",
    "next_vendor",
    "next_limit",
    "next_radio",
    "next_limit2",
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


class _WifiGuideDialog(QDialog):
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
            label.setObjectName("wifi_guide_" + key)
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
        self.setWindowTitle(t("wifi_manual.title"))
        self.scroll.setAccessibleName(t("wifi_manual.title"))
        for key, label in self.labels.items():
            label.setText(t("wifi_manual." + key))
        self.close_button.setText(t("btn.close"))


class WifiManualGuideButton(QPushButton):
    """Manual entry independent of any existing Wi-Fi evidence or request."""

    def __init__(self) -> None:
        super().__init__()
        self._dialog: _WifiGuideDialog | None = None
        self.setObjectName("Ghost")
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self._view)
        self.retranslate()

    def _view(self) -> None:
        if self._dialog is not None:
            return
        dialog = _WifiGuideDialog(self)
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
        self.setText(t("wifi_manual.open"))
        self.setAccessibleName(self.text())
        self.setAccessibleDescription(t("wifi_manual.description"))
        if self._dialog is not None:
            self._dialog.retranslate()
