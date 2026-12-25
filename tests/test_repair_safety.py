"""隔离的修复与回滚行为测试。所有系统写入均被替换，HOSTS 位于 tmp_path。"""
import hashlib
import json
import os
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw
from core.backup import BackupStore
from core.context import DiagnosticContext
from core.models import ActionState
from core.repair import base, dns_actions, netbios_actions, proxy_actions, rollback, tcp_actions
from core.repair.base import REGISTRY
from core.repair.engine import RepairEngine, RepairPlan


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(pw, "HOSTS_PATH", str(tmp_path / "hosts"))
    monkeypatch.setattr(pw, "is_elevated", lambda: True)
    monkeypatch.setattr(pw, "collect_adapters", lambda: [])
    monkeypatch.setattr(pw, "run_cmd", lambda *a, **kw: pytest.fail("意外的系统命令"))
    monkeypatch.setattr(rollback, "reg_import", lambda *a: pytest.fail("意外导入"))
    return BackupStore(str(tmp_path / "backups"))


def test_session_binding_and_corrupt_manifest(store):
    session = store.begin(kind="test")
    store.save(session)
    for sid in ("..", "../invalid", session.path, "bad:stream"):
        with pytest.raises(ValueError):
            store.load(sid)
    manifest = Path(session.manifest_path)
    doc = json.loads(manifest.read_bytes())
    doc["session_id"] = "other"
    manifest.write_text(json.dumps(doc), encoding="utf8")
    assert store.list_sessions() == []
    assert RepairEngine(store=store).rollback(session.session_id, None).error
    manifest.write_bytes(b"{")
    assert RepairEngine(store=store).rollback(session.session_id, None).error


def test_snapshot_directory_and_hosts_destination(store, tmp_path):
    session = store.begin(kind="test")
    target = Path(pw.HOSTS_PATH)
    target.write_bytes(b"original")
    item = store.capture_file(session, str(target), key="hosts", label="test")
    target.write_bytes(b"changed")
    original = item.file_name
    for name in ("../hosts", str(target), os.path.join("files", "..", "hosts.bak"),
                 os.path.join("files", "hosts:stream.bak"), "reg/file.reg"):
        item.file_name = name
        assert rollback.rollback_item(store, session, None, item).state is ActionState.ROLLBACK_FAILED
    item.file_name = original
    item.payload["source_path"] = str(tmp_path / "other")
    result = rollback.rollback_item(store, session, None, item)
    assert result.state is ActionState.ROLLBACK_FAILED
    assert target.read_bytes() == b"changed"
    assert not (tmp_path / "other").exists()


def test_registry_digest_and_scope(store, monkeypatch):
    # Preserve the isolated export/digest/scope validators independently, but
    # a legacy WinINET receipt must never read the file or import it.
    from core.backup import validate_registry_export
    session = store.begin(kind="test")
    raw = ("Windows Registry Editor Version 5.00\r\n\r\n"
           "[HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings]\r\n"
           '"ProxyEnable"=dword:00000001\r\n').encode("utf-16")

    def export(argv, **kwargs):
        assert argv[:2] == ["reg", "export"]
        Path(argv[3]).write_bytes(raw)
        return 0, ""

    monkeypatch.setattr(pw, "run_cmd", export)
    imported = Mock(side_effect=AssertionError("no registry import"))
    monkeypatch.setattr(rollback, "reg_import", imported)
    item = store.capture_registry(session, proxy_actions.WININET_KEY_FULL,
                                  key="reg:wininet", label="test")
    path = Path(session.path, item.file_name)
    assert rollback._verified_snapshot(store, session, item, "reg")[1] == raw
    validate_registry_export(raw, proxy_actions.WININET_KEY_FULL)
    with pytest.raises(ValueError):
        validate_registry_export(raw, tcp_actions.TCPIP_PARAMS)
    digest = item.payload["sha256"]
    path.write_bytes(raw + b"xx")
    for expected in ("", digest):
        item.payload["sha256"] = expected
        with pytest.raises(ValueError):
            rollback._verified_snapshot(store, session, item, "reg")
    guard = Mock(side_effect=AssertionError("metadata-only legacy review"))
    monkeypatch.setattr(rollback, "_verified_snapshot", guard)
    for expected in ("", digest, hashlib.sha256(raw + b"xx").hexdigest()):
        item.payload["sha256"] = expected
        result = rollback.rollback_item(store, session, None, item)
        assert result.state is ActionState.SKIPPED and result.verified is False
    item.payload["hive_path"] = tcp_actions.TCPIP_PARAMS
    result = rollback.rollback_item(store, session, None, item)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    imported.assert_not_called()
    guard.assert_not_called()


def test_same_kind_rollback_is_scoped_after_reload(store, monkeypatch):
    session = store.begin(kind="test")
    for name in ("autotuning", "heuristics"):
        payload = {"level": "normal"}
        if name == "autotuning":
            payload["source"] = "netsh int tcp show global"
        item = store.capture_state(session, key="tcp:" + name, kind="tcp", label=name,
                                   payload=payload)
        item.action_id = "tcp." + name
    store.save(session)
    setter = Mock(return_value="Ok.")
    read = Mock(side_effect=[(0, _auto_row("restricted")), (0, _auto_row("normal"))])
    monkeypatch.setattr(pw, "run_cmd", read)
    monkeypatch.setattr(rollback, "netsh_tcp_set", setter)
    result = REGISTRY.get("tcp.autotuning").rollback(store, store.load(session.session_id), None)
    assert result.state is ActionState.ROLLED_BACK and result.verified is True
    setter.assert_called_once_with("autotuninglevel", "normal")
    assert _tcp_calls(read) == [_auto_show(), _auto_show()]


