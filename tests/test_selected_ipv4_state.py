"""Bound local IPv4 state facts; no live Windows or network operations."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw, i18n
from core.checks.adapter_check import AdapterCheck
from core.checks.ip_check import IpConfigCheck
from core.models import DiagnosticReport
from core.rootcause import analyze,suggested_repair_actions
from app import i18n_en,i18n_zh

IP="192.0.2.10"
IDX=17


def row(state,*,address=IP,index=IDX):
    return {"IPAddress":address,"InterfaceIndex":index,"PrefixLength":24,"AddressState":state}


@pytest.mark.parametrize("raw,expected",[
    (0,"invalid"),(1,"tentative"),(2,"duplicate"),(3,"deprecated"),(4,"preferred"),
    ("Invalid","invalid"),("Tentative","tentative"),("Duplicate","duplicate"),
    ("Deprecated","deprecated"),("Preferred","preferred"),(None,None),(True,None),(2.0,None),
    ("2",None),("unknown",None),(" Preferred ",None),(5,None),([],None),
])
def test_exact_address_and_interface_binding(raw,expected):
    assert pw._bound_first_ipv4_state([row(raw)],IDX,IP)==expected
    assert pw._bound_first_ipv4_state([row(raw,index=18)],IDX,IP) is None
    assert pw._bound_first_ipv4_state([row(raw,index=True)],1,IP) is None
    assert pw._bound_first_ipv4_state([row(raw),row(raw,index=18)],IDX,IP) is None
    assert pw._bound_first_ipv4_state([row(raw),row("Preferred")],IDX,IP) is None
    assert pw._bound_first_ipv4_state([row(raw)],str(IDX),IP) is None
    assert pw._bound_first_ipv4_state([row(raw,address="192.0.2.010")],IDX,"192.0.2.010") is None
    assert pw._bound_first_ipv4_state([row(raw)],IDX,"192.0.2.11") is None


def test_collect_preserves_existing_ipv4_order_selection_and_fields(monkeypatch):
    raw={"Name":"EXAMPLE","InterfaceDescription":"physical example","Status":"Up","ifIndex":IDX,
         "InterfaceGuid":"test-guid","Ips":[row(2),row(4,address="192.0.2.11")],"Ips6":[],
         "Gateway":{"NextHop":"192.0.2.1","RouteMetric":10,"InterfaceMetric":10},
         "InterfaceMetric":10,"Dns":[],"NlMtu":1500}
    def fake(script,*,timeout,require_output):
        assert timeout==40 and require_output is True
        assert "PrefixOrigin, SuffixOrigin, AddressState" in script
        return [raw]
    mock=Mock(side_effect=fake);monkeypatch.setattr(pw,"run_ps_json",mock)
    a=pw.collect_adapters()[0]
    assert a.ipv4==[IP,"192.0.2.11"] and a.primary_ipv4==IP
    assert a.gateway=="192.0.2.1" and a.mtu==1500
    assert a.ipv4_primary_address_state=="duplicate"
    assert pw.primary_adapter([a]) is a and a.to_dict()["ipv4_primary_address_state"]=="duplicate"
    raw["Ips"]=[dict(row(4),InterfaceIndex=17)]
    raw["Ips"][0].pop("AddressState")
    legacy=pw.collect_adapters()[0]
    assert legacy.primary_ipv4==IP and legacy.ipv4_primary_address_state is None
    assert mock.call_count==2


def test_report_state_is_neutral_preserves_action_and_score(monkeypatch):
    forbidden=Mock(side_effect=AssertionError("no live query"))
    monkeypatch.setattr(pw,"collect_adapters",forbidden)
    base=pw.AdapterInfo(name="EXAMPLE",status="Up",if_index=IDX,interface_guid="test-guid",
                        ipv4=[IP],prefix_len=24,gateway="192.0.2.1",ipv4_dhcp_enabled=True,dns_v4=["192.0.2.53"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    def result(ad,check):
        return check.run(SimpleNamespace(adapters=[ad],primary=ad,windows_connectivity_status=lambda:"unknown"))
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            for check in (IpConfigCheck(),AdapterCheck()):
                old=result(base,check)
                old_score=DiagnosticReport(results=[old]).score
                for state in ("invalid","tentative","duplicate","deprecated","preferred",None,"private sentinel",True,2,[]):
                    ad=replace(base,ipv4_primary_address_state=state)
                    candidate=result(ad,check)
                    assert candidate.severity is old.severity and candidate.advice==old.advice and candidate.action_ids==old.action_ids
                    assert DiagnosticReport(results=[candidate]).score==old_score
                    assert suggested_repair_actions(DiagnosticReport(results=[candidate]))==suggested_repair_actions(DiagnosticReport(results=[old]))
                    metric,=[m for m in candidate.metrics if m.name=="metric.ipv4_address_state"]
                    key=state if state in ("invalid","tentative","duplicate","deprecated","preferred") else "unknown"
                    assert metric.value==i18n.t("check.ip.state."+key) and metric.ok is None
                    expected_state=state if key!="unknown" else None
                    assert candidate.evidence["primary"]["ipv4_primary_address_state"]==expected_state
                    assert candidate.evidence["adapters"][0]["ipv4_primary_address_state"]==expected_state
                    assert "private sentinel" not in repr(candidate.evidence)
                    metric4,=[m for m in candidate.metrics if m.name=="metric.ipv4"]
                    if state in ("invalid","tentative","duplicate","deprecated"):
                        assert metric4.ok is None
                        if isinstance(check,IpConfigCheck):assert candidate.summary_key=="check.ip.summary_address_state"
                    else:
                        assert metric4.ok is True
    finally:i18n.set_language(previous)
    forbidden.assert_not_called()
