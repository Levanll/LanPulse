"""Manual bind reference: synthetic selections only, never run displayed text."""
import ast
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw


_EXPECTED = {
    ("ipv4", "tcp"): (
        "netsh interface ipv4 show excludedportrange protocol=tcp store=active",
        "netsh interface ipv4 show excludedportrange protocol=tcp store=persistent",
    ),
    ("ipv4", "udp"): (
        "netsh interface ipv4 show excludedportrange protocol=udp store=active",
        "netsh interface ipv4 show excludedportrange protocol=udp store=persistent",
    ),
    ("ipv6", "tcp"): (
        "netsh interface ipv6 show excludedportrange protocol=tcp store=active",
        "netsh interface ipv6 show excludedportrange protocol=tcp store=persistent",
    ),
    ("ipv6", "udp"): (
        "netsh interface ipv6 show excludedportrange protocol=udp store=active",
        "netsh interface ipv6 show excludedportrange protocol=udp store=persistent",
    ),
}


def test_exact_literal_table_and_closed_selections():
    from app.ui.pages import port_bind_guide as guide
    source = Path(guide.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    table, = [node.value for node in tree.body
              if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
              and target.id == "_COMMANDS" for target in node.targets)]
    assert ast.literal_eval(table) == _EXPECTED == guide._COMMANDS
    strings = [value for pair in _EXPECTED.values() for value in pair]
    assert len(set(strings)) == len(strings) == 8
    assert sorted(node.value for node in ast.walk(tree)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and node.value.startswith("netsh ")) == sorted(strings)
    allowed_imports = {"__future__", "PySide6.QtCore", "PySide6.QtWidgets",
                       "app.ui.widgets", "core.i18n"}
    assert {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)} == allowed_imports
    assert not any(isinstance(node, ast.Import) for node in ast.walk(tree))
    calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute)}
    assert calls.isdisjoint({"startDetached", "startProcess", "run_ps", "run_ps_json",
                             "openUrl", "clipboard", "copy", "paste", "setMimeData", "connectToHost"})
    for (family, protocol), pair in _EXPECTED.items():
        assert guide.commands_for(family, protocol) == pair
    class OtherString(str):
        pass
    for bad in (None, "", "IPv4", "TCP", " ipv4", "ipv6 ", "udp\n", "tcp; exit",
                b"tcp", 1, True, 1.0, [], {}, OtherString("ipv4"), OtherString("tcp")):
        assert guide.commands_for(bad, "tcp") == ()
        assert guide.commands_for("ipv4", bad) == ()
    assert guide.commands_for("tcp", "ipv4") == ()
    assert guide.commands_for("ipv4", "ipv4") == ()


