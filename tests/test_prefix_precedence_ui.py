"""Actual Qt prefix precedence observation tests; no provider, process or network."""
from __future__ import annotations

import subprocess
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import prefix_precedence as svc, i18n, platform_win as pw
from app.ui.pages.prefix_precedence import display_lines, status_key


def sample():
    return svc.PrefixPrecedenceSnapshot("observed",4294967295,40)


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
            raise AssertionError(("Prefix precedence HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"Prefix precedence control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("Prefix precedence HFW measurement after scroll", semantic,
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
    message=f"Prefix precedence geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "Prefix precedence button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["prefix-precedence","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE-PC")
    monkeypatch.setattr(pw,"is_elevated",lambda:False)
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,"write_audit",audit)
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs)
    window=mw.MainWindow(state,settings=prefs,elevated=False)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700);app.processEvents()
    assert window.size()==QSize(1080,700),(window.size())
    return app,old,window,state,prefs,forbidden,audit


def _details(panel,app,expected,inspect=None):
    from PySide6.QtCore import QTimer,Qt
    from PySide6.QtWidgets import QScrollArea,QLabel,QPushButton,QPlainTextEdit,QLineEdit
    errors=[];seen=[]
    def check():
        dialog=panel._dialog
        try:
            assert dialog is app.activeModalWidget() and dialog.isVisible()
            scroll,=dialog.findChildren(QScrollArea)
            labels=scroll.widget().findChildren(QLabel)
            close,=dialog.findChildren(QPushButton)
            assert [label.text() for label in labels]==expected
            assert not dialog.findChildren(QPlainTextEdit) and not dialog.findChildren(QLineEdit)
            for label in labels:
                assert label.wordWrap() and label.textFormat()==Qt.TextFormat.PlainText
                assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
            if inspect is not None:inspect(dialog,scroll,labels,close)
            seen.append(True)
        except BaseException as exc:errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():dialog.reject()
    QTimer.singleShot(0,check);panel.btn_details.click()
    if errors:raise errors[0]
    assert seen==[True] and panel._dialog is None


