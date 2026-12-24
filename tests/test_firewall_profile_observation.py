"""Exact Windows-reported firewall profile observations; no native calls."""
from __future__ import annotations

from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.checks.firewall_check import FirewallCheck, parse_firewall_profiles
from core.firewall_repair_evidence import parse_firewall_profiles_strict
from core.models import CheckResult, DiagnosticReport, Severity
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions

ID = "firewall.ensure_enabled"
NAMES = ("Domain", "Private", "Public")
KEYS = ("domain", "private", "public")


@pytest.fixture
def no_native(monkeypatch):
    guard = Mock(side_effect=AssertionError("unexpected native command"))
    for name in ("run_cmd", "run_ps_json", "collect_adapters"):
        monkeypatch.setattr(pw, name, guard)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    yield guard
    guard.assert_not_called()


def english(states=("OFF", "OFF", "OFF")):
    return "".join(f"{name} Profile Settings:\nState : {value}\n"
                   for name, value in zip(NAMES, states) if value is not None)


def chinese(states=("关闭", "关闭", "关闭")):
    headings = ("域配置文件 设置", "专用配置文件设置", "公用配置文件 设置")
    return "".join(f"{name}：\r\n状态               {value}\r\n"
                   for name, value in zip(headings, states) if value is not None)


def observed(text, rc=0):
    ctx = SimpleNamespace(cmd=Mock(return_value=(rc, text)), elevated=False)
    result = FirewallCheck().run(ctx)
    ctx.cmd.assert_called_once_with(("netsh", "advfirewall", "show", "allprofiles"), timeout=20)
    return result


def report(*rows):
    return DiagnosticReport(results=list(rows))


def test_complete_firewall_observations_match_existing_strict_repair_grammar(no_native):
    all_on = dict.fromkeys(KEYS, "ON")
    all_off = dict.fromkeys(KEYS, "OFF")
    mixed = {"domain": "ON", "private": "OFF", "public": "ON"}
    for out, expected, severity, score, actions in (
        (english(("ON", "ON", "ON")), all_on, Severity.OK, 100, []),
        (chinese(("启用", "打开", "开启")), all_on, Severity.OK, 100, []),
        (english(), all_off, Severity.WARN, 82, [ID]),
        (chinese(), all_off, Severity.WARN, 82, [ID]),
        (english(("ON", "OFF", "ON")), mixed, Severity.INFO, 96, []),
        (chinese(("打开", "关闭", "启用")), mixed, Severity.INFO, 96, []),
    ):
        assert parse_firewall_profiles_strict(out) == expected
        r = observed(out)
        assert r.severity is severity and report(r).score == score
        assert r.evidence["confirmed_profile_states"] == expected
        assert r.evidence["unverified_profile_count"] == 0
        assert r.action_ids == actions and suggested_repair_actions(report(r)) == actions
        assert analyze([r]).actions() == actions


def test_duplicate_firewall_blocks_and_state_rows_are_unconfirmed_even_when_agree(no_native):
    baseline = english()
    extras = ("State : OFF\n", "State : ON\n",
              "Public Profile Settings:\nState : OFF\n",
              "Public Profile Settings:\n")
    for extra in extras:
        out = baseline + extra
        with pytest.raises(ValueError):
            parse_firewall_profiles_strict(out)
        r = observed(out)
        assert r.severity is Severity.INFO and report(r).score == 96
        assert r.evidence["unverified_profile_count"] == 1
        assert r.evidence["profiles"]["public"]["state_conflict"] == "true"
        assert r.evidence["profiles"]["public"]["state"] == "OFF"
        assert "confirmed_profile_states" not in r.evidence
        assert len(r.metrics) == 2 and r.action_ids == []
        assert suggested_repair_actions(report(r)) == [] and analyze([r]).root_causes == []