def _deny_native(monkeypatch):
    import socket
    import subprocess
    forbidden = Mock(side_effect=AssertionError("native/network/process forbidden"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (socket, "socket"),
                      (socket, "getaddrinfo"), (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(obj, attr, forbidden)
    return forbidden


def _empty(dialog):
    assert dialog.active_command.text() == dialog.persistent_command.text() == ""
    assert not dialog.active_command.isVisible() and not dialog.persistent_command.isVisible()
    assert dialog.required.isVisible()


def _selected(dialog, family, protocol):
    from PySide6.QtCore import Qt
    assert dialog.family.currentData() == family
    assert dialog.protocol.currentData() == protocol
    pair = _EXPECTED[(family, protocol)]
    assert (dialog.active_command.text(), dialog.persistent_command.text()) == pair
    assert dialog.active_label.isVisible() and dialog.persistent_label.isVisible()
    assert not dialog.required.isVisible()
    for label in (dialog.active_command, dialog.persistent_command):
        assert label.isVisible() and label.textFormat() == Qt.TextFormat.PlainText
        assert label.wordWrap()
        assert label.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
        assert label.contextMenuPolicy() == Qt.ContextMenuPolicy.NoContextMenu
        assert label.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_dialog_explicit_selection_locale_keyboard_and_reentry(monkeypatch):
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit, QLineEdit
    from app.ui.pages.port_bind_guide import PortBindGuidePanel
    app = QApplication.instance() or QApplication(["bind-guide", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    forbidden = _deny_native(monkeypatch)
    panel = PortBindGuidePanel()
    panel.resize(500, 200); panel.show(); app.processEvents()
    seen, errors = [], []

    def inspect():
        dialog = panel._dialog
        try:
            assert app.activeModalWidget() is dialog and dialog.isVisible()
            assert panel._dialog is dialog
            panel._view()
            assert panel._dialog is dialog
            assert not dialog.findChildren(QPlainTextEdit) and not dialog.findChildren(QLineEdit)
            assert dialog.family.currentIndex() == dialog.protocol.currentIndex() == 0
            assert dialog.family.currentData() is dialog.protocol.currentData() is None
            assert not dialog.family.isEditable() and not dialog.protocol.isEditable()
            _empty(dialog)
            # Actual focus/keyboard selection, not inferred from another panel.
            dialog.family.setFocus()
            QTest.keyClick(dialog.family, Qt.Key.Key_Down)
            app.processEvents()
            assert dialog.family.currentData() == "ipv4"
            _empty(dialog)
            QTest.keyClick(dialog.family, Qt.Key.Key_Tab)
            app.processEvents()
            assert app.focusWidget() is dialog.protocol
            QTest.keyClick(dialog.protocol, Qt.Key.Key_Down)
            app.processEvents()
            _selected(dialog, "ipv4", "tcp")
            for lang in ("zh", "en"):
                i18n.set_language(lang); panel.retranslate(); app.processEvents()
                assert dialog.windowTitle() == i18n.t("port_bind_guide.title")
                assert dialog.family.accessibleName() == i18n.t("port_bind_guide.family_label")
                assert dialog.protocol.accessibleName() == i18n.t("port_bind_guide.protocol_label")
                _selected(dialog, "ipv4", "tcp")
                for fi, family in ((1, "ipv4"), (2, "ipv6")):
                    for pi, protocol in ((1, "tcp"), (2, "udp")):
                        dialog.family.setCurrentIndex(fi); dialog.protocol.setCurrentIndex(pi)
                        app.processEvents(); _selected(dialog, family, protocol)
                dialog.family.setCurrentIndex(0); _empty(dialog)
                dialog.family.setCurrentIndex(1); dialog.protocol.setCurrentIndex(-1); _empty(dialog)
                dialog.protocol.setCurrentIndex(1); _selected(dialog, "ipv4", "tcp")
                # Even if internal item data is malformed, stale prior text clears
                # immediately; a valid-looking token on the wrong index is rejected.
                dialog.family.setItemData(1, "ipv6"); _empty(dialog)
                dialog.family.setItemData(1, "invalid"); _empty(dialog)
                dialog.family.setItemData(1, "ipv4"); _selected(dialog, "ipv4", "tcp")
                dialog.protocol.setItemData(1, "udp"); _empty(dialog)
                dialog.protocol.setItemData(1, "tcp"); _selected(dialog, "ipv4", "tcp")
            dialog.close_button.setFocus()
            QTest.keyClick(dialog.close_button, Qt.Key.Key_Space)
            app.processEvents(); assert not dialog.isVisible()
            seen.append("selected")
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():
                dialog.reject()

    def reopened():
        dialog = panel._dialog
        try:
            assert dialog.family.currentData() is dialog.protocol.currentData() is None
            assert dialog.family.currentIndex() == dialog.protocol.currentIndex() == 0
            _empty(dialog)
            QTest.keyClick(dialog, Qt.Key.Key_Escape); app.processEvents()
            assert not dialog.isVisible()
            seen.append("reopened")
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():
                dialog.reject()

    try:
        QTimer.singleShot(0, inspect)
        panel.btn_guide.click()
        assert seen == ["selected"] and not errors and panel._dialog is None, errors
        QTimer.singleShot(0, reopened)
        panel.btn_guide.click()
        assert seen == ["selected", "reopened"] and not errors and panel._dialog is None, errors
        forbidden.assert_not_called()
    finally:
        panel.close(); panel.deleteLater(); i18n.set_language(old); app.processEvents()


def _natural_height(label):
    from PySide6.QtWidgets import QLabel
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
        ref.setText(label.text()); ref.ensurePolished()
        assert ref.minimumHeight() == ref.minimumWidth() == 0
        assert ref.font() == label.font()
        assert ref.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
        assert ref.contentsMargins() == label.contentsMargins()
        assert ref.frameWidth() == label.frameWidth()
        assert ref.margin() == label.margin() and ref.indent() == label.indent()
        assert ref.alignment() == label.alignment() and ref.wordWrap() == label.wordWrap()
        assert ref.textFormat() == label.textFormat() and ref.text() == label.text()
        return ref.heightForWidth(label.width())
    finally:
        ref.deleteLater()


def _fit_reach(app, scroll, control, label=False, semantic=()):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    previous = None
    for _ in range(10):
        app.processEvents(); QTest.qWait(3)
        viewport = scroll.viewport()
        w, h = control.width(), control.height()
        try:
            natural = _natural_height(control) if label and w > 0 else 0
            measured = control.heightForWidth(w) if label and w > 0 else 0
        except AssertionError as exc:
            raise AssertionError(("bind reference HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        assert 0 < w <= viewport.width() and 0 < h <= viewport.height(), (
            "bind reference control size", semantic, "actual", (w, h),
            "viewport", (viewport.width(), viewport.height()), "natural HFW", natural,
            "own HFW", measured, "minimum", control.minimumHeight())
        center = control.mapTo(scroll.widget(), QPoint(w//2, h//2))
        scroll.ensureVisible(center.x(), center.y(), (w+1)//2, (h+1)//2)
        app.processEvents(); QTest.qWait(3)
        top = control.mapTo(viewport, QPoint(0, 0))
        bottom = control.mapTo(viewport, QPoint(control.width()-1, control.height()-1))
        try:
            natural = _natural_height(control) if label else 0
            measured = control.heightForWidth(control.width()) if label else 0
        except AssertionError as exc:
            raise AssertionError(("bind reference HFW measurement after scroll", semantic,
                                  "actual", (control.width(),control.height()), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        sample = (w, h, natural, measured, control.minimumHeight(),
                  top.x(), top.y(), bottom.x(), bottom.y(), viewport.width(), viewport.height())
        valid = (control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                 and (not label or control.height() >= measured == natural == control.minimumHeight() > 0))
        if valid and sample == previous:
            if label:
                assert control.wordWrap() and control.textFormat() == Qt.TextFormat.PlainText
            return sample
        previous = sample if valid else None
    raise AssertionError(("bind reference geometry", semantic,
                          "actual w/h, natural HFW, own HFW, minimum, corners, viewport", sample))


def _apply_large(controls):
    from PySide6.QtGui import QFontMetrics
    styles = tuple(control.styleSheet() for control in controls)
    heights = tuple(QFontMetrics(control.font()).height() for control in controls)
    for control, style, height in zip(controls, styles, heights):
        control.setStyleSheet(style + f"\nfont-size:{max(16, (height*5+3)//4)}px;")
    return styles, heights


def _restore_styles(controls, styles):
    for control, style in zip(controls, styles):
        control.setStyleSheet(style)


def test_actual_main_bilingual_natural_overflow_and_dialog_geometry(tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, QSize, QTimer
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QApplication, QMessageBox, QLabel
    from app.ui import main_window as mw, state as st
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["bind-guide-main", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    forbidden = _deny_native(monkeypatch)
    prefs = Settings(str(tmp_path/"prefs.json"), {"auto_scan_on_start":False, "allow_network_probe":False, "check_updates":False})
    window = mw.MainWindow(st.AppState(settings=prefs), settings=prefs)
    window.show(); window.switch_page(window.PAGE_SCENARIO); window.resize(1080,700)
    page = window.scenario_page; panel = page.port_bind_guide; scroll = page._scenario_scroll
    controls = (panel.hint, panel.btn_guide)
    shrink_languages = set()
    errors = []; seen = []

    def inspect_dialog(lang, large):
        dialog = panel._dialog
        try:
            assert dialog is app.activeModalWidget()
            dialog.resize(420,300); app.processEvents()
            assert dialog.size() == QSize(420,300)
            label_keys = (
                "intro", "intro_scope", "intro_no_io", "error13", "error13_limit",
                "error48", "error48_limit", "error49", "error49_limit",
                "family_label", "protocol_label", "required", "active_label", "active_command",
                "persistent_label", "persistent_command", "dynamic", "dynamic_limit",
                "interpretation", "interpretation_limit", "failure", "failure_consult",
                "caution", "caution_limit", "caution_protect",
            )
            labels = tuple(getattr(dialog, key) for key in label_keys)
            all_controls = (*labels, dialog.family, dialog.protocol, dialog.close_button)
            for key, label in zip(label_keys, labels):
                if key not in ("active_command", "persistent_command"):
                    assert label.text() == i18n.t("port_bind_guide." + key)
            styles, heights = None, None
            try:
                if large:
                    styles, heights = _apply_large(all_controls)
                    app.processEvents()
                    assert all(QFontMetrics(c.font()).height() > h for c, h in zip(all_controls, heights))
                _empty(dialog)
                for key in ("intro", "intro_scope", "intro_no_io", "error13", "error13_limit",
                            "error48", "error48_limit", "error49", "error49_limit",
                            "family_label", "family", "protocol_label", "protocol", "required",
                            "dynamic", "dynamic_limit", "interpretation", "interpretation_limit",
                            "failure", "failure_consult", "caution", "caution_limit", "caution_protect"):
                    control = getattr(dialog, key)
                    _fit_reach(app, dialog.scroll, control, isinstance(control, QLabel),
                               (lang, large, "dialog", key, "unset"))
                for family_i, family in ((1,"ipv4"),(2,"ipv6")):
                    for protocol_i, protocol in ((1,"tcp"),(2,"udp")):
                        dialog.family.setCurrentIndex(family_i); dialog.protocol.setCurrentIndex(protocol_i)
                        app.processEvents(); _selected(dialog, family, protocol)
                        for key in ("active_label", "active_command", "persistent_label", "persistent_command"):
                            _fit_reach(app, dialog.scroll, getattr(dialog, key), True,
                                       (lang, large, "dialog", key, family, protocol))
                assert dialog.scroll.verticalScrollBar().maximum() > 0
                assert dialog.scroll.horizontalScrollBar().maximum() == 0
                close = dialog.close_button
                assert close.isVisible() and dialog.rect().contains(close.mapTo(dialog, QPoint(0,0)))
                assert dialog.rect().contains(close.mapTo(dialog, QPoint(close.width()-1,close.height()-1)))
                dialog.protocol.setCurrentIndex(0); _empty(dialog)
                _fit_reach(app, dialog.scroll, dialog.required, True,
                           (lang, large, "dialog", "required", "cleared"))
            finally:
                if styles is not None:
                    _restore_styles(all_controls, styles); app.processEvents()
                    assert all(QFontMetrics(c.font()).height() == h for c, h in zip(all_controls, heights))
                    _fit_reach(app, dialog.scroll, dialog.required, True,
                               (lang, large, "dialog", "required", "font restored"))
            seen.append((lang,large))
            dialog.close_button.click(); assert not dialog.isVisible()
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():
                dialog.reject()

    try:
        for lang in ("zh","en"):
            i18n.set_language(lang); page.retranslate(); app.processEvents()
            for large in (False,True):
                styles, heights = None, None
                try:
                    if large:
                        styles, heights = _apply_large(controls); app.processEvents()
                        assert all(QFontMetrics(c.font()).height() > h for c,h in zip(controls,heights))
                    window.resize(1440,900); app.processEvents()
                    assert window.size() == QSize(1440,900)
                    _fit_reach(app,scroll,panel.hint,True,(lang,large,"main","hint","wide"))
                    _fit_reach(app,scroll,panel.btn_guide,False,(lang,large,"main","button","wide"))
                    window.resize(1080,700); app.processEvents()
                    assert window.size() == QSize(1080,700)
                    prior = scroll.widget().minimumWidth()
                    # Natural width first, then separate horizontal overflow stress.
                    for overflow in (False,True):
                        if overflow:
                            scroll.widget().setMinimumWidth(scroll.viewport().width()+80); app.processEvents()
                            assert scroll.widget().width() > scroll.viewport().width()
                        else:
                            assert scroll.widget().minimumWidth() == prior
                        mode = "overflow" if overflow else "natural"
                        _fit_reach(app,scroll,panel.hint,True,(lang,large,"main","hint",mode))
                        _fit_reach(app,scroll,panel.btn_guide,False,(lang,large,"main","button",mode))
                        full = panel.hint.text()
                        panel.hint.setText("Short")
                        shorter = _fit_reach(app,scroll,panel.hint,True,(lang,large,"main","hint",mode,"short"))
                        panel.hint.setText(full)
                        restored = _fit_reach(app,scroll,panel.hint,True,(lang,large,"main","hint",mode,"restored"))
                        assert panel.hint.text() == full == i18n.t("port_bind_guide.hint")
                        if shorter[2] < restored[2]:
                            assert shorter[1] < restored[1] and shorter[4] < restored[4]
                            shrink_languages.add(lang)
                        if overflow:
                            scroll.widget().setMinimumWidth(prior); app.processEvents()
                    assert scroll.widget().minimumWidth() == prior
                    QTimer.singleShot(0, lambda lang=lang, large=large: inspect_dialog(lang,large))
                    panel.btn_guide.click()
                    assert seen[-1:] == [(lang,large)] and panel._dialog is None and not errors, errors
                finally:
                    if styles is not None:
                        _restore_styles(controls,styles); app.processEvents()
                        assert all(QFontMetrics(c.font()).height() == h for c,h in zip(controls,heights))
                        _fit_reach(app,scroll,panel.hint,True,(lang,large,"main","hint","font restored"))
        assert shrink_languages == {"zh","en"}
        assert seen == [("zh",False),("zh",True),("en",False),("en",True)]
        assert not window._runner.busy and not window._pending_kind
        forbidden.assert_not_called()
    finally:
        window.close(); window.deleteLater(); i18n.set_language(old); app.processEvents()


def test_guide_does_not_touch_runner_panels_or_report(tmp_path, monkeypatch):
    import time
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app import report as report_module
    from app.ui import main_window as mw, state as st
    from core import local_tcp_listener as tcp, local_udp_endpoint as udp
    from core.models import DiagnosticReport, CheckResult, Severity
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["bind-guide-report", "-platform", "offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old = i18n.get_language()
    monkeypatch.setattr(pw,"app_data_dir",lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    forbidden = _deny_native(monkeypatch)
    entered, release, calls = Event(), Event(), []
    udp_value = udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    tcp_value = tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    def fake_read(*,owner,port):
        calls.append((owner,port)); entered.set(); assert release.wait(5)
        return udp.UdpEndpointReadResult(owner,udp_value)
    monkeypatch.setattr(mw,"read_owned_udp_endpoint",fake_read)
    monkeypatch.setattr(mw,"read_owned_listener",forbidden)
    prefs = Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state = st.AppState(settings=prefs); window = mw.MainWindow(state,settings=prefs)
    window.show(); window.switch_page(window.PAGE_SCENARIO); app.processEvents()
    sentinel = DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report = sentinel
    page = window.scenario_page; panel = page.port_bind_guide
    listener, endpoint = page.local_listener, page.local_udp
    seen, errors = [], []
    def inspect(lang, busy, baseline, owner):
        dialog = panel._dialog
        try:
            assert dialog is app.activeModalWidget() and dialog.isVisible()
            assert dialog.family.currentData() is dialog.protocol.currentData() is None
            _empty(dialog)
            assert listener.port_input.toPlainText() == "443" and listener._snapshot == tcp_value
            assert endpoint.port_input.toPlainText() == "8080"
            assert window._runner.busy == busy
            assert window._pending_kind == ("local_udp" if busy else "")
            assert window._udp_owner is endpoint._owner is owner
            assert endpoint._snapshot == (None if busy else udp_value)
            # Explicit guide interaction while a real fake-reader task remains occupied.
            dialog.protocol.setCurrentIndex(2); _empty(dialog)
            dialog.family.setCurrentIndex(1); _selected(dialog,"ipv4","udp")
            panel._view(); assert panel._dialog is dialog
            dialog.protocol.setCurrentIndex(0); _empty(dialog)
            assert window._runner.busy == busy and window._udp_owner is endpoint._owner is owner
            assert listener._snapshot == tcp_value
            assert endpoint._snapshot == (None if busy else udp_value)
            assert state.report is sentinel
            assert baseline == (sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
            seen.append((lang,busy))
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():dialog.reject()
    try:
        listener.port_input.setPlainText("443")
        token = object(); assert listener.begin(token,"443"); listener.finish(token,tcp_value)
        endpoint.port_input.setPlainText("8080")
        i18n.set_language("zh"); page.retranslate(); app.processEvents()
        baseline = (sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        endpoint.btn_read.click(); assert entered.wait(5)
        owner = window._udp_owner
        assert window._runner.busy and owner is endpoint._owner and owner is not None
        QTimer.singleShot(0,lambda:inspect("zh",True,baseline,owner))
        panel.btn_guide.click()
        assert seen == [("zh",True)] and not errors,errors
        assert window._runner.busy and window._pending_kind == "local_udp" and endpoint._owner is owner
        release.set(); assert window._runner.wait(1000); app.processEvents()
        assert endpoint._snapshot == udp_value and not window._runner.busy and window._udp_owner is endpoint._owner is None
        for lang in ("zh","en"):
            i18n.set_language(lang); page.retranslate(); app.processEvents()
            baseline = (sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
            QTimer.singleShot(0,lambda lang=lang,base=baseline:inspect(lang,False,base,None))
            panel.btn_guide.click()
            assert seen[-1:] == [(lang,False)] and not errors and panel._dialog is None,errors
            assert baseline == (sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert seen == [("zh",True),("zh",False),("en",False)]
        assert calls == [(owner,"8080")]
        assert listener._snapshot == tcp_value and endpoint._snapshot == udp_value
        assert listener.port_input.toPlainText() == "443" and endpoint.port_input.toPlainText() == "8080"
        assert state.report is sentinel and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set(); window._runner.wait(); app.processEvents(); window.close(); window.deleteLater()
        i18n.set_language(old); app.processEvents()
