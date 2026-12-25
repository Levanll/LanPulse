"""Static guide exercised through the real Scenario page; no live reads."""
import ast
from pathlib import Path
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, wifi_availability as wa


_KEYS = ["scope","scope_control","scope_manual","no_read","no_change","no_disrupt","physical","physical_detail","physical_variation","wifi","wifi_control","airplane","airplane_remember","airplane_limit","compare","compare_expected","compare_limit","compare_scope","compare_cause","band","band_docs","band_example","band_limit","band_protect","managed","managed_admin","managed_limit","managed_bypass","next","next_vendor","next_limit","next_radio","next_limit2"]


def test_guide_closed_static_module_and_translation():
    from app.ui.pages import wifi_manual_guide as guide
    tree = ast.parse(Path(guide.__file__).read_text(encoding="utf-8"))
    assert tuple(_KEYS) == guide._GUIDE_KEYS
    assert all(0 < len(i18n_en.CATALOG["wifi_manual."+k]) <= 60 for k in _KEYS)
    assert {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)} == {
        "__future__", "PySide6.QtCore", "PySide6.QtWidgets", "core.i18n"}
    assert not any(isinstance(node, ast.Import) for node in ast.walk(tree))
    calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute)}
    assert calls.isdisjoint({"startDetached", "startProcess", "run_ps", "run_ps_json",
                             "openUrl", "clipboard", "copy", "paste", "setMimeData",
                             "connectToHost", "emit", "write", "setOpenExternalLinks"})
    expected = {"wifi_manual." + key for key in (*_KEYS,"open","description","title")}
    for catalog in (i18n_en.CATALOG, i18n_zh.CATALOG):
        assert {key for key in catalog if key.startswith("wifi_manual.")} == expected
    assert "Manual guide" in i18n_en.CATALOG["wifi_manual.open"]
    assert "手动指引" in i18n_zh.CATALOG["wifi_manual.open"]
    for key, en, zh in (
        ("scope_manual","not a test result","不是检测结果"),
        ("no_read","This guide does not read radio state or scan Wi-Fi","本指引不会读取无线电状态，也不扫描"),
        ("no_change","changes no settings","不更改任何设置"),
        ("airplane_limit","alone does not establish","无法确认"),
        ("compare_limit","Do not join unknown networks","不要连接陌生网络"),
        ("compare_cause","does not prove","不能证明"),
        ("band_limit","not a reason to change settings","并不是更改设置的理由"),
        ("band_protect","Do not change router, driver or advanced settings","不要仅因此修改路由器设置、驱动或高级参数"),
        ("managed_limit","does not read or diagnose","不读取或判断"),
        ("next_radio","do not establish","不能证明"),
        ("next_limit2","do not establish internet access","不能证明互联网可达"),
    ):
        assert en in i18n_en.CATALOG["wifi_manual."+key]
        assert zh in i18n_zh.CATALOG["wifi_manual."+key]


