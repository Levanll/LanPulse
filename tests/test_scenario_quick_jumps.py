"""The symptom shortcuts navigate only; no system or network tests."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from core import i18n, platform_win as pw
from app import i18n_en, i18n_zh


@pytest.mark.parametrize("language", ["en", "zh"])
def test_quick_jumps_no_actions_preserve_results(language, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    from core.scenarios import all_scenarios
    from core.dns_policy_hint import DnsPolicyHint
    from core.proxy_environment import ProxyEnvironment, VariableState
    from core.lan_route_hint import RouteHint
    import socket

    for owner, name in ((pw, "run_ps_json"), (pw, "run_cmd"), (pw, "collect_adapters"),
                        (socket, "socket"), (socket, "getaddrinfo")):
        monkeypatch.setattr(owner, name, Mock(side_effect=AssertionError("unexpected actual query")))
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    app = QApplication.instance() or QApplication(["quick-jumps", "-platform", "offscreen"])
    page = None
    try:
        i18n.set_language(language)
        sentinel = object()
        page = ScenarioPage(SimpleNamespace(report=sentinel))
        page.setStyleSheet(QSS)
        page.resize(810, 640)
        page.show()
        app.processEvents()
        assert (page.width(), page.height()) == (810, 640)
        scroll = page._scenario_scroll
        spies = [QSignalSpy(getattr(page, name)) for name in (
            "scenario_chosen", "diagnostics_requested", "wlan_history_requested",
            "wifi_availability_requested", "net_device_codes_requested", "proxy_env_requested",
            "dns_policy_requested", "dns_suffix_requested", "ip_states_requested", "destination_requested",
            "lan_route_requested", "lan_route_cancel_requested", "observation_requested",
            "observation_stop_requested", "portal_hint_requested", "portal_hint_stop_requested",
            "network_profiles_requested", "network_profiles_stop_requested")]
        page.destination_input.setText("example.invalid")
        page.lan_route_input.setText("192.168.1.70")
        page.begin_lan_route(page.lan_route_input.text())
        page.finish_lan_route(RouteHint(17, 24, "on_link"))
        page.finish_proxy_env(ProxyEnvironment(process=(VariableState.CONFIGURED,) * 4))
        page.finish_dns_policy(DnsPolicyHint("partial", (256, 1, 254, 1)))
        app.processEvents()
        original = (page.lan_route_input.text(), page._lan_route_result, page._proxy_env, page._dns_policy)
        targets = ((page.btn_jump_proxy, page.proxy_env_hint, page.btn_proxy_env, "proxy"),
                   (page.btn_jump_lan, page.lan_route_hint, page.lan_route_input, "lan"),
                   (page.btn_jump_dns, page.dns_policy_hint, page.btn_dns_policy, "dns"))
        rendered = (page.proxy_env_result.text(), page.lan_route_result.text(), page.dns_policy_result.text())
        assert all(rendered)
        assert (page.width(), page.height()) == (810, 640)
        for action in ("keyboard", "mouse"):
            for button, hint, target, key in targets:
                assert button.isVisible() and button.isEnabled()
                assert button.accessibleName() == button.text()
                assert button.accessibleDescription() == i18n.t("scenario.jump_" + key + "_description")
                button.setFocus()
                if action == "keyboard":
                    QTest.keyClick(button, Qt.Key.Key_Space)
                else:
                    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                app.processEvents()
                assert target.hasFocus()
                for widget in (hint, target):
                    start = widget.mapTo(scroll.viewport(), widget.rect().topLeft())
                    end = widget.mapTo(scroll.viewport(), widget.rect().bottomRight())
                    assert start.y() >= 0 and end.y() < scroll.viewport().height()
                assert scroll.horizontalScrollBar().maximum() == 0
                assert rendered == (page.proxy_env_result.text(), page.lan_route_result.text(), page.dns_policy_result.text())
                assert page.destination_input.text() == "example.invalid"
        for button, hint, target, _ in targets:
            target.setEnabled(False)
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)
            app.processEvents()
            assert button.hasFocus() and not target.isEnabled()
            for widget in (hint, target):
                start = widget.mapTo(scroll.viewport(), widget.rect().topLeft())
                end = widget.mapTo(scroll.viewport(), widget.rect().bottomRight())
                assert start.y() >= 0 and end.y() < scroll.viewport().height()
            target.setEnabled(True)
        assert original == (page.lan_route_input.text(), page._lan_route_result, page._proxy_env, page._dns_policy)
        page.begin_dns_policy()
        page.btn_jump_dns.setFocus()
        QTest.keyClick(page.btn_jump_dns, Qt.Key.Key_Space)
        app.processEvents()
        assert page.btn_jump_dns.hasFocus() and not page.btn_dns_policy.isEnabled()
        assert page._dns_policy_loading
        assert page.btn_dns_policy.mapTo(scroll.viewport(), page.btn_dns_policy.rect().topLeft()).y() >= 0
        page.finish_dns_policy(DnsPolicyHint("partial", (256, 1, 254, 1)))
        i18n.set_language("zh" if language == "en" else "en")
        page.retranslate()
        app.processEvents()
        assert page.jump_hint.text() == i18n.t("scenario.jump_hint")
        assert original == (page.lan_route_input.text(), page._lan_route_result, page._proxy_env, page._dns_policy)
        assert [card.scenario.scenario_id for card in page._cards] == [s.scenario_id for s in all_scenarios()]
        assert page.state.report is sentinel
        assert all(spy.count() == 0 for spy in spies)
        for owner, name in ((pw, "run_ps_json"), (pw, "run_cmd"), (pw, "collect_adapters"),
                            (socket, "socket"), (socket, "getaddrinfo")):
            getattr(owner, name).assert_not_called()
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(previous)
        app.processEvents()