def test_snapshot_collision_preserves_first_copy(store):
    session = store.begin(kind="test")
    first, second = [store.capture_state(session, key=k, kind="test", label="test",
                                         payload={"k": k}) for k in ("a:b", "a_b")]
    assert first.file_name != second.file_name
    assert json.loads(Path(session.path, first.file_name).read_bytes())["k"] == "a:b"


def test_refresh_before_backup_and_english_autotuning(store, monkeypatch):
    ctx = DiagnosticContext(elevated=True, hostname="TEST", os_name="Windows", build=1)
    ctx._cache["repair:tcp_global"] = {"autotuning": "disabled"}
    cmd = Mock(return_value=(0, _auto_row("normal")))
    monkeypatch.setattr(pw, "run_cmd", cmd)
    report = RepairEngine(store=store, dry_run=True).execute(
        RepairPlan(action_ids=["tcp.autotuning"]), ctx)
    assert not report.aborted
    item = store.load(report.session_id).items[0]
    assert item.payload["level"] == "normal"
    assert item.action_id == "tcp.autotuning"
    assert _tcp_calls(cmd) == [_auto_show()]


def _auto_row(level, field="Receive Window Auto-Tuning Level"):
    return f"TCP Global Parameters\n----------------------------------------------\n{field} : {level}\n"


def _tcp_calls(cmd):
    return [(c.args[0], c.kwargs) for c in cmd.call_args_list]


def _auto_show():
    return (["netsh", "int", "tcp", "show", "global"], {"timeout": 25})


def _auto_set(level):
    return (["netsh", "int", "tcp", "set", "global", f"autotuninglevel={level}"], {"timeout": 25})


