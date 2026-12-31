"""Actual Qt remote TCP observation tests; no real provider, process or network."""
from __future__ import annotations

import subprocess
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import remote_tcp_states as svc, i18n, platform_win as pw
from app.ui.pages.remote_tcp_states import display_lines, status_key

_TARGET="192.0.2.44"
_OTHER="192.0.2.45"
_PORT="38192"
_OTHER_PORT="38193"


def sample():
    return svc.RemoteTcpSnapshot("observed",13,(1,)*13)


def cell(index):
    return tuple(1 if i==index else 0 for i in range(13))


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
            raise AssertionError(("Remote TCP HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"Remote TCP control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("Remote TCP HFW measurement after scroll", semantic,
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
    message=f"Remote TCP geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "Remote TCP button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["remote-tcp","-platform","offscreen"])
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


def _set_input(panel,entry=_TARGET,port=_PORT):
    panel.entry_input.setPlainText(entry)
    panel.port_input.setPlainText(port)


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


def test_actual_remote_tcp_inputs_states_locale_and_details(tmp_path,monkeypatch):
    from PySide6.QtCore import QMimeData,QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.remote_tcp;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_remote_tcp",forbidden)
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
        owner=object();assert panel.begin(owner,_TARGET,_PORT);panel.finish(owner,result)
        assert panel._snapshot==result
    try:
        assert not panel.entry_input.toPlainText() and not panel.port_input.toPlainText() and not panel.btn_read.isEnabled()
        assert all(not c.isUndoRedoEnabled() and not c.acceptDrops() for c in (panel.entry_input,panel.port_input))
        panel.port_input.setPlainText(_PORT)
        for bad in ("localhost","192.0.2.*",_TARGET+"\n"+_OTHER,_TARGET+"\n","192.0.02.44",
                    _TARGET+";exit","0.1.2.3","224.0.0.1","255.255.255.255","::1"):
            panel.entry_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("remote_tcp.invalid_input") and panel.btn_clear.isEnabled()
        for exact in ("127.0.0.1","10.0.0.1","203.0.113.7",_TARGET):
            mime=QMimeData();mime.setText(exact);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()==exact and panel.btn_read.isEnabled()
        for bad in ("","0","01","+1","-1",_PORT+"\n","443;exit","65536","４４３"):
            panel.port_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.port_input.insertFromMimeData(mime)
            assert panel.port_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("remote_tcp.invalid_input") and panel.btn_clear.isEnabled()
        for exact in ("1","65535",_PORT):
            mime=QMimeData();mime.setText(exact);panel.port_input.insertFromMimeData(mime)
            assert panel.port_input.toPlainText()==exact and panel.btn_read.isEnabled()
        for field,bad in ((panel.entry_input,_TARGET+"\n"),(panel.port_input,_PORT+"\n")):
            # Reentry from either whole invalid paste cannot admit repopulated inputs.
            events=[]
            def during_paste():
                if events:return
                events.append(True);_set_input(panel);window._on_remote_tcp_requested(_TARGET,_PORT)
            field.textChanged.connect(during_paste)
            try:
                mime=QMimeData();mime.setText(bad);field.insertFromMimeData(mime)
            finally:field.textChanged.disconnect(during_paste)
            assert events==[True] and not window._runner.busy and not panel.btn_read.isEnabled()
            assert panel._snapshot is None and panel._owner is window._remote_tcp_owner is None
            field.clear();_set_input(panel)
        for field,other,exact in ((panel.entry_input,_OTHER,_TARGET),(panel.port_input,_OTHER_PORT,_PORT)):
            owner=object();assert panel.begin(owner,_TARGET,_PORT)
            field.setPlainText(other);field.setPlainText(exact)
            panel.finish(owner,value);assert panel._snapshot is None
        owner=object();assert panel.begin(owner,_TARGET,_PORT)
        panel.finish(object(),value);assert panel._owner is owner and panel._snapshot is None
        panel.finish(owner,value);assert panel._snapshot==value
        controls=(panel.hint,panel.hint_entry,panel.entry_input,panel.hint_port,panel.port_input,
                  panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel.entry_input.toPlainText()==_TARGET and panel.port_input.toPlainText()==_PORT
            assert panel._snapshot==value
            assert panel.entry_input.accessibleName()==i18n.t("remote_tcp.input")
            assert panel.port_input.accessibleName()==i18n.t("remote_tcp.port_input")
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
            names=("closed","listen","syn_sent","syn_received","established","fin_wait_1","fin_wait_2",
                   "close_wait","closing","last_ack","time_wait","delete_tcb","unknown")
            words=tuple(i18n.t("remote_tcp.state_"+name) for name in names)
            for result in (*(svc.RemoteTcpSnapshot("observed",1,cell(n)) for n in range(13)),
                           *(svc.RemoteTcpSnapshot(s) for s in svc._OTHER)):
                prime(result);lines=display_lines(result)
                assert panel.status.text()==i18n.t("remote_tcp."+status_key(result))==lines[0]
                if result.state=="observed":
                    expect=[i18n.t("remote_tcp.total",count=1)]
                    expect.extend(i18n.t("remote_tcp.cell",state=word,count=count) for word,count in zip(words,result.counts))
                    assert lines[1:15]==expect
                assert all(_TARGET not in line and _OTHER not in line and _PORT not in line for line in lines)
                _details(panel,app,lines)
            prime(value)
        panel.btn_clear.click();assert panel.entry_input.toPlainText()==panel.port_input.toPlainText()==""
        assert not panel.btn_read.isEnabled() and panel._snapshot is None
        assert requests.count()==0 and state.report is None and not window._runner.busy and not window._pending_kind
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_remote_tcp_runner_aba_stop_failure_drain_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.remote_tcp
    entered,release=Event(),Event();calls=[];mode=["normal"];value=sample()
    def fake_read(*,owner,target,port):
        calls.append((owner,target,port));entered.set();assert release.wait(5)
        if mode[0]=="failed":raise RuntimeError("synthetic failure")
        return svc.RemoteTcpReadResult(object() if mode[0]=="stale" else owner,value)
    monkeypatch.setattr(mw,"read_owned_remote_tcp",fake_read)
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
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="remote_tcp"
        assert panel._owner is window._remote_tcp_owner is calls[-1][0]
        assert not panel.btn_read.isEnabled() and not panel.entry_input.isEnabled() and not panel.port_input.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._remote_tcp_owner is panel._owner is None and not window._pending_kind
    try:
        window._on_remote_tcp_requested(_TARGET,_PORT);assert not calls
        _set_input(panel)
        for field,other,exact in ((panel.entry_input,_OTHER,_TARGET),(panel.port_input,_OTHER_PORT,_PORT)):
            start();before=len(calls);field.setPlainText(other);field.setPlainText(exact)
            window._on_remote_tcp_requested(_TARGET,_PORT);assert len(calls)==before and window._runner.busy
            drain();assert panel._snapshot is None
        start();panel.clear();_set_input(panel)
        window._on_remote_tcp_requested(_TARGET,_PORT);assert len(calls)==3 and panel._state=="stopping"
        drain();assert panel._snapshot is None
        start();panel.btn_stop.click();assert window._runner.busy and panel._state=="stopping"
        window._on_remote_tcp_requested(_TARGET,_PORT);assert len(calls)==4 and not panel.btn_read.isEnabled()
        drain();assert panel._snapshot is None and cancelled.count()==1
        start();drain();assert panel._snapshot==value and done.count()==4
        mode[0]="stale";start();drain()
        assert panel._snapshot==svc.RemoteTcpSnapshot("malformed") and done.count()==5
        mode[0]="failed";start();drain()
        assert panel._snapshot==svc.RemoteTcpSnapshot() and failed.count()==1
        assert panel.btn_read.isEnabled() and not window._closing
        mode[0]="normal";start();assert not window.close();drain()
        assert window._closing and not window.isVisible() and panel._snapshot is None and cancelled.count()==2
        assert [(target,port) for _,target,port in calls]==[(_TARGET,_PORT)]*8
        assert state.report is None and audit.call_count==before_audit and not prefs.get_bool("allow_network_probe")
        assert not any("remote_tcp" in key for key in prefs.as_dict())
        assert all(_TARGET.encode() not in path.read_bytes() and _OTHER.encode() not in path.read_bytes()
                   and _PORT.encode() not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_remote_tcp_modal_cross_lane_report_and_settings_isolation(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as listener_core,local_udp_endpoint as udp
    from core import ipv4_neighbor_cache as nc,wlan_radio_status as radio,wlan_native_session as wlan_session
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.remote_tcp;listener=page.local_listener;endpoint=page.local_udp
    before_prefs=prefs.as_dict();before_audit=audit.call_count
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    lvalue=listener_core.ListenerSnapshot("observed",1,v4_loopback=1)
    uvalue=udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    for p,port,value in ((listener,"443",lvalue),(endpoint,"8080",uvalue)):
        p.port_input.setPlainText(port);owner=object();assert p.begin(owner,port);p.finish(owner,value)
    neighbor=page.ipv4_neighbor;nvalue=nc.IPv4NeighborSnapshot("observed","stale")
    neighbor.entry_input.setPlainText("192.168.77.9");neighbor.index_input.setPlainText("42")
    owner=object();assert neighbor.begin(owner,"192.168.77.9","42");neighbor.finish(owner,nvalue)
    rpanel=page.wlan_radio;rvalue=radio.WlanRadioSnapshot("none")
    radio_guid="12345678-1234-1234-1234-123456789abc"
    monkeypatch.setattr(wlan_session,"_SEALED",False)
    rpanel.entry_input.setPlainText(radio_guid)
    owner=object();assert rpanel.begin(owner,radio_guid);rpanel.finish(owner,rvalue)
    assert not panel.entry_input.toPlainText() and not panel.port_input.toPlainText() and not panel.btn_read.isEnabled()
    _set_input(panel);value=sample()
    def prime():
        owner=object();assert panel.begin(owner,_TARGET,_PORT);panel.finish(owner,value)
    def unchanged():
        assert listener._snapshot==lvalue and endpoint._snapshot==uvalue
        assert listener.port_input.toPlainText()=="443" and endpoint.port_input.toPlainText()=="8080"
        assert neighbor._snapshot==nvalue and neighbor.entry_input.toPlainText()=="192.168.77.9" and neighbor.index_input.toPlainText()=="42"
        assert rpanel._snapshot==rvalue and rpanel.entry_input.toPlainText()==radio_guid
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert prefs.as_dict()==before_prefs and audit.call_count==before_audit
        assert all(_TARGET not in item and _PORT not in item for item in baseline)
    entered,release=Event(),Event()
    def read_listener(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return listener_core.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_listener)
    read=Mock(side_effect=lambda **kw:svc.RemoteTcpReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_remote_tcp",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new remote admission forbidden")
        def modal_lane(dialog,*_):
            unchanged();window._on_remote_tcp_requested(_TARGET,_PORT)
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.port_input.setPlainText(_OTHER_PORT);panel.port_input.setPlainText(_PORT)
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._remote_tcp_owner is panel._owner is None and panel._snapshot is None
            window._on_remote_tcp_requested(_TARGET,_PORT);window._on_remote_tcp_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.entry_input.setPlainText(_OTHER);panel.entry_input.setPlainText(_TARGET)
            assert window._closing and window._remote_tcp_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        assert all(_TARGET.encode() not in path.read_bytes() and _PORT.encode() not in path.read_bytes()
                   for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_remote_tcp_reentrant_render_both_inputs_provisional_stop(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.remote_tcp
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[];value=sample()
    def fake_read(*,owner,target,port):
        calls.append((owner,target,port));entered.set();assert release.wait(5)
        return svc.RemoteTcpReadResult(owner,value)
    monkeypatch.setattr(mw,"read_owned_remote_tcp",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        _set_input(panel);entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._remote_tcp_owner is calls[-1][0] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._remote_tcp_owner is None and not window._runner.busy and not window._pending_kind
    try:
        owner=start();flip_locale();assert panel._owner is owner and panel._valid
        drain();assert panel._snapshot==value
        flip_locale();assert panel._snapshot==value
        for held in (False,True):
            for field,other,exact in ((panel.entry_input,_OTHER,_TARGET),(panel.port_input,_OTHER_PORT,_PORT)):
                for render in (False,True):
                    owner=start()
                    if not held:drain();assert panel._snapshot==value
                    control=panel.status if render else panel.hint
                    original=control.setText;events=[];before=len(calls)
                    def on_text(text):
                        original(text)
                        if events:return
                        events.append(True);field.setPlainText(other);field.setPlainText(exact)
                    with monkeypatch.context() as m:
                        m.setattr(control,"setText",on_text);flip_locale()
                    assert events==[True] and len(calls)==before and panel._snapshot is None and not panel._valid
                    if held:
                        assert panel._owner is owner is window._remote_tcp_owner and window._runner.busy
                        window._on_remote_tcp_requested(_TARGET,_PORT);assert len(calls)==before
                        drain();assert panel._snapshot is None
                    else:
                        assert panel._owner is None and panel.btn_read.isEnabled()
        before=len(calls);original=panel.status.setText
        for field,other,exact in ((panel.entry_input,_OTHER,_TARGET),(panel.port_input,_OTHER_PORT,_PORT)):
            events=[]
            def on_begin(text):
                original(text)
                if events or text!=i18n.t("remote_tcp.reading"):return
                events.append(True);field.setPlainText(other);field.setPlainText(exact)
            with monkeypatch.context() as m:
                m.setattr(panel.status,"setText",on_begin);panel.btn_read.click()
            assert events==[True] and len(calls)==before and panel._owner is window._remote_tcp_owner is None
            assert not window._runner.busy and not window._pending_kind and panel._snapshot is None and panel.btn_read.isEnabled()
        # Actual provisional Stop click while begin renders, before main admission.
        events=[]
        def on_provisional_stop(text):
            original(text)
            if events or text!=i18n.t("remote_tcp.reading"):return
            events.append(True)
            assert panel.btn_stop.isEnabled() and panel._owner is not None
            assert window._remote_tcp_owner is None and not window._pending_kind
            panel.btn_stop.click()
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_provisional_stop);panel.btn_read.click()
        assert events==[True] and len(calls)==before and panel._owner is window._remote_tcp_owner is None
        assert not window._runner.busy and not window._pending_kind and panel._snapshot is None
        assert panel.btn_read.isEnabled() and panel.status.text()==i18n.t("remote_tcp.cancelled")
        events=[]
        def during_clear():
            if events:return
            events.append(True);_set_input(panel);window._on_remote_tcp_requested(_TARGET,_PORT)
        panel.entry_input.textChanged.connect(during_clear)
        try:panel.clear()
        finally:panel.entry_input.textChanged.disconnect(during_clear)
        assert events==[True] and len(calls)==before and panel._owner is window._remote_tcp_owner is None
        assert not window._runner.busy and not window._pending_kind
        panel.clear();assert panel.entry_input.toPlainText()==panel.port_input.toPlainText()==""
        assert not panel.btn_read.isEnabled() and state.report is None and audit.call_count==before_audit
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_remote_tcp_narrow_scaled_reach_no_horizontal_regression(monkeypatch):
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
    app=QApplication.instance() or QApplication(["remote-tcp-scaled","-platform","offscreen"])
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
                    scroll=page._scenario_scroll;panel=page.remote_tcp
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    _set_input(panel);token=object();assert panel.begin(token,_TARGET,_PORT);panel.finish(token,sample())
                    app.processEvents()
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    for n,control in enumerate((panel.hint,panel.exhaustion_hint,panel.exhaustion_events,panel.exhaustion_boundary,
                                                 panel.rdp_symptoms,panel.rdp_host,panel.rdp_path,panel.rdp_freeze,
                                                 panel.rdp_boundary,panel.rdp_safety,panel.hint_entry,panel.entry_input,panel.hint_port,panel.port_input,
                                                 panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)):
                        _fit_reach(app,scroll,control,isinstance(control,QLabel),(language,width,scale,n))
                        if isinstance(control,QPushButton):_assert_button_natural_width(control,(language,width,scale,n))
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)


def test_actual_remote_tcp_exhaustion_manual_guidance_without_target_and_scaled(monkeypatch):
    import os
    import re
    import socket
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(os,"startfile",forbidden,raising=False)
    app=QApplication.instance() or QApplication(["remote-tcp-exhaustion","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object()
    page=ScenarioPage(SimpleNamespace(report=sentinel))
    panel=page.remote_tcp;scroll=page._scenario_scroll
    guides=(panel.exhaustion_hint,panel.exhaustion_events,panel.exhaustion_boundary,
            panel.rdp_symptoms,panel.rdp_host,panel.rdp_path,panel.rdp_freeze,
            panel.rdp_boundary,panel.rdp_safety)
    keys=("remote_tcp.exhaustion_hint","remote_tcp.exhaustion_events","remote_tcp.exhaustion_boundary",
          "remote_tcp.rdp_symptoms","remote_tcp.rdp_host","remote_tcp.rdp_path","remote_tcp.rdp_freeze",
          "remote_tcp.rdp_boundary","remote_tcp.rdp_safety")
    expected={
        "en": (("several destinations","one possibility","10055","WSAENOBUFS","not proof"),
               ("Event Viewer","Windows Logs","System","Tcpip","4227","4231","around the failure",
                "Missing, unreadable or unrelated","does not read"),
               ("One destination","TIME_WAIT","CLOSE_WAIT","cannot establish","identify an app",
                "vendor or IT","do not change port ranges","registry","timers","terminate processes","weaken protection"),
               ("Remote Desktop (RDP)","no connection","denied access","freezes or disconnects","does not prove access rights"),
               ("owner or IT","awake","Windows Home cannot host built-in RDP","configured for remote access","account is authorized"),
               ("approved direct RDP","TCP 3389 is only the default","gateway","VPN","UDP","IPv6"),
               ("recurring freezes","failure stage and time","client and host Windows builds","release health"),
               ("not an RDP session","ESTABLISHED","does not prove authentication","reads no RDP settings"),
               ("Do not expose RDP","Network Level Authentication (NLA)","firewall protection","change UDP settings","bypass an approved VPN","reset networking")),
        "zh": (("多个目标","可能原因之一","10055","WSAENOBUFS","不能据此认定"),
               ("事件查看器","Windows 日志","系统","Tcpip","4227","4231","故障发生时间附近",
                "没有相关事件、无法查看或事件无关","不读取这些日志"),
               ("单个目标","TIME_WAIT","CLOSE_WAIT","不能认定","识别应用","应用厂商或 IT",
                "不要仅据此修改端口范围","注册表","计时器","终止进程","降低安全防护"),
               ("远程桌面（RDP）","完全无法连接","被拒绝","卡死或掉线","不证明有访问权限"),
               ("所有者或 IT","唤醒状态","Windows 家庭版不能作为内置 RDP 主机","已配置远程访问","账号获准使用"),
               ("获准使用的直连 RDP","TCP 3389 仅为默认值","网关","VPN","UDP","IPv6"),
               ("反复卡死","故障阶段及时间","客户端与主机 Windows 系统版本","Windows 版本运行状况"),
               ("不是 RDP 会话","ESTABLISHED","不能证明认证成功","不读取 RDP 设置"),
               ("不要仅据此将 RDP 暴露到互联网","网络级别身份验证（NLA）","防火墙防护","更改 UDP 设置","绕过获准使用的 VPN","重置网络")),
    }
    spies=[QSignalSpy(signal) for signal in (panel.requested,panel.stop_requested,
            panel.entry_input.textChanged,panel.port_input.textChanged,panel.btn_read.clicked,
            panel.btn_stop.clicked,panel.btn_clear.clicked,panel.btn_details.clicked)]
    try:
        page.resize(1080,700);page.show();app.processEvents()
        for language in ("en","zh"):
            i18n.set_language(language);page.retranslate();baseline=None
            for scale in (1.0,2.0):
                page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                    lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
                app.processEvents()
                heights=tuple(QFontMetrics(label.font()).height() for label in guides)
                if baseline is None:baseline=heights
                else:assert all(big>=1.8*small for small,big in zip(baseline,heights))
                for n,(label,key,fragments) in enumerate(zip(guides,keys,expected[language])):
                    assert label.isVisible() and label.wordWrap()
                    assert label.textFormat()==Qt.TextFormat.PlainText
                    assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                    assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
                    assert label.focusPolicy()==Qt.FocusPolicy.NoFocus
                    assert label.text()==i18n.t(key) and all(x in label.text() for x in fragments)
                    _fit_reach(app,scroll,label,True,(language,1080,scale,"exhaustion",n))
                assert panel.body.indexOf(panel.hint)<panel.body.indexOf(guides[0])
                assert tuple(panel.body.indexOf(w) for w in guides)==tuple(
                    range(panel.body.indexOf(guides[0]),panel.body.indexOf(guides[0])+len(guides)))
                assert panel.body.indexOf(guides[-1])<panel.body.indexOf(panel.hint_entry)<panel.body.indexOf(panel.entry_input)
                assert scroll.horizontalScrollBar().maximum()==0
                assert panel.entry_input.toPlainText()==panel.port_input.toPlainText()==""
                assert not panel.btn_read.isEnabled() and panel._owner is panel._snapshot is None
                assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()
