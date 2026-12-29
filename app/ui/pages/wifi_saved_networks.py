"""Explicit manual review of saved Wi-Fi profiles; no profile access or changes."""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget
from shiboken6 import isValid

from app.ui.pages.wifi_manual_guide import _GuideText
from core.i18n import t


_WARNING_KEYS = ("scope", "identity_symptom", "identity_review", "identity_privacy",
                 "password", "managed", "disruption", "no_change")


class _SavedNetworksDialog(QDialog):
    """Navigation is separately chosen after reading the safety guidance."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.requested = False
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        self.scroll = scroll
        self.labels = []
        for key in _WARNING_KEYS:
            label = _GuideText()
            label.setObjectName("saved_wifi_" + key)
            self.labels.append(label)
            content_layout.addWidget(label)
        content_layout.addStretch()
        self.open_button = QPushButton()
        self.open_button.setObjectName("Ghost")
        self.open_button.setAutoDefault(False)
        self.open_button.clicked.connect(self._request)
        layout.addWidget(self.open_button)
        self.close_button = QPushButton()
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button)
        self.retranslate()
        self.resize(520, 365)
        self.close_button.setFocus()

    def _request(self) -> None:
        if (not self.isVisible() or not self.open_button.isVisible()
                or not self.open_button.isEnabled()
                or QApplication.activeModalWidget() is not self):
            return
        self.requested = True
        self.accept()

    def retranslate(self) -> None:
        self.setWindowTitle(t("wifi_saved.title"))
        self.scroll.setAccessibleName(t("wifi_saved.title"))
        for key, label in zip(_WARNING_KEYS, self.labels):
            label.setText(t("wifi_saved." + key))
        self.open_button.setText(t("wifi_saved.settings"))
        self.open_button.setAccessibleName(self.open_button.text())
        self.close_button.setText(t("btn.close"))


class WifiSavedNetworksButton(QPushButton):
    """The fixed Settings page can be requested only from the current dialog."""

    def __init__(self) -> None:
        super().__init__()
        self._dialog: _SavedNetworksDialog | None = None
        self._opening = False
        self._epoch = 0
        self.setObjectName("Ghost")
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self._view)
        self.retranslate()

    def _invalidate(self) -> None:
        self._epoch += 1
        dialog = self._dialog
        if dialog is not None and isValid(dialog):
            dialog.reject()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._invalidate()
        super().hideEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        if (event.type() == QEvent.Type.EnabledChange and hasattr(self, "_epoch")
                and not self.isEnabled()):
            self._invalidate()
        super().changeEvent(event)

    def _view(self) -> None:
        if (self._opening or self._dialog is not None or not self.isVisible()
                or not self.isEnabled() or QApplication.activeModalWidget() is not None):
            return
        self._opening = True
        self._epoch += 1
        epoch = self._epoch
        dialog = None
        try:
            dialog = _SavedNetworksDialog(self)
            self._dialog = dialog
            if (not isValid(self) or not isValid(dialog) or self._epoch != epoch
                    or not self.isVisible() or not self.isEnabled()):
                return
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            if (not isValid(self) or not isValid(dialog) or self._epoch != epoch
                    or self._dialog is not dialog or not self.isVisible()
                    or not self.isEnabled() or QApplication.activeModalWidget() is not None
                    or not accepted or not dialog.requested):
                return
            try:
                startfile = getattr(os, "startfile", None)
                if not callable(startfile):
                    raise NotImplementedError
                startfile("ms-settings:network-wifisettings")  # noqa: S606 - fixed OS page, explicit click
            except (OSError, NotImplementedError):
                QMessageBox.warning(self, t("err.open_failed"), t("wifi_saved.unavailable"))
        finally:
            if isValid(self):
                if self._dialog is dialog:
                    self._dialog = None
                self._opening = False
                if isValid(self) and self.isVisible() and self.isEnabled():
                    self.setFocus(Qt.FocusReason.OtherFocusReason)
            if dialog is not None and isValid(dialog):
                dialog.deleteLater()

    def retranslate(self) -> None:
        self.setText(t("wifi_saved.open"))
        self.setAccessibleName(self.text())
        self.setAccessibleDescription(t("wifi_saved.description"))
        if self._dialog is not None and isValid(self._dialog):
            self._dialog.retranslate()
