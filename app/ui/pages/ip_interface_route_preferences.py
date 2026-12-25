"""One explicitly selected IP interface route-preference observation."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from app.ui.widgets import Panel
from core.i18n import t
from core.ip_interface_route_preferences import (
    RoutePreferenceSnapshot, display_lines, normalize_family, normalize_index, status_key, valid_result,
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
    """Never accept a valid prefix of invalid or multiline pasted input."""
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
        self.setPlainText(text if normalize_index(text) is not None else "")


class RoutePreferencePanel(Panel):
    requested = Signal(str, str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._index = self._family = None
        self._valid = False
        self._state = "idle"
        self._snapshot: RoutePreferenceSnapshot | None = None
        self._dialog = None
        self._placeholder = t("route_pref.select_family")
        self._placeholder_update = None
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.hint_index = _GuideText()
        self.body.addWidget(self.hint_index)
        self.family = QComboBox()
        self.family.setEditable(False)
        self.family.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.family.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.family.setMinimumContentsLength(8)
        self.family.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.family.addItem(self._placeholder, None)
        self.family.addItem("IPv4", "ipv4")
        self.family.addItem("IPv6", "ipv6")
        self._family_model = self.family.model()
        self.body.addWidget(self.family)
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
        self.family.currentIndexChanged.connect(self._on_input_changed)
        self._family_model.dataChanged.connect(self._on_family_data_changed)
        self._family_model.rowsInserted.connect(self._on_input_changed)
        self._family_model.rowsRemoved.connect(self._on_input_changed)
        self._family_model.rowsMoved.connect(self._on_input_changed)
        self._family_model.layoutChanged.connect(self._on_input_changed)
        self._family_model.modelReset.connect(self._on_input_changed)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _family_model_valid(self) -> bool:
        return (self.family.model() is self._family_model and self.family.count() == 3
                and self.family.itemText(0) == self._placeholder and self.family.itemData(0) is None
                and self.family.itemText(1) == "IPv4" and normalize_family(self.family.itemData(1)) == "ipv4"
                and self.family.itemText(2) == "IPv6" and normalize_family(self.family.itemData(2)) == "ipv6")

    def selected_family(self) -> str | None:
        i, value = self.family.currentIndex(), self.family.currentData()
        if self._family_model_valid() and i in (1, 2) and normalize_family(value) == ("ipv4", "ipv6")[i-1]:
            return value
        return None

    def _on_family_data_changed(self, first, last, roles) -> None:
        # Only the exact own localized display/edit update at the unset row
        # is exempt. Never suppress input edits, selection changes, other
        # role updates or model changes during a synchronous callback.
        if (self._placeholder_update == self._placeholder and self._placeholder_update is not None
                and self._family_model_valid() and first.isValid() and last.isValid()
                and first.model() is self._family_model and last.model() is self._family_model
                and not first.parent().isValid() and not last.parent().isValid()
                and first.row() == last.row() == 0 and first.column() == last.column() == 0
                and roles and set(roles) <= {Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole}):
            return
        self._on_input_changed()

    def _request(self) -> None:
        text, family = self.index_input.toPlainText(), self.selected_family()
        if self._owner is None and normalize_index(text) is not None and family is not None:
            self.requested.emit(text, family)

    def _on_input_changed(self, *_args) -> None:
        self._snapshot = None
        self._valid = False  # Sticky across A -> B -> A, including the family.
        self._state = "idle" if self._owner is None else "stopping"
        self._render()

    def begin(self, owner: object, index: str, family: str) -> bool:
        if (owner is None or self._owner is not None or normalize_index(index) is None
                or normalize_family(family) is None or index != self.index_input.toPlainText()
                or family != self.selected_family()):
            return False
        self._owner = owner
        self._index, self._family = index, family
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

    def finish(self, owner: object, result: RoutePreferenceSnapshot | None) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._index == self.index_input.toPlainText()
                    and self._family == self.selected_family() and result is not None)
        self._owner = self._index = self._family = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else RoutePreferenceSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        self._render()

    def clear(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"
        # Reset both controls before rendering; a dialog reject can reenter.
        with QSignalBlocker(self.index_input), QSignalBlocker(self.family):
            self.index_input.clear()
            self.family.setCurrentIndex(0)
        self._render()

    def _view(self) -> None:
        if self._owner is not None or self._dialog is not None or self._snapshot is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("route_pref.details"))
        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        scroll.setAccessibleName(t("route_pref.details"))
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 8, 8, 8)
        content_layout.setSpacing(8)
        for text in display_lines(self._snapshot):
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
        text, family = self.index_input.toPlainText(), self.selected_family()
        valid = normalize_index(text) is not None and family is not None
        self.index_input.setEnabled(not busy)
        self.family.setEnabled(not busy)
        self.btn_read.setEnabled(not busy and valid)
        self.btn_stop.setEnabled(busy and self._state == "reading")
        self.btn_details.setEnabled(not busy and self._snapshot is not None)
        self.btn_clear.setEnabled(not busy and (bool(text) or self.family.currentIndex() != 0 or self._state != "idle"))
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if key == "idle" and (text or self.family.currentIndex() != 0) and not valid:
            key = "invalid"
        self.status.setText("" if key == "idle" else t("route_pref." + key))
        self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("route_pref.hint"))
        self.hint_index.setText(t("route_pref.hint_index"))
        # The two canonical choices are immutable; only localize the unset label.
        # Validate before and after the synchronous model signal. Do not repair
        # an unexpected model into an implicitly accepted selection.
        placeholder = t("route_pref.select_family")
        if not self._family_model_valid():
            self._on_input_changed()
        elif placeholder != self._placeholder:
            self._placeholder = placeholder
            self._placeholder_update = placeholder
            try:
                self.family.setItemText(0, placeholder)
            finally:
                self._placeholder_update = None
            if not self._family_model_valid():
                self._on_input_changed()
        self.family.setAccessibleName(t("route_pref.select_family"))
        self.index_input.setAccessibleName(t("route_pref.input"))
        self.index_input.setPlaceholderText(t("route_pref.input"))
        self.btn_read.setText(t("route_pref.read"))
        self.btn_stop.setText(t("route_pref.stop"))
        self.btn_details.setText(t("route_pref.details"))
        self.btn_clear.setText(t("route_pref.clear"))
        self._render()
