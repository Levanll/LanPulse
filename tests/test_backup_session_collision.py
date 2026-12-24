"""Deterministic private-directory tests for exclusive backup session allocation."""
import os
import re
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from core import backup, platform_win as pw

_STAMP = "20261224-184738"
_FIXED_LOCAL = time.strptime(_STAMP, "%Y%m%d-%H%M%S")


class _OsSpy:
    """Only the backup module sees these spies, not pathlib or pytest."""

    def __init__(self):
        self.mkdir = Mock(wraps=os.mkdir)
        self.makedirs = Mock(wraps=os.makedirs)

    def __getattr__(self, name):
        return getattr(os, name)


def _id(prefix, sequence):
    # Distinct actual UUID values can still have identical six-hex prefixes.
    return uuid.UUID(hex=prefix + f"{sequence:026x}")


def _tree(path):
    return {p.relative_to(path).as_posix(): None if p.is_dir() else p.read_bytes()
            for p in sorted(path.rglob("*"))}


@pytest.fixture
def isolated_store(tmp_path, monkeypatch):
    store = backup.BackupStore(str(tmp_path / "backups"))
    io = _OsSpy()
    random_id = Mock()
    clock = SimpleNamespace(strftime=time.strftime, localtime=lambda *_: _FIXED_LOCAL,
                            time=Mock(side_effect=(100.0, 101.0)))
    host = Mock(return_value="synthetic-host")
    elevated = Mock(return_value=False)
    forbidden = Mock(side_effect=AssertionError("native command forbidden"))
    monkeypatch.setattr(backup, "os", io)
    monkeypatch.setattr(backup, "uuid", SimpleNamespace(uuid4=random_id))
    monkeypatch.setattr(backup, "time", clock)
    monkeypatch.setattr(pw, "computer_name", host)
    monkeypatch.setattr(pw, "is_elevated", elevated)
    monkeypatch.setattr(pw, "run_cmd", forbidden)
    monkeypatch.setattr(pw, "run_ps", forbidden)
    yield store, io, random_id, clock, host, elevated
    forbidden.assert_not_called()


def _existing(store, random_id):
    random_id.side_effect = [_id("aabbcc", 1)]
    session = store.begin(kind="test", note="old synthetic note")
    store.capture_state(session, key="synthetic", kind="tcp", label="synthetic state",
                        payload={"level": "normal"})
    return session


def test_backup_session_collision_allocates_distinct_id_without_reuse(isolated_store):
    store, io, random_id, clock, host, elevated = isolated_store
    old = _existing(store, random_id)
    root = Path(store.root)
    old_path = Path(old.path)
    old_tree = _tree(old_path)
    old_fingerprint = backup.rollback_confirmation_fingerprint(store.load(old.session_id))
    assert old.session_id == _STAMP + "_aabbcc"
    assert old_tree["manifest.json"] and old_tree["state/synthetic.json"]
    assert old.restored_at is None
    assert io.mkdir.call_args_list == [call(str(old_path))]
    io.mkdir.reset_mock()
    io.makedirs.reset_mock()
    random_id.reset_mock()
    random_id.side_effect = [_id("aabbcc", 2), _id("aabbcc", 3), _id("ddeeff", 4)]

    new = store.begin(kind="test", note="new synthetic note")
    new_path = root / (_STAMP + "_ddeeff")
    assert new.session_id == _STAMP + "_ddeeff"
    assert re.fullmatch(r"\d{8}-\d{6}_[0-9a-f]{6}", new.session_id)
    assert new.path == str(new_path) and new.created_at == 101.0
    assert new.host == "synthetic-host" and new.elevated is False
    assert new.items == [] and new.restored_at is None
    assert random_id.call_count == 3
    assert io.mkdir.call_args_list == [call(str(old_path)), call(str(old_path)), call(str(new_path))]
    assert io.makedirs.call_args_list == [call(str(new_path / sub), exist_ok=True)
                                          for sub in ("files", "reg", "state")]
    assert _tree(old_path) == old_tree
    assert _tree(new_path) == {"files": None, "reg": None, "state": None}
    assert host.call_count == elevated.call_count == clock.time.call_count == 2

    store.save(new)
    old_loaded = store.load(old.session_id)
    new_loaded = store.load(new.session_id)
    assert old_loaded.items[0].payload == {"level": "normal"}
    assert old_loaded.restored_at is None
    assert backup.rollback_confirmation_fingerprint(old_loaded) == old_fingerprint
    assert new_loaded.items == [] and new_loaded.note == "new synthetic note"
    assert backup.rollback_confirmation_fingerprint(new_loaded) != old_fingerprint
    assert [s.session_id for s in store.list_sessions()] == [new.session_id, old.session_id]
    assert _tree(old_path) == old_tree
    assert set(p.name for p in root.iterdir()) == {old.session_id, new.session_id}