def test_tcp_autotuning_strict_reader_enums_and_policy(store, monkeypatch):
    from core.i18n import t

    levels = ("disabled", "highlyrestricted", "restricted", "normal", "experimental")
    for field in ("Receive Window Auto-Tuning Level", "接收窗口自动调节级别", "接收窗口自动调谐级别"):
        for level in levels:
            cmd = Mock(return_value=(0, _auto_row(f" {level.upper()} ", field)))
            monkeypatch.setattr(pw, "run_cmd", cmd)
            assert base.read_tcp_autotuning() == level
            assert _tcp_calls(cmd) == [_auto_show()]
            assert base.parse_tcp_autotuning(f"{field}：{level}") == level

    assert base.parse_tcp_autotuning(_auto_row("normal").replace("\n", "\r\n")) == "normal"

    for raw in ("normal-extra", "normal disabled", "normal\r\n", "normal;echo", "default",
                "nоrmal", None, True, 1, b"normal", [], {}):
        assert base.normalize_autotuning_level(raw) is None
    valid = _auto_row("normal")
    for rc, output, key in (
        (0, "", "repair.autotuning.read_unconfirmed"),
        (0, "TCP Global Parameters", "repair.autotuning.read_unconfirmed"),
        (0, _auto_row("normal-extra"), "repair.autotuning.read_unconfirmed"),
        (0, _auto_row("default"), "repair.autotuning.read_unconfirmed"),
        (0, _auto_row("normal disabled"), "repair.autotuning.read_unconfirmed"),
        (0, _auto_row("normal", "An unrelated auto-tuning setting"), "repair.autotuning.read_unconfirmed"),
        (0, valid + _auto_row("normal"), "repair.autotuning.read_unconfirmed"),
        (0, valid + _auto_row("restricted", "接收窗口自动调节级别"), "repair.autotuning.read_unconfirmed"),
        (0, valid + "\nReceive Window Auto-Tuning Level normal", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\nError: SYNTHETIC_PRIVATE_TEXT", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\x00", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\x85", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\x9f", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\u2028", "repair.autotuning.read_unconfirmed"),
        (0, valid + "\u2029", "repair.autotuning.read_unconfirmed"),
        (0, valid.replace("\n", "\r"), "repair.autotuning.read_unconfirmed"),
        (0, valid + "\n** The above autotuninglevel setting is the result of Group\n Policy overriding any local configuration.", "repair.autotuning.policy_unconfirmed"),
        (0, valid + "\n组策略覆盖", "repair.autotuning.policy_unconfirmed"),
        (0, valid + "\nSYNTHETIC_PRIVATE_TEXT is not a valid argument", "repair.autotuning.read_unconfirmed"),
        (-1, "SYNTHETIC_PRIVATE_TEXT", "repair.autotuning.read_unconfirmed"),
        (-2, "SYNTHETIC_PRIVATE_TEXT", "repair.autotuning.read_unconfirmed"),
        (5, valid, "repair.autotuning.read_unconfirmed"),
    ):
        cmd = Mock(return_value=(rc, output))
        monkeypatch.setattr(pw, "run_cmd", cmd)
        with pytest.raises(base.AutotuningReceiptError) as raised:
            base.read_tcp_autotuning()
        assert str(raised.value) == t(key)
        assert "SYNTHETIC_PRIVATE_TEXT" not in str(raised.value)
        assert _tcp_calls(cmd) == [_auto_show()]

    policy = valid + "\nThe above autotuninglevel setting is the result of Group Policy overriding any local configuration."
    cmd = Mock(return_value=(0, policy))
    monkeypatch.setattr(pw, "run_cmd", cmd)
    preview = REGISTRY.get("tcp.autotuning").preview(None)
    assert preview.before == t("common.unknown")
    assert t("repair.autotuning.policy_unconfirmed") in preview.note
    assert preview.after == "normal" and _tcp_calls(cmd) == [_auto_show()]


def test_tcp_autotuning_engine_confirmed_and_unconfirmed_receipts(store, monkeypatch):
    from core.i18n import t
    from core.repair.engine import repair_summary_lines

    ctx = DiagnosticContext(elevated=True, hostname="TEST", os_name="Windows", build=1)
    cmd = Mock(side_effect=[(0, _auto_row("restricted")), (0, _auto_row("restricted")),
                            (0, "Ok."), (0, _auto_row("normal"))])
    monkeypatch.setattr(pw, "run_cmd", cmd)
    report = RepairEngine(store=store).execute(RepairPlan(action_ids=["tcp.autotuning"]), ctx)
    assert not report.aborted and not report.partial and report.ok_count == 1
    assert report.results[0].state is ActionState.APPLIED and report.results[0].verified is True
    assert _tcp_calls(cmd) == [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show()]
    saved = store.load(report.session_id)
    assert saved.items[0].payload == {"level": "restricted", "source": "netsh int tcp show global",
                                      "schema": base.AUTOTUNING_SNAPSHOT_SCHEMA}
    assert saved.items[0].kind == "tcp" and saved.items[0].action_id == "tcp.autotuning"
    assert json.loads(Path(saved.path, saved.items[0].file_name).read_bytes()) == saved.items[0].payload
    assert t("repair.autotuning.scope") in repair_summary_lines(report)

    # Backup failure aborts the whole plan, before even the independent DNS
    # cache action can execute; no actual network/system write.
    cmd = Mock(side_effect=[(0, _auto_row("normal-extra"))])
    monkeypatch.setattr(pw, "run_cmd", cmd)
    report = RepairEngine(store=store).execute(
        RepairPlan(action_ids=["dns.flush_cache", "tcp.autotuning"]), ctx)
    assert report.aborted and report.results == []
    assert t("repair.autotuning.read_unconfirmed") in report.abort_reason
    assert _tcp_calls(cmd) == [_auto_show()]

    good = (0, _auto_row("restricted"))
    for responses, calls in (
        ([good, (0, _auto_row("disabled"))], [_auto_show(), _auto_show()]),
        ([good, (0, _auto_row("restricted") + "\nGroup Policy override")], [_auto_show(), _auto_show()]),
        ([good, good, (5, "SYNTHETIC_PRIVATE_TEXT")], [_auto_show(), _auto_show(), _auto_set("normal")]),
        ([good, good, (0, "Error: SYNTHETIC_PRIVATE_TEXT")], [_auto_show(), _auto_show(), _auto_set("normal")]),
        ([good, good, (0, "Group Policy override")], [_auto_show(), _auto_show(), _auto_set("normal")]),
        ([good, good, (0, "Ok."), (0, _auto_row("normal-extra"))], [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show()]),
        ([good, good, (0, "Ok."), good], [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show()]),
        ([good, good, (0, "Ok."), (5, "SYNTHETIC_PRIVATE_TEXT")], [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show()]),
        ([good, good, (0, "Ok."), (0, _auto_row("normal") + "\nGroup Policy override")], [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show()]),
    ):
        cmd = Mock(side_effect=responses)
        monkeypatch.setattr(pw, "run_cmd", cmd)
        report = RepairEngine(store=store).execute(RepairPlan(action_ids=["tcp.autotuning"]), ctx)
        assert not report.aborted and report.partial and report.fail_count == 1
        result = report.results[0]
        assert result.state is ActionState.FAILED and result.verified is False
        assert _tcp_calls(cmd) == calls
        assert "SYNTHETIC_PRIVATE_TEXT" not in str(result.to_dict())
        backup = store.load(report.session_id)
        assert backup.restored_at is None and backup.items[0].payload["level"] == "restricted"
        assert Path(backup.path, backup.items[0].file_name).is_file()
        caution = t("repair.autotuning.partial_hint", session=report.session_id)
        assert caution in report.rollback_hint and caution in repair_summary_lines(report)


def test_tcp_autotuning_prepared_instance_and_backup_fingerprint(store, monkeypatch):
    from core.i18n import t

    for change in ("payload", "source", "file", "owner", "duplicate", "restored", "name"):
        cmd = Mock(return_value=(0, _auto_row("disabled")))
        monkeypatch.setattr(pw, "run_cmd", cmd)
        action = REGISTRY.get("tcp.autotuning")
        session = store.begin(kind="test")
        assert action.backup(store, session, None) == ["tcp:autotuning"]
        assert _tcp_calls(cmd) == [_auto_show()]
        other = REGISTRY.get("tcp.autotuning")
        assert other.apply(None).state is ActionState.FAILED
        saved = store.load(session.session_id)
        item = saved.items[0]
        if change == "payload":
            item.payload["level"] = "normal"
        elif change == "source":
            item.payload["source"] = "other"
        elif change == "file":
            Path(saved.path, item.file_name).write_bytes(b"{}")
        elif change == "owner":
            item.action_id = "tcp.heuristics"
        elif change == "duplicate":
            saved.items.append(item)
        elif change == "restored":
            saved.restored_at = 1.0
        elif change == "name":
            item.file_name = "state/not-the-prepared-file.json"
        store.save(saved)
        for _ in range(2):
            result = action.apply(None)
            assert result.state is ActionState.FAILED and result.verified is False
            assert result.error == t("repair.autotuning.backup_unconfirmed")
        assert not action.verify(None)[0]
        assert _tcp_calls(cmd) == [_auto_show()]
        assert Path(saved.manifest_path).is_file()


def test_tcp_autotuning_attempt_receipt_is_single_use(store, monkeypatch):
    cmd = Mock(side_effect=[(0, _auto_row("disabled")), (0, _auto_row("disabled")),
                            (0, "Ok."), (0, _auto_row("normal")),
                            (0, _auto_row("disabled")), (0, _auto_row("normal-extra"))])
    monkeypatch.setattr(pw, "run_cmd", cmd)
    action = REGISTRY.get("tcp.autotuning")
    assert not action.verify(None)[0]
    assert action.apply(None).state is ActionState.FAILED
    action.backup(store, store.begin(kind="test"), None)
    assert action.apply(None).state is ActionState.APPLIED
    assert action.verify(None)[0] is True
    assert action.verify(None)[0] is False
    assert action.apply(None).state is ActionState.FAILED
    action.backup(store, store.begin(kind="test"), None)
    # A later failed backup invalidates the still-unconsumed previous preparation.
    with pytest.raises(base.AutotuningReceiptError):
        action.backup(store, store.begin(kind="test"), None)
    assert action.apply(None).state is ActionState.FAILED
    assert action.verify(None)[0] is False
    assert _tcp_calls(cmd) == [_auto_show(), _auto_show(), _auto_set("normal"), _auto_show(),
                              _auto_show(), _auto_show()]

    # A previous successful but unverified write cannot be used as the
    # current attempt's receipt after a new backup or failed setter.
    cmd = Mock(side_effect=[(0, _auto_row("disabled")), (0, _auto_row("disabled")),
                            (0, "Ok."), (0, _auto_row("restricted")),
                            (0, _auto_row("restricted")), (5, "PRIVATE_WRITE_ERROR")])
    monkeypatch.setattr(pw, "run_cmd", cmd)
    action = REGISTRY.get("tcp.autotuning")
    action.backup(store, store.begin(kind="test"), None)
    assert action.apply(None).state is ActionState.APPLIED
    action.backup(store, store.begin(kind="test"), None)
    assert not action.verify(None)[0]
    failed = action.apply(None)
    assert failed.state is ActionState.FAILED and failed.verified is False
    assert "PRIVATE_WRITE_ERROR" not in str(failed.to_dict())
    assert not action.verify(None)[0]
    assert _tcp_calls(cmd) == [_auto_show(), _auto_show(), _auto_set("normal"),
                              _auto_show(), _auto_show(), _auto_set("normal")]


def test_tcp_autotuning_full_rollback_supported_legacy_and_current_values(store, monkeypatch):
    from core.i18n import t
    from core.repair.engine import rollback_summary_lines

    for level in ("disabled", "highlyrestricted", "restricted", "normal", "experimental"):
        for owner, modern in (("", False), ("tcp.autotuning", False), ("tcp.autotuning", True)):
            session = store.begin(kind="test")
            payload = {"level": level, "source": "netsh int tcp show global"}
            if modern:
                payload["schema"] = base.AUTOTUNING_SNAPSHOT_SCHEMA
            item = store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                                       payload=payload)
            item.action_id = owner
            store.save(session)
            cmd = Mock(side_effect=[(0, _auto_row("normal")), (0, "Ok."), (0, _auto_row(level))])
            monkeypatch.setattr(pw, "run_cmd", cmd)
            report = RepairEngine(store=store).rollback(session.session_id, None)
            assert report.ok_count == 1 and report.fail_count == 0 and report.marked_restored
            assert report.results[0].state is ActionState.ROLLED_BACK and report.results[0].verified is True
            assert report.results[0].message == t("msg.autotuning_restored", level=level)
            assert _tcp_calls(cmd) == [_auto_show(), _auto_set(level), _auto_show()]
            assert store.load(session.session_id).restored_at is not None
            assert t("repair.autotuning.scope") in rollback_summary_lines(report)


