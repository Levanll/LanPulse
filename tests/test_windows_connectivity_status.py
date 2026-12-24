"""Read-only Windows-reported profile status; no live network calls."""
import pytest
from app import i18n_en, i18n_zh

from core import platform_win as pw
from core import i18n
from core.checks.adapter_check import AdapterCheck
from core.context import DiagnosticContext
from core.models import Severity
from core.scenarios import checks_for



@pytest.mark.parametrize("raw,expected", [
    ({"IPv4": "Internet", "IPv6": "Disconnected"}, "internet"),
    ([{"IPv4": "NoTraffic", "IPv6": "Internet"}], "internet"),
    ([{"IPv4": "Subnet", "IPv6": "LocalNetwork"}, {"IPv4": "Disconnected", "IPv6": "NoTraffic"}], "not_reported"),
    ([], "unknown"),
    (None, "unknown"),
    ({"IPv4": "Internet"}, "unknown"),
    ([{"IPv4": "Internet", "IPv6": "Internet"}, {"IPv4": "Subnet", "IPv6": None}], "unknown"),
    ([{"IPv4": "Internet", "IPv6": "Internet"}, "unexpected"], "unknown"),
    ({"IPv4": "Internet", "IPv6": "unexpected"}, "unknown"),
    ({"IPv4": 3, "IPv6": "Internet"}, "unknown"),
])
def test_windows_profile_status_is_neutral_cached_local_observation(monkeypatch, raw, expected):
    calls = []

    def fake(script, *, timeout, require_output):
        calls.append((script, timeout, require_output))
        assert "Get-NetConnectionProfile -ErrorAction Stop" in script
        assert "Name" not in script and "Interface" not in script
        assert timeout == 5.0 and require_output is True
        return raw

    monkeypatch.setattr(pw, "run_ps_json", fake)
    primary = pw.AdapterInfo(name="synthetic", status="Up", ipv4=["192.0.2.1"], prefix_len=24)
    ctx = DiagnosticContext(elevated=False, hostname="synthetic", os_name="Windows", build=0,
                            _adapters=[primary], allow_probe=False, region_override="cn")
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            result = AdapterCheck().run(ctx)
            assert not result.failed and result.severity is Severity.OK
            assert result.action_ids == [] and result.advice == []
            assert result.evidence == {
                "adapters": [primary.to_dict()],
                "primary": {**primary.to_dict(), "dhcp_renew_qualified": False},
            }
            assert result.evidence["primary"]["dhcp_renew_qualified"] is False
            status = next(m for m in result.metrics if m.name == "metric.windows_connectivity")
            assert status.value == i18n.t("check.adapter.windows_connectivity." + expected)
            assert not status.value.startswith("⟦") and status.ok is None
        assert ctx.windows_connectivity_status() == expected
        assert len(calls) == 1
    finally:
        i18n.set_language(original)


def test_windows_status_read_error_does_not_break_adapter_check(monkeypatch):
    def denied(*args, **kwargs):
        raise pw.PowerShellJSONError("private output sentinel")

    monkeypatch.setattr(pw, "run_ps_json", denied)
    ctx = DiagnosticContext(elevated=False, hostname="synthetic", os_name="Windows", build=0,
                            _adapters=[], allow_probe=False)
    result = AdapterCheck().run(ctx)
    assert not result.failed and result.severity is Severity.CRITICAL
    assert result.evidence == {"adapters": []}
    assert "private output sentinel" not in str(result.to_dict())
    assert ctx.windows_connectivity_status() == "unknown"


def test_windows_offline_scenario_is_targeted():
    assert checks_for("windows_offline") == [
        "adapter", "connectivity", "dns_resolve", "proxy", "gateway", "dns_server",
    ]
    assert set(checks_for("windows_offline")) < set(checks_for("full"))
