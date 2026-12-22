"""HOSTS rollback verification in temp paths only; never touch the real file."""
import os
import stat
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock

import pytest

from core import platform_win as pw
from core.backup import BackupStore
from core.models import ActionState
from core.repair import rollback as rb
from core.repair.engine import RepairEngine, RepairPlan
from core.repair.hosts_actions import DEFAULT_HOSTS_TEXT


@pytest.fixture
def sandbox(tmp_path,monkeypatch):
    target=tmp_path/"system"/"hosts";target.parent.mkdir()
    monkeypatch.setattr(pw,"HOSTS_PATH",str(target))
    monkeypatch.setattr(pw,"is_elevated",lambda:True)
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE")
    return target,BackupStore(str(tmp_path/"backups"))


def backup(target,store,raw):
    target.write_bytes(raw)
    session=store.begin(kind="test")
    item=store.capture_file(session,str(target),key="hosts",label="HOSTS")
    item.action_id="hosts.restore_default";store.save(session)
    return session,item


def test_exact_byte_roundtrip_and_missing_destination(sandbox):
    target,store=sandbox
    for raw in (b"",b"\xef\xbb\xbf# sample\r\n# other\n# lone\r",b"# sample\xff",b"# no newline"):
        session,item=backup(target,store,raw)
        target.unlink()
        result=rb.rollback_item(store,session,None,item,elevated=True)
        assert result.state is ActionState.ROLLED_BACK and result.verified is True
        assert target.read_bytes()==raw
        assert Path(store.snapshot_path(session,item.file_name,"files")).read_bytes()==raw


def test_noop_partial_wrong_or_missing_write_never_marks_restored(sandbox,monkeypatch):
    target,store=sandbox
    raw=b"# original\r\n"
    for mode in ("noop","partial","wrong","missing","raise"):
        session,item=backup(target,store,raw);target.write_bytes(b"# modified")
        def fake_writer(path,text):
            assert path==str(target) and text.encode("utf-8",errors="surrogateescape")==raw
            if mode=="partial":target.write_bytes(raw[:2])
            elif mode=="wrong":target.write_bytes(b"# wrong")
            elif mode=="missing":target.unlink()
            elif mode=="raise":raise OSError("synthetic write problem")
        writer=Mock(side_effect=fake_writer);monkeypatch.setattr(pw,"write_hosts_file",writer)
        report=RepairEngine(store=store).rollback(session.session_id,None)
        assert report.results[0].state is ActionState.ROLLBACK_FAILED and report.results[0].verified is False
        assert store.load(session.session_id).restored_at is None
        assert writer.call_count==1
        assert Path(store.snapshot_path(session,item.file_name,"files")).read_bytes()==raw


def test_invalid_existing_destination_and_corrupt_backup_refuse_write(sandbox,monkeypatch):
    target,store=sandbox
    session,item=backup(target,store,b"# snapshot")
    writer=Mock(side_effect=AssertionError("must not write"));monkeypatch.setattr(pw,"write_hosts_file",writer)
    target.unlink();target.mkdir()
    r=rb.rollback_item(store,session,None,item,elevated=True)
    assert r.state is ActionState.ROLLBACK_FAILED and r.verified is False
    target.rmdir();target.write_bytes(b"# live")
    Path(store.snapshot_path(session,item.file_name,"files")).write_bytes(b"# invalid")
    r=rb.rollback_item(store,session,None,item,elevated=True)
    assert r.state is ActionState.ROLLBACK_FAILED and r.verified is False
    writer.assert_not_called();assert target.read_bytes()==b"# live"