def test_tcp_autotuning_rollback_rejects_malformed_ownership_and_unconfirmed_restore(store, monkeypatch):
    from core.i18n import t
    from core.repair.engine import rollback_summary_lines

    for key, kind, owner, payload in (
        ("tcp:autotuning", "tcp", "", {}),
        ("tcp:autotuning", "tcp", "", {"level": "normal"}),
        ("tcp:autotuning", "tcp", "", {"level": "normal", "source": "other"}),
        ("tcp:autotuning", "tcp", "", {"level": "normal-extra", "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": "normal;echo", "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": "normal\n", "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": 1, "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": True, "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": ["normal"], "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "tcp", "", {"level": "normal", "source": base.AUTOTUNING_SOURCE,
                                        "schema": base.AUTOTUNING_SNAPSHOT_SCHEMA}),
        ("tcp:autotuning", "tcp", "tcp.autotuning", {"level": "normal", "source": base.AUTOTUNING_SOURCE,
                                                      "schema": "unknown"}),
        ("tcp:autotuning", "tcp", "tcp.heuristics", {"level": "normal", "source": base.AUTOTUNING_SOURCE}),
        ("tcp:heuristics", "tcp", "tcp.autotuning", {"level": "normal", "source": base.AUTOTUNING_SOURCE}),
        ("tcp:autotuning", "registry", "tcp.autotuning", {"level": "normal", "source": base.AUTOTUNING_SOURCE}),
    ):
        session = store.begin(kind="test")
        item = store.capture_state(session, key=key, kind=kind, label="TCP", payload=payload)
        item.action_id = owner
        store.save(session)
        cmd = Mock(side_effect=AssertionError("native command forbidden"))
        monkeypatch.setattr(pw, "run_cmd", cmd)
        report = RepairEngine(store=store).rollback(session.session_id, None)
        assert report.fail_count == 1 and not report.marked_restored
        assert report.results[0].verified is False
        assert t("repair.autotuning.snapshot_unconfirmed") in report.results[0].error
        assert store.load(session.session_id).restored_at is None
        cmd.assert_not_called()

    good = (0, _auto_row("normal"))
    for responses, calls in (
        ([(0, _auto_row("normal-extra"))], [_auto_show()]),
        ([(0, _auto_row("normal") + "\nGroup Policy override")], [_auto_show()]),
        ([(5, "SYNTHETIC_PRIVATE_TEXT")], [_auto_show()]),
        ([good, (5, "SYNTHETIC_PRIVATE_TEXT")], [_auto_show(), _auto_set("restricted")]),
        ([good, (0, "Group Policy override")], [_auto_show(), _auto_set("restricted")]),
        ([good, (0, "Ok."), good], [_auto_show(), _auto_set("restricted"), _auto_show()]),
        ([good, (0, "Ok."), (0, _auto_row("restricted-extra"))], [_auto_show(), _auto_set("restricted"), _auto_show()]),
        ([good, (0, "Ok."), (5, "SYNTHETIC_PRIVATE_TEXT")], [_auto_show(), _auto_set("restricted"), _auto_show()]),
        ([good, (0, "Ok."), (0, _auto_row("restricted") + "\nGroup Policy override")], [_auto_show(), _auto_set("restricted"), _auto_show()]),
    ):
        for full in (True, False):
            session = store.begin(kind="test")
            item = store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                                       payload={"level": "restricted", "source": base.AUTOTUNING_SOURCE})
            cmd = Mock(side_effect=responses)
            monkeypatch.setattr(pw, "run_cmd", cmd)
            if full:
                report = RepairEngine(store=store).rollback(session.session_id, None)
                assert report.fail_count == 1 and not report.marked_restored
                assert t("repair.autotuning.rollback_hint") in rollback_summary_lines(report)
                assert "可直接重试" not in "\n".join(rollback_summary_lines(report))
                result = report.results[0]
            else:
                result = REGISTRY.get("tcp.autotuning").rollback(store, store.load(session.session_id), None)
                assert t("repair.autotuning.rollback_hint") in result.detail
            assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
            assert "SYNTHETIC_PRIVATE_TEXT" not in str(result.to_dict())
            assert _tcp_calls(cmd) == calls
            saved = store.load(session.session_id)
            assert saved.restored_at is None and saved.items[0].payload["level"] == "restricted"
            assert Path(saved.path, item.file_name).is_file()

    session = store.begin(kind="test")
    item = store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                               payload={"level": "normal", "source": base.AUTOTUNING_SOURCE})
    cmd = Mock(side_effect=AssertionError("native command forbidden"))
    monkeypatch.setattr(pw, "run_cmd", cmd)
    result = rollback.rollback_item(store, session, None, item, elevated=False)
    assert result.state is ActionState.SKIPPED and result.verified is False
    cmd.assert_not_called()


