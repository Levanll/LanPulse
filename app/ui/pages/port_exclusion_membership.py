"""Explicit local IPv4 TCP active exclusion membership; session-only."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from app.ui.pages.dns_registration_config import _GuideText
from app.ui.pages.ipv4_neighbor_cache import _ExactInput
from core.excluded_port_member_parser import normalize_port
from core.excluded_port_member_runner import ExclusionSnapshot, session_blocked, valid_result
from core.i18n import t


def _status_text(key: str) -> str:
    return {
        "idle": "",
        "reading": t("port_exclusion_member.reading"),
        "stopping": t("port_exclusion_member.stopping"),
        "cancelled": t("port_exclusion_member.cancelled"),
        "invalid_input": t("port_exclusion_member.invalid_input"),
        "incompatible": t("port_exclusion_member.incompatible"),
        "unavailable": t("port_exclusion_member.unavailable"),
        "timeout": t("port_exclusion_member.timeout"),
        "busy": t("port_exclusion_member.busy"),
        "session_blocked": t("port_exclusion_member.session_blocked"),
        "quarantined": t("port_exclusion_member.quarantined"),
        "unsupported_output": t("port_exclusion_member.unsupported_output"),
        "malformed": t("port_exclusion_member.malformed"),
        "capped": t("port_exclusion_member.capped"),
        "listed": t("port_exclusion_member.listed"),
        "not_listed": t("port_exclusion_member.not_listed"),
    }.get(key, t("port_exclusion_member.unavailable"))


class PortExclusionMembership(QWidget):
    requested = Signal(str, object)
    stop_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._owner = self._port = self._request_generation = None
        self._generation = 0
        self._valid = False
        self._state = "idle"
        self._snapshot: ExclusionSnapshot | None = None
        self._invalid_paste = False
        self._clearing = False
        self._dropped = False
        self._render_epoch = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.hint = _GuideText()
        self.entry_input = _ExactInput(normalize_port)
        self.btn_read = QPushButton()
        self.btn_stop = QPushButton()
        self.btn_clear = QPushButton()
        self.status = _GuideText()
        self.caveat = _GuideText()
        self.privacy = _GuideText()
        self.latch = _GuideText()
        for control in (self.hint, self.entry_input, self.btn_read, self.btn_stop,
                        self.btn_clear, self.status, self.caveat, self.privacy, self.latch):
            layout.addWidget(control)
        for button in (self.btn_read, self.btn_stop, self.btn_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
        self.hint.setBuddy(self.entry_input)
        self.entry_input.textChanged.connect(self._on_input_changed)
        self.entry_input.paste_rejected.connect(self._on_paste_rejected)
        self.entry_input.paste_finished.connect(self._on_paste_finished)
        self.btn_read.clicked.connect(self._request)
        self.btn_stop.clicked.connect(self._request_stop)
        self.btn_clear.clicked.connect(self.clear)
        self.retranslate()

    def _valid_input(self, entry: object) -> bool:
        return (not self._clearing and not self.entry_input._in_paste
                and not self._invalid_paste and normalize_port(entry) is not None)

    def _request(self) -> None:
        entry = self.entry_input.toPlainText()
        if (self._owner is None and self.isVisible() and not session_blocked()
                and QApplication.activeModalWidget() is None and self._valid_input(entry)):
            self.requested.emit(entry, self._generation)
        else:
            self._render()

    def _invalidate(self) -> None:
        self._generation += 1
        self._snapshot = None
        self._valid = False
        self._state = "idle" if self._owner is None else "stopping"

    def _changed(self) -> None:
        self._invalidate()
        owner = self._owner
        if owner is not None:
            self.stop_requested.emit(owner)
        self._render()

    def _on_input_changed(self) -> None:
        if self._clearing:
            return
        self._invalid_paste = False
        self._changed()

    def _on_paste_rejected(self) -> None:
        if not self._clearing:
            self._invalid_paste = True
            self._changed()

    def _on_paste_finished(self) -> None:
        # A valid replacement with identical text may not emit textChanged.
        # Paste itself always invalidates the old owner/generation/receipt.
        if not self._clearing:
            self._changed()

    def begin(self, owner: object, entry: str, generation: object) -> bool:
        if (owner is None or self._owner is not None or session_blocked()
                or not self.isVisible() or QApplication.activeModalWidget() is not None
                or type(generation) is not int or generation != self._generation
                or not self._valid_input(entry) or entry != self.entry_input.toPlainText()):
            return False
        self._owner, self._port, self._request_generation = owner, entry, generation
        self._valid = True
        self._snapshot = None
        self._dropped = False
        self._state = "reading"
        self._render()
        return True

    def current(self, owner: object, entry: str, generation: int) -> bool:
        return (owner is not None and self._owner is owner and self._valid
                and self._state == "reading" and self._port == entry
                and self._request_generation == generation == self._generation
                and self.isVisible() and QApplication.activeModalWidget() is None
                and self._valid_input(entry) and self.entry_input.toPlainText() == entry)

    def _request_stop(self) -> None:
        owner = self._owner
        if owner is not None and self._state == "reading":
            self.stop_requested.emit(owner)

    def stop(self, owner: object, *, render: bool = True) -> None:
        if owner is not None and self._owner is owner:
            self._invalidate()
            if render:
                self._render()

    def quarantine(self, owner: object) -> None:
        if owner is not None and self._owner is owner:
            self._invalidate()
            self._state = "quarantined"
            self._render()

    def finish(self, owner: object, result: ExclusionSnapshot | None, *,
               render: bool = True, accept: bool = True) -> None:
        if owner is None or self._owner is not owner:
            return
        accepted = (accept and self.current(owner, self._port, self._request_generation)
                    and result is not None)
        self._owner = self._port = self._request_generation = None
        self._valid = False
        self._snapshot = (result if valid_result(result) else ExclusionSnapshot("malformed")) if accepted else None
        self._state = "result" if accepted else ("idle" if self._dropped else "cancelled")
        self._dropped = False
        if render:
            self._render()

    def clear(self) -> None:
        if self._owner is None:
            self._clear_local(False)

    def drop(self) -> None:
        self._clear_local(True)

    def _clear_local(self, drop: bool) -> None:
        if self._clearing:
            return
        owner = self._owner
        self._clearing = True
        try:
            self._invalidate()
            self._dropped = drop and owner is not None
            self._invalid_paste = False
            # State invalidation above is explicit. Block reentrant text
            # callbacks during owned disposal so they cannot refill the field.
            blocker = QSignalBlocker(self.entry_input)
            try:
                self.entry_input.clear()
            finally:
                blocker.unblock()
            if drop and owner is not None:
                self.stop_requested.emit(owner)
        finally:
            self._clearing = False
            self._render()

    def _render(self) -> None:
        self._render_epoch += 1
        epoch = self._render_epoch
        busy = self._owner is not None
        entry = self.entry_input.toPlainText()
        valid = self._valid_input(entry)
        blocked = session_blocked()
        for widget, enabled in (
            (self.entry_input, not busy),
            (self.btn_read, not busy and valid and not blocked),
            (self.btn_stop, busy and self._state == "reading"),
            (self.btn_clear, not busy and (bool(entry) or self._invalid_paste or self._state != "idle")),
        ):
            if epoch != self._render_epoch:
                return
            widget.setEnabled(enabled)
        if epoch != self._render_epoch:
            return
        key = self._snapshot.state if self._state == "result" and valid_result(self._snapshot) else self._state
        if key == "idle" and (entry or self._invalid_paste) and not valid:
            key = "invalid_input"
        self.status.setText(_status_text(key))
        if epoch != self._render_epoch:
            return
        self.status.setVisible(key != "idle")
        if epoch != self._render_epoch:
            return
        self.latch.setVisible(blocked)

    def retranslate(self) -> None:
        self.hint.setText(t("port_exclusion_member.hint"))
        self.entry_input.setAccessibleName(t("port_exclusion_member.input"))
        self.entry_input.setPlaceholderText(t("port_exclusion_member.input"))
        self.btn_read.setText(t("port_exclusion_member.read"))
        self.btn_stop.setText(t("port_exclusion_member.stop"))
        self.btn_clear.setText(t("port_exclusion_member.clear"))
        self.caveat.setText(t("port_exclusion_member.caveat"))
        self.privacy.setText(t("port_exclusion_member.privacy"))
        self.latch.setText(t("port_exclusion_member.latch"))
        self._render()
