"""Neutral secondary-link-local observations; use only synthetic snapshots."""
from __future__ import annotations

import html
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import i18n
from core.checks._secondary_ipv4 import secondary_ipv4_metrics
from core.checks.adapter_check import AdapterCheck
from core.checks.ip_check import IpConfigCheck
from core.models import DiagnosticReport, Severity
from core.platform_win import AdapterInfo
from core.rootcause import suggested_repair_actions

NAME = "metric.secondary_ipv4_link_local"
SUMMARY = "check.secondary_ipv4.summary"


def adapter(index=1, **kwargs):
    values = dict(name=f"Adapter {index}", status="Up", if_index=index,
                  ipv4=["192.0.2.20"], prefix_len=24, gateway="192.0.2.1",
                  ipv4_dhcp_enabled=True, dhcp=True, dns_v4=["192.0.2.1"])
    values.update(kwargs)
    return AdapterInfo(**values)


def context(primary, *secondary):
    return SimpleNamespace(primary=primary, adapters=[primary, *secondary] if primary else [],
                           allow_probe=False, windows_connectivity_status=Mock(return_value="unknown"))


def observations(result):
    return [m for m in result.metrics if m.name == NAME]


@pytest.mark.parametrize("check,primary_name,secondary_name", [
    (IpConfigCheck, "Wi-Fi", "Ethernet"), (AdapterCheck, "Wi-Fi", "Ethernet"),
    (IpConfigCheck, "Ethernet", "Wi-Fi"), (AdapterCheck, "Ethernet", "Wi-Fi"),
])
def test_healthy_primary_does_not_hide_secondary(check, primary_name, secondary_name):
    primary = adapter(3, name=primary_name)
    secondary = adapter(7, name=secondary_name, ipv4=["169.254.12.3", "169.254.0.1"],
                        prefix_len=16, gateway="", ipv4_dhcp_enabled=True, dhcp=False,
                        ipv6=["2001:db8::3"])
    baseline = check().run(context(primary, adapter(7, name=secondary_name)))
    ctx = context(primary, secondary)
    result = check().run(ctx)
    row, = observations(result)
    assert row.value == f"{secondary_name!r} [ifIndex 7]"
    assert row.note == "check.secondary_ipv4.dhcp_enabled" and row.ok is None
    assert result.summary_key == SUMMARY and result.summary_args == {"n": 1}
    assert result.severity is baseline.severity is Severity.OK
    assert result.action_ids == baseline.action_ids == []
    assert result.advice == baseline.advice and result.evidence["primary"] == baseline.evidence["primary"]
    assert result.evidence["adapters"] == [primary.to_dict(), secondary.to_dict()]
    assert result.metrics[:-1] == baseline.metrics
    assert DiagnosticReport(results=[result]).score == DiagnosticReport(results=[baseline]).score
    assert suggested_repair_actions(DiagnosticReport(results=[result])) == []
    assert ctx.windows_connectivity_status.call_count == (1 if check is AdapterCheck else 0)


@pytest.mark.parametrize("enabled,origin,expected", [
    (True, False, "dhcp_enabled"), (False, True, "dhcp_disabled"), (None, True, "dhcp_unknown"),
    ("Enabled", True, "dhcp_unknown"),
])
def test_configured_dhcp_state_not_address_origin(enabled, origin, expected):
    primary = adapter(1)
    secondary = adapter(2, ipv4=["169.254.255.255"], ipv4_dhcp_enabled=enabled, dhcp=origin)
    rows, count = secondary_ipv4_metrics([primary, secondary], primary)
    assert count == 1 and len(rows) == 1
    assert rows[0].note.endswith(expected) and rows[0].ok is None


@pytest.mark.parametrize("values,reason", [
    ([], "empty"), (["169.254.1.2", "192.0.2.4"], "mixed"), (["169.254.x.2"], "malformed"),
    (["169.254.1.2/16"], "prefix in address"), (["::ffff:169.254.1.2"], "IPv6 mapped"),
    (["169.253.255.255"], "outside low"), (["169.255.0.0"], "outside high"),
    (["169.254.1.2", ""], "blank member"), ([169254], "numeric member"),
    (None, "None"), ("169.254.1.2", "string instead of list"), (("169.254.1.2",), "tuple"),
])
def test_empty_malformed_or_mixed_address_list_no_inference(values, reason):
    primary = adapter(1)
    other = adapter(2, ipv4=values)
    assert secondary_ipv4_metrics([primary, other], primary) == ([], 0), reason


