"""One explicit local WLAN interface automatic-configuration flag read; no WLAN controls."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.pages.ipv4_neighbor_cache import _ExactInput
from app.ui.widgets import Panel
from core.i18n import t
from core.wlan_autoconfig import WlanAutoConfigSnapshot, session_blocked, valid_guid, valid_result


def status_key(value: WlanAutoConfigSnapshot | None) -> str:
    if not valid_result(value):
        return "malformed"
    return ("enabled" if value.enabled else "disabled") if value.state == "observed" else value.state


def _status_text(key: str) -> str:
    return {
        "reading": lambda: t("wlan_autoconfig.reading"),
        "stopping": lambda: t("wlan_autoconfig.stopping"),
        "cancelled": lambda: t("wlan_autoconfig.cancelled"),
        "invalid_input": lambda: t("wlan_autoconfig.invalid_input"),
        "access_denied": lambda: t("wlan_autoconfig.access_denied"),
        "unavailable": lambda: t("wlan_autoconfig.unavailable"),
        "incompatible": lambda: t("wlan_autoconfig.incompatible"),
        "malformed": lambda: t("wlan_autoconfig.malformed"),
        "timeout": lambda: t("wlan_autoconfig.timeout"),
        "busy": lambda: t("wlan_autoconfig.busy"),
        "session_blocked": lambda: t("wlan_autoconfig.session_blocked"),
        "enabled": lambda: t("wlan_autoconfig.enabled"),
        "disabled": lambda: t("wlan_autoconfig.disabled"),
    }[key]()


def display_lines(value: WlanAutoConfigSnapshot) -> list[str]:
    key = status_key(value)
    lines = [_status_text(key)]
    if key == "disabled":
        lines.append(t("wlan_autoconfig.disabled_caution"))
    elif key == "enabled":
        lines.append(t("wlan_autoconfig.enabled_caution"))
    else:
        lines.append(t("wlan_autoconfig.unknown_caution"))
    lines.extend((
        t("wlan_autoconfig.scope"),
        t("wlan_autoconfig.service_caution"),
        t("wlan_autoconfig.cause_caution"),
        t("wlan_autoconfig.compatibility"),
        t("wlan_autoconfig.no_io"),
        t("wlan_autoconfig.privacy"),
        t("wlan_autoconfig.stop_caution"),
        t("wlan_autoconfig.latch_caution"),
    ))
    return lines


def _exact_guid(value: object) -> str | None:
    # _ExactInput requires None for rejected paste, not boolean False.
    return value if valid_guid(value) else None


class WlanAutoConfigPanel(Panel):
    requested = Signal(str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._entry = None
        self._valid = False
        self._state = "idle"
        self._snapshot: WlanAutoConfigSnapshot | None = None
        self._dialog = None
        self._invalid_paste = False
        self._render_epoch = 0
        self._clearing = False
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.hint_entry = _GuideText()
        self.body.addWidget(self.hint_entry)
        self.hint_source = _GuideText()
        self.body.addWidget(self.hint_source)
        self.hint_wcm = _GuideText()
        self.body.addWidget(self.hint_wcm)
        self.hint_wcm_boundary = _GuideText()
        self.body.addWidget(self.hint_wcm_boundary)
        self.hint_wcm_safety = _GuideText()
        self.body.addWidget(self.hint_wcm_safety)
        self.entry_input = _ExactInput(_exact_guid)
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
        self.entry_input.paste_finished.connect(self._render)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _valid_input(self, entry: str) -> bool:
        return (not self._clearing and not self.entry_input._in_paste
                and not self._invalid_paste and valid_guid(entry))

    def _request(self) -> None:
        entry = self.entry_input.toPlainText()
        if session_blocked():
            self._render()
            return
        if self._owner is None and self._dialog is None and self._valid_input(entry):
            self.requested.emit(entry)

    def _invalidate(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"

    def _on_input_changed(self) -> None:
        self._invalid_paste = False
        self._invalidate()
        self._render()

    def _on_paste_rejected(self) -> None:
        self._invalid_paste = True
        self._invalidate()
        self._render()

    def begin(self, owner: object, entry: str) -> bool:
        if session_blocked():
            self._render()
            return False
        if (owner is None or self._owner is not None or self._dialog is not None
                or not self._valid_input(entry) or entry != self.entry_input.toPlainText()):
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

    def finish(self, owner: object, result: WlanAutoConfigSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._valid_input(self._entry)
                    and self._entry == self.entry_input.toPlainText() and result is not None)
        self._owner = self._entry = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else WlanAutoConfigSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        # Clear never resets the shared WLAN app-session launch latch.
        self._invalidate()
        if self._clearing:
            return
        self._clearing = True
        try:
            self._invalid_paste = False
            self.entry_input.clear()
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
            dialog.setWindowTitle(t("wlan_autoconfig.details").replace("\n", " "))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("wlan_autoconfig.details").replace("\n", " "))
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
            if (self._owner is None and self._snapshot is snapshot and self._dialog is dialog
                    and self._render_epoch == epoch):
                dialog.exec()
        finally:
            if self._dialog is dialog:
                self._dialog = None
            dialog.deleteLater()

    def _render(self) -> None:
        self._render_epoch += 1
        epoch = self._render_epoch
        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.reject()
            if self._render_epoch != epoch:
                return
        busy = self._owner is not None
        sealed = session_blocked()
        entry = self.entry_input.toPlainText()
        valid = self._valid_input(entry)
        for control, enabled in (
            (self.entry_input, not busy and not sealed),
            (self.btn_read, not busy and not sealed and valid),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and self._snapshot is not None),
            (self.btn_clear, not busy and (bool(entry) or self._invalid_paste or self._snapshot is not None
                                          or (self._state != "idle" and not sealed))),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if not busy and sealed and key != "timeout":
            key = "session_blocked"
        elif key == "idle" and (entry or self._invalid_paste) and not valid:
            key = "invalid_input"
        self.status.setText("" if key == "idle" else _status_text(key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("wlan_autoconfig.hint"))
        self.hint_entry.setText(t("wlan_autoconfig.hint_entry"))
        self.hint_source.setText(t("wlan_autoconfig.hint_source"))
        self.hint_wcm.setText(t("wlan_autoconfig.hint_wcm"))
        self.hint_wcm_boundary.setText(t("wlan_autoconfig.hint_wcm_boundary"))
        self.hint_wcm_safety.setText(t("wlan_autoconfig.hint_wcm_safety"))
        self.entry_input.setAccessibleName(t("wlan_autoconfig.input"))
        self.entry_input.setPlaceholderText(t("wlan_autoconfig.input"))
        self.btn_read.setText(t("wlan_autoconfig.read"))
        self.btn_stop.setText(t("wlan_autoconfig.stop"))
        self.btn_details.setText(t("wlan_autoconfig.details"))
        self.btn_details.setAccessibleName(t("wlan_autoconfig.details").replace("\n", " "))
        self.btn_clear.setText(t("wlan_autoconfig.clear"))
        self._render()
