"""Actual Qt RSC UI tests; all provider/process/network calls mocked or forbidden."""
from __future__ import annotations

import subprocess
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import adapter_rsc_status as svc, i18n, platform_win as pw
from app.ui.pages.adapter_rsc_status import display_lines, status_key


def snap(state="observed", total=None, ipv4=None, ipv6=None):
    return svc.RscSnapshot(state, total, ipv4, ipv6)


def sample():
    return snap("observed",12,(2,1,1,0,3,0,1,0,4),(0,2,1,3,0,1,0,2,3))


def cell(index):
    return tuple(1 if i==index else 0 for i in range(9))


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
            raise AssertionError(("RSC HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"RSC control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("RSC HFW measurement after scroll", semantic,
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
    message=f"RSC geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "RSC button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["rsc-status","-platform","offscreen"])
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


def test_actual_rsc_states_locale_and_detail_geometry(tmp_path,monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton,QPlainTextEdit,QLineEdit
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.rsc_status;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_rsc",forbidden)
    requests=QSignalSpy(panel.requested)
    value=sample()
    before_audit=audit.call_count;before_prefs=prefs.as_dict()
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
        token=object();assert panel.begin(token)
        panel.finish(object(),result);assert panel._owner is token and panel._snapshot is None
        panel.finish(token,result);assert panel._snapshot==result
    try:
        assert not panel.findChildren(QPlainTextEdit) and not panel.findChildren(QLineEdit)
        assert panel.btn_read.isEnabled() and not panel.btn_details.isEnabled() and not panel.btn_stop.isEnabled()
        assert panel._snapshot is panel._owner is None and requests.count()==0
        token=object();assert panel.begin(token)
        panel.clear();panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token)
        panel.finish(token,snap("observed",1,(1,)*9,cell(8)))
        assert panel._snapshot==snap("malformed")
        prime(value)
        controls=(panel.hint,panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel._snapshot==value and requests.count()==0
            assert panel.btn_stop.text()==("停止并丢弃" if lang=="zh" else "Stop and discard")
            caution=display_lines(value)[-1]
            assert ("系统提供程序可能继续运行" if lang=="zh" else "system provider may continue") in caution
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
            # Independent expected row-major sequence; all nine combinations
            # per family, including zero and partial unknown, without hiding odd pairs.
            words=tuple(i18n.t("rsc_status."+name) for name in ("yes","no","unknown"))
            for v4 in range(9):
                for v6 in range(9):
                    result=snap("observed",1,cell(v4),cell(v6))
                    lines=display_lines(result)
                    expected=[i18n.t("rsc_status.result"),i18n.t("rsc_status.total",count=1)]
                    for family,index in (("ipv4",v4),("ipv6",v6)):
                        expected.append(i18n.t("rsc_status."+family))
                        for configured in range(3):
                            for operational in range(3):
                                expected.append(i18n.t("rsc_status.cell",configured=words[configured],
                                    operational=words[operational],count=int(3*configured+operational==index)))
                    assert status_key(result)=="result" and lines[:22]==expected and len(expected)==22
                    assert all("⟦" not in line and "PRIVATE" not in line for line in lines)
            for result in (snap("none"),snap("capped"),snap("incompatible"),snap("unavailable"),snap("malformed"),
                           snap("observed",1,cell(8),cell(8)),snap("observed",1,cell(2),cell(6))):
                prime(result)
                assert panel.status.text()==i18n.t("rsc_status."+status_key(result))
                lines=display_lines(result)
                assert all("PRIVATE" not in line and "⟦" not in line for line in lines)
                _details(panel,app,lines)
            prime(value)
        panel.btn_clear.click()
        assert panel._snapshot is None and panel._state=="idle" and panel.btn_read.isEnabled()
        assert not panel.btn_details.isEnabled() and not panel.btn_clear.isEnabled()
        assert requests.count()==0 and state.report is None and not window._runner.busy
        assert audit.call_count==before_audit and prefs.as_dict()==before_prefs
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_rsc_runner_admission_stop_drain_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    panel=window.scenario_page.rsc_status
    entered,release=Event(),Event();calls=[]
    value=sample();wrong=[False];supplied=[value]
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        return svc.RscReadResult(object() if wrong[0] else owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_rsc",fake_read)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    before_audit=audit.call_count
    def start():
        entered.clear();release.clear()
        window.scenario_page._scenario_scroll.ensureWidgetVisible(panel.btn_read)
        window.activateWindow();app.setActiveWindow(window);panel.btn_read.setFocus()
        for _ in range(50):
            app.processEvents();QTest.qWait(10)
            if app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus():break
        assert app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus()
        QTest.keyClick(panel.btn_read,Qt.Key.Key_Space)
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="rsc_status"
        assert panel._owner is window._rsc_status_owner is calls[-1] and not panel.btn_read.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._rsc_status_owner is panel._owner is None
    try:
        assert not calls and panel._snapshot is None
        start();window._on_rsc_status_requested();assert len(calls)==1
        panel.clear();assert panel._state=="stopping" and not panel.btn_read.isEnabled()
        window._on_rsc_status_requested();assert len(calls)==1
        drain();assert panel._snapshot is None and done.count()==1
        start();active=panel._owner
        panel.finish(calls[0],value);assert panel._owner is active and panel._snapshot is None
        panel.btn_stop.click();assert window._runner.busy and panel._state=="stopping"
        window._on_rsc_status_requested();assert len(calls)==2
        drain();assert panel._snapshot is None and cancelled.count()==1
        wrong[0]=True;start();drain();wrong[0]=False
        assert panel._snapshot==snap("malformed")
        start();drain();assert panel._snapshot==value and done.count()==3
        for result in (snap("none"),snap("capped"),snap("incompatible"),snap("unavailable"),snap("malformed")):
            supplied[0]=result;start();drain();assert panel._snapshot==result
        start();assert not window.close();drain()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==10 and state.report is None and audit.call_count==before_audit
        assert not any('rsc_status' in key for key in prefs.as_dict())
        assert not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_modal_reentry_preserves_dns_and_other_lanes_reports(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as tcp, dns_cache_observation as dc, dns_registration_config as dr
    from core import dhcp_client_service as dhcp, ipv4_neighbor_cache as neighbor
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.rsc_status;listener=page.local_listener
    cache=page.dns_cache;registration=page.dns_registration
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    lvalue=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    listener.port_input.setPlainText("443");owner=object();assert listener.begin(owner,"443");listener.finish(owner,lvalue)
    cache.entry_input.setPlainText("synthetic.example");owner=object();assert cache.begin(owner,"synthetic.example")
    cvalue=dc.DnsCacheSnapshot("observed",4,(1,1,1,1));cache.finish(owner,cvalue)
    registration.index_input.setPlainText("42");owner=object();assert registration.begin(owner,"42")
    rvalue=dr.DnsRegistrationSnapshot("observed","disabled","enabled");registration.finish(owner,rvalue)
    service=page.dhcp_client_service;owner=object();assert service.begin(owner)
    service_value=dhcp.DhcpClientServiceSnapshot("observed","running","auto");service.finish(owner,service_value)
    neighbor_panel=page.ipv4_neighbor;owner=object()
    neighbor_panel.entry_input.setPlainText("192.168.77.9");neighbor_panel.index_input.setPlainText("42")
    assert neighbor_panel.begin(owner,"192.168.77.9","42")
    neighbor_value=neighbor.IPv4NeighborSnapshot("observed","stale");neighbor_panel.finish(owner,neighbor_value)
    value=snap("observed",1,cell(1),cell(7))
    before_audit=audit.call_count;before_prefs=prefs.as_dict()
    def prime():
        owner=object();assert panel.begin(owner);panel.finish(owner,value)
    def unchanged():
        assert listener._snapshot==lvalue and listener.port_input.toPlainText()=="443"
        assert cache._snapshot==cvalue and cache.entry_input.toPlainText()=="synthetic.example"
        assert registration._snapshot==rvalue and registration.index_input.toPlainText()=="42"
        assert service._snapshot==service_value and neighbor_panel._snapshot==neighbor_value
        assert neighbor_panel.entry_input.toPlainText()=="192.168.77.9" and neighbor_panel.index_input.toPlainText()=="42"
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert prefs.as_dict()==before_prefs
    entered,release=Event(),Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    read=Mock(side_effect=lambda **kw:svc.RscReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_rsc",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new RSC admission forbidden")
        def modal_lane(dialog,*_):
            unchanged()
            window._on_rsc_status_requested()
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.clear();assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._rsc_status_owner is panel._owner is None and panel._snapshot is None
            window._on_rsc_status_requested();window._on_rsc_status_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.clear()
            assert window._closing and window._rsc_status_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe") and audit.call_count==before_audit
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_retranslate_and_render_callbacks_preserve_owner(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.rsc_status
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[]
    result=sample()
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        return svc.RscReadResult(owner,result)
    monkeypatch.setattr(mw,"read_owned_rsc",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._rsc_status_owner is calls[-1] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._rsc_status_owner is None and not window._runner.busy
    def callback_clear(render=False):
        before=len(calls);events=[]
        control=panel.status if render else panel.hint
        original=control.setText
        def on_text(text):
            original(text)
            if events:return
            events.append(text);panel.clear()
        with monkeypatch.context() as m:
            m.setattr(control,"setText",on_text)
            flip_locale()
        assert len(events)==1 and len(calls)==before and panel._snapshot is None and not panel._valid
        if panel._owner is None:
            assert panel._state=="idle" and not panel.status.isVisible() and panel.btn_read.isEnabled()
        else:
            assert panel.status.text()==i18n.t("rsc_status.stopping") and not panel.btn_read.isEnabled()
    try:
        i18n.set_language("en");page.retranslate();app.processEvents()
        owner=start();flip_locale()
        assert panel._owner is owner and panel._valid and panel._state=="reading"
        drain();assert panel._snapshot==result
        flip_locale();assert panel._snapshot==result
        for held in (False,True):
            for render in (False,True):
                owner=start()
                if not held:drain();assert panel._snapshot==result
                callback_clear(render)
                if held:
                    assert panel._owner is window._rsc_status_owner is owner and window._runner.busy
                    before=len(calls);window._on_rsc_status_requested()
                    assert len(calls)==before
                    drain();assert panel._snapshot is None and panel._state=="cancelled"
        original=panel.status.setText;events=[]
        def on_begin(text):
            original(text)
            if events or text!=i18n.t("rsc_status.reading"):return
            events.append(text);panel.clear()
        before=len(calls)
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_begin);panel.btn_read.click()
        assert len(events)==1 and len(calls)==before and panel._owner is window._rsc_status_owner is None
        assert not window._runner.busy and panel._snapshot is None and panel.btn_read.isEnabled()
        assert len(calls)==5 and state.report is None and audit.call_count==before_audit
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_rsc_panel_narrow_scaled_reach_and_no_horizontal_regression(monkeypatch):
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
    app=QApplication.instance() or QApplication(["rsc-status-scaled","-platform","offscreen"])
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
                    scroll=page._scenario_scroll;panel=page.rsc_status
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
