"""One explicit local NCSI configuration observation, not an Internet test."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.widgets import Panel
from core.i18n import t
from core.ncsi_probe_config import NcsiProbeSnapshot, session_blocked, valid_result


def status_key(value: NcsiProbeSnapshot | None) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def _status_text(key: str) -> str:
    return {
        "reading": lambda: t("ncsi_probe.reading"),
        "stopping": lambda: t("ncsi_probe.stopping"),
        "cancelled": lambda: t("ncsi_probe.cancelled"),
        "unavailable": lambda: t("ncsi_probe.unavailable"),
        "incompatible": lambda: t("ncsi_probe.incompatible"),
        "malformed": lambda: t("ncsi_probe.malformed"),
        "timeout": lambda: t("ncsi_probe.timeout"),
        "busy": lambda: t("ncsi_probe.busy"),
        "session_blocked": lambda: t("ncsi_probe.session_blocked"),
        "result": lambda: t("ncsi_probe.result"),
    }[key]()


def _cell_text(index: int, state: str) -> str:
    if state == "explicit_zero":
        return t("ncsi_probe.local_zero") if index == 0 else t("ncsi_probe.policy_zero")
    if state == "explicit_one":
        return t("ncsi_probe.local_one") if index == 0 else t("ncsi_probe.policy_one")
    return {
        "absent": lambda: t("ncsi_probe.cell_absent"),
        "other_dword": lambda: t("ncsi_probe.cell_other"),
        "malformed": lambda: t("ncsi_probe.cell_malformed"),
        "access_denied": lambda: t("ncsi_probe.cell_denied"),
        "unavailable": lambda: t("ncsi_probe.cell_unavailable"),
    }[state]()


def display_lines(value: NcsiProbeSnapshot | None) -> list[str]:
    key = status_key(value)
    lines = [_status_text(key)]
    if key == "result":
        names = (t("ncsi_probe.local_active"), t("ncsi_probe.policy_active"),
                 t("ncsi_probe.policy_passive"))
        for index, state in enumerate(value.cells):
            lines.append(t("ncsi_probe.row", name=names[index], state=_cell_text(index, state)))
    lines.extend((
        t("ncsi_probe.scope"),
        t("ncsi_probe.effect_caution"),
        t("ncsi_probe.none_caution"),
        t("ncsi_probe.connectivity_caution"),
        t("ncsi_probe.admin_caution"),
        t("ncsi_probe.compatibility"),
        t("ncsi_probe.no_io"),
        t("ncsi_probe.privacy"),
        t("ncsi_probe.stop_caution"),
        t("ncsi_probe.latch_caution"),
    ))
    return lines


class NcsiProbePanel(Panel):
    requested = Signal()
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._valid = False
        self._state = "idle"
        self._snapshot: NcsiProbeSnapshot | None = None
        self._dialog = None
        self._render_epoch = 0
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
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
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        if session_blocked():
            self._render()
            return
        if self._owner is None and self._dialog is None:
            self.requested.emit()

    def begin(self, owner: object) -> bool:
        if session_blocked():
            self._render()
            return False
        if owner is None or self._owner is not None or self._dialog is not None:
            return False
        self._owner = owner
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

    def finish(self, owner: object, result: NcsiProbeSnapshot | None, *,
               malformed: bool = False, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = self._valid and (result is not None or malformed)
        self._owner = None
        self._valid = False
        self._snapshot = None
        if not accepted:
            self._state = "cancelled"
        elif malformed or not valid_result(result):
            # UI-only malformed status; never retain an invalid core result.
            self._state = "malformed"
        else:
            self._snapshot = result
            self._state = "result"
        if render:
            self._render()

    def clear(self) -> None:
        # Clear discards the view, not a worker or the core session latch.
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"
        self._render()

    def _view(self) -> None:
        has_details = self._snapshot is not None or self._state == "malformed"
        if self._owner is not None or self._dialog is not None or not has_details:
            return
        snapshot = self._snapshot
        state = self._state
        epoch = self._render_epoch
        dialog = QDialog(self)
        self._dialog = dialog
        try:
            dialog.setWindowTitle(t("ncsi_probe.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("ncsi_probe.details"))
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
            if (self._owner is None and self._snapshot is snapshot and self._state == state
                    and self._dialog is dialog and self._render_epoch == epoch):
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
        for control, enabled in (
            (self.btn_read, not busy and not sealed),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and (self._snapshot is not None or self._state == "malformed")),
            (self.btn_clear, not busy and self._state != "idle"),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if not busy and sealed:
            key = "session_blocked"
        self.status.setText("" if key == "idle" else _status_text(key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        self.hint.setText(t("ncsi_probe.hint"))
        self.btn_read.setText(t("ncsi_probe.read"))
        self.btn_stop.setText(t("ncsi_probe.stop"))
        self.btn_details.setText(t("ncsi_probe.details"))
        self.btn_clear.setText(t("ncsi_probe.clear"))
        self._render()