def test_tcp_autotuning_rollback_session_uniqueness_and_snapshot_binding(store, monkeypatch):
    from core.i18n import t

    payload = {"level": "restricted", "source": base.AUTOTUNING_SOURCE}
    for shape in ("duplicate_key", "duplicate_owner", "misowned_key", "missing_file",
                  "mismatched_file", "duplicate_json", "oversize", "unsafe_path"):
        for route in ("full", "single", "direct"):
            session = store.begin(kind="test")
            item = store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                                       payload=dict(payload))
            item.action_id = "tcp.autotuning"
            path = Path(session.path, item.file_name)
            if shape == "duplicate_key":
                store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                                    payload=dict(payload))
            elif shape == "duplicate_owner":
                competing = store.capture_state(session, key="tcp:other", kind="tcp", label="TCP",
                                                payload=dict(payload))
                competing.action_id = "tcp.autotuning"
            elif shape == "misowned_key":
                item.action_id = "tcp.heuristics"
            elif shape == "missing_file":
                path.unlink()
            elif shape == "mismatched_file":
                path.write_text(json.dumps(dict(payload, level="normal")), encoding="utf-8")
            elif shape == "duplicate_json":
                path.write_text('{"level":"normal","level":"restricted","source":"netsh int tcp show global"}',
                                encoding="utf-8")
            elif shape == "oversize":
                path.write_bytes(b" " * 4097)
            elif shape == "unsafe_path":
                item.file_name = os.path.join("state", "..", "other.json")
            store.save(session)
            cmd = Mock(side_effect=AssertionError("unexpected native command"))
            monkeypatch.setattr(pw, "run_cmd", cmd)
            if route == "full":
                report = RepairEngine(store=store).rollback(session.session_id, None)
                expected_failures = 2 if shape.startswith("duplicate_") and shape != "duplicate_json" else 1
                assert report.fail_count == expected_failures and report.ok_count == 0
                assert not report.marked_restored
                for failed in report.results:
                    assert failed.state is ActionState.ROLLBACK_FAILED and failed.verified is False
                    assert t("repair.autotuning.snapshot_unconfirmed") in failed.error
            elif route == "single":
                failed = REGISTRY.get("tcp.autotuning").rollback(store, store.load(session.session_id), None)
                assert failed.state is ActionState.ROLLBACK_FAILED and failed.verified is False
                assert t("repair.autotuning.snapshot_unconfirmed") in failed.error
                if shape == "duplicate_owner":
                    assert "tcp:other" in failed.error and "tcp:autotuning" in failed.error
            else:
                failed = rollback.rollback_item(store, session, None, item, elevated=True)
                assert failed.state is ActionState.ROLLBACK_FAILED and failed.verified is False
                assert t("repair.autotuning.snapshot_unconfirmed") in failed.error
            cmd.assert_not_called()
            assert store.load(session.session_id).restored_at is None

    # Even a valid but stale/detached in-memory item cannot authorize a different
    # persisted snapshot. These are actual loaded sessions, not mock manifests.
    session = store.begin(kind="test")
    item = store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP",
                               payload=dict(payload))
    another_load = store.load(session.session_id)
    cmd = Mock(side_effect=AssertionError("unexpected native command"))
    monkeypatch.setattr(pw, "run_cmd", cmd)
    detached = rollback.rollback_item(store, session, None, another_load.items[0], elevated=True)
    assert detached.state is ActionState.ROLLBACK_FAILED and detached.verified is False
    another_load.items[0].payload["level"] = "normal"
    Path(another_load.path, another_load.items[0].file_name).write_text(
        json.dumps(another_load.items[0].payload), encoding="utf-8",
    )
    store.save(another_load)
    stale = rollback.rollback_item(store, session, None, item, elevated=True)
    assert stale.state is ActionState.ROLLBACK_FAILED and stale.verified is False
    single = REGISTRY.get("tcp.autotuning").rollback(store, session, None)
    assert single.state is ActionState.ROLLBACK_FAILED and single.verified is False
    cmd.assert_not_called()

    # A whole-session duplicate refuses every auto-tuning write but still
    # restores the independent legacy WSH item through its original command.
    session = store.begin(kind="test")
    store.capture_state(session, key="tcp:autotuning", kind="tcp", label="TCP", payload=dict(payload))
    competing = store.capture_state(session, key="tcp:other", kind="tcp", label="TCP", payload=dict(payload))
    competing.action_id = "tcp.autotuning"
    heur = store.capture_state(session, key="tcp:heuristics", kind="tcp", label="WSH",
                              payload={"level": "disabled"})
    heur.action_id = "tcp.heuristics"
    store.save(session)
    wsh = Mock(return_value="Ok.")
    monkeypatch.setattr(rollback, "run_or_raise", wsh)
    report = RepairEngine(store=store).rollback(session.session_id, None)
    assert report.fail_count == 2 and report.ok_count == 1 and not report.marked_restored
    wsh.assert_called_once_with(["netsh", "int", "tcp", "set", "heuristics", "wsh=disabled"],
                                timeout=25, what="恢复窗口缩放启发式为 disabled")
    cmd.assert_not_called()


