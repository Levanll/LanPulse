"""Forward IPv4 DNS receipts with synthetic commands; never modify Windows."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.models import ActionState
from core.repair import base, dns_actions as da
from core.repair.engine import RepairEngine, RepairPlan, repair_summary_lines

STATIC = "dns.set_public"
AUTO = "dns.restore_dhcp"
A, B, C = "192.0.2.53", "192.0.2.54", "192.0.2.55"
AD = pw.AdapterInfo(name="EXAMPLE", status="Up", if_index=17, interface_guid="test-guid")
ORIGINAL = da._DnsSnapshot((A, B), False, "primary")
STATIC_FINAL = da._DnsSnapshot((A, B, C), False, "primary")
AUTO_FINAL = da._DnsSnapshot((), True, "primary")
RAW = "PRIVATE-DNS-CONSOLE\nprivate-host.example.invalid"
STATIC_CALLS = [
    call(["netsh", "interface", "ipv4", "set", "dnsservers", "name=EXAMPLE",
          "source=static", f"address={A}", "register=primary", "validate=no"], timeout=30.0),
    call(["netsh", "interface", "ipv4", "add", "dnsservers", "name=EXAMPLE",
          f"address={B}", "index=2", "validate=no"], timeout=30.0),
    call(["netsh", "interface", "ipv4", "add", "dnsservers", "name=EXAMPLE",
          f"address={C}", "index=3", "validate=no"], timeout=30.0),
]
AUTO_CALLS = [
    call(["netsh", "interface", "ipv4", "set", "dnsservers", "name=EXAMPLE",
          "source=dhcp", "register=primary"], timeout=30.0),
]


@pytest.fixture
def localized():
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    try:
        yield
    finally:
        i18n.set_language(previous)


def _run(tmp_path, monkeypatch, action_id, command_results, snapshots):
    commands = Mock(side_effect=command_results)
    reads = Mock(side_effect=snapshots)
    unexpected = Mock(side_effect=AssertionError("unexpected real provider"))
    monkeypatch.setattr(pw, "run_cmd", commands)
    monkeypatch.setattr(pw, "collect_adapters", unexpected)
    monkeypatch.setattr(pw, "run_ps_json", unexpected)
    monkeypatch.setattr(da, "_read_bound_dns_snapshot", reads)
    store = BackupStore(str(tmp_path))
    ctx = SimpleNamespace(primary=AD, elevated=True)
    params = {STATIC: {"servers": [A, B, C]}} if action_id == STATIC else {}
    plan = RepairPlan(action_ids=[action_id], params=params)
    report = RepairEngine(store=store).execute(plan, ctx)
    assert not report.aborted
    [result] = report.results
    [item] = store.load(report.session_id).items
    assert item.kind == "dns"
    assert item.payload == {"interface_guid": "test-guid", "interface_index": 17,
                            "alias": "EXAMPLE", "servers": [A, B], "was_dhcp": False,
                            "registration_mode": "primary"}
    unexpected.assert_not_called()
    for text in (str(result.to_dict()), str(report.to_dict()), "\n".join(repair_summary_lines(report))):
        assert "PRIVATE-DNS-CONSOLE" not in text
        assert "PRIVATE-DNS-EXCEPTION" not in text
        assert "PRIVATE-DNS-READ" not in text
        assert "private-host.example.invalid" not in text
    return report, result, commands, reads


def test_dns_static_write_partial_receipt_and_no_following_commands(tmp_path, monkeypatch, localized):
    cases = (
        ([(5, RAW)], 0, 1, "repair.dns_write.stage_set"),
        ([(0, RAW), (5, RAW)], 1, 2, "repair.dns_write.stage_add"),
        ([(0, RAW), (0, RAW), (5, RAW)], 2, 3, "repair.dns_write.stage_add"),
        ([(0, RAW), (0, "syntax is incorrect " + RAW)], 1, 2, "repair.dns_write.stage_add"),
        ([(0, RAW), (-1, RAW)], 1, 2, "repair.dns_write.stage_add"),
        ([(-2, RAW)], 0, 1, "repair.dns_write.stage_set"),
        ([(0, RAW), RuntimeError("PRIVATE-DNS-EXCEPTION")], 1, 2, "repair.dns_write.stage_add"),
    )
    for lang in ("en", "zh"):
        i18n.set_language(lang)
        for i, (responses, returned, attempted, stage_key) in enumerate(cases):
            report, result, commands, reads = _run(
                tmp_path / f"{lang}-{i}", monkeypatch, STATIC, responses, [ORIGINAL, ORIGINAL])
            assert result.state is ActionState.FAILED and result.verified is None
            assert report.partial and report.fail_count == 1 and report.ok_count == 0
            stage = i18n.t(stage_key, index=attempted)
            assert i18n.t("repair.dns_write.failed", stage=stage, returned=returned,
                          total=3, remaining=3-attempted) in result.error
            assert i18n.t("repair.dns_write.failure_next") in result.error
            assert commands.call_args_list == STATIC_CALLS[:attempted]
            assert reads.call_count == 2  # backup + fresh pre-write guard only
            assert not result.detail  # exception path remains unchanged


def test_dns_write_success_readback_and_automatic_failure(tmp_path, monkeypatch, localized):
    for lang in ("en", "zh"):
        i18n.set_language(lang)
        for action_id, planned, final in ((STATIC, STATIC_CALLS, STATIC_FINAL),
                                         (AUTO, AUTO_CALLS, AUTO_FINAL)):
            for ok in (True, False):
                # A returned command sequence is never a substitute for the existing readback.
                end = final if ok else ORIGINAL
                report, result, commands, reads = _run(
                    tmp_path / f"{lang}-{action_id}-{ok}", monkeypatch, action_id,
                    [(0, RAW)] * len(planned), [ORIGINAL, ORIGINAL, end])
                assert result.state is (ActionState.APPLIED if ok else ActionState.FAILED)
                assert result.verified is ok and report.partial is (not ok)
                assert report.ok_count == int(ok) and report.fail_count == int(not ok)
                assert result.message == i18n.t("repair.dns_write.returned",
                                               completed=len(planned), total=len(planned))
                assert i18n.t("repair.dns_write.output_omitted") in result.detail
                assert commands.call_args_list == planned and reads.call_count == 3
                if not ok:
                    assert i18n.t("msg.dns_config.mismatch") in result.error
        for i, failure in enumerate(((5, RAW), (-1, RAW), RuntimeError("PRIVATE-DNS-EXCEPTION"))):
            report, result, commands, reads = _run(
                tmp_path / f"{lang}-auto-failure-{i}", monkeypatch, AUTO, [failure], [ORIGINAL, ORIGINAL])
            assert result.state is ActionState.FAILED and result.verified is None
            assert report.partial and report.fail_count == 1
            assert i18n.t("repair.dns_write.failed", stage=i18n.t("repair.dns_write.stage_auto"),
                          returned=0, total=1, remaining=0) in result.error
            assert commands.call_args_list == AUTO_CALLS and reads.call_count == 2


def test_dns_write_guard_and_actual_bilingual_tooltip(tmp_path, monkeypatch, localized):
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.repair import ActionRow
    from core.action_ids import ACTIONS

    app = QApplication.instance() or QApplication(["dns-write-receipt", "-platform", "offscreen"])
    for lang in ("en", "zh"):
        i18n.set_language(lang)
        for action_id in (STATIC, AUTO):
            report, result, commands, reads = _run(
                tmp_path / f"{lang}-{action_id}-guard", monkeypatch, action_id, [],
                [ORIGINAL, RuntimeError("PRIVATE-DNS-READ")])
            assert result.state is ActionState.FAILED and result.verified is None
            assert i18n.t("repair.dns_write.prepare_unconfirmed") in result.error
            assert reads.call_count == 2
            commands.assert_not_called()

        report, result, commands, reads = _run(
            tmp_path / f"{lang}-partial", monkeypatch, STATIC,
            [(0, RAW), RuntimeError("PRIVATE-DNS-EXCEPTION")], [ORIGINAL, ORIGINAL])
        row = ActionRow(ACTIONS[STATIC])
        row.show()
        try:
            row.set_state(result)
            app.processEvents()
            assert row.state_label.toolTip() == result.error
            assert i18n.t("repair.dns_write.stage_add", index=2) in row.state_label.toolTip()
            assert i18n.t("repair.dns_write.failure_next") in row.state_label.toolTip()
            assert "PRIVATE-DNS" not in row.state_label.toolTip()
            assert commands.call_args_list == STATIC_CALLS[:2] and reads.call_count == 2
        finally:
            row.close()
            row.deleteLater()
            app.processEvents()


def test_dns_write_shared_default_helper_retains_rollback_contract(monkeypatch):
    # Default shared helper behavior is deliberately unchanged. Actual
    # rollback identity/backup/readback tests cover the rollback caller.
    outputs = Mock(side_effect=[(0, "RAW-FIRST"), (0, "RAW-SECOND"), (0, "RAW-THIRD")])
    monkeypatch.setattr(pw, "run_cmd", outputs)
    assert base.netsh_dns_static("EXAMPLE", [A, B, C], registration_mode="primary") == "RAW-FIRSTRAW-SECONDRAW-THIRD"
    assert outputs.call_args_list == STATIC_CALLS
    sentinel = RuntimeError("legacy rollback exception")
    failing = Mock(side_effect=[(0, "RAW-FIRST"), sentinel])
    monkeypatch.setattr(pw, "run_cmd", failing)
    with pytest.raises(RuntimeError) as error:
        base.netsh_dns_static("EXAMPLE", [A, B, C], registration_mode="primary")
    assert error.value is sentinel and failing.call_args_list == STATIC_CALLS[:2]
    auto = Mock(return_value=(0, "RAW-AUTO"))
    monkeypatch.setattr(pw, "run_cmd", auto)
    assert base.netsh_dns_dhcp("EXAMPLE", registration_mode="primary") == "RAW-AUTO"
    assert auto.call_args_list == AUTO_CALLS