def test_actual_prefix_precedence_states_locale_and_details(tmp_path,monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton,QPlainTextEdit,QLineEdit
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.prefix_precedence;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_prefix_precedence",forbidden)
    requests=QSignalSpy(panel.requested);value=sample()
    def geometry(lang,large):
        def inspect(dialog,area,labels,close):
            controls=(*labels,close);styles,heights=None,None
            try:
                if large:
                    styles,heights=_apply_large(controls);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()>h for c,h in zip(controls,heights))
                for w,h in ((570,460),(420,300)):
                    dialog.resize(w,h);app.processEvents()
                    assert dialog.size()==QSize(w,h) and area.horizontalScrollBar().maximum()==0
                    if (w,h)==(420,300):assert area.verticalScrollBar().maximum()>0
                    prior=None
                    for n,label in enumerate(labels):
                        _fit_reach(app,area,label,True,(lang,large,w,h,n))
                        if prior is not None:assert prior.geometry().bottom()<label.geometry().top()
                        prior=label
                    assert close.isVisible() and dialog.rect().contains(close.geometry())
                    assert close.geometry().top()>area.geometry().bottom()
                    _assert_button_natural_width(close,(lang,large,w,h,"close"))
            finally:
                if styles is not None:
                    _restore_styles(controls,styles);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()==h for c,h in zip(controls,heights))
        return inspect
    def prime(result):
        owner=object();assert panel.begin(owner);panel.finish(owner,result)
        assert panel._snapshot==result
    try:
        assert not panel.findChildren(QPlainTextEdit) and not panel.findChildren(QLineEdit)
        assert panel.btn_read.isEnabled() and not panel.btn_stop.isEnabled()
        assert not panel.btn_details.isEnabled() and not panel.btn_clear.isEnabled()
        owner=object();assert panel.begin(owner)
        panel.finish(object(),value);assert panel._owner is owner and panel._snapshot is None
        panel.finish(owner,value);assert panel._snapshot==value
        controls=(panel.hint,panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel._snapshot==value
            for large in (False,True):
                styles,heights=None,None
                try:
                    if large:
                        styles,heights=_apply_large(controls);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()>h for c,h in zip(controls,heights))
                    assert window.size()==QSize(1080,700)
                    prior=scroll.widget().minimumWidth()
                    try:
                        for overflow in (False,True):
                            if overflow:
                                scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                                assert scroll.widget().width()>scroll.viewport().width()
                            for n,c in enumerate(controls):
                                _fit_reach(app,scroll,c,isinstance(c,QLabel),(lang,large,overflow,n))
                                if isinstance(c,QPushButton):_assert_button_natural_width(c,(lang,large,overflow,n))
                        _details(panel,app,display_lines(value),geometry(lang,large))
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior and window.size()==QSize(1080,700)
                finally:
                    if styles is not None:
                        _restore_styles(controls,styles);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()==h for c,h in zip(controls,heights))
            for result,relation in ((sample(),"ipv4_higher"),
                     (svc.PrefixPrecedenceSnapshot("observed",0,4294967295),"ipv6_higher"),
                     (svc.PrefixPrecedenceSnapshot("observed",0,0),"equal")):
                prime(result);lines=display_lines(result)
                assert panel.status.text()==i18n.t("prefix_precedence.result")==lines[0]
                assert lines[1:4]==[i18n.t("prefix_precedence.ipv4_value",precedence=result.ipv4_mapped),
                                    i18n.t("prefix_precedence.ipv6_value",precedence=result.ipv6_default),
                                    i18n.t("prefix_precedence."+relation)]
                _details(panel,app,lines)
            for name in svc._PROVIDER_STATES:
                result=svc.PrefixPrecedenceSnapshot(name);prime(result);lines=display_lines(result)
                assert panel.status.text()==i18n.t("prefix_precedence."+status_key(result))==lines[0]
                assert len(lines)==9 and "4294967295" not in " ".join(lines)
                assert not any(line.startswith(i18n.t("prefix_precedence.ipv4_value",precedence=0)[:-1])
                               for line in lines)
                _details(panel,app,lines)
            owner=object();assert panel.begin(owner);panel.finish(owner,svc.PrefixPrecedenceSnapshot("observed",True,3))
            assert panel._snapshot==svc.PrefixPrecedenceSnapshot("malformed")
            prime(value)
        panel.btn_clear.click()
        assert panel.btn_read.isEnabled() and panel._snapshot is None and not panel.status.isVisible()
        assert requests.count()==0 and state.report is None and not window._runner.busy and not window._pending_kind
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_prefix_precedence_runner_stop_failure_drain_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.prefix_precedence
    entered,release=Event(),Event();calls=[];mode=["normal"];value=sample()
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        if mode[0]=="failed":raise RuntimeError("synthetic failure")
        if mode[0]=="invalid":return svc.PrefixPrecedenceReadResult(owner,svc.PrefixPrecedenceSnapshot("observed",True,3))
        return svc.PrefixPrecedenceReadResult(object() if mode[0]=="stale" else owner,value)
    monkeypatch.setattr(mw,"read_owned_prefix_precedence",fake_read)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    failed=QSignalSpy(window._runner.failed);before_audit=audit.call_count
    def start():
        entered.clear();release.clear()
        page._scenario_scroll.ensureWidgetVisible(panel.btn_read)
        window.activateWindow();app.setActiveWindow(window);panel.btn_read.setFocus()
        for _ in range(50):
            app.processEvents();QTest.qWait(10)
            if app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus():break
        assert app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus()
        QTest.keyClick(panel.btn_read,Qt.Key.Key_Space)
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="prefix_precedence"
        assert panel._owner is window._prefix_precedence_owner is calls[-1]
        assert not panel.btn_read.isEnabled() and panel.btn_stop.isEnabled()
        assert not panel.btn_clear.isEnabled() and not panel.btn_details.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._prefix_precedence_owner is panel._owner is None and not window._pending_kind
    try:
        start();panel.btn_stop.click()
        assert window._runner.busy and panel._state=="stopping"
        panel.finish(object(),value)
        window._on_prefix_precedence_requested();assert len(calls)==1 and not panel.btn_read.isEnabled()
        drain();assert panel._snapshot is None and cancelled.count()==1
        start();panel.clear()
        assert panel._owner is window._prefix_precedence_owner is calls[-1] and panel._state=="stopping"
        window._on_prefix_precedence_requested();assert len(calls)==2 and window._runner.busy
        drain();assert panel._snapshot is None and done.count()==1
        start();drain();assert panel._snapshot==value and done.count()==2
        mode[0]="stale";start();drain()
        assert panel._snapshot==svc.PrefixPrecedenceSnapshot("malformed") and done.count()==3
        mode[0]="invalid";start();drain()
        assert panel._snapshot==svc.PrefixPrecedenceSnapshot("malformed") and done.count()==4
        mode[0]="failed";start();drain()
        assert panel._snapshot==svc.PrefixPrecedenceSnapshot() and failed.count()==1
        assert panel.btn_read.isEnabled() and not window._closing
        mode[0]="normal";start();assert not window.close();drain()
        assert window._closing and not window.isVisible() and panel._snapshot is None and cancelled.count()==2
        assert len(calls)==len({id(owner) for owner in calls})==7
        assert state.report is None and audit.call_count==before_audit and not prefs.get_bool("allow_network_probe")
        assert not any("prefix_precedence" in key for key in prefs.as_dict())
        assert all(b"4294967295" not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_prefix_precedence_modal_cross_lane_report_and_settings_isolation(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as listener_core, remote_tcp_states as remote_core
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.prefix_precedence;listener=page.local_listener;remote=page.remote_tcp
    before_prefs=prefs.as_dict();before_audit=audit.call_count
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    lvalue=listener_core.ListenerSnapshot("observed",1,v4_loopback=1)
    listener.port_input.setPlainText("443");owner=object();assert listener.begin(owner,"443");listener.finish(owner,lvalue)
    rvalue=remote_core.RemoteTcpSnapshot("observed",1,(1,)+(0,)*12)
    remote.entry_input.setPlainText("192.0.2.44");remote.port_input.setPlainText("38192")
    owner=object();assert remote.begin(owner,"192.0.2.44","38192");remote.finish(owner,rvalue)
    value=sample()
    def prime():
        owner=object();assert panel.begin(owner);panel.finish(owner,value)
    def unchanged():
        assert listener._snapshot==lvalue and listener.port_input.toPlainText()=="443"
        assert remote._snapshot==rvalue and remote.entry_input.toPlainText()=="192.0.2.44"
        assert remote.port_input.toPlainText()=="38192"
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert prefs.as_dict()==before_prefs and audit.call_count==before_audit
        assert all("4294967295" not in item and "::ffff:0:0/96" not in item for item in baseline)
    entered,release=Event(),Event()
    def read_listener(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return listener_core.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_listener)
    read=Mock(side_effect=lambda **kw:svc.PrefixPrecedenceReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_prefix_precedence",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new prefix admission forbidden")
        def modal_lane(dialog,*_):
            unchanged();window._on_prefix_precedence_requested()
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.clear();assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._prefix_precedence_owner is panel._owner is None and panel._snapshot is None
            window._on_prefix_precedence_requested();window._on_prefix_precedence_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.clear()
            assert window._closing and window._prefix_precedence_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        assert all(b"4294967295" not in path.read_bytes() and b"::ffff:0:0/96" not in path.read_bytes()
                   for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_prefix_precedence_reentrant_render_and_provisional_stop(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.prefix_precedence
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[];value=sample()
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        return svc.PrefixPrecedenceReadResult(owner,value)
    monkeypatch.setattr(mw,"read_owned_prefix_precedence",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._prefix_precedence_owner is calls[-1] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._prefix_precedence_owner is None and not window._runner.busy and not window._pending_kind
    try:
        owner=start();flip_locale();assert panel._owner is owner and panel._valid
        drain();assert panel._snapshot==value
        flip_locale();assert panel._snapshot==value
        for held in (False,True):
            for control in (panel.status,panel.hint):
                owner=start()
                if not held:drain();assert panel._snapshot==value
                original=control.setText;events=[];before=len(calls)
                def on_text(text):
                    original(text)
                    if events:return
                    events.append(True);panel.clear()
                with monkeypatch.context() as m:
                    m.setattr(control,"setText",on_text);flip_locale()
                assert events==[True] and len(calls)==before and panel._snapshot is None and not panel._valid
                if held:
                    assert panel._owner is owner is window._prefix_precedence_owner and window._runner.busy
                    window._on_prefix_precedence_requested();assert len(calls)==before
                    drain();assert panel._snapshot is None
                else:
                    assert panel._owner is None and panel.btn_read.isEnabled()
        before=len(calls);original=panel.status.setText
        for action in (panel.clear,panel.btn_stop.click):
            events=[]
            def on_begin(text):
                original(text)
                if events or text!=i18n.t("prefix_precedence.reading"):return
                events.append(True)
                assert panel.btn_stop.isEnabled() and panel._owner is not None
                assert window._prefix_precedence_owner is None and not window._pending_kind
                action()
            with monkeypatch.context() as m:
                m.setattr(panel.status,"setText",on_begin);panel.btn_read.click()
            assert events==[True] and len(calls)==before and panel._owner is window._prefix_precedence_owner is None
            assert not window._runner.busy and not window._pending_kind and panel._snapshot is None
            assert panel.btn_read.isEnabled() and panel.status.text()==i18n.t("prefix_precedence.cancelled")
        assert state.report is None and audit.call_count==before_audit
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_prefix_precedence_narrow_scaled_reach_no_horizontal_regression(monkeypatch):
    import re
    import socket
    from types import SimpleNamespace
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QLabel,QPushButton
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    app=QApplication.instance() or QApplication(["prefix-precedence-scaled","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    try:
        for language in ("en","zh"):
            i18n.set_language(language)
            for width,scale in ((813,1.0),(813,1.4),(813,1.6),(810,1.0),(570,1.0)):
                page=ScenarioPage(SimpleNamespace(report=None))
                try:
                    page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                        lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
                    page.resize(width,700);page.show();app.processEvents()
                    assert page.size()==QSize(width,700)
                    scroll=page._scenario_scroll;panel=page.prefix_precedence
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    token=object();assert panel.begin(token);panel.finish(token,sample())
                    app.processEvents()
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    for n,control in enumerate((panel.hint,panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)):
                        _fit_reach(app,scroll,control,isinstance(control,QLabel),(language,width,scale,n))
                        if isinstance(control,QPushButton):_assert_button_natural_width(control,(language,width,scale,n))
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)