def test_tcp_autotuning_failed_manual_backup_is_not_restorable(store, monkeypatch):
    from core.repair.engine import create_manual_backup

    # The real manual-backup dispatcher keeps going after capture exceptions.
    # A capture_state that appended/saved before raising must be removed from
    # its session rather than becoming a trusted legacy item.
    with monkeypatch.context() as patch:
        real_capture = store.capture_state
        def append_then_fail(*args, **kwargs):
            real_capture(*args, **kwargs)
            raise OSError("SYNTHETIC_PRIVATE_TEXT")
        patch.setattr(store, "capture_state", append_then_fail)
        patch.setattr(REGISTRY, "ids", lambda: ["tcp.autotuning"])
        cmd = Mock(return_value=(0, _auto_row("restricted")))
        patch.setattr(pw, "run_cmd", cmd)
        session = create_manual_backup(store, SimpleNamespace(primary=None))
        assert session.items == [] and store.load(session.session_id).items == []
        assert "部分项目未成功" in session.note
        assert "SYNTHETIC_PRIVATE_TEXT" not in session.note
        assert _tcp_calls(cmd) == [_auto_show()]

    # Simulate persistent failure to finalize ownership or save cleanup after
    # the real capture_state has saved the pending new-format item. The
    # caller's session is cleaned; the on-disk pending item is deliberately
    # not accepted as a legacy backup by direct or single rollback.
    session = store.begin(kind="手工备份")
    previous = store.capture_state(session, key="tcp:heuristics", kind="tcp", label="WSH",
                                   payload={"level": "disabled"})
    with monkeypatch.context() as patch:
        real_save = store.save
        calls = 0
        def save_pending_only(value):
            nonlocal calls
            calls += 1
            if calls == 1:
                return real_save(value)
            raise OSError("SYNTHETIC_PRIVATE_TEXT")
        patch.setattr(store, "save", save_pending_only)
        cmd = Mock(return_value=(0, _auto_row("restricted")))
        patch.setattr(pw, "run_cmd", cmd)
        action = REGISTRY.get("tcp.autotuning")
        with pytest.raises(base.AutotuningReceiptError) as raised:
            action.backup(store, session, None)
        assert "SYNTHETIC_PRIVATE_TEXT" not in str(raised.value)
        assert session.items == [previous]
        assert calls == 3
        assert _tcp_calls(cmd) == [_auto_show()]
        assert action.apply(None).state is ActionState.FAILED
        persisted = store.load(session.session_id)
        pending = next(item for item in persisted.items if item.key == "tcp:autotuning")
        assert pending.payload["schema"] == base.AUTOTUNING_SNAPSHOT_SCHEMA
        assert pending.action_id == ""
        cmd = Mock(side_effect=AssertionError("unexpected native command"))
        patch.setattr(pw, "run_cmd", cmd)
        direct = rollback.rollback_item(store, persisted, None, pending, elevated=True)
        single = REGISTRY.get("tcp.autotuning").rollback(store, persisted, None)
        assert direct.state is ActionState.ROLLBACK_FAILED and direct.verified is False
        assert single.state is ActionState.ROLLBACK_FAILED and single.verified is False
        cmd.assert_not_called()


