"""Actual Qt geometry for the two responsive ScenarioPage button rows."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw


def _settle(app):
    from PySide6.QtTest import QTest
    for _ in range(5):
        app.processEvents()
        QTest.qWait(15)


def _size(top, app, width, height):
    top.resize(width, height)
    _settle(app)
    assert (top.width(), top.height()) == (width, height)


def _natural(button):
    return button.minimumSize().expandedTo(button.minimumSizeHint()).expandedTo(button.sizeHint())


def _rows(page):
    root = page.layout()
    nav_layout = root.itemAt(0).widget().layout()
    nav = nav_layout.itemAt(1).layout()
    panel = page.btn_adapter_counter.parentWidget()
    body = panel.layout()
    assert body is panel.body and body.itemAt(4).layout() is not None
    counter = body.itemAt(4).layout()
    return ((nav, (page.btn_jump_proxy, page.btn_jump_lan, page.btn_jump_dns)),
            (counter, (page.btn_adapter_counter, page.btn_adapter_counter_stop)))


def _fit(row, buttons):
    required = [_natural(button) for button in buttons]
    margins = row.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    assert row.count() == len(buttons)
    assert row.hasHeightForWidth()
    gap = row.spacing()
    width = row.geometry().width()
    assert row.minimumSize().width() == max(size.width() for size in required)
    assert row.sizeHint().width() == sum(size.width() for size in required) + gap * (len(buttons) - 1)
    horizontal = width >= sum(size.width() for size in required) + gap * (len(buttons) - 1)
    height = (max(size.height() for size in required) if horizontal else
              sum(size.height() for size in required) + gap * (len(buttons) - 1))
    assert row.heightForWidth(width) == row.minimumHeightForWidth(width) == height
    assert row.geometry().height() >= height
    for index, (button, natural) in enumerate(zip(buttons, required)):
        assert row.itemAt(index).widget() is button
        assert button.isVisible()
        assert button.width() >= natural.width() and button.height() >= natural.height()
        assert row.geometry().contains(button.geometry())
        if index:
            previous = buttons[index - 1]
            if horizontal:
                assert button.x() == previous.x() + previous.width() + gap
                assert abs(button.geometry().center().y() - previous.geometry().center().y()) <= 1
            else:
                assert button.x() == previous.x()
                assert button.y() == previous.y() + previous.height() + gap
        if not horizontal:
            assert button.width() == width
    return horizontal


def _reach(page, app, nav, counter):
    from PySide6.QtCore import QPoint
    # Navigation is outside the scrolling surface; all four corners must
    # remain directly reachable even when the inner content needs scrolling.
    for button in nav:
        for corner in (button.rect().topLeft(), button.rect().topRight(),
                       button.rect().bottomLeft(), button.rect().bottomRight()):
            assert page.rect().contains(button.mapTo(page, corner))
    scroll = page._scenario_scroll
    viewport = scroll.viewport()
    for button in counter:
        # On a genuinely narrower or enlarged viewport, each corner can
        # require its own horizontal scroll. Do not claim simultaneous fit.
        for corner in (button.rect().topLeft(), button.rect().topRight(),
                       button.rect().bottomLeft(), button.rect().bottomRight()):
            pt = button.mapTo(scroll.widget(), corner)
            scroll.ensureVisible(pt.x(), pt.y(), 2, 2)
            _settle(app)
            assert viewport.rect().contains(button.mapTo(viewport, corner))
        if button.width() <= viewport.width() and button.height() <= viewport.height():
            center = button.mapTo(scroll.widget(), QPoint(button.width() // 2, button.height() // 2))
            scroll.ensureVisible(center.x(), center.y(), (button.width() + 1) // 2, (button.height() + 1) // 2)
            _settle(app)
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().topLeft()))
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().bottomRight()))


def _sample(page, app, require_no_horizontal):
    (nav_row, nav), (counter_row, counter) = _rows(page)
    assert nav_row.spacing() == 6 and counter_row.spacing() == 12
    assert all(button.objectName() == "Ghost" and not button.autoDefault() for button in nav + counter)
    for button in nav:
        assert button.accessibleName() == button.text() and button.accessibleDescription()
    assert tuple(button.text() for button in counter) == (
        i18n.t("adapter_counter.start"), i18n.t("adapter_counter.stop"))
    modes = _fit(nav_row, nav), _fit(counter_row, counter)
    if require_no_horizontal:
        assert page._scenario_scroll.horizontalScrollBar().maximum() == 0
    _reach(page, app, nav, counter)
    return modes


def _forbid(monkeypatch):
    import socket
    import subprocess
    forbidden = Mock(side_effect=AssertionError("unexpected live operation"))
    for owner, name in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"),
                        (pw, "collect_adapters"), (socket, "socket"), (socket, "getaddrinfo"),
                        (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(owner, name, forbidden)
    return forbidden


def _ownership_lifecycle(app):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QPushButton, QWidget, QWidgetItem
    from shiboken6 import delete, isValid
    from app.ui.pages.scenario import _ResponsiveButtonRow
    owner = QWidget()
    row = _ResponsiveButtonRow(6)
    owner.setLayout(row)
    released = QPushButton("One", owner)
    retained = QPushButton("Two", owner)
    row.addWidget(released)
    row.addWidget(retained)
    first = row.itemAt(0)
    second = row.itemAt(1)
    assert type(first) is type(second) is QWidgetItem
    assert row.takeAt(-1) is None and row.takeAt(9) is None
    assert row.takeAt(0) is first and row.count() == 1 and row.itemAt(0) is second
    assert isValid(first) and released.parentWidget() is owner
    delete(first)  # The caller owns this taken item, not its button.
    assert not isValid(first) and isValid(released) and released.parentWidget() is owner
    row.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(app)
    assert not isValid(row) and not isValid(second)
    assert isValid(released) and isValid(retained)
    assert released.parentWidget() is owner and retained.parentWidget() is owner
    owner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(app)
    assert not isValid(released) and not isValid(retained)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_responsive_rows_real_standalone_geometry_and_actions(language, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app = QApplication.instance() or QApplication(["responsive-rows", "-platform", "offscreen"])
    forbidden = _forbid(monkeypatch)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    page = None
    try:
        i18n.set_language(language)
        sentinel = object()
        page = ScenarioPage(SimpleNamespace(report=sentinel))
        page.setStyleSheet(QSS)
        page.show()
        page.activateWindow()
        _size(page, app, 1100, 640)
        rows = _rows(page)
        assert _sample(page, app, True) == (True, True)
        _size(page, app, 810, 640)
        assert _sample(page, app, True) == ((False, False) if language == "en" else (True, True))
        nav, counter = rows[0][1], rows[1][1]
        nav[0].setFocus()
        QTest.keyClick(nav[0], Qt.Key.Key_Tab)
        assert nav[1].hasFocus()
        QTest.keyClick(nav[1], Qt.Key.Key_Tab)
        assert nav[2].hasFocus()
        _size(page, app, 570, 460)
        assert nav[2].hasFocus()
        assert _sample(page, app, False)[0] is False
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (nav, counter)
        # Existing signals and idle/running/stopping enablement, with no
        # MainWindow connected to these synthetic clicks.
        start, stop = counter
        start_spy = QSignalSpy(page.adapter_counter_requested)
        stop_spy = QSignalSpy(page.adapter_counter_stop_requested)
        assert start.isEnabled() and not stop.isEnabled()
        start.click()
        assert start_spy.count() == 1 and stop_spy.count() == 0
        page.begin_adapter_counter()
        assert not start.isEnabled() and stop.isEnabled()
        _settle(app)
        _sample(page, app, False)
        stop.click()
        assert start_spy.count() == stop_spy.count() == 1
        page.stop_adapter_counter()
        assert not start.isEnabled() and not stop.isEnabled()
        page.finish_adapter_counter(None)
        assert start.isEnabled() and not stop.isEnabled()
        assert nav[2].hasFocus()
        i18n.set_language("zh" if language == "en" else "en")
        page.retranslate()
        _size(page, app, 810, 640)
        assert nav[2].hasFocus()
        assert _sample(page, app, True) == ((True, True) if language == "en" else (False, False))
        i18n.set_language(language)
        page.retranslate()
        _size(page, app, 1100, 640)
        assert nav[2].hasFocus()
        assert _sample(page, app, True) == (True, True)
        assert page.state.report is sentinel
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (nav, counter)
        forbidden.assert_not_called()
        # Exercise transferred items independently of the live buttons:
        # returned item is the caller's, retained item is disposed on the
        # native row's destruction even if Python still has its wrapper.
        _ownership_lifecycle(app)
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(previous)
        _settle(app)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_responsive_rows_actual_main_font_cycle(language, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from app.ui.theme import QSS
    from core.models import CheckResult, DiagnosticReport, Severity
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["responsive-main", "-platform", "offscreen"])
    forbidden = _forbid(monkeypatch)
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(pw, "computer_name", lambda: "SYNTHETIC-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()
    window = None
    try:
        i18n.set_language(language)
        prefs = Settings(str(tmp_path / "prefs.json"), {"auto_scan_on_start": False,
                         "allow_network_probe": False, "check_updates": False})
        state = state_mod.AppState(settings=prefs)
        window = mw.MainWindow(state, settings=prefs, elevated=False)
        window.setStyleSheet(QSS)
        window.resize(1080, 700)
        window.show()
        window.switch_page(window.PAGE_SCENARIO)
        window.retranslate()
        page = window.scenario_page
        page.retranslate()
        sentinel = DiagnosticReport(results=[CheckResult("synthetic", "Synthetic", "network",
                                    severity=Severity.WARN, summary="Synthetic only")])
        state.report = sentinel
        baseline = sentinel.to_json(indent=2)
        _size(window, app, 1080, 700)
        normal = _sample(page, app, True)
        assert normal == ((False, False) if language == "en" else (True, True))
        rows = _rows(page)
        controls = rows[0][1] + rows[1][1]
        styles = tuple(button.styleSheet() for button in controls)
        normal_font = tuple(button.font().pointSizeF() for button in controls)
        window.activateWindow()
        focused = rows[0][1][2]
        focused.setFocus()
        _settle(app)
        assert focused.hasFocus()
        try:
            for button, style in zip(controls, styles):
                button.setStyleSheet(style + ";font-size:20pt;")
            _size(window, app, 1080, 700)
            assert focused.hasFocus()
            assert all(button.font().pointSizeF() > size for button, size in zip(controls, normal_font))
            enlarged = _sample(page, app, False)
            assert enlarged[0] is False
            i18n.set_language("zh" if language == "en" else "en")
            window.retranslate()
            page.retranslate()
            _size(window, app, 1080, 700)
            assert focused.hasFocus()
            _sample(page, app, False)
        finally:
            for button, style in zip(controls, styles):
                button.setStyleSheet(style)
            i18n.set_language(language)
            window.retranslate()
            page.retranslate()
            _size(window, app, 1080, 700)
        assert focused.hasFocus()
        assert tuple(button.styleSheet() for button in controls) == styles
        assert tuple(button.font().pointSizeF() for button in controls) == normal_font
        assert _sample(page, app, True) == normal
        assert tuple(tuple(pair) for _, pair in _rows(page)) == (rows[0][1], rows[1][1])
        assert state.report is sentinel and sentinel.to_json(indent=2) == baseline
        assert not window._runner.busy
        audit.assert_not_called()
        forbidden.assert_not_called()
    finally:
        if window is not None:
            window.close()
            window.deleteLater()
        i18n.set_language(previous)
        _settle(app)


def test_scaled_scenario_action_labels_before_and_after_resume(monkeypatch):
    """Close every measured width binding without clipping action labels."""
    import re
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QStyle, QStyleOptionButton
    from app.ui.pages.scenario import (
        ScenarioCard, ScenarioPage, _AdapterCounterStartButton, _ScenarioWifiManualGuideButton,
        _ResponsiveButtonRow, _ScenarioWrappedReadButton,
    )
    from app.ui.theme import QSS
    from core import resume_comparison as rc

    app = QApplication.instance() or QApplication(["scaled-action-fit", "-platform", "offscreen"])
    forbidden = _forbid(monkeypatch)
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    previous = i18n.get_language()

    # These exact catalog changes insert line breaks only; action wording,
    # translation keys, button identity and signals remain unchanged.
    original_english = {
        "wlan_history.button": "View recent Wi-Fi connection records",
        "dhcp_history.button": "View recent DHCP client events",
        "wifi_availability.button": "Check why Wi-Fi may be unavailable",
        "net_device_codes.button": "Check network device problem codes",
        "conflict_history.read": "Read recent address-conflict indications",
        "conflict_history.details": "View address-conflict indications (Tcpip 4199)",
        "connection_cost.read": "Read connection cost and data restrictions",
        "connection_cost.details": "View preferred connection cost indicators",
        "wpad_config.read": "Read active-connection proxy configuration",
        "wpad_config.details": "View active-connection proxy configuration",
        "resume.details": "View baseline / comparison details",
        "protocol_bindings.read": "Read IPv4 / IPv6 protocol bindings",
        "ipv6_global_policy.details": "View global IPv6 configuration details",
        "firewall_profile.details": "View firewall profile policy details",
        "port_bind_guide.open": "Bind error / excluded ranges guide",
        "discovery_services.read": "Read Network discovery service states",
        "discovery_services.details": "View Network discovery service details",
    }
    for key, original in original_english.items():
        assert i18n_en.CATALOG[key].replace("\n", " ") == original
        assert i18n_en.CATALOG[key].count("\n") == 1
    assert i18n_en.CATALOG["wifi_manual.open"] == "Can't find Wi-Fi networks? Manual guide"

    def check_geometry(page, language):
        scroll = page._scenario_scroll
        viewport = scroll.viewport()
        inner = scroll.widget()
        # Immediate raw original HBAR gate before any layout/hint inspection.
        assert (page.width(), page.height()) == (813, 700)
        assert scroll.horizontalScrollBar().maximum() == 0
        _settle(app)
        assert scroll.horizontalScrollBar().maximum() == 0

        # Resolve each exact known action by owner, not by its panel's
        # absolute position in the scroll layout (new panels can shift it).
        # Require a unique direct panel, shared button parent, original row
        # slot, responsive layout type and the same ordered action widgets.
        panels = [inner.layout().itemAt(i).widget() for i in range(inner.layout().count())]
        seen = []
        previous_panel_index = -1
        for row_index, buttons in (
            (1, (page.btn_observation, page.btn_observation_stop)),
            (1, (page.btn_portal_hint, page.btn_portal_hint_stop)),
            (6, (page.btn_lan_route, page.btn_lan_route_cancel)),
            (1, (page.btn_network_profiles, page.btn_network_profiles_stop, page.btn_network_profiles_clear)),
        ):
            panel = buttons[0].parentWidget()
            assert panel is not None and sum(item is panel for item in panels) == 1
            assert all(item is not panel for item in seen)
            seen.append(panel)
            panel_index = next(i for i, item in enumerate(panels) if item is panel)
            assert panel_index > previous_panel_index
            previous_panel_index = panel_index
            assert panel.parentWidget() is inner
            assert all(button.parentWidget() is panel for button in buttons)
            assert panel.layout() is panel.body and panel.body.count() > row_index
            row = panel.body.itemAt(row_index).layout()
            assert type(row) is _ResponsiveButtonRow
            assert row.spacing() == 12
            mode = _fit(row, buttons)
            if language == "en":
                assert not mode

        (nav_row, nav), (counter_row, counter) = _rows(page)
        _fit(nav_row, nav)
        _fit(counter_row, counter)
        _reach(page, app, nav, counter)
        for button in nav:
            assert button.accessibleName() == button.text()
            assert page.rect().contains(button.mapTo(page, button.rect().topLeft()))
            assert page.rect().contains(button.mapTo(page, button.rect().bottomRight()))

        # The adapter button keeps its canonical text and normal-mode QSS.
        # Only its actual display option may wrap at a narrow enlarged width.
        adapter = page.btn_adapter_counter
        assert isinstance(adapter, _AdapterCounterStartButton)
        assert adapter.text() == i18n.t("adapter_counter.start")
        if language == "en":
            assert adapter._display_text() == "Observe adapter error\nand discard counters"
        else:
            assert adapter._display_text() == adapter.text()

        # Local manual-guide display may wrap, but shared text/accessibility
        # and existing main-window natural geometry checks stay unchanged.
        guide = page.wifi_manual_guide
        assert isinstance(guide, _ScenarioWifiManualGuideButton)
        assert guide.text() == i18n.t("wifi_manual.open")
        assert guide.accessibleName() == guide.text()
        assert guide._display_text().replace("\n", " ") == guide.text()

        # ScenarioCard is a composite button with empty native text, icon
        # and child labels. Its preferred width is intentionally shrinkable.
        # Check every card against actual minimum/HFW and every child, not
        # the native push-button's unwrapped preferred size.
        cards = [button for button in inner.findChildren(ScenarioCard) if button.isVisible()]
        assert len(cards) == len(page._cards) and set(cards) == set(page._cards)
        for card in cards:
            assert card.text() == ""
            assert card.accessibleName() == card.title.text()
            assert card.accessibleDescription() == card.desc.text()
            assert card.title.wordWrap() and card.desc.wordWrap()
            minimum = card.minimumSize().expandedTo(card.minimumSizeHint())
            assert card.width() >= minimum.width() and card.height() >= minimum.height()
            assert card.height() >= card.heightForWidth(card.width())
            labels = card.findChildren(QLabel, options=Qt.FindChildOption.FindDirectChildrenOnly)
            assert len(labels) == 5 and card.title in labels and card.desc in labels and card.count in labels
            assert len([label for label in labels if label.text() == card.scenario.icon]) == 1
            assert len([label for label in labels if label.text() == "›"]) == 1
            for label in labels:
                assert label.isVisible()
                tl = label.mapTo(card, label.rect().topLeft())
                br = label.mapTo(card, label.rect().bottomRight())
                assert card.rect().contains(tl) and card.rect().contains(br)
                if label in (card.title, card.desc):
                    assert label.height() >= label.heightForWidth(label.width()) > 0
                else:
                    assert label.width() >= label.fontMetrics().horizontalAdvance(label.text())
                    assert label.height() >= label.fontMetrics().height()
            # Even a card taller than the viewport must expose both edges
            # independently; simultaneous fit is required whenever possible.
            assert card.width() <= viewport.width()
            for y in (0, card.height() - 1):
                center = card.mapTo(inner, QPoint(card.width() // 2, y))
                scroll.ensureVisible(center.x(), center.y(), (card.width() + 1) // 2, 4)
                _settle(app)
                assert viewport.rect().contains(card.mapTo(viewport, QPoint(0, y)))
                assert viewport.rect().contains(card.mapTo(viewport, QPoint(card.width() - 1, y)))
            if card.height() <= viewport.height():
                center = card.mapTo(inner, QPoint(card.width() // 2, card.height() // 2))
                scroll.ensureVisible(center.x(), center.y(), (card.width() + 1) // 2, (card.height() + 1) // 2)
                _settle(app)
                assert viewport.rect().contains(card.mapTo(viewport, card.rect().topLeft()))
                assert viewport.rect().contains(card.mapTo(viewport, card.rect().bottomRight()))
            assert scroll.horizontalScrollBar().maximum() == 0

        # Native (non-composite) scenario actions, including disabled stop
        # controls, retain full native style text bounds and scroll reach.
        buttons = [button for button in inner.findChildren(QPushButton)
                   if button.isVisible() and not isinstance(button, ScenarioCard)]
        assert page.wifi_manual_guide in buttons and page.btn_network_profiles in buttons
        assert adapter in buttons and page.btn_conflict_details in buttons
        # The added DNS cache panel is directly in this scroll surface and
        # all four distinct controls must be covered by the same native
        # text-size/visibility/scroll reach checks, before and after resume.
        cache = page.dns_cache
        assert sum(item is page.dns_registration for item in panels) == sum(item is cache for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is cache) == (
            next(i for i, item in enumerate(panels) if item is page.dns_registration) + 1)
        assert cache.parentWidget() is inner and cache.layout() is cache.body
        cache_buttons = (cache.btn_read, cache.btn_stop, cache.btn_details, cache.btn_clear)
        assert len(set(cache_buttons)) == 4
        assert all(button.parentWidget() is cache and sum(item is button for item in buttons) == 1
                   for button in cache_buttons)
        cache_children = [cache.body.itemAt(i).widget() for i in range(cache.body.count())]
        assert tuple(child for child in cache_children if child in cache_buttons) == cache_buttons
        # The new DHCP Client observation is distinct from the DNS Client
        # panel. Its four controls must enter the same complete native gate
        # before and after resume, including disabled discard.
        dhcp = page.dhcp_client_service
        dns_service = page.btn_dns_client_service.parentWidget()
        assert sum(item is dhcp for item in panels) == sum(item is dns_service for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is dhcp) == (
            next(i for i, item in enumerate(panels) if item is dns_service) + 1)
        assert dhcp.parentWidget() is inner and dhcp.layout() is dhcp.body
        dhcp_buttons = (dhcp.btn_read, dhcp.btn_stop, dhcp.btn_details, dhcp.btn_clear)
        assert len(set(dhcp_buttons)) == 4
        assert all(button.parentWidget() is dhcp and sum(item is button for item in buttons) == 1
                   for button in dhcp_buttons)
        dhcp_children = [dhcp.body.itemAt(i).widget() for i in range(dhcp.body.count())]
        assert tuple(child for child in dhcp_children if child in dhcp_buttons) == dhcp_buttons
        # Both IPv4 neighbor inputs and all native actions belong to the new
        # independent panel, and every action enters the existing full gate.
        neighbor = page.ipv4_neighbor
        assert sum(item is neighbor for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is neighbor) == (
            next(i for i, item in enumerate(panels) if item is dhcp) + 1)
        assert neighbor.parentWidget() is inner and neighbor.layout() is neighbor.body
        neighbor_buttons = (neighbor.btn_read, neighbor.btn_stop, neighbor.btn_details, neighbor.btn_clear)
        assert len(set(neighbor_buttons)) == 4
        assert all(button.parentWidget() is neighbor and sum(item is button for item in buttons) == 1
                   for button in neighbor_buttons)
        children = [neighbor.body.itemAt(i).widget() for i in range(neighbor.body.count())]
        inputs = (neighbor.entry_input, neighbor.index_input)
        assert inputs[0] is not inputs[1] and all(widget.parentWidget() is neighbor for widget in inputs)
        assert tuple(child for child in children if child in inputs+neighbor_buttons) == inputs+neighbor_buttons
        # RSC is independent from the adapter power panel. Every action,
        # including disabled discard, must enter this same full native gate.
        rsc = page.rsc_status
        power = page.btn_power_config.parentWidget()
        assert sum(item is rsc for item in panels) == sum(item is power for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is rsc) == (
            next(i for i, item in enumerate(panels) if item is power) + 1)
        assert rsc.parentWidget() is inner and rsc.layout() is rsc.body
        rsc_buttons = (rsc.btn_read, rsc.btn_stop, rsc.btn_details, rsc.btn_clear)
        assert len(set(rsc_buttons)) == 4
        assert all(button.parentWidget() is rsc and sum(item is button for item in buttons) == 1
                   for button in rsc_buttons)
        rsc_children = [rsc.body.itemAt(i).widget() for i in range(rsc.body.count())]
        assert tuple(child for child in rsc_children if child in rsc_buttons) == rsc_buttons
        # The manually entered WLAN GUID and its four native actions belong
        # to a distinct panel directly after Wi-Fi history, with no auto-read.
        radio = page.wlan_radio
        history = page.btn_wifi_availability.parentWidget()
        assert sum(item is radio for item in panels) == sum(item is history for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is radio) == (
            next(i for i, item in enumerate(panels) if item is history) + 1)
        assert radio.parentWidget() is inner and radio.layout() is radio.body
        radio_buttons = (radio.btn_read, radio.btn_stop, radio.btn_details, radio.btn_clear)
        assert len(set(radio_buttons)) == 4
        assert all(button.parentWidget() is radio and sum(item is button for item in buttons) == 1
                   for button in radio_buttons)
        radio_children = [radio.body.itemAt(i).widget() for i in range(radio.body.count())]
        assert radio.entry_input.parentWidget() is radio
        assert tuple(child for child in radio_children if child in (radio.entry_input,)+radio_buttons) == (
            radio.entry_input,)+radio_buttons
        # PHY capability is independently owned after radio. Its exact
        # input and all four controls are included in the same native gate.
        phy = page.wlan_phy
        assert sum(item is phy for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is phy) == (
            next(i for i, item in enumerate(panels) if item is radio) + 1)
        assert phy.parentWidget() is inner and phy.layout() is phy.body
        phy_buttons = (phy.btn_read, phy.btn_stop, phy.btn_details, phy.btn_clear)
        assert len(set(phy_buttons)) == 4
        assert all(button.parentWidget() is phy and sum(item is button for item in buttons) == 1
                   for button in phy_buttons)
        phy_children = [phy.body.itemAt(i).widget() for i in range(phy.body.count())]
        assert phy.entry_input.parentWidget() is phy and phy.entry_input is not radio.entry_input
        assert tuple(child for child in phy_children if child in (phy.entry_input,)+phy_buttons) == (
            phy.entry_input,)+phy_buttons
        # The remote TCP input pair and all four native controls are owned
        # by one distinct panel directly after local UDP, not a local bind test.
        remote = page.remote_tcp
        udp = page.local_udp
        assert sum(item is remote for item in panels) == sum(item is udp for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is remote) == (
            next(i for i, item in enumerate(panels) if item is udp) + 1)
        assert remote.parentWidget() is inner and remote.layout() is remote.body
        remote_buttons = (remote.btn_read, remote.btn_stop, remote.btn_details, remote.btn_clear)
        assert len(set(remote_buttons)) == 4
        assert all(button.parentWidget() is remote and sum(item is button for item in buttons) == 1
                   for button in remote_buttons)
        remote_inputs = (remote.entry_input, remote.port_input)
        assert remote_inputs[0] is not remote_inputs[1] and all(widget.parentWidget() is remote for widget in remote_inputs)
        remote_children = [remote.body.itemAt(i).widget() for i in range(remote.body.count())]
        assert tuple(child for child in remote_children if child in remote_inputs+remote_buttons) == remote_inputs+remote_buttons
        # Prefix precedence is independent of the IPv6 global registry policy
        # panel. All four native actions enter this same before/after gate.
        prefix = page.prefix_precedence
        global_policy = page.btn_ipv6_global_policy.parentWidget()
        assert sum(item is prefix for item in panels) == sum(item is global_policy for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is prefix) == (
            next(i for i, item in enumerate(panels) if item is global_policy) + 1)
        assert prefix.parentWidget() is inner and prefix.layout() is prefix.body
        prefix_buttons = (prefix.btn_read, prefix.btn_stop, prefix.btn_details, prefix.btn_clear)
        assert len(set(prefix_buttons)) == 4
        assert all(button.parentWidget() is prefix and sum(item is button for item in buttons) == 1
                   for button in prefix_buttons)
        prefix_children = [prefix.body.itemAt(i).widget() for i in range(prefix.body.count())]
        assert tuple(child for child in prefix_children if child in prefix_buttons) == prefix_buttons
        # NCSI configuration is separate from reported network profiles.
        # It has no user input and all native controls enter this same gate.
        ncsi = page.ncsi_probe
        profiles = page.network_profiles_hint.parentWidget()
        assert sum(item is ncsi for item in panels) == sum(item is profiles for item in panels) == 1
        assert next(i for i, item in enumerate(panels) if item is ncsi) == (
            next(i for i, item in enumerate(panels) if item is profiles) + 1)
        assert ncsi.parentWidget() is inner and ncsi.layout() is ncsi.body
        ncsi_buttons = (ncsi.btn_read, ncsi.btn_stop, ncsi.btn_details, ncsi.btn_clear)
        assert len(set(ncsi_buttons)) == 4
        assert all(button.parentWidget() is ncsi and sum(item is button for item in buttons) == 1
                   for button in ncsi_buttons)
        ncsi_children = [ncsi.body.itemAt(i).widget() for i in range(ncsi.body.count())]
        assert tuple(child for child in ncsi_children if child in ncsi_buttons) == ncsi_buttons
        for button in buttons:
            preferred = button.minimumSizeHint().expandedTo(button.sizeHint())
            assert button.width() >= preferred.width() and button.height() >= preferred.height(), button.text()
            assert button.width() <= viewport.width() and button.height() <= viewport.height(), button.text()
            option = QStyleOptionButton()
            button.initStyleOption(option)
            if button in (adapter, guide) or isinstance(button, _ScenarioWrappedReadButton):
                option = button._display_option()
                expected_text = button._display_text()
                if isinstance(button, _ScenarioWrappedReadButton):
                    assert expected_text.replace("\n", " ") == button.text()
            else:
                expected_text = button.text()
            assert option.text == expected_text
            text_size = button.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value, expected_text)
            contents = button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, option, button)
            assert contents.width() >= text_size.width() and contents.height() >= text_size.height(), button.text()
            center = button.mapTo(inner, QPoint(button.width() // 2, button.height() // 2))
            scroll.ensureVisible(center.x(), center.y(), (button.width() + 1) // 2, (button.height() + 1) // 2)
            _settle(app)
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().topLeft())), button.text()
            assert viewport.rect().contains(button.mapTo(viewport, button.rect().bottomRight())), button.text()
            assert scroll.horizontalScrollBar().maximum() == 0

    try:
        for language in ("en", "zh"):
            i18n.set_language(language)
            for scale in (1.4, 1.6):
                sentinel = object()
                page = ScenarioPage(SimpleNamespace(report=sentinel))
                try:
                    page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                        lambda m: f"font-size: {float(m[1]) * scale}pt", QSS))
                    page.resize(813, 700)
                    page.show()
                    app.processEvents()
                    check_geometry(page, language)
                    before_owner = object()
                    assert page.begin_resume("baseline", before_owner)
                    page.finish_resume(before_owner, rc.ResumeSnapshot(((64, 0, 0),) * 4,
                        "internet", (256, 250, 1, 1, 1, 1, 1, 1)))
                    after_owner = object()
                    assert page.begin_resume("after", after_owner)
                    page.finish_resume(after_owner, rc.ResumeSnapshot(((0, 0, 64),) * 4,
                        "not_reported", (256, 1, 250, 1, 1, 1, 1, 1)))
                    app.processEvents()
                    check_geometry(page, language)
                    assert page.state.report is sentinel
                    forbidden.assert_not_called()
                finally:
                    page.close()
                    page.deleteLater()
                    _settle(app)
    finally:
        i18n.set_language(previous)
        _settle(app)


def test_six_wrapped_read_buttons_keep_native_keyboard_signal_identity(monkeypatch):
    import re
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage, _ScenarioWrappedReadButton
    from app.ui.theme import QSS

    app=QApplication.instance() or QApplication(["legacy-read-actions","-platform","offscreen"])
    forbidden=_forbid(monkeypatch)
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language()
    sentinel=object()
    try:
        for language in ("en","zh"):
            i18n.set_language(language)
            page=ScenarioPage(SimpleNamespace(report=sentinel))
            try:
                page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                    lambda m:f"font-size: {float(m[1])*2.0}pt",QSS))
                page.resize(813,700);page.show();app.processEvents()
                assert page._scenario_scroll.horizontalScrollBar().maximum()==0
                page.destination_input.setText("example.com")
                page.lan_route_input.setText("192.168.1.10")
                controls=(
                    (page.btn_portal_hint,page.portal_hint_requested,"portal_hint.start",[]),
                    (page.btn_proxy_env,page.proxy_env_requested,"proxy_env.button",[]),
                    (page.btn_destination,page.destination_requested,"destination.button",["example.com"]),
                    (page.btn_lan_route,page.lan_route_requested,"lan_route.button",["192.168.1.10"]),
                    (page.btn_dns_policy,page.dns_policy_requested,"dns_policy.button",[]),
                    (page.btn_dns_suffix,page.dns_suffix_requested,"dns_suffix.button",[]),
                )
                spies=[QSignalSpy(signal) for _,signal,_,_ in controls]
                unrelated=[QSignalSpy(page.scenario_chosen),QSignalSpy(page.diagnostics_requested)]
                for n,(button,_,key,payload) in enumerate(controls):
                    assert isinstance(button,_ScenarioWrappedReadButton)
                    assert button.text()==i18n.t(key) and button.isEnabled()
                    assert button._display_text().replace("\n"," ")==button.text()
                    page._scenario_scroll.ensureWidgetVisible(button)
                    page.activateWindow();app.setActiveWindow(page);button.setFocus(Qt.FocusReason.TabFocusReason)
                    for _ in range(50):
                        app.processEvents();QTest.qWait(10)
                        if button.hasFocus():break
                    assert button.hasFocus()
                    QTest.keyClick(button,Qt.Key.Key_Space);app.processEvents()
                    assert tuple(spy.count() for spy in spies)==tuple(int(i<=n) for i in range(6))
                    assert spies[n].at(0)==payload
                    assert page._scenario_scroll.horizontalScrollBar().maximum()==0
                assert page.state.report is sentinel and all(spy.count()==0 for spy in unrelated)
                forbidden.assert_not_called()
            finally:
                page.close();page.deleteLater();_settle(app)
    finally:
        i18n.set_language(old);_settle(app)