def test_malformed_firewall_scope_returns_no_fabricated_profile_state(no_native):
    good = english()
    variants = [
        good.replace("Domain Profile Settings", "Unexpected Domain Profile Settings"),
        good.replace("Private Profile Settings", "Guest Profile Settings"),
        good.replace("Public Profile Settings:", "Public Profile Settings: extra"),
        # The legacy repair parser may ignore foreign headings; diagnosis must
        # not borrow their State for an earlier recognized empty block.
        *(good.replace("State : OFF\n", heading + "\nState : OFF\n", 1)
          for heading in ("Guest Profile:", "Guest Profile", "Profile: Guest",
                          "Guest/Profile!", "Guest:", "Unsupported heading",
                          "State Guest Profile:", "Statement of Guest Profile:",
                          "访客配置：", "未知标题：", "Settings:", "Logging:")),
        good + "Ok.\nPublic Profile Settings:\nState : OFF\n",
        "State : OFF\n" + good,
        good + "An error occurred: synthetic\n",
        good.replace("\n", "\u2028"),
        good.replace("\n", "\r"),
        good + "\x00",
        good + "x" * 32769,
    ]
    for out in variants:
        assert parse_firewall_profiles(out) == {}
        r = observed(out)
        assert r.severity is Severity.SKIP and r.action_ids == []
        assert "confirmed_profile_states" not in r.evidence
        assert len(r.metrics) == 1 and r.metrics[0].name == "metric.return_code"
        assert not analyze([r]).root_causes
    for rc, out in ((True, good), (0, None), ("0", good)):
        r = observed(out, rc)
        assert r.severity is Severity.SKIP and r.action_ids == []
        assert "confirmed_profile_states" not in r.evidence


def test_legitimate_partial_firewall_rows_and_policy_conflicts_remain_separate(no_native):
    cases = [
        (english(("OFF", None, None)), Severity.INFO, 2, 1),
        (english(("ON", None, None)), Severity.SKIP, 2, 1),
        (english(("OFF", "Enabled", None)), Severity.INFO, 2, 1),
        (chinese(("关闭", None, "开启")), Severity.INFO, 1, 2),
    ]
    for out, sev, unknown, count in cases:
        r = observed(out)
        assert r.severity is sev and r.evidence["unverified_profile_count"] == unknown
        assert len(r.metrics) == count and r.action_ids == []
        assert "confirmed_profile_states" not in r.evidence
    # Standard inert sections and rows preserve complete profiles. A profile
    # term in a recognized value (not a heading) does not open a foreign scope.
    en_block = (
        "-----\nState : OFF\nFirewall Policy  BlockInbound,AllowOutbound\n"
        "Settings:\nLocalFirewallRules N/A (GPO-store only)\n"
        "LocalConSecRules N/A (GPO-store only)\nInboundUserNotification Enable\n"
        "RemoteManagement Not Configured\nUnicastResponseToMulticast Enable\n"
        "Logging:\nLogAllowedConnections Disable\nLogDroppedConnections Disable\n"
        "FileName  C:\\synthetic\\Guest Profile\\firewall.log\nMaxFileSize 4096\n"
    )
    zh_block = (
        "-----\n状态：关闭\n防火墙策略  阻止入站,允许出站\n"
        "设置：\n本地防火墙规则  未配置\n本地连接安全规则  未配置\n"
        "入站用户通知  启用\n远程管理  未配置\n对多播的单播响应  启用\n"
        "日志记录：\n记录允许的连接  禁用\n记录丢弃的连接  禁用\n"
        "文件名  C:\\synthetic\\访客配置\\firewall.log\n最大文件大小  4096\n"
    )
    for full in (
        "".join(f"{name} Profile Settings:\n{en_block}" for name in NAMES) + "Ok.\n",
        "".join(f"{name}：\n{zh_block}" for name in ("域配置文件设置", "专用配置文件设置", "公用配置文件设置")) + "确定。\n",
    ):
        r = observed(full)
        assert r.severity is Severity.WARN
        assert r.evidence["confirmed_profile_states"] == dict.fromkeys(KEYS, "OFF")
        assert r.action_ids == [ID]
        assert suggested_repair_actions(report(r)) == [ID]

    out = english(("ON", "ON", "ON")) + "Firewall Policy : BlockInbound,AllowOutbound\nFirewall Policy : AllowInbound,AllowOutbound\n"
    r = observed(out)
    assert r.severity is Severity.OK and r.evidence["confirmed_profile_states"] == dict.fromkeys(KEYS, "ON")
    assert r.evidence["profiles"]["public"]["policy_conflict"] == "true"
    assert r.metrics[-1].note == i18n.t("value.inbound_unknown")