def _deny_native(monkeypatch):
    import socket
    import subprocess
    forbidden = Mock(side_effect=AssertionError("native/network/process forbidden"))
    for obj, attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),
                      (pw,"collect_adapters"),(socket,"socket"),(socket,"getaddrinfo"),
                      (subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    return forbidden


def _setup(tmp_path, monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as st
    from core.settings import Settings
    app = QApplication.instance() or QApplication(["wifi-manual","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old = i18n.get_language()
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE-PC")
    monkeypatch.setattr(pw,"is_elevated",lambda:False)
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    audit = Mock()
    monkeypatch.setattr(mw,"write_audit",audit)
    forbidden = _deny_native(monkeypatch)
    prefs = Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state = st.AppState(settings=prefs); window = mw.MainWindow(state,settings=prefs,elevated=False)
    window.show(); window.switch_page(window.PAGE_SCENARIO); window.resize(1080,700); app.processEvents()
    assert window.size()==QSize(1080,700), ("actual main size",window.size())
    return app,old,window,state,prefs,forbidden,audit


def _assert_labels(dialog):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QPushButton
    assert tuple(dialog.labels) == tuple(_KEYS)
    assert not dialog.findChildren(QComboBox)
    assert not dialog.findChildren(QLineEdit) and not dialog.findChildren(QPlainTextEdit)
    assert dialog.findChildren(QPushButton) == [dialog.close_button]
    for key,label in dialog.labels.items():
        assert label.text() == i18n.t("wifi_manual."+key)
        assert label.textFormat() == Qt.TextFormat.PlainText and label.wordWrap()
        assert label.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
        assert label.contextMenuPolicy() == Qt.ContextMenuPolicy.NoContextMenu
        assert label.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert dialog.windowTitle() == dialog.scroll.accessibleName() == i18n.t("wifi_manual.title")


def _wait_keyboard_focus(app,window,button,phase):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    for _ in range(50):
        app.processEvents(); QTest.qWait(10)
        if (app.activeWindow() is window and app.focusWidget() is button
                and button.hasFocus() and button.focusPolicy()==Qt.FocusPolicy.StrongFocus):
            return
    raise AssertionError(f"Wi-Fi guide keyboard focus {phase}: active={app.activeWindow()} "
                         f"focus={app.focusWidget()} remembered={window.focusWidget()} "
                         f"buttonFocus={button.hasFocus()} visible={button.isVisible()} enabled={button.isEnabled()}")


def _verify_restored_focus(app,window,button,phase):
    # Headless platform may deactivate all windows on closing a modal.
    # Check the parent's remembered focus BEFORE test-only window activation.
    # Do not setFocus on the button here, nor manufacture focus events.
    app.processEvents()
    assert app.activeModalWidget() is None
    assert window.focusWidget() is button, (
        f"Wi-Fi guide {phase} remembered focus: {window.focusWidget()}")
    active=app.activeWindow()
    assert active is window or active is None, f"Wi-Fi guide {phase}: unexpected active window {active}"
    if active is None:
        assert app.focusWidget() is None
        window.activateWindow(); app.setActiveWindow(window)
    _wait_keyboard_focus(app,window,button,(phase,"after test-only main activation"))


def test_actual_entry_keyboard_busy_locale_reopen_report_invariance(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from app import report as report_module
    from app.ui import main_window as mw
    from core import local_tcp_listener as tcp, local_udp_endpoint as udp
    from core.models import DiagnosticReport, CheckResult, Severity
    app,old,window,state,prefs,forbidden,audit = _setup(tmp_path,monkeypatch)
    page = window.scenario_page; button = page.wifi_manual_guide
    sentinel = DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report = sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    entered,release = Event(),Event()
    result = wa.WifiAvailability("Running",(1,0,0,0,0),(1,0,1,0,0,0))
    def fake_read():
        entered.set(); assert release.wait(5)
        return result
    read = Mock(side_effect=fake_read)
    monkeypatch.setattr(mw,"read_wifi_availability",read)
    for attr in ("read_wlan_history","read_net_device_codes","read_owned_udp_endpoint","read_owned_listener"):
        monkeypatch.setattr(mw,attr,forbidden)
    spies = [QSignalSpy(getattr(page,name)) for name in ("wifi_availability_requested",
             "wlan_history_requested","net_device_codes_requested","scenario_chosen","diagnostics_requested")]
    listener,endpoint = page.local_listener,page.local_udp
    tcp_value = tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    udp_value = udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    seen,errors = [],[]
    def snapshot():
        return (sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    def inspect(busy,close_mode):
        dialog = button._dialog
        try:
            assert dialog is app.activeModalWidget() and dialog.isVisible()
            _assert_labels(dialog)
            assert button.isEnabled() and window._runner.busy == busy
            assert page._wifi_availability_loading == busy
            assert page._wifi_availability == (None if busy else result)
            assert window._pending_kind == ("wifi_availability" if busy else "")
            baseline = snapshot()
            button._view(); assert button._dialog is dialog
            for lang in ("zh","en"):
                i18n.set_language(lang); page.retranslate(); app.processEvents(); _assert_labels(dialog)
                assert button.text() == button.accessibleName() == i18n.t("wifi_manual.open")
                assert button.accessibleDescription() == i18n.t("wifi_manual.description")
                assert page._wifi_availability_loading == busy
                assert page._wifi_availability == (None if busy else result)
                assert page.wifi_availability_result.text() == (i18n.t("wifi_availability.reading") if busy else "\n".join(wa.display_lines(result)))
                assert state.report is sentinel and window._runner.busy == busy
            # Restore language before comparing localized report representations.
            i18n.set_language("en"); page.retranslate(); app.processEvents()
            assert snapshot() == baseline
            assert listener._snapshot == tcp_value and endpoint._snapshot == udp_value
            assert listener.port_input.toPlainText() == "443" and endpoint.port_input.toPlainText() == "8080"
            assert [spy.count() for spy in spies] == [1,0,0,0,0]
            if close_mode == "button":
                dialog.close_button.setFocus()
                QTest.keyClick(dialog.close_button,Qt.Key.Key_Space)
            elif close_mode == "escape":
                QTest.keyClick(dialog,Qt.Key.Key_Escape)
            else:
                assert dialog.close()
            app.processEvents(); assert not dialog.isVisible()
            seen.append(close_mode)
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible(): dialog.reject()
    try:
        i18n.set_language("en"); page.retranslate(); app.processEvents()
        for panel,port,value in ((listener,"443",tcp_value),(endpoint,"8080",udp_value)):
            panel.port_input.setPlainText(port)
            owner=object(); assert panel.begin(owner,port); panel.finish(owner,value)
        page.btn_wifi_availability.click(); assert entered.wait(5) and window._runner.busy
        start_audit=audit.call_count
        for busy,close_mode in ((True,"button"),(False,"escape"),(False,"window")):
            if not busy and not release.is_set():
                release.set(); assert window._runner.wait(2000); app.processEvents()
            page._scenario_scroll.ensureWidgetVisible(button)
            if not seen:
                window.activateWindow(); app.setActiveWindow(window)
                button.setFocus(Qt.FocusReason.TabFocusReason)
            _wait_keyboard_focus(app,window,button,(close_mode,"before open"))
            QTimer.singleShot(0,lambda busy=busy,mode=close_mode:inspect(busy,mode))
            QTest.keyClick(button,Qt.Key.Key_Space)
            if errors:
                raise errors[0]
            assert seen[-1:] == [close_mode] and button._dialog is None
            _verify_restored_focus(app,window,button,close_mode)
        assert seen==["button","escape","window"]
        assert read.call_count==1 and [spy.count() for spy in spies]==[1,0,0,0,0]
        assert audit.call_count==start_audit and not prefs.get_bool("allow_network_probe")
        assert state.report is sentinel and not window._runner.busy
        forbidden.assert_not_called()
    finally:
        release.set(); window._runner.wait(); app.processEvents()
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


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
            raise AssertionError(("Wi-Fi manual guide HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"Wi-Fi manual guide control size semantic={semantic} actual={w}x{h} "
                     f"viewport={viewport.width()}x{viewport.height()} naturalHFW={natural} "
                     f"ownHFW={measured} minimum={control.minimumHeight()}")
            print(message,flush=True)
            raise AssertionError(message)
        center = control.mapTo(scroll.widget(), QPoint(w//2, h//2))
        scroll.ensureVisible(center.x(), center.y(), (w+1)//2, (h+1)//2)
        app.processEvents(); QTest.qWait(3)
        top = control.mapTo(viewport, QPoint(0, 0))
        bottom = control.mapTo(viewport, QPoint(control.width()-1, control.height()-1))
        try:
            natural = _natural_height(control) if label else 0
            measured = control.heightForWidth(control.width()) if label else 0
        except AssertionError as exc:
            raise AssertionError(("Wi-Fi manual guide HFW measurement after scroll", semantic,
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
    message=f"Wi-Fi manual guide geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
    print(message,flush=True)
    raise AssertionError(message)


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


def _assert_button_natural_width(button,semantic):
    from PySide6.QtGui import QFontMetrics
    natural=QFontMetrics(button.font()).horizontalAdvance(button.text())
    preferred=button.sizeHint().width()
    minimum=button.minimumSizeHint().width()
    assert button.width()>=max(natural,preferred,minimum)>0, (
        "Wi-Fi manual guide button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())


def test_actual_bilingual_geometry_natural_and_overflow(tmp_path,monkeypatch):
    from PySide6.QtCore import QTimer, QSize
    from PySide6.QtGui import QFontMetrics
    app,old,window,state,prefs,forbidden,audit = _setup(tmp_path,monkeypatch)
    page=window.scenario_page; button=page.wifi_manual_guide; scroll=page._scenario_scroll
    errors,seen=[],[]
    def inspect(lang,large):
        dialog=button._dialog
        try:
            assert dialog is app.activeModalWidget()
            _assert_labels(dialog)
            controls=(*dialog.labels.values(),dialog.close_button)
            styles,heights=None,None
            try:
                if large:
                    styles,heights=_apply_large(controls);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()>h for c,h in zip(controls,heights))
                for width,height in ((570,460),(420,300)):
                    dialog.resize(width,height);app.processEvents()
                    assert dialog.size()==QSize(width,height)
                    assert dialog.scroll.horizontalScrollBar().maximum()==0
                    assert dialog.scroll.verticalScrollBar().maximum()>0
                    last=None
                    for key,label in dialog.labels.items():
                        _fit_reach(app,dialog.scroll,label,True,(lang,large,width,height,key,QFontMetrics(label.font()).height()))
                        if last is not None:
                            assert last.geometry().bottom()<label.geometry().top()
                        last=label
                    assert dialog.close_button.isVisible()
                    _assert_button_natural_width(dialog.close_button,(lang,large,width,height,"close"))
                    assert dialog.rect().contains(dialog.close_button.geometry())
                    assert dialog.close_button.geometry().top()>dialog.scroll.geometry().bottom()
                seen.append((lang,large))
            finally:
                if styles is not None:
                    _restore_styles(controls,styles);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()==h for c,h in zip(controls,heights))
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():dialog.reject()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            for large in (False,True):
                styles,heights=None,None
                try:
                    if large:
                        styles,heights=_apply_large((button,));app.processEvents()
                        assert QFontMetrics(button.font()).height()>heights[0]
                    assert window.size()==QSize(1080,700), (lang,large,"natural main size",window.size())
                    prior=scroll.widget().minimumWidth()
                    try:
                        _fit_reach(app,scroll,button,False,(lang,large,"main","natural"))
                        _assert_button_natural_width(button,(lang,large,"main","natural"))
                        scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                        assert scroll.widget().width()>scroll.viewport().width()
                        _fit_reach(app,scroll,button,False,(lang,large,"main","overflow"))
                        _assert_button_natural_width(button,(lang,large,"main","overflow"))
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior
                    assert window.size()==QSize(1080,700), (lang,large,"restored main size",window.size())
                    _fit_reach(app,scroll,button,False,(lang,large,"main","restored"))
                    _assert_button_natural_width(button,(lang,large,"main","restored"))
                    QTimer.singleShot(0,lambda lang=lang,large=large:inspect(lang,large))
                    button.click()
                    if errors:
                        raise errors[0]
                    assert seen[-1:]==[(lang,large)] and button._dialog is None
                finally:
                    if styles is not None:
                        _restore_styles((button,),styles);app.processEvents()
                        assert QFontMetrics(button.font()).height()==heights[0]
                        assert window.size()==QSize(1080,700), (lang,large,"font restored main size",window.size())
                        _fit_reach(app,scroll,button,False,(lang,large,"main","font restored"))
                        _assert_button_natural_width(button,(lang,large,"main","font restored"))
        assert seen==[("zh",False),("zh",True),("en",False),("en",True)]
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()