def test_backup_session_collision_exhaustion_preserves_old_directory(isolated_store):
    store, io, random_id, clock, host, elevated = isolated_store
    old = _existing(store, random_id)
    root = Path(store.root)
    old_tree = _tree(root)
    old_fingerprint = backup.rollback_confirmation_fingerprint(store.load(old.session_id))
    io.mkdir.reset_mock()
    io.makedirs.reset_mock()
    random_id.reset_mock()
    clock.time.reset_mock()
    host.reset_mock()
    elevated.reset_mock()
    random_id.side_effect = [_id("aabbcc", i) for i in range(2, 10)]

    assert backup._SESSION_CREATE_ATTEMPTS == 8
    with pytest.raises(FileExistsError) as caught:
        store.begin(kind="test")
    assert Path(caught.value.filename) == Path(old.path)
    assert random_id.call_count == 8
    assert io.mkdir.call_args_list == [call(old.path)] * 8
    io.makedirs.assert_not_called()
    clock.time.assert_not_called()
    host.assert_not_called()
    elevated.assert_not_called()
    assert _tree(root) == old_tree
    assert backup.rollback_confirmation_fingerprint(store.load(old.session_id)) == old_fingerprint
    assert [s.session_id for s in store.list_sessions()] == [old.session_id]


def test_backup_session_allocation_noncollision_and_manifest_errors_do_not_retry(isolated_store, monkeypatch):
    store, io, random_id, clock, host, elevated = isolated_store
    root = Path(store.root)
    for error in (PermissionError("synthetic denied"), FileNotFoundError("synthetic missing"),
                  OSError("synthetic I/O error"), ValueError("synthetic invalid")):
        io.mkdir.reset_mock(side_effect=True)
        random_id.reset_mock(side_effect=True)
        random_id.side_effect = [_id("aabbcc", 1)]
        io.mkdir.side_effect = error
        with pytest.raises(type(error)) as caught:
            store.begin(kind="test")
        assert caught.value is error
        random_id.assert_called_once_with()
        io.mkdir.assert_called_once_with(str(root / (_STAMP + "_aabbcc")))
        assert _tree(root) == {}
    io.mkdir.reset_mock(side_effect=True)
    random_id.reset_mock(side_effect=True)
    random_id.side_effect = [_id("aabbcc", 1)]
    # Includes a FileExistsError originating from validation, not candidate
    # mkdir: neither may be interpreted as a retryable allocation collision.
    for error in (ValueError("synthetic redirected manifest"), FileExistsError("synthetic validation failure")):
        random_id.reset_mock(side_effect=True)
        random_id.side_effect = [_id("aabbcc", 1)]
        with monkeypatch.context() as scoped:
            validate = Mock(side_effect=error)
            scoped.setattr(store, "_manifest", validate)
            with pytest.raises(type(error)) as caught:
                store.begin(kind="test")
            assert caught.value is error
            validate.assert_called_once_with(_STAMP + "_aabbcc")
        random_id.assert_called_once_with()
        io.mkdir.assert_not_called()
        assert _tree(root) == {}
    io.makedirs.assert_not_called()
    clock.time.assert_not_called()
    host.assert_not_called()
    elevated.assert_not_called()


def test_backup_session_postallocation_failure_does_not_retry_or_remove(isolated_store):
    store, io, random_id, clock, host, elevated = isolated_store
    root = Path(store.root)
    expected = {}
    for prefix, error in (("aabbcc", FileExistsError("synthetic subfolder collision")),
                          ("ddeeff", PermissionError("synthetic subfolder denied"))):
        io.mkdir.reset_mock()
        io.makedirs.reset_mock(side_effect=True)
        random_id.reset_mock(side_effect=True)
        random_id.side_effect = [_id(prefix, 1)]
        io.makedirs.side_effect = error
        allocated = root / (_STAMP + "_" + prefix)
        with pytest.raises(type(error)) as caught:
            store.begin(kind="test")
        assert caught.value is error
        random_id.assert_called_once_with()
        io.mkdir.assert_called_once_with(str(allocated))
        io.makedirs.assert_called_once_with(str(allocated / "files"), exist_ok=True)
        expected[allocated.name] = None
        assert _tree(root) == expected
    clock.time.assert_not_called()
    host.assert_not_called()
    elevated.assert_not_called()