def test_dns_mode_not_taken_from_alias(store, monkeypatch):
    for mode, expected in (("Statically Configured DNS Servers", False),
                           ("DNS servers configured through DHCP", True)):
        output = f'Configuration for interface "dhcp 192.0.2.8"\n{mode}: 192.0.2.53'
        monkeypatch.setattr(base, "run_or_raise", Mock(return_value=output))
        assert base.read_dns_config("dhcp 192.0.2.8") == (["192.0.2.53"], expected)

        assert base.read_dns_config("dhcp 192.0.2.8", strict_source=True) == (["192.0.2.53"], expected)

    target = SimpleNamespace(primary=pw.AdapterInfo(name="Lab", status="Up", if_index=17, interface_guid="test-guid"))
    monkeypatch.setattr(pw,"collect_adapters",Mock(return_value=[target.primary]))
    monkeypatch.setattr(pw,"run_ps_json",Mock(return_value={"mode":"primary"}))
    write_static = Mock(side_effect=AssertionError("real writes are not needed"))
    write_dhcp = Mock(side_effect=AssertionError("real writes are not needed"))
    monkeypatch.setattr(dns_actions, "netsh_dns_static", write_static)
    monkeypatch.setattr(dns_actions, "netsh_dns_dhcp", write_dhcp)
    known = 'Configuration for interface "Lab"\n'
    for response in (
        known + "DNS Servers: 192.0.2.53",
        known + "Statically Configured DNS Servers: 192.0.2.53\n"
                "DNS servers configured through DHCP: 192.0.2.53",
        known + "Statically Configured DNS Servers: 999.0.0.1",
        known + "Statically Configured DNS Servers: 192.0.2.53\n    192.0.2",
        known + "Statically Configured DNS Servers: 192.0.2.53\n    2001:db8::53",
        'Configuration for interface "Other"\nStatically Configured DNS Servers: 192.0.2.53',
    ):
        monkeypatch.setattr(base, "run_or_raise", Mock(return_value=response))
        for action in ("dns.set_public", "dns.restore_dhcp"):
            report = RepairEngine(store=store).execute(RepairPlan(action_ids=[action]), target)
            assert report.aborted and "无法确认原 DNS 模式和地址" in report.abort_reason
    write_static.assert_not_called()
    write_dhcp.assert_not_called()

    monkeypatch.setattr(base, "run_or_raise", Mock(return_value=(
        '接口 "Lab" 的配置\n    静态配置的 DNS 服务器：192.0.2.53\n'
        '                               192.0.2.54\n    注册使用哪个后缀: 只有主要'
    )))
    report = RepairEngine(store=store, dry_run=True).execute(
        RepairPlan(action_ids=["dns.set_public"]), target)
    assert not report.aborted
    backup = store.load(report.session_id).items[0]
    assert backup.payload["was_dhcp"] is False
    assert backup.payload["servers"] == ["192.0.2.53", "192.0.2.54"]


def test_current_alias_requires_live_guid(store, monkeypatch):
    ctx = SimpleNamespace(adapters=[SimpleNamespace(interface_guid="guid", name="old")])
    assert rollback._current_alias("guid", ctx) is None
    current = SimpleNamespace(interface_guid="GUID", name="new", is_virtual=False)
    monkeypatch.setattr(pw, "collect_adapters", lambda: [current])
    assert rollback._current_alias("guid", ctx) == "new"


