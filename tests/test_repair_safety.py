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
    session = store.begin(kind="test")
    raw = ("Windows Registry Editor Version 5.00\r\n\r\n"
           "[HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings]\r\n"
           '"ProxyEnable"=dword:00000001\r\n').encode("utf-16")

    def export(argv, **kwargs):
        assert argv[:2] == ["reg", "export"]
        Path(argv[3]).write_bytes(raw)
        return 0, ""

    monkeypatch.setattr(pw, "run_cmd", export)
    imported = Mock(return_value="")
    monkeypatch.setattr(rollback, "reg_import", imported)
    item = store.capture_registry(session, proxy_actions.WININET_KEY_FULL,
                                  key="reg:wininet", label="test")
    path = Path(session.path, item.file_name)
    assert rollback.rollback_item(store, session, None, item).state is ActionState.ROLLED_BACK
    imported.assert_called_once()
    for expected in ("", item.payload["sha256"], hashlib.sha256(raw + b"xx").hexdigest()):
        item.payload["sha256"] = expected
        path.write_bytes(raw + b"xx")
        if expected == hashlib.sha256(raw + b"xx").hexdigest():
            item.payload["hive_path"] = tcp_actions.TCPIP_PARAMS
        assert rollback.rollback_item(store, session, None, item).state is ActionState.ROLLBACK_FAILED
    imported.assert_called_once()


def test_same_kind_rollback_is_scoped_after_reload(store, monkeypatch):
    session = store.begin(kind="test")
    for name in ("autotuning", "heuristics"):
        item = store.capture_state(session, key="tcp:" + name, kind="tcp", label=name,
                                   payload={"level": "normal"})
        item.action_id = "tcp." + name
    store.save(session)
    setter = Mock()
    monkeypatch.setattr(rollback, "netsh_tcp_set", setter)
    result = REGISTRY.get("tcp.autotuning").rollback(store, store.load(session.session_id), None)
    assert result.state is ActionState.ROLLED_BACK
    setter.assert_called_once_with("autotuninglevel", "normal")


def test_snapshot_collision_preserves_first_copy(store):
    session = store.begin(kind="test")
    first, second = [store.capture_state(session, key=k, kind="test", label="test",
                                         payload={"k": k}) for k in ("a:b", "a_b")]
    assert first.file_name != second.file_name
    assert json.loads(Path(session.path, first.file_name).read_bytes())["k"] == "a:b"


def test_refresh_before_backup_and_english_autotuning(store, monkeypatch):
    ctx = DiagnosticContext(elevated=True, hostname="TEST", os_name="Windows", build=1)
    ctx._cache["repair:tcp_global"] = {"autotuning": "disabled"}
    monkeypatch.setattr(tcp_actions, "read_tcp_global",
                        lambda: {"Receive Window Auto-Tuning Level": "normal"})
    report = RepairEngine(store=store, dry_run=True).execute(
        RepairPlan(action_ids=["tcp.autotuning"]), ctx)
    assert not report.aborted
    item = store.load(report.session_id).items[0]
    assert item.payload["level"] == "normal"
    assert item.action_id == "tcp.autotuning"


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
    state = {"ProxyEnable": 1, "ProxyServer": "localhost:8080"}
    monkeypatch.setattr(proxy_actions, "read_proxy_scope", lambda: proxy_actions.ProxyScope.PER_USER)
    monkeypatch.setattr(proxy_actions, "read_proxy_state", lambda: dict(state))
    monkeypatch.setattr(proxy_actions, "_write_dword", state.__setitem__)
    monkeypatch.setattr(proxy_actions, "notify_proxy_changed", lambda: (True, "ok"))
    action = REGISTRY.get("proxy.restore_auto")
    assert action.apply(None).state is ActionState.APPLIED
    assert state == {"ProxyEnable": 0, "ProxyServer": "localhost:8080"}
    assert action.verify(None)[0]
    assert action.apply(None).state is ActionState.SKIPPED


def test_netbios_round_trip_and_read_failure(store, monkeypatch):
    # Existing-value rollback uses the mocked helpers, not native registry APIs.
    monkeypatch.setitem(sys.modules, "winreg", ModuleType("winreg"))
    guid = "{00000000-0000-0000-0000-000000000001}"
    ctx = SimpleNamespace(primary=SimpleNamespace(
        name="LAN", interface_guid=guid, is_virtual=False))
    values = {guid: 1}
    monkeypatch.setattr(netbios_actions, "_read_options", values.__getitem__)
    monkeypatch.setattr(netbios_actions, "_write_options", values.__setitem__)
    action = REGISTRY.get("netbios.disable_public")
    plan = RepairPlan(action_ids=[action.action_id])
    engine = RepairEngine(store=store)
    report = engine.execute(plan, ctx)
    assert report.ok_count == 1 and values[guid] == 2
    result = action.rollback(store, store.load(report.session_id), ctx)
    assert result.state is ActionState.ROLLED_BACK and values[guid] == 1
    monkeypatch.setattr(netbios_actions, "_read_options", Mock(side_effect=PermissionError))
    assert engine.execute(plan, ctx).aborted
    assert values[guid] == 1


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
