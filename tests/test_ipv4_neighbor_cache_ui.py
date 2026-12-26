"""Actual Qt cache UI tests; every provider/process/network call is mocked or forbidden."""
from __future__ import annotations

import subprocess
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import ipv4_neighbor_cache as dc, i18n, platform_win as pw
from app.ui.pages.ipv4_neighbor_cache import display_lines, status_key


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
            raise AssertionError(("IPv4 neighbor HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"IPv4 neighbor control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("IPv4 neighbor HFW measurement after scroll", semantic,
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
    message=f"IPv4 neighbor geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "IPv4 neighbor button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["ipv4-neighbor","-platform","offscreen"])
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


def _set_input(panel,entry="192.168.77.9",index="38192746"):
    panel.entry_input.setPlainText(entry)
    panel.index_input.setPlainText(index)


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


def test_actual_panel_inputs_locale_invalidations_and_detail_geometry(tmp_path,monkeypatch):
    from PySide6.QtCore import QMimeData,QSize,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ipv4_neighbor;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_ipv4_neighbor",forbidden)
    requests=QSignalSpy(panel.requested)
    value=dc.IPv4NeighborSnapshot("observed","stale")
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
                    for number,label in enumerate(labels):
                        _fit_reach(app,area,label,True,(lang,large,w,h,number,QFontMetrics(label.font()).height()))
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
    try:
        assert not panel.entry_input.toPlainText() and not panel.index_input.toPlainText() and not panel.btn_read.isEnabled()
        panel.index_input.setPlainText("38192746")
        for bad in ("localhost","192.168.77.*","192.168.77.9\n192.168.77.8","192.168.77.9\n","192.168.77.09","192.168.77.9;exit","127.0.0.1","::1","8.8.8.8"):
            panel.entry_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("ipv4_neighbor.invalid") and panel.btn_clear.isEnabled()
        for exact in ("10.0.0.0","172.31.255.255","192.168.77.9"):
            mime=QMimeData();mime.setText(exact);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()==exact and panel.btn_read.isEnabled()
        for bad in ("","0","01","+1","-1","38192746\n","42;exit","4294967295","４２"):
            panel.index_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.index_input.insertFromMimeData(mime)
            assert panel.index_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("ipv4_neighbor.invalid") and panel.btn_clear.isEnabled()
        for exact in ("1","4294967294","38192746"):
            mime=QMimeData();mime.setText(exact);panel.index_input.insertFromMimeData(mime)
            assert panel.index_input.toPlainText()==exact and panel.btn_read.isEnabled()
        # Reentry from an invalid whole paste must not admit a valid-looking pair.
        events=[]
        def during_paste():
            if events:return
            events.append(True)
            _set_input(panel)
            window._on_ipv4_neighbor_requested("192.168.77.9","38192746")
        panel.index_input.textChanged.connect(during_paste)
        try:
            mime=QMimeData();mime.setText("38192746\n");panel.index_input.insertFromMimeData(mime)
        finally:panel.index_input.textChanged.disconnect(during_paste)
        assert events==[True] and not window._runner.busy and not panel.btn_read.isEnabled()
        assert panel._snapshot is None and panel._owner is window._ipv4_neighbor_owner is None
        panel.index_input.clear();assert not panel.btn_read.isEnabled()
        panel.index_input.setPlainText("38192746")
        token=object();assert panel.begin(token,"192.168.77.9","38192746")
        panel.index_input.setPlainText("38192747");panel.index_input.setPlainText("38192746")
        panel.finish(token,value);assert panel._snapshot is None
        _set_input(panel);assert panel.btn_read.isEnabled() and not panel.entry_input.isUndoRedoEnabled() and not panel.index_input.isUndoRedoEnabled()
        token=object();assert panel.begin(token,"192.168.77.9","38192746")
        panel.entry_input.setPlainText("192.168.77.8");panel.entry_input.setPlainText("192.168.77.9")
        panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token,"192.168.77.9","38192746")
        panel.finish(object(),value);assert panel._owner is token and panel._snapshot is None
        panel.finish(token,value);assert panel._snapshot==value
        main_controls=(panel.hint,panel.hint_entry,panel.entry_input,panel.hint_index,panel.index_input,panel.btn_read,
                       panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel.entry_input.toPlainText()=="192.168.77.9"
            assert panel._snapshot==value
            assert panel.entry_input.accessibleName()==i18n.t("ipv4_neighbor.input")
            assert panel.index_input.accessibleName()==i18n.t("ipv4_neighbor.index_input")
            assert panel.index_input.toPlainText()=="38192746"
            for large in (False,True):
                styles,heights=None,None
                try:
                    if large:
                        styles,heights=_apply_large(main_controls);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()>h for c,h in zip(main_controls,heights))
                    assert window.size()==QSize(1080,700)
                    prior=scroll.widget().minimumWidth()
                    try:
                        for overflow in (False,True):
                            if overflow:
                                scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                                assert scroll.widget().width()>scroll.viewport().width()
                            for n,c in enumerate(main_controls):
                                _fit_reach(app,scroll,c,isinstance(c,QLabel),(lang,large,overflow,n))
                                if isinstance(c,QPushButton):_assert_button_natural_width(c,(lang,large,overflow,n))
                        _details(panel,app,display_lines(value),geometry(lang,large))
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior and window.size()==QSize(1080,700)
                finally:
                    if styles is not None:
                        _restore_styles(main_controls,styles);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()==h for c,h in zip(main_controls,heights))
            for result in (dc.IPv4NeighborSnapshot("none"),dc.IPv4NeighborSnapshot("multiple"),
                           dc.IPv4NeighborSnapshot(),dc.IPv4NeighborSnapshot("malformed"),
                           *(dc.IPv4NeighborSnapshot("observed",name) for name in (
                               "unreachable","incomplete","probe","delay","stale","reachable","permanent","unknown"))):
                owner=object();assert panel.begin(owner,"192.168.77.9","38192746");panel.finish(owner,result)
                assert panel.status.text()==i18n.t("ipv4_neighbor."+status_key(result))
                lines=display_lines(result)
                assert lines[0]==i18n.t("ipv4_neighbor."+status_key(result))
                if result.state=="observed":assert lines[1]==i18n.t("ipv4_neighbor.state_"+result.neighbor_state)
                assert all("192.168.77.9" not in line and "38192746" not in line for line in lines)
                _details(panel,app,lines)
            token=object();assert panel.begin(token,"192.168.77.9","38192746");panel.finish(token,value)
        panel.btn_clear.click();assert panel.entry_input.toPlainText()==panel.index_input.toPlainText()==""
        assert not panel.btn_read.isEnabled() and panel._snapshot is None
        assert requests.count()==0 and state.report is None and not window._runner.busy
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_runner_aba_stop_drain_admission_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    panel=window.scenario_page.ipv4_neighbor
    entered,release=Event(),Event();calls=[]
    supplied=[dc.IPv4NeighborSnapshot("observed","stale")]
    def fake_read(*,owner,target,index):
        calls.append((owner,target,index));entered.set();assert release.wait(5)
        return dc.IPv4NeighborReadResult(owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_ipv4_neighbor",fake_read)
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
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="ipv4_neighbor"
        assert panel._owner is window._ipv4_neighbor_owner and panel._owner is not None
        assert not panel.btn_read.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._ipv4_neighbor_owner is panel._owner is None
    try:
        window._on_ipv4_neighbor_requested("192.168.77.9","38192746");assert not calls
        _set_input(panel)
        start();panel.index_input.setPlainText("38192747");panel.index_input.setPlainText("38192746")
        window._on_ipv4_neighbor_requested("192.168.77.9","38192746");assert len(calls)==1 and window._runner.busy
        drain();assert panel._snapshot is None
        start();panel.clear();_set_input(panel)
        window._on_ipv4_neighbor_requested("192.168.77.9","38192746");assert len(calls)==2 and panel._state=="stopping"
        drain();assert panel._snapshot is None
        start();panel.btn_stop.click();assert window._runner.busy and panel._state=="stopping"
        assert not panel.btn_read.isEnabled();window._on_ipv4_neighbor_requested("192.168.77.9","38192746");assert len(calls)==3
        drain();assert panel._snapshot is None and cancelled.count()==1
        start();drain();assert panel._snapshot==supplied[0] and done.count()==3
        assert [(target,index) for _,target,index in calls]==[("192.168.77.9","38192746")]*4
        for result in (dc.IPv4NeighborSnapshot("none"),dc.IPv4NeighborSnapshot("multiple"),
                       dc.IPv4NeighborSnapshot(),dc.IPv4NeighborSnapshot("malformed")):
            supplied[0]=result;start();drain();assert panel._snapshot==result
        start();assert not window.close();drain()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==9 and state.report is None and audit.call_count==before_audit
        assert not prefs.get_bool("allow_network_probe")
        assert not any("ipv4_neighbor" in key for key in prefs.as_dict())
        assert all(b"192.168.77.9" not in path.read_bytes() and b"38192746" not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_modal_reentry_preserves_other_lanes_and_reports(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as tcp,local_udp_endpoint as udp,lan_route_hint as lr
    from core import ip_interface_route_preferences as rp
    from core import dns_registration_config as dr
    from core import dns_cache_observation as dns_cache, dhcp_client_service as dhcp_service
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ipv4_neighbor;listener=page.local_listener;endpoint=page.local_udp
    other=page.route_preferences; registration=page.dns_registration
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    route=lr.RouteHint(42,24,"on_link")
    page.lan_route_input.setText("192.168.1.9");page.begin_lan_route("192.168.1.9");page.finish_lan_route(route)
    assert not panel.entry_input.toPlainText() and not panel.index_input.toPlainText() and not panel.btn_read.isEnabled()
    lvalue=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    uvalue=udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    rvalue=rp.RoutePreferenceSnapshot("observed","enabled","disabled",25)
    for p,port,value in ((listener,"443",lvalue),(endpoint,"8080",uvalue)):
        p.port_input.setPlainText(port);owner=object();assert p.begin(owner,port);p.finish(owner,value)
    other.index_input.setPlainText("42");other.family.setCurrentIndex(1)
    owner=object();assert other.begin(owner,"42","ipv4");other.finish(owner,rvalue)
    reg_value=dr.DnsRegistrationSnapshot("observed","disabled","enabled")
    registration.index_input.setPlainText("42");owner=object()
    assert registration.begin(owner,"42");registration.finish(owner,reg_value)
    cache_panel=page.dns_cache;dhcp_panel=page.dhcp_client_service
    cache_value=dns_cache.DnsCacheSnapshot("observed",1,(1,0,0,0))
    cache_panel.entry_input.setPlainText("sentinel.example");owner=object()
    assert cache_panel.begin(owner,"sentinel.example");cache_panel.finish(owner,cache_value)
    dhcp_value=dhcp_service.DhcpClientServiceSnapshot("none");owner=object()
    assert dhcp_panel.begin(owner);dhcp_panel.finish(owner,dhcp_value)
    assert not panel.entry_input.toPlainText() and not panel.index_input.toPlainText()
    _set_input(panel)
    value=dc.IPv4NeighborSnapshot("observed","stale")
    def prime():
        owner=object();assert panel.begin(owner,"192.168.77.9","38192746");panel.finish(owner,value)
    def unchanged():
        assert page._lan_route_result==route and page.lan_route_input.text()=="192.168.1.9"
        assert listener._snapshot==lvalue and endpoint._snapshot==uvalue
        assert listener.port_input.toPlainText()=="443" and endpoint.port_input.toPlainText()=="8080"
        assert other._snapshot==rvalue and other.selected_family()=="ipv4" and other.index_input.toPlainText()=="42"
        assert registration._snapshot==reg_value and registration.index_input.toPlainText()=="42"
        assert cache_panel._snapshot==cache_value and cache_panel.entry_input.toPlainText()=="sentinel.example"
        assert dhcp_panel._snapshot==dhcp_value
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    entered,release=Event(),Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    read=Mock(side_effect=lambda **kw:dc.IPv4NeighborReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_ipv4_neighbor",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new cache admission forbidden")
        def modal_lane(dialog,*_):
            unchanged()
            window._on_ipv4_neighbor_requested("192.168.77.9","38192746")
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.entry_input.setPlainText("192.168.77.8");panel.entry_input.setPlainText("192.168.77.9")
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._ipv4_neighbor_owner is panel._owner is None and panel._snapshot is None
            window._on_ipv4_neighbor_requested("192.168.77.9","38192746");window._on_ipv4_neighbor_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        read.assert_called_once()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.entry_input.setPlainText("192.168.77.8");panel.entry_input.setPlainText("192.168.77.9")
            assert window._closing and window._ipv4_neighbor_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_retranslate_and_render_callbacks_do_not_mask_input_or_owner(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ipv4_neighbor
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[]
    result=dc.IPv4NeighborSnapshot("observed","stale")
    def fake_read(*,owner,target,index):
        calls.append((owner,target,index));entered.set();assert release.wait(5)
        return dc.IPv4NeighborReadResult(owner,result)
    monkeypatch.setattr(mw,"read_owned_ipv4_neighbor",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        _set_input(panel);entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._ipv4_neighbor_owner is calls[-1][0] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._ipv4_neighbor_owner is None and not window._runner.busy
    def callback_edit(aba,render=False):
        calls_before=len(calls);events=[]
        control=panel.status if render else panel.hint
        original=control.setText
        def on_text(text):
            original(text)
            if events:return
            events.append(text)
            panel.entry_input.setPlainText("192.168.77.8")
            if aba:panel.entry_input.setPlainText("192.168.77.9")
        with monkeypatch.context() as m:
            m.setattr(control,"setText",on_text)
            flip_locale()
        assert len(events)==1 and len(calls)==calls_before
        assert panel._snapshot is None and not panel._valid
        assert panel.entry_input.toPlainText()==("192.168.77.9" if aba else "192.168.77.8")
        if panel._owner is None:
            assert not panel.status.isVisible() and panel.btn_read.isEnabled() and not panel.btn_details.isEnabled()
        else:
            assert panel.status.text()==i18n.t("ipv4_neighbor.stopping") and not panel.btn_read.isEnabled()
    try:
        i18n.set_language("en");page.retranslate();app.processEvents()
        owner=start();flip_locale()
        assert panel._owner is owner and panel._valid and panel._state=="reading"
        assert panel.entry_input.toPlainText()=="192.168.77.9"
        drain();assert panel._snapshot==result
        flip_locale();assert panel._snapshot==result
        for held in (False,True):
            for render in (False,True):
                for aba in (False,True):
                    owner=start()
                    if not held:
                        drain();assert panel._snapshot==result
                    callback_edit(aba,render)
                    if held:
                        assert panel._owner is window._ipv4_neighbor_owner is owner and window._runner.busy
                        assert panel._state=="stopping" and not panel.btn_read.isEnabled()
                        before=len(calls)
                        window._on_ipv4_neighbor_requested("192.168.77.9","38192746")
                        assert len(calls)==before
                        drain();assert panel._snapshot is None and panel._state=="cancelled"
                    else:
                        assert panel._owner is None and panel._state=="idle"
        # A real input ABA is triggered synchronously by begin's status render,
        # before runner admission. No query may be started for the stale input.
        _set_input(panel);original=panel.status.setText;events=[]
        def on_begin(text):
            original(text)
            if events or text!=i18n.t("ipv4_neighbor.reading"):return
            events.append(text)
            panel.index_input.setPlainText("38192747");panel.index_input.setPlainText("38192746")
        before=len(calls)
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_begin)
            panel.btn_read.click()
        assert len(events)==1 and len(calls)==before and panel._owner is window._ipv4_neighbor_owner is None
        assert not window._runner.busy and panel._snapshot is None and panel.btn_read.isEnabled()
        # Both fields can be synchronously repopulated during a Clear. Even a
        # matching explicit admission must not start until clearing has drained.
        events=[]
        def during_clear():
            if events:return
            events.append(True)
            _set_input(panel)
            window._on_ipv4_neighbor_requested("192.168.77.9","38192746")
        panel.entry_input.textChanged.connect(during_clear)
        try:panel.clear()
        finally:panel.entry_input.textChanged.disconnect(during_clear)
        assert events==[True] and len(calls)==before and not window._runner.busy
        assert panel._snapshot is None and panel._owner is window._ipv4_neighbor_owner is None
        panel.clear();assert panel.entry_input.toPlainText()==panel.index_input.toPlainText()==""
        assert len(calls)==9 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called();assert audit.call_count==before_audit
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_neighbor_panel_narrow_scaled_reach_and_no_horizontal_regression(monkeypatch):
    import re
    import socket
    from types import SimpleNamespace
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    app=QApplication.instance() or QApplication(["neighbor-scaled","-platform","offscreen"])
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
                    scroll=page._scenario_scroll;panel=page.ipv4_neighbor
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    _set_input(panel);token=object();assert panel.begin(token,"192.168.77.9","38192746")
                    panel.finish(token,dc.IPv4NeighborSnapshot("observed","stale"))
                    app.processEvents()
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    for n,control in enumerate((panel.hint,panel.hint_entry,panel.entry_input,panel.hint_index,panel.index_input,panel.btn_read,
                            panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)):
                        _fit_reach(app,scroll,control,isinstance(control,QLabel),(language,width,scale,n))
                        if isinstance(control,QPushButton):_assert_button_natural_width(control,(language,width,scale,n))
                    assert "192.168.77.9" not in panel.status.text() and "38192746" not in panel.status.text()
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)