def test_dhcp_unsafe_target_never_runs_commands(store):
    action = REGISTRY.get("adapter.renew_dhcp")
    for alias, dhcp in (("LAN", False), ("LAN*", True), ("?", True), ("", True)):
        ctx = SimpleNamespace(primary=SimpleNamespace(
            name=alias, dhcp=dhcp, interface_guid="guid", is_virtual=False))
        with pytest.raises(ValueError):
            action.apply(ctx)
        report = RepairEngine(store=store).execute(RepairPlan(action_ids=[action.action_id]), ctx)
        assert report.aborted and not report.results


def test_winhttp_preserved(store, monkeypatch):
    from core import proxy_scope
    guard = Mock(side_effect=AssertionError("paused action cannot read, write or notify"))
    monkeypatch.setattr(proxy_scope, "read_proxy_scope", guard)
    monkeypatch.setitem(sys.modules, "winreg", SimpleNamespace(OpenKey=guard, SetValueEx=guard,
                                                              QueryValueEx=guard, DeleteValue=guard))
    for aid in ("proxy.reset", "proxy.restore_auto"):
        action = REGISTRY.get(aid)
        with pytest.raises(ValueError):
            action.apply(None)
        with pytest.raises(ValueError):
            action.backup(store, None, None)
        assert action.verify(None)[0] is False
    guard.assert_not_called()


def test_netbios_old_round_trip_is_now_record_only_without_native(store, monkeypatch):
    from core.backup import BackupItem
    from core import i18n
    fail = Mock(side_effect=AssertionError("no native or snapshot file access for paused record"))
    fake = ModuleType("winreg")
    for name in ("OpenKey", "QueryValueEx", "CreateKeyEx", "SetValueEx", "DeleteValue", "DeleteKey"):
        setattr(fake, name, fail)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    begin = Mock(wraps=store.begin)
    monkeypatch.setattr(store, "begin", begin)
    guid = "{00000000-0000-0000-0000-000000000001}"
    action = REGISTRY.get("netbios.disable_public")
    plan = RepairPlan(action_ids=[action.action_id])
    engine = RepairEngine(store=store)
    assert engine.execute(plan, None).aborted
    begin.assert_not_called()
    session = store.begin(kind="historical synthetic")
    session.items.append(BackupItem("reg:netbt.snapshot", "netbios", "legacy",
                                    {"interface_guid": guid, "existed": True, "original": 1}))
    store.save(session)
    monkeypatch.setattr(pw, "is_elevated", fail)
    monkeypatch.setattr(store, "snapshot_path", fail)
    result = action.rollback(store, store.load(session.session_id), None)
    assert result.state is ActionState.SKIPPED and result.verified is False
    assert i18n.t("repair.netbios_pause.record_only") in "\n".join(result.detail)
    old = store.load(session.session_id)
    report = engine.rollback(session.session_id, None)
    assert report.skipped_count == 1 and not report.marked_restored
    assert report.results[0].verified is False
    assert store.load(session.session_id).items[0].payload == old.items[0].payload
    assert store.load(session.session_id).restored_at is None
    assert engine.execute(plan, None).aborted
    begin.assert_called_once()
    fail.assert_not_called()


def test_missing_hosts_recreated_then_undone(store):
    target = Path(pw.HOSTS_PATH)
    engine = RepairEngine(store=store)
    plan = RepairPlan(action_ids=["hosts.restore_default"])
    report = engine.execute(plan, None)
    assert report.ok_count == 1 and target.exists()
    restored = engine.rollback(report.session_id, None)
    assert restored.ok_count == 1 and not target.exists()
    assert Path(report.session_path, "files", "created-hosts.bak").is_file()


def test_hosts_new_changes_are_preserved(store):
    target = Path(pw.HOSTS_PATH)
    engine = RepairEngine(store=store)
    report = engine.execute(RepairPlan(action_ids=["hosts.restore_default"]), None)
    assert report.ok_count == 1
    target.write_bytes(b"new custom entries")
    assert engine.rollback(report.session_id, None).fail_count == 1
    assert target.read_bytes() == b"new custom entries"


def test_dry_run_never_restores_even_valid_session(store):
    target = Path(pw.HOSTS_PATH)
    target.write_bytes(b"before")
    session = store.begin(kind="test")
    store.capture_file(session, str(target), key="hosts", label="test")
    target.write_bytes(b"current")
    report = RepairEngine(store=store, dry_run=True).rollback(session.session_id, None)
    assert report.error and not report.results
    assert target.read_bytes() == b"current"


def test_hosts_marker_save_failure_precedes_creation(store, monkeypatch):
    action = REGISTRY.get("hosts.restore_default")
    action.backup(store, store.begin(kind="test"), None)
    monkeypatch.setattr(store, "save", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        action.apply(None)
    assert not Path(pw.HOSTS_PATH).exists()


def test_close_during_modification_is_ignored():
    from app.ui.main_window import MainWindow

    for kind in ("repair", "rollback", "hosts_save", "backup", "dryrun"):
        window, event = Mock(), Mock()
        window._runner.busy = True
        window._pending_kind = kind
        MainWindow.closeEvent(window, event)
        event.ignore.assert_called_once()
        window.pt.stop.assert_not_called()


def test_skipped_plan_is_visible(store):
    plan = RepairPlan(skipped_action_ids=["test.unavailable"], notes=["「test.unavailable」已跳过"])
    report = RepairEngine(store=store).execute(plan, None)
    assert report.skipped_count == 1
    assert report.ok_count == 0
    assert report.results[0].message == plan.notes[0]