def test_current_firewall_evidence_roundtrip_and_contradictory_history_fail_closed(no_native):
    r = observed(english())
    new = CheckResult.from_dict(json.loads(json.dumps(r.to_dict())))
    assert new.evidence == r.evidence and analyze([new]).actions() == [ID]
    assert suggested_repair_actions(report(new)) == [ID]
    variants = [
        lambda x: x.evidence.pop("confirmed_profile_states"),
        lambda x: x.evidence.update(confirmed_profile_states={"domain": "OFF", "private": "OFF"}),
        lambda x: x.evidence["confirmed_profile_states"].update(public=False),
        lambda x: x.evidence["confirmed_profile_states"].update(public="ON"),
        lambda x: x.evidence["profiles"]["public"].update(state="ON"),
        lambda x: x.evidence["profiles"]["public"].update(state_conflict="true"),
        lambda x: x.evidence.update(returncode=False),
        lambda x: x.evidence.update(unverified_profile_count=False),
        lambda x: x.evidence.update(unverified_profile_count=1),
        lambda x: setattr(x, "error", "synthetic failed check"),
        lambda x: setattr(x, "summary_key", "check.firewall.summary_part_off"),
        lambda x: setattr(x, "summary_args", {"profiles_parts": ["profile.private"]}),
        lambda x: setattr(x, "action_ids", []),
        lambda x: setattr(x, "severity", Severity.CRITICAL),
    ]
    for mutate in variants:
        bad = deepcopy(new)
        mutate(bad)
        a = analyze([bad])
        assert not a.root_causes and a.actions() == []
        assert suggested_repair_actions(report(bad)) == []


def test_duplicate_or_unrelated_firewall_recommendations_do_not_consume_other_actions(no_native):
    good = observed(english())
    stale = CheckResult("firewall", "old", "old", severity=Severity.WARN,
                        action_ids=[ID], summary="old all-off")
    independent = CheckResult("dns_resolve", "dns", "network", severity=Severity.WARN,
                              action_ids=[ID, "dns.flush_cache"])
    for rows in ([stale, good, independent], [good, stale, independent],
                 [good, deepcopy(good), independent], [independent]):
        a = analyze(rows)
        assert all(x.rule_id != "firewall_off" for x in a.root_causes)
        assert ID not in a.actions()
        assert suggested_repair_actions(report(*rows)) == ["dns.flush_cache"]
        assert all(ID not in x["action_ids"] for x in a.to_dict()["root_causes"])
    assert suggested_repair_actions(report(good, independent)) == [ID, "dns.flush_cache"]
    old = Analysis(root_causes=[RootCause("firewall_off", "t", "i", "a",
                                          action_ids=[ID, "dns.flush_cache"])])
    assert old.actions() == ["dns.flush_cache"]
    assert old.to_dict()["root_causes"][0]["action_ids"] == ["dns.flush_cache"]


def test_firewall_bilingual_observation_and_root_cause_copy_are_not_reachability_proof(no_native):
    previous = i18n.get_language()
    try:
        for lang, out in (("en", english()), ("zh", chinese())):
            i18n.set_language(lang)
            result = observed(out)
            labels = i18n.t("sep.list").join(i18n.t("profile." + k) for k in KEYS)
            assert result.summary == i18n.t("check.firewall.summary_all_off", profiles=labels)
            assert result.detail.endswith(i18n.t("check.firewall.detail.note"))
            assert result.advice == [i18n.t("check.firewall.advice.all_off")]
            cause, = analyze([result]).root_causes
            assert cause.confidence == "high" and cause.excluded == []
            assert cause.title_key == "rootcause.firewall_off.title"
            assert cause.impact_key == "rootcause.firewall_off.impact"
            assert cause.action_ids == [ID]
            copy = " ".join((result.summary, result.detail, i18n.t(cause.impact_key)))
            assert ("does not establish" if lang == "en" else "不能说明") in copy
    finally:
        i18n.set_language(previous)
