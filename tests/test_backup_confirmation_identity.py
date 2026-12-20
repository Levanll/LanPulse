"""Exercise rollback identity with a fake confirmation and no real backup store."""

from types import SimpleNamespace

from app.ui.pages import backup
from core.i18n import get_language, set_language, t


def test_rollback_confirmation_distinguishes_same_second_sessions(monkeypatch):
    boxes = []
    emitted = []
    response = None

    class FakeBox:
        Icon = SimpleNamespace(Warning=4)
        StandardButton = SimpleNamespace(Yes=1, No=2)

        def __init__(self, parent):
            self.controls = {}
            boxes.append(self.controls)

        def __getattr__(self, name):
            return lambda value: self.controls.update({name: value})

        def button(self, choice):
            return SimpleNamespace(setText=lambda label: None)

        def exec(self):
            return response

    monkeypatch.setattr(backup, "QMessageBox", FakeBox)
    previous = get_language()
    stamp = 1_797_765_033  # both fakes were created in one second
    sessions = [
        SimpleNamespace(
            session_id=f"20261220-111033_{index:06x}",
            created_at=stamp + index / 10,
            items=[SimpleNamespace(label="Synthetic configuration", payload={})],
        )
        for index in range(2)
    ]
    try:
        for locale in ("en", "zh"):
            set_language(locale)
            response = FakeBox.StandardButton.No
            emitted.clear()
            for session in sessions:
                backup.BackupPage._do_rollback(SimpleNamespace(
                    _current_session=lambda: session,
                    request_rollback=SimpleNamespace(emit=emitted.append),
                ))
            first, second = boxes[-2:]
            assert first["setText"] != second["setText"]
            for box, session in zip((first, second), sessions):
                time_text = backup.time.strftime(
                    "%Y-%m-%d %H:%M:%S", backup.time.localtime(session.created_at)
                )
                assert f"{time_text} ({session.session_id})" in box["setText"]
                assert "Synthetic configuration" in box["setText"]
                assert t("backup.confirm_tail") in box["setText"]
                assert box["setTextFormat"] == backup.Qt.TextFormat.PlainText
                assert box["setDefaultButton"] == FakeBox.StandardButton.No
            assert not emitted

            # Pure signal capture: no actual QMessageBox or rollback handler.
            response = FakeBox.StandardButton.Yes
            backup.BackupPage._do_rollback(SimpleNamespace(
                _current_session=lambda: sessions[1],
                request_rollback=SimpleNamespace(emit=emitted.append),
            ))
            assert emitted == [sessions[1].session_id]
    finally:
        set_language(previous)