def test_hardlink_rejected_before_write(sandbox,monkeypatch):
    target,store=sandbox
    session,item=backup(target,store,b"# snapshot")
    other=target.with_name("other")
    try:os.link(target,other)
    except OSError:pytest.skip("hardlink unsupported by fixture filesystem")
    writer=Mock(side_effect=AssertionError("must not write"));monkeypatch.setattr(pw,"write_hosts_file",writer)
    result=rb.rollback_item(store,session,None,item,elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    writer.assert_not_called();assert other.read_bytes()==b"# snapshot"


def test_synthetic_reparse_and_dangling_link_are_not_missing(sandbox,monkeypatch):
    target,store=sandbox
    session,item=backup(target,store,b"# snapshot")
    writer=Mock(side_effect=AssertionError("must not write"));monkeypatch.setattr(pw,"write_hosts_file",writer)
    original=Path.stat
    for suspect,mode,flags in ((target,stat.S_IFLNK,0),(target,stat.S_IFREG,stat.FILE_ATTRIBUTE_REPARSE_POINT),
                               (target.parent,stat.S_IFDIR,stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        def fake_stat(path,*args,**kw):
            if path==suspect and kw.get("follow_symlinks") is False:
                return SimpleNamespace(st_mode=mode,st_file_attributes=flags,st_nlink=1)
            return original(path,*args,**kw)
        with monkeypatch.context() as patch:
            patch.setattr(Path,"stat",fake_stat)
            result=rb.rollback_item(store,session,None,item,elevated=True)
            assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    writer.assert_not_called()


def test_unreadable_after_write_is_failed_and_backup_retained(sandbox,monkeypatch):
    target,store=sandbox
    session,item=backup(target,store,b"# snapshot")
    target.write_bytes(b"# changed")
    original=Path.read_bytes
    def writer(path,text):
        assert path==str(target)
        target.write_bytes(text.encode("utf-8",errors="surrogateescape"))
    call=Mock(side_effect=writer);monkeypatch.setattr(pw,"write_hosts_file",call)
    def no_read(path):
        if path==target:raise PermissionError("synthetic read failure")
        return original(path)
    monkeypatch.setattr(Path,"read_bytes",no_read)
    report=RepairEngine(store=store).rollback(session.session_id,None)
    assert report.results[0].state is ActionState.ROLLBACK_FAILED and report.results[0].verified is False
    assert store.load(session.session_id).restored_at is None
    call.assert_called_once()
    assert original(Path(store.snapshot_path(session,item.file_name,"files")))==b"# snapshot"


def test_missing_created_branch_verified_rename_and_already_missing(sandbox):
    target,store=sandbox
    engine=RepairEngine(store=store)
    report=engine.execute(RepairPlan(action_ids=["hosts.restore_default"]),None)
    assert not report.aborted and target.read_bytes()==DEFAULT_HOSTS_TEXT.encode("utf-8")
    session=store.load(report.session_id);item=session.items[0]
    result=rb.rollback_item(store,session,None,item,elevated=True)
    assert result.state is ActionState.ROLLED_BACK and result.verified is True and not target.exists()
    archive=Path(store.snapshot_path(session,os.path.join("files","created-hosts.bak"),"files"))
    assert archive.read_bytes()==DEFAULT_HOSTS_TEXT.encode("utf-8")
    result=rb.rollback_item(store,session,None,item,elevated=True)
    assert result.state is ActionState.SKIPPED and archive.exists()


def test_created_rename_noop_or_wrong_archive_no_auto_compensation(sandbox,monkeypatch):
    target,store=sandbox
    engine=RepairEngine(store=store)
    for mode in ("noop","wrong","reappear"):
        if target.exists():target.unlink()
        report=engine.execute(RepairPlan(action_ids=["hosts.restore_default"]),None)
        session=store.load(report.session_id);item=session.items[0]
        # Patch Path.rename only for rollback, never for preparation.
        original=Path.rename
        def fake_rename(src,dest):
            assert src==target
            if mode=="noop":return dest
            if mode=="wrong":src.unlink();dest.write_bytes(b"# wrong");return dest
            original(src,dest)
            src.write_bytes(b"# reappeared")
            return dest
        with monkeypatch.context() as patch:
            renamer=Mock(side_effect=lambda src,dest:fake_rename(src,dest))
            patch.setattr(Path,"rename",lambda src,dest:renamer(src,dest))
            result=rb.rollback_item(store,session,None,item,elevated=True)
            assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
            assert renamer.call_count==1
        assert store.load(session.session_id).restored_at is None

def test_backup_hardlink_and_non_elevated_gate(sandbox,monkeypatch):
    target,store=sandbox
    session,item=backup(target,store,b"# snapshot")
    src=Path(store.snapshot_path(session,item.file_name,"files"))
    alias=src.with_name("linked.bak")
    try:os.link(src,alias)
    except OSError:pytest.skip("hardlink unsupported by fixture filesystem")
    writer=Mock(side_effect=AssertionError("must not write"));monkeypatch.setattr(pw,"write_hosts_file",writer)
    r=rb.rollback_item(store,session,None,item,elevated=False)
    assert r.state is ActionState.SKIPPED
    r=rb.rollback_item(store,session,None,item,elevated=True)
    assert r.state is ActionState.ROLLBACK_FAILED and r.verified is False
    writer.assert_not_called();assert alias.read_bytes()==b"# snapshot"


def test_created_archive_existing_refuses_rename(sandbox,monkeypatch):
    target,store=sandbox
    report=RepairEngine(store=store).execute(RepairPlan(action_ids=["hosts.restore_default"]),None)
    session=store.load(report.session_id);item=session.items[0]
    archive=Path(store.snapshot_path(session,os.path.join("files","created-hosts.bak"),"files"))
    archive.write_bytes(b"# prior")
    renamer=Mock(side_effect=AssertionError("must not rename"))
    monkeypatch.setattr(Path,"rename",renamer)
    r=rb.rollback_item(store,session,None,item,elevated=True)
    assert r.state is ActionState.ROLLBACK_FAILED and r.verified is False
    renamer.assert_not_called()
    assert target.read_bytes()==DEFAULT_HOSTS_TEXT.encode("utf-8") and archive.read_bytes()==b"# prior"
