"""Paired geometry diagnostic only. No product acceptance or live network reads."""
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
    args.add_argument("--kind", choices=("base", "candidate"), required=True)
    arg = args.parse_args()
    checkout = arg.checkout.resolve(strict=True)
    sys.path.insert(0, str(checkout))
    os.chdir(checkout)
    from PySide6 import __version__ as pyside_version
    from PySide6.QtCore import QPoint, QSize, Qt, qVersion
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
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

    app = QApplication(["ip-skip-geometry-diagnostic", "-platform", "offscreen"])
    app.setQuitOnLastWindowClosed(False)
    assert app.platformName() == "offscreen", "Unexpected Qt platform"
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    screen = app.primaryScreen()

    def emit(event, payload):
        # All keys/strings come from the fixed diagnostic, never from
        # provider output, widget text, file paths or host identifiers.
        print("DIAG " + json.dumps({"kind": arg.kind, "event": event, **payload},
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

    def natural_height(label):
        if label.width() <= 0:
            return -1
        ref = QLabel(label.parentWidget())
        try:
            ref.setObjectName(label.objectName())
            ref.setStyleSheet(label.styleSheet())
            ref.setFont(label.font())
            ref.setTextFormat(label.textFormat())
            ref.setWordWrap(label.wordWrap())
            ref.setAlignment(label.alignment())
            ref.setMargin(label.margin())
            ref.setIndent(label.indent())
            ref.setFrameStyle(label.frameStyle())
            ref.setContentsMargins(label.contentsMargins())
            ref.setTextInteractionFlags(label.textInteractionFlags())
            ref.setSizePolicy(label.sizePolicy())
            ref.setText(label.text())
            ref.ensurePolished()
            assert ref.minimumHeight() == ref.minimumWidth() == 0, "Independent label minimum"
            assert ref.font() == label.font() and ref.contentsMargins() == label.contentsMargins(), "Independent label metrics"
            return ref.heightForWidth(label.width())
        finally:
            ref.deleteLater()

    def edges(w, scroll):
        if not w.isVisible() or w.width() <= 0 or w.height() <= 0 or not scroll.isVisible():
            return []
        viewport = scroll.viewport()
        width, height = w.width(), w.height()
        out = []
        for y in (0, height - 1):
            center = w.mapTo(scroll.widget(), QPoint(width // 2, y))
            scroll.ensureVisible(center.x(), center.y(), (width + 1) // 2, 4)
            app.processEvents()
            QTest.qWait(8)
            points = [w.mapTo(viewport, QPoint(x, y)) for x in (0, width - 1)]
            out.append({"corners": [[p.x(), p.y()] for p in points],
                        "visible": [viewport.rect().contains(p) for p in points],
                        "bar": [scroll.horizontalScrollBar().value(), scroll.verticalScrollBar().value()]})
        return out

    def hierarchy(page):
        root = page.layout()
        assert root.count() == 2, "Unexpected outer layout"
        nav = root.itemAt(0).widget()
        scroll = page._scenario_scroll
        assert root.itemAt(1).widget() is scroll, "Unexpected scroll placement"
        nav_layout = nav.layout()
        assert nav_layout.count() == 2 and nav_layout.itemAt(0).widget() is page.jump_hint, "Unexpected nav layout"
        row = nav_layout.itemAt(1).layout()
        # Both exact source pins add precisely three widget items with
        # stretch factor 1; neither adds a separate spacer.
        buttons = (page.btn_jump_proxy, page.btn_jump_lan, page.btn_jump_dns)
        assert row.count() == 3, "Unexpected navigation row"
        for index, button in enumerate(buttons):
            item = row.itemAt(index)
            assert item.widget() is button and item.spacerItem() is None and row.stretch(index) == 1, "Unexpected navigation item"
        # Both sources directly add a Panel(QFrame) to the scroll inner
        # layout. Its QVBoxLayout is Panel.body, not a nested body widget.
        # Bind the entire same section by class, layout and direct membership.
        controls = (page.ip_states_hint, page.btn_ip_states, page.ip_states_result)
        panel = controls[2].parentWidget()
        assert type(panel) is Panel and panel.parentWidget() is scroll.widget(), "Unexpected IP panel parent/class"
        body = panel.layout()
        assert body is panel.body and body.count() == 3, "Unexpected IP panel layout"
        assert all(control.parentWidget() is panel and body.itemAt(index).widget() is control
                   for index, control in enumerate(controls)), "Unexpected IP panel controls"
        inner_layout = scroll.widget().layout()
        panel_index = inner_layout.indexOf(panel)
        assert panel_index >= 0 and inner_layout.itemAt(panel_index).widget() is panel, "Unexpected IP panel membership"
        if arg.kind == "candidate":
            assert page._ip_states_panel is panel, "Candidate IP panel reference mismatch"
        else:
            assert not hasattr(page, "_ip_states_panel"), "Unexpected baseline panel reference"
        return root, nav, row, scroll, panel, buttons

    def sample(top, page, surface, lang, phase, requested, report_ok=True):
        root, nav, row, scroll, panel, buttons = hierarchy(page)
        assert page.ip_states_hint.text() == i18n.t("ip_states.hint") and page.btn_ip_states.text() == i18n.t("ip_states.button"), "Locale mismatch"
        data = {"surface": surface, "lang": lang, "phase": phase, "requested": list(requested),
                "top": widget_dims(top), "page": widget_dims(page), "root": layout_dims(root),
                "direct": [item_dims(root.itemAt(i)) for i in range(2)],
                "nav": widget_dims(nav), "nav_layout": layout_dims(nav.layout()), "nav_row": layout_dims(row),
                "nav_hint": widget_dims(page.jump_hint),
                "nav_buttons": [dict(widget_dims(b), item=item_dims(row.itemAt(i)),
                                     text_width=QFontMetrics(b.font()).horizontalAdvance(b.text())) for i, b in enumerate(buttons)],
                "scroll": widget_dims(scroll), "viewport": dims(scroll.viewport().size()),
                "inner": widget_dims(scroll.widget()), "inner_layout": layout_dims(scroll.widget().layout()),
                "horizontal_max": scroll.horizontalScrollBar().maximum(), "vertical_max": scroll.verticalScrollBar().maximum(),
                "ip_panel": widget_dims(panel), "ip_layout": layout_dims(panel.layout()), "report_same": report_ok}
        controls = (page.ip_states_hint, page.btn_ip_states, page.ip_states_result)
        data["ip_controls"] = []
        for number, control in enumerate(controls):
            metrics = widget_dims(control)
            if number == 1:
                metrics["text_width"] = QFontMetrics(control.font()).horizontalAdvance(control.text())
            else:
                metrics["natural_hfw"] = natural_height(control)
                metrics["own_hfw"] = control.heightForWidth(control.width())
            metrics["edges"] = edges(control, scroll)
            data["ip_controls"].append(metrics)
        emit("geometry", data)

    value4 = ((10, 1, 1, 3, 1, 1, 3), 2, (10, 0xffffffff))
    value6 = ((18, 0, 0, 17, 0, 1, 0), 17, tuple(range(1, 17)))
    if arg.kind == "base":
        value = ip.AddressStates("ok", ip.FamilyStates(*value4), ip.FamilyStates(*value6))
    else:
        value = ip.AddressStates("ok", ip.FamilyStates(*value4, (3, 4, 3)), ip.FamilyStates(*value6, (17, 1, 0)))
    assert ip.valid_result(value), "Synthetic shape invalid"
    sentinel = DiagnosticReport(results=[CheckResult("synthetic", "Synthetic", "network", severity=Severity.WARN, summary="Synthetic only")])
    report_json = sentinel.to_json(indent=2)

    def same_report(state):
        return state.report is sentinel and sentinel.to_json(indent=2) == report_json

    def clear(page):
        page.begin_ip_states()
        page.finish_ip_states(None)

    def populate(page):
        page.begin_ip_states()
        page.finish_ip_states(value)

    def font_cycle(top, page, surface, lang, requested, state):
        controls = (page.ip_states_hint, page.btn_ip_states, page.ip_states_result)
        styles = tuple(c.styleSheet() for c in controls)
        try:
            for control, style in zip(controls, styles):
                control.setStyleSheet(style + ";font-size:24pt;")
            request(top, requested)
            sample(top, page, surface, lang, "large", requested, same_report(state))
        finally:
            for control, style in zip(controls, styles):
                control.setStyleSheet(style)
            request(top, requested)
            assert tuple(c.styleSheet() for c in controls) == styles, "Font style restoration"
        sample(top, page, surface, lang, "font_restored", requested, same_report(state))

    def visibility_probe(page, lang, requested, state):
        _, nav, _, scroll, panel, _ = hierarchy(page)
        for name, target in (("ip", panel), ("nav", nav), ("scroll", scroll)):
            was_hidden = target.isHidden()
            try:
                target.hide()
                request(page, requested)
                sample(page, page, "standalone", lang, "hide_" + name, requested, same_report(state))
            finally:
                target.setVisible(not was_hidden)
                request(page, requested)
                assert target.isHidden() == was_hidden, "Visibility restoration"
            sample(page, page, "standalone", lang, "restore_" + name, requested, same_report(state))

    with tempfile.TemporaryDirectory(prefix="ip-skip-geometry-") as temp:
        pw.app_data_dir = lambda: temp
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            state = SimpleNamespace(report=sentinel)
            page = scenario.ScenarioPage(state)
            try:
                page.setStyleSheet(QSS)
                page.resize(810, 640)
                page.show()
                settle()
                for size in ((810, 640), (570, 460)):
                    clear(page)
                    request(page, size)
                    sample(page, page, "standalone", lang, "before", size, same_report(state))
                    populate(page)
                    request(page, size)
                    sample(page, page, "standalone", lang, "result", size, same_report(state))
                    if size == (810, 640):
                        visibility_probe(page, lang, size, state)
                    font_cycle(page, page, "standalone", lang, size, state)
                    clear(page)
                    request(page, size)
                    sample(page, page, "standalone", lang, "clear", size, same_report(state))
            finally:
                page.close()
                page.deleteLater()
                settle()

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
                size = (1080, 700)
                clear(page)
                request(window, size)
                sample(window, page, "main", lang, "before", size, same_report(state))
                populate(page)
                request(window, size)
                sample(window, page, "main", lang, "result", size, same_report(state))
                font_cycle(window, page, "main", lang, size, state)
                clear(page)
                request(window, size)
                sample(window, page, "main", lang, "clear", size, same_report(state))
                assert not window._runner.busy, "Unexpected runner"
                assert audit.call_count == before_audit, "Unexpected diagnostic audit"
            finally:
                window.close()
                window.deleteLater()
                settle()
        assert forbidden.call_count == 0, "Unexpected attempted live operation"
        # All audited operations are mocked; startup-only mock calls are
        # recorded, while each diagnostic MainWindow phase must add none.
    emit("complete_not_product_acceptance", {"provider_calls": forbidden.call_count, "audit_calls": audit.call_count})


if __name__ == "__main__":
    main()
