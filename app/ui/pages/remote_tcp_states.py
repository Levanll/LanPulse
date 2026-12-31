"""Explicit one remote IPv4 TCP endpoint's local connection-table counts."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.pages.ipv4_neighbor_cache import _ExactInput
from app.ui.widgets import Panel
from core.i18n import t
from core.remote_tcp_states import (
    RemoteTcpSnapshot, normalize_port, normalize_remote_ipv4, valid_result,
)


def status_key(value: RemoteTcpSnapshot | None) -> str:
    if not valid_result(value):
        return "malformed"
    return "result" if value.state == "observed" else value.state


def _status_text(key: str) -> str:
    return {
        "reading": lambda: t("remote_tcp.reading"),
        "stopping": lambda: t("remote_tcp.stopping"),
        "cancelled": lambda: t("remote_tcp.cancelled"),
        "invalid_input": lambda: t("remote_tcp.invalid_input"),
        "none": lambda: t("remote_tcp.none"),
        "capped": lambda: t("remote_tcp.capped"),
        "unavailable": lambda: t("remote_tcp.unavailable"),
        "incompatible": lambda: t("remote_tcp.incompatible"),
        "malformed": lambda: t("remote_tcp.malformed"),
        "result": lambda: t("remote_tcp.result"),
    }[key]()


def display_lines(value: RemoteTcpSnapshot) -> list[str]:
    key = status_key(value)
    lines = [_status_text(key)]
    if key == "result":
        lines.append(t("remote_tcp.total", count=value.total))
        states = (
            t("remote_tcp.state_closed"), t("remote_tcp.state_listen"),
            t("remote_tcp.state_syn_sent"), t("remote_tcp.state_syn_received"),
            t("remote_tcp.state_established"), t("remote_tcp.state_fin_wait_1"),
            t("remote_tcp.state_fin_wait_2"), t("remote_tcp.state_close_wait"),
            t("remote_tcp.state_closing"), t("remote_tcp.state_last_ack"),
            t("remote_tcp.state_time_wait"), t("remote_tcp.state_delete_tcb"),
            t("remote_tcp.state_unknown"),
        )
        for state, count in zip(states, value.counts):
            lines.append(t("remote_tcp.cell", state=state, count=count))
    lines.extend((
        t("remote_tcp.scope"),
        t("remote_tcp.state_caution"),
        t("remote_tcp.syn_caution"),
        t("remote_tcp.established_caution"),
        t("remote_tcp.none_caution"),
        t("remote_tcp.path_caution"),
        t("remote_tcp.compatibility"),
        t("remote_tcp.no_io"),
        t("remote_tcp.audit"),
        t("remote_tcp.stop_caution"),
    ))
    return lines


class RemoteTcpPanel(Panel):
    requested = Signal(str, str)
    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._owner = None
        self._entry = self._port = None
        self._valid = False
        self._state = "idle"
        self._snapshot: RemoteTcpSnapshot | None = None
        self._dialog = None
        self._invalid_target_paste = self._invalid_port_paste = False
        self._render_epoch = 0
        self._clearing = False
        self.hint = _GuideText()
        self.body.addWidget(self.hint)
        self.exhaustion_hint = _GuideText()
        self.exhaustion_events = _GuideText()
        self.exhaustion_boundary = _GuideText()
        for guide in (self.exhaustion_hint, self.exhaustion_events, self.exhaustion_boundary):
            self.body.addWidget(guide)
        self.rdp_symptoms = _GuideText()
        self.rdp_host = _GuideText()
        self.rdp_path = _GuideText()
        self.rdp_freeze = _GuideText()
        self.rdp_boundary = _GuideText()
        self.rdp_safety = _GuideText()
        for guide in (self.rdp_symptoms, self.rdp_host, self.rdp_path,
                      self.rdp_freeze, self.rdp_boundary, self.rdp_safety):
            self.body.addWidget(guide)
        self.hint_entry = _GuideText()
        self.body.addWidget(self.hint_entry)
        self.entry_input = _ExactInput(normalize_remote_ipv4)
        self.body.addWidget(self.entry_input)
        self.hint_port = _GuideText()
        self.body.addWidget(self.hint_port)
        self.port_input = _ExactInput(normalize_port)
        self.body.addWidget(self.port_input)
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
        self.entry_input.textChanged.connect(lambda: self._on_input_changed("target"))
        self.port_input.textChanged.connect(lambda: self._on_input_changed("port"))
        self.entry_input.paste_rejected.connect(lambda: self._on_paste_rejected("target"))
        self.port_input.paste_rejected.connect(lambda: self._on_paste_rejected("port"))
        self.entry_input.paste_finished.connect(self._render)
        self.port_input.paste_finished.connect(self._render)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_details.clicked.connect(self._view)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _request(self) -> None:
        target, port = self.entry_input.toPlainText(), self.port_input.toPlainText()
        if self._owner is None and self._dialog is None and self._valid_inputs(target, port):
            self.requested.emit(target, port)

    def _valid_inputs(self, target: str, port: str) -> bool:
        return (not self._clearing and not self.entry_input._in_paste and not self.port_input._in_paste
                and not self._invalid_target_paste and not self._invalid_port_paste
                and normalize_remote_ipv4(target) is not None and normalize_port(port) is not None)

    def _invalidate(self) -> None:
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"

    def _on_input_changed(self, field: str) -> None:
        if field == "target":
            self._invalid_target_paste = False
        else:
            self._invalid_port_paste = False
        self._invalidate()
        self._render()

    def _on_paste_rejected(self, field: str) -> None:
        if field == "target":
            self._invalid_target_paste = True
        else:
            self._invalid_port_paste = True
        self._invalidate()
        self._render()

    def begin(self, owner: object, entry: str, port: str) -> bool:
        if (owner is None or self._owner is not None or self._dialog is not None
                or not self._valid_inputs(entry, port) or entry != self.entry_input.toPlainText()
                or port != self.port_input.toPlainText()):
            return False
        self._owner = owner
        self._entry, self._port = entry, port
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

    def finish(self, owner: object, result: RemoteTcpSnapshot | None, *, render: bool = True) -> None:
        if owner is None or owner is not self._owner:
            return
        accepted = (self._valid and self._valid_inputs(self._entry, self._port)
                    and self._entry == self.entry_input.toPlainText() and self._port == self.port_input.toPlainText()
                    and result is not None)
        self._owner = self._entry = self._port = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else RemoteTcpSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else "cancelled"
        if render:
            self._render()

    def clear(self) -> None:
        self._invalidate()
        if self._clearing:
            return
        self._clearing = True
        try:
            self._invalid_target_paste = self._invalid_port_paste = False
            # No admission while either input is being cleared, including reentry.
            self.entry_input.clear()
            self.port_input.clear()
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
            dialog.setWindowTitle(t("remote_tcp.details"))
            layout = QVBoxLayout(dialog)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            scroll.setAccessibleName(t("remote_tcp.details"))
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
        target, port = self.entry_input.toPlainText(), self.port_input.toPlainText()
        valid = self._valid_inputs(target, port)
        for control, enabled in (
            (self.entry_input, not busy), (self.port_input, not busy), (self.btn_read, not busy and valid),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_details, not busy and self._snapshot is not None),
            (self.btn_clear, not busy and (bool(target) or bool(port) or self._invalid_target_paste or self._invalid_port_paste or self._state != "idle")),
        ):
            control.setEnabled(enabled)
            if self._render_epoch != epoch:
                return
        key = status_key(self._snapshot) if self._state == "result" else self._state
        if key == "idle" and (target or port or self._invalid_target_paste or self._invalid_port_paste) and not valid:
            key = "invalid_input"
        self.status.setText("" if key == "idle" else _status_text(key))
        if self._render_epoch == epoch:
            self.status.setVisible(key != "idle")

    def retranslate(self) -> None:
        # Only presentation text; a genuine synchronous input change must
        # still traverse textChanged and invalidate results, even an ABA.
        self.hint.setText(t("remote_tcp.hint"))
        self.exhaustion_hint.setText(t("remote_tcp.exhaustion_hint"))
        self.exhaustion_events.setText(t("remote_tcp.exhaustion_events"))
        self.exhaustion_boundary.setText(t("remote_tcp.exhaustion_boundary"))
        self.rdp_symptoms.setText(t("remote_tcp.rdp_symptoms"))
        self.rdp_host.setText(t("remote_tcp.rdp_host"))
        self.rdp_path.setText(t("remote_tcp.rdp_path"))
        self.rdp_freeze.setText(t("remote_tcp.rdp_freeze"))
        self.rdp_boundary.setText(t("remote_tcp.rdp_boundary"))
        self.rdp_safety.setText(t("remote_tcp.rdp_safety"))
        self.hint_entry.setText(t("remote_tcp.hint_entry"))
        self.entry_input.setAccessibleName(t("remote_tcp.input"))
        self.entry_input.setPlaceholderText(t("remote_tcp.input"))
        self.hint_port.setText(t("remote_tcp.hint_port"))
        self.port_input.setAccessibleName(t("remote_tcp.port_input"))
        self.port_input.setPlaceholderText(t("remote_tcp.port_input"))
        self.btn_read.setText(t("remote_tcp.read"))
        self.btn_stop.setText(t("remote_tcp.stop"))
        self.btn_details.setText(t("remote_tcp.details"))
        self.btn_clear.setText(t("remote_tcp.clear"))
        self._render()