def test_virtual_down_duplicate_or_ambiguous_interfaces_excluded():
    primary = adapter(1)
    apipa = ["169.254.0.0"]
    rows = [primary, adapter(1, ipv4=apipa), adapter(2, ipv4=apipa, is_virtual=True),
            adapter(3, ipv4=apipa, status="Disconnected"), adapter(4, ipv4=apipa),
            adapter(4, ipv4=apipa), adapter(0, ipv4=apipa), adapter(5, ipv4=apipa, name=""),
            adapter(6, ipv4=apipa)]
    result, count = secondary_ipv4_metrics(rows, primary)
    assert count == len(result) == 1 and result[0].value.endswith("[ifIndex 6]")
    assert secondary_ipv4_metrics(rows, adapter(1)) == ([], 0)
    assert secondary_ipv4_metrics(rows, None) == ([], 0)


def test_bounded_display_and_explicit_omitted_count():
    primary = adapter(1)
    others = [adapter(i, ipv4=["169.254.1.2"]) for i in range(2, 14)]
    rows, total = secondary_ipv4_metrics([primary, *others], primary)
    assert total == 12 and len(rows) == 9
    assert all(row.name == NAME and row.ok is None for row in rows[:8])
    assert rows[-1].name == "metric.secondary_ipv4_more" and rows[-1].value == "4"
    result = IpConfigCheck().run(context(primary, *others))
    assert result.summary_args == {"n": 12}


@pytest.mark.parametrize("check", [IpConfigCheck, AdapterCheck])
def test_primary_problem_and_no_primary_unchanged(check):
    primary = adapter(1, ipv4=["169.254.1.2"], prefix_len=16, gateway="")
    other = adapter(2, ipv4=["169.254.2.2"])
    baseline = check().run(context(primary))
    result = check().run(context(primary, other))
    assert result.severity is baseline.severity is Severity.CRITICAL
    assert result.action_ids == baseline.action_ids and result.advice == baseline.advice
    assert result.summary == baseline.summary and result.summary_key == baseline.summary_key
    assert len(observations(result)) == 1
    empty = check().run(context(None))
    assert empty.severity is Severity.CRITICAL and not observations(empty)


def test_bilingual_neutral_render_and_literal_escaped_interface_name():
    from app import report as export
    from app.ui.pages.diagnose import DiagnosePage
    from app.ui.i18n_ui import tr_result_summary
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(["secondary-test", "-platform", "offscreen"])

    class State(QObject):
        report_changed = Signal(object)
        report_historical = False

    primary = adapter(1)
    other = adapter(2, name="Wired <img src=x>\n\u202e", ipv4=["169.254.1.3"])
    result = IpConfigCheck().run(context(primary, other))
    row, = observations(result)
    assert "\n" not in row.value and "\u202e" not in row.value
    assert "[ifIndex 2]" in row.value and "\\n" in row.value and "\\u202e" in row.value
    original = i18n.get_language()
    state = State()
    state.report = DiagnosticReport(results=[result])
    page = DiagnosePage(state)
    page.show()
    app.processEvents()
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            page.retranslate()
            app.processEvents()
            assert tr_result_summary(result) == i18n.t(SUMMARY, n=1)
            note = i18n.t(row.note)
            report_html = export._metrics_html([row])
            assert html.escape(row.value) in report_html and html.escape(note) in report_html
            assert '<img src=x>' not in report_html and 'class="mono na"' in report_html
            assert row.note not in report_html
            assert export._metric_note(row) == note
            text = export._build_text(DiagnosticReport(results=[result]))
            assert row.value in text and note in text
            detail = DiagnosePage._render_html(None, result)
            part = next(x for x in detail.split("<tr>") if html.escape(row.value) in x)
            assert html.escape(note) in part and "<img src=x>" not in part
            assert i18n.t("diagnose.metric_indicator.attention") not in part
            assert i18n.t("diagnose.metric_indicator.expected") not in part
            plain = page.detail_view.toPlainText()
            assert row.value in plain and note in plain
            assert not page.btn_proxy_settings.isVisible()
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(original)
        app.processEvents()
