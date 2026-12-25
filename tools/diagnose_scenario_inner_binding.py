"""Inner binding geometry diagnostic only; no product or network acceptance."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--checkout", type=Path, required=True)
    arg = args.parse_args()
    checkout = arg.checkout.resolve(strict=True)
    sys.path.insert(0, str(checkout))
    os.chdir(checkout)
    from PySide6 import __version__ as pyside_version
    from PySide6.QtCore import QPoint, QSize, Qt, qVersion
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QMessageBox, QVBoxLayout
    from app import i18n_en, i18n_zh
    from app.ui import main_window as mw, state as state_mod
    from app.ui.pages import scenario
    from app.ui.theme import QSS
    from app.ui.widgets import Panel
    from core import i18n, ip_address_states as ip, platform_win as pw
    from core.models import CheckResult, DiagnosticReport, Severity
    from core.settings import Settings

    # Prove Python is using the chosen checkout, not diagnostic source or
    # a previously imported implementation. The workflow pins Git identities.
    for mod in (scenario, mw, ip, pw, i18n_en, i18n_zh):
        assert Path(mod.__file__).resolve().is_relative_to(checkout), "Checkout import mismatch"
    assert pyside_version == "6.12.1" and sys.version_info[:3] == (3, 12, 10), "Runtime mismatch"

    forbidden = Mock(side_effect=AssertionError("Live operation forbidden"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"), (pw, "collect_adapters"),
                      (socket, "socket"), (socket, "getaddrinfo"), (subprocess, "run"), (subprocess, "Popen"),
                      (mw, "read_address_states")):
        setattr(obj, attr, forbidden)
    pw.computer_name = lambda: "SYNTHETIC-PC"
    pw.is_elevated = lambda: False
    mw.HostsPage.reload = lambda self: None
    mw.MainWindow._maybe_check_updates = lambda self: None
    QMessageBox.exec = lambda self: QMessageBox.StandardButton.Yes
    audit = Mock()
    mw.write_audit = audit

    app = QApplication(["scenario-inner-binding-diagnostic", "-platform", "offscreen"])
    app.setQuitOnLastWindowClosed(False)
    assert app.platformName() == "offscreen", "Unexpected Qt platform"
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    screen = app.primaryScreen()

    def emit(event, payload):
        # All keys/strings come from the fixed diagnostic, never from
        # provider output, widget text, file paths or host identifiers.
        print("DIAG " + json.dumps({"kind": "base", "event": event, **payload},
                                   ensure_ascii=True, separators=(",", ":")), flush=True)

    def font_dims(w):
        font = w.font()
        fm = QFontMetrics(font)
        return [font.pointSizeF(), font.pixelSize(), fm.height(), fm.averageCharWidth()]

    app_font = QFontMetrics(app.font())
    emit("runtime", {"python": list(sys.version_info[:3]), "qt": qVersion(), "pyside": pyside_version,
                     "qss_sha256": hashlib.sha256(QSS.encode("utf-8")).hexdigest(),
                     "dpi": [screen.logicalDotsPerInchX(), screen.logicalDotsPerInchY(), screen.devicePixelRatio()],
                     "app_font": [app.font().pointSizeF(), app.font().pixelSize(), app_font.height(), app_font.averageCharWidth()]})

    def dims(size):
        return [size.width(), size.height()]

    def item_dims(item):
        return {"min": dims(item.minimumSize()), "hint": dims(item.sizeHint())}

    def layout_dims(layout):
        return {"min": dims(layout.minimumSize()), "hint": dims(layout.sizeHint()),
                "constraint": layout.sizeConstraint().value, "items": layout.count()}

    def widget_dims(w):
        policy = w.sizePolicy()
        return {"size": dims(w.size()), "minimum": dims(w.minimumSize()), "hint": dims(w.sizeHint()),
                "minimum_hint": dims(w.minimumSizeHint()), "policy": [policy.horizontalPolicy().value, policy.verticalPolicy().value],
                "visible": w.isVisible(), "font": font_dims(w)}

    def settle():
        for _ in range(5):
            app.processEvents()
            QTest.qWait(15)

    def request(top, size):
        top.resize(*size)
        settle()

    def margins(obj):
        m = obj.contentsMargins()
        return [m.left(), m.top(), m.right(), m.bottom()]

    ids = ("intro", "scenario_grid", "history", "conflict", "observation", "cost",
           "resume", "power", "portal", "proxy_env", "wpad", "destination", "route_preferences",
           "dns_registration", "dns_client", "doh", "ip_states", "bindings", "ipv6_policy",
           "neighbor", "mtu_store", "wired", "profiles", "firewall", "smb", "local_listener",
           "local_udp", "port_bind_guide", "discovery", "full_card", "advanced", "stretch")

    def structures(page):
        root = page.layout()
        scroll = page._scenario_scroll
        assert root.count() == 2 and root.itemAt(1).widget() is scroll, "Unexpected root"
        inner = scroll.widget()
        lay = inner.layout()
        assert type(lay) is QVBoxLayout and lay.count() == len(ids) == 32, "Unexpected inner layout"
        assert margins(lay) == [2, 2, 10, 10] and lay.spacing() == 13, "Unexpected inner metrics"
        direct = {0: page.intro, 12: page.route_preferences, 13: page.dns_registration,
                  25: page.local_listener, 26: page.local_udp, 27: page.port_bind_guide,
                  29: page._cards[-1]}
        for index, widget in direct.items():
            assert lay.itemAt(index).widget() is widget and widget.parentWidget() is inner, "Direct identity"
        grid = lay.itemAt(1).layout()
        assert type(grid) is QGridLayout and grid.count() == len(page._cards[:-1]) == 6, "Grid identity"
        for index, card in enumerate(page._cards[:-1]):
            assert grid.itemAt(index).widget() is card and card.parentWidget() is inner, "Grid card identity"
        assert lay.itemAt(31).spacerItem() is not None, "Unexpected stretch"

        anchors = {
            2: page.wlan_history_hint, 3: page.conflict_history_hint, 4: page.observation_hint,
            5: page.connection_cost_hint, 6: page.resume_hint, 7: page.power_config_hint,
            8: page.portal_hint, 9: page.proxy_env_hint, 10: page.wpad_config_hint,
            11: page.destination_hint, 14: page.dns_client_service_hint,
            15: page.doh_correlation_hint, 16: page.ip_states_hint, 17: page.protocol_bindings_hint,
            18: page.ipv6_global_policy_hint, 19: page.default_neighbor_hint, 20: page.mtu_store_hint,
            21: page.wired_rates_hint, 22: page.network_profiles_hint, 23: page.firewall_policy_hint,
            24: page.smb_policy_hint, 28: page.discovery_services_hint, 30: page.adv_label,
        }
        assert set(direct) | set(anchors) | {1, 31} == set(range(32)), "Incomplete hierarchy"
        for index, label in anchors.items():
            panel = label.parentWidget()
            assert type(panel) is Panel and panel.parentWidget() is inner, "Unexpected panel parent"
            assert lay.itemAt(index).widget() is panel and panel.layout() is panel.body, "Panel identity"
            if index == 30:
                assert panel.body.count() == 1 and panel.body.itemAt(0).layout().itemAt(0).widget() is label, "Advanced anchor"
            else:
                assert panel.body.itemAt(0).widget() is label, "Panel anchor"
        panel = lay.itemAt(4).widget()
        body = panel.body
        assert body.count() == 6, "Observation body count"
        for index, widget in ((0, page.observation_hint), (2, page.observation_result),
                              (3, page.adapter_counter_hint), (5, page.adapter_counter_result)):
            assert body.itemAt(index).widget() is widget and widget.parentWidget() is panel, "Observation body identity"
        rows = (body.itemAt(1).layout(), body.itemAt(4).layout())
        buttons = ((page.btn_observation, page.btn_observation_stop),
                   (page.btn_adapter_counter, page.btn_adapter_counter_stop))
        for row, pair in zip(rows, buttons):
            assert type(row) is QHBoxLayout and row.count() == 2, "Observation row count"
            for index, widget in enumerate(pair):
                item = row.itemAt(index)
                assert item.widget() is widget and item.spacerItem() is None and widget.parentWidget() is panel, "Observation row identity"
        return scroll, inner, lay, panel, body, rows, buttons

    def width_item(item):
        data = {"min": item.minimumSize().width(), "hint": item.sizeHint().width(),
                "geometry": item.geometry().width(), "empty": item.isEmpty(), "alignment": item.alignment().value}
        widget = item.widget()
        if widget is not None:
            data["widget"] = {"min": widget.minimumWidth(), "min_hint": widget.minimumSizeHint().width(),
                              "hint": widget.sizeHint().width(), "width": widget.width(),
                              "hidden": widget.isHidden(), "visible": widget.isVisible(),
                              "policy": widget.sizePolicy().horizontalPolicy().value}
        return data

    def row_data(row, pair):
        return {"layout": layout_dims(row), "margins": margins(row), "spacing": row.spacing(),
                "items": [{**width_item(row.itemAt(index)), "font": font_dims(widget),
                           "text_width": QFontMetrics(widget.font()).horizontalAdvance(widget.text())}
                          for index, widget in enumerate(pair)]}

    def snapshot(window, page, state, lang, phase):
        scroll, inner, lay, panel, body, rows, buttons = structures(page)
        direct = [{"id": name, **width_item(lay.itemAt(index))} for index, name in enumerate(ids)]
        nonempty = [entry for entry in direct if not entry["empty"]]
        max_min = max(entry["min"] for entry in nonempty)
        next_non_obs = max(entry["min"] for entry in nonempty if entry["id"] != "observation")
        data = {"lang": lang, "phase": phase, "requested": [1080, 700],
                "top": widget_dims(window), "page": widget_dims(page),
                "viewport": dims(scroll.viewport().size()), "inner": widget_dims(inner),
                "inner_layout": layout_dims(lay), "inner_margins": margins(lay), "inner_spacing": lay.spacing(),
                "horizontal_max": scroll.horizontalScrollBar().maximum(),
                "vertical_max": scroll.verticalScrollBar().maximum(), "direct": direct,
                "direct_max": max_min, "direct_ties": [entry["id"] for entry in nonempty if entry["min"] == max_min],
                "other_max": next_non_obs,
                "observation": {"panel": widget_dims(panel), "frame_width": panel.frameWidth(),
                                "contents_margins": margins(panel), "body": layout_dims(body),
                                "body_margins": margins(body), "body_spacing": body.spacing(),
                                "body_items": [width_item(body.itemAt(i)) for i in range(6)],
                                "rows": [row_data(row, pair) for row, pair in zip(rows, buttons)]},
                "report_same": state.report is sentinel and sentinel.to_json(indent=2) == report_json}
        assert data["report_same"], "Diagnostic report changed"
        emit("binding", data)
        return data

    # Geometry can legitimately resize when the constraints change. Compare
    # actual layout minimum widths, not sibling geometry or preferred hints.
    def direct_minima(data):
        return [item["min"] for item in data["direct"]]

    def visibility(widget):
        return (widget.isHidden(), widget.isVisible())

    def restore_key(data):
        return (data["top"]["size"], data["page"]["size"], data["viewport"],
                data["inner"]["size"][0], data["inner"]["minimum_hint"][0],
                data["inner_layout"]["min"][0], data["horizontal_max"], direct_minima(data),
                data["observation"]["panel"]["minimum_hint"][0],
                data["observation"]["body"]["min"][0],
                [item["min"] for item in data["observation"]["body_items"]],
                [row["layout"]["min"][0] for row in data["observation"]["rows"]])

    sentinel = DiagnosticReport(results=[CheckResult("synthetic", "Synthetic", "network", severity=Severity.WARN, summary="Synthetic only")])
    report_json = sentinel.to_json(indent=2)
    with tempfile.TemporaryDirectory(prefix="scenario-inner-binding-") as temp:
        pw.app_data_dir = lambda: temp
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            prefs = Settings(str(Path(temp) / ("prefs-" + lang + ".json")),
                             {"auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False})
            state = state_mod.AppState(settings=prefs)
            window = mw.MainWindow(state, settings=prefs, elevated=False)
            try:
                window.setStyleSheet(QSS)
                window.resize(1080, 700)
                window.show()
                window.switch_page(window.PAGE_SCENARIO)
                i18n.set_language(lang)
                window.retranslate()
                page = window.scenario_page
                page.retranslate()
                state.report = sentinel
                before_audit = audit.call_count
                request(window, (1080, 700))
                _, _, _, panel, _, _, buttons = structures(page)
                start, stop = buttons[1]
                controls = (panel, start, stop)
                baseline_visibility = tuple(visibility(widget) for widget in controls)
                assert baseline_visibility == ((False, True),) * 3, "Unexpected baseline visibility"
                baseline = snapshot(window, page, state, lang, "baseline")
                for phase, targets in (("panel", (panel,)), ("start", (start,)),
                                       ("stop", (stop,)), ("both", (start, stop))):
                    try:
                        for widget in targets:
                            widget.hide()
                        request(window, (1080, 700))
                        assert all(widget.isHidden() for widget in targets), "Hide not applied"
                        current = snapshot(window, page, state, lang, "hide_" + phase)
                        emit("other_minima", {"lang": lang, "phase": phase,
                             "changed": [name for index, name in enumerate(ids) if index != 4 and
                                         direct_minima(current)[index] != direct_minima(baseline)[index]]})
                    finally:
                        # Restore only explicit visibility of owned targets.
                        for widget in targets:
                            widget.setVisible(not baseline_visibility[controls.index(widget)][0])
                        request(window, (1080, 700))
                        assert tuple(visibility(widget) for widget in controls) == baseline_visibility, "Visibility restoration"
                    restored = snapshot(window, page, state, lang, "restore_" + phase)
                    assert restore_key(restored) == restore_key(baseline), "Baseline width restoration"
                assert not window._runner.busy and audit.call_count == before_audit, "Unexpected runner or audit"
                emit("locale_complete", {"lang": lang, "restored": True})
            finally:
                window.close()
                window.deleteLater()
                settle()
        assert forbidden.call_count == 0, "Unexpected attempted live operation"
    emit("complete_not_product_acceptance", {"provider_calls": forbidden.call_count, "audit_calls": audit.call_count})


if __name__ == "__main__":
    main()
