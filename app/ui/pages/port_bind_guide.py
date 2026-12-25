"""Manual bind-error reference. Never run, parse, or copy a command."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from app.ui.widgets import Panel
from core.i18n import t


# Exact documented, fixed display strings. No formatting or arbitrary input.
_COMMANDS = {
    ("ipv4", "tcp"): (
        "netsh interface ipv4 show excludedportrange protocol=tcp store=active",
        "netsh interface ipv4 show excludedportrange protocol=tcp store=persistent",
    ),
    ("ipv4", "udp"): (
        "netsh interface ipv4 show excludedportrange protocol=udp store=active",
        "netsh interface ipv4 show excludedportrange protocol=udp store=persistent",
    ),
    ("ipv6", "tcp"): (
        "netsh interface ipv6 show excludedportrange protocol=tcp store=active",
        "netsh interface ipv6 show excludedportrange protocol=tcp store=persistent",
    ),
    ("ipv6", "udp"): (
        "netsh interface ipv6 show excludedportrange protocol=udp store=active",
        "netsh interface ipv6 show excludedportrange protocol=udp store=persistent",
    ),
}


def commands_for(family: object, protocol: object) -> tuple[str, ...]:
    if type(family) is not str or type(protocol) is not str:
        return ()
    return _COMMANDS.get((family, protocol), ())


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


class _GuideDialog(QDialog):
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

        self.intro = _GuideText()
        self.intro_scope = _GuideText()
        self.intro_no_io = _GuideText()
        self.error13 = _GuideText()
        self.error13_limit = _GuideText()
        self.error48 = _GuideText()
        self.error48_limit = _GuideText()
        self.error49 = _GuideText()
        self.error49_limit = _GuideText()
        for key in ("intro", "intro_scope", "intro_no_io", "error13", "error13_limit", "error48", "error48_limit", "error49", "error49_limit"):
            content_layout.addWidget(getattr(self, key))

        self.family_label = _GuideText()
        self.family = self._selector()
        self.family_label.setBuddy(self.family)
        self.protocol_label = _GuideText()
        self.protocol = self._selector()
        self.protocol_label.setBuddy(self.protocol)
        for control in (self.family_label, self.family, self.protocol_label, self.protocol):
            content_layout.addWidget(control)

        self.required = _GuideText()
        self.active_label = _GuideText()
        self.active_command = _GuideText()
        self.persistent_label = _GuideText()
        self.persistent_command = _GuideText()
        for label in (self.required, self.active_label, self.active_command,
                      self.persistent_label, self.persistent_command):
            content_layout.addWidget(label)

        self.dynamic = _GuideText()
        self.dynamic_limit = _GuideText()
        self.interpretation = _GuideText()
        self.interpretation_limit = _GuideText()
        self.failure = _GuideText()
        self.failure_consult = _GuideText()
        self.caution = _GuideText()
        self.caution_limit = _GuideText()
        self.caution_protect = _GuideText()
        for key in ("dynamic", "dynamic_limit", "interpretation", "interpretation_limit", "failure", "failure_consult", "caution", "caution_limit", "caution_protect"):
            content_layout.addWidget(getattr(self, key))
        content_layout.addStretch()
        self.close_button = QPushButton()
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button)

        self._refreshing = False
        self.family.currentIndexChanged.connect(self._render_commands)
        self.protocol.currentIndexChanged.connect(self._render_commands)
        for combo in (self.family, self.protocol):
            combo.model().dataChanged.connect(self._on_model_changed)
        self.retranslate()
        self.resize(570, 460)
        self.family.setFocus()

    @staticmethod
    def _selector() -> QComboBox:
        combo = QComboBox()
        combo.setEditable(False)
        combo.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    @staticmethod
    def _populate(combo: QComboBox, placeholder: str,
                  options: tuple[tuple[str, str], ...]) -> None:
        # Locale updates restore only a currently valid explicit selection.
        previous = _GuideDialog._selected(combo, tuple(key for _, key in options))
        blocker = QSignalBlocker(combo)
        try:
            combo.clear()
            combo.addItem(placeholder, None)
            for title, key in options:
                combo.addItem(title, key)
            selected = next((i for i, (_, key) in enumerate(options, 1)
                             if type(previous) is str and previous == key), 0)
            combo.setCurrentIndex(selected)
        finally:
            blocker.unblock()

    @staticmethod
    def _selected(combo: QComboBox, keys: tuple[str, ...]) -> str | None:
        index, data = combo.currentIndex(), combo.currentData()
        if 1 <= index <= len(keys) and type(data) is str and data == keys[index - 1]:
            return data
        return None

    def _on_model_changed(self, *_args) -> None:
        self._render_commands()

    def _render_commands(self, _index: int = -1) -> None:
        if self._refreshing:
            return
        commands = commands_for(self._selected(self.family, ("ipv4", "ipv6")),
                                self._selected(self.protocol, ("tcp", "udp")))
        self.active_command.setText(commands[0] if commands else "")
        self.persistent_command.setText(commands[1] if commands else "")
        self.required.setVisible(not commands)
        for label in (self.active_label, self.active_command, self.persistent_label,
                      self.persistent_command):
            label.setVisible(bool(commands))

    def retranslate(self) -> None:
        self.setWindowTitle(t("port_bind_guide.title"))
        self.scroll.setAccessibleName(t("port_bind_guide.title"))
        for key in ("intro", "intro_scope", "intro_no_io", "error13", "error13_limit",
                    "error48", "error48_limit", "error49", "error49_limit", "family_label",
                    "protocol_label", "required", "active_label", "persistent_label",
                    "dynamic", "dynamic_limit", "interpretation", "interpretation_limit",
                    "failure", "failure_consult", "caution", "caution_limit", "caution_protect"):
            getattr(self, key).setText(t("port_bind_guide." + key))
        self.family.setAccessibleName(t("port_bind_guide.family_label"))
        self.protocol.setAccessibleName(t("port_bind_guide.protocol_label"))
        self.active_command.setAccessibleName(t("port_bind_guide.active_label"))
        self.persistent_command.setAccessibleName(t("port_bind_guide.persistent_label"))
        self._refreshing = True
        try:
            self._populate(self.family, t("port_bind_guide.select_family"),
                           (("IPv4", "ipv4"), ("IPv6", "ipv6")))
            self._populate(self.protocol, t("port_bind_guide.select_protocol"),
                           (("TCP", "tcp"), ("UDP", "udp")))
        finally:
            self._refreshing = False
        self.close_button.setText(t("btn.close"))
        self._render_commands()


class PortBindGuidePanel(Panel):
    """Unconditional manual reference, independent of the observation panels."""

    def __init__(self) -> None:
        super().__init__()
        self._dialog: _GuideDialog | None = None
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.btn_guide = QPushButton()
        self.btn_guide.setObjectName("Ghost")
        self.btn_guide.setAutoDefault(False)
        self.body.addWidget(self.btn_guide)
        self.btn_guide.clicked.connect(self._view)
        self.retranslate()

    def _view(self) -> None:
        if self._dialog is not None:
            return
        dialog = _GuideDialog(self)
        self._dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()

    def retranslate(self) -> None:
        self.hint.setText(t("port_bind_guide.hint"))
        self.btn_guide.setText(t("port_bind_guide.open"))
        if self._dialog is not None:
            self._dialog.retranslate()
