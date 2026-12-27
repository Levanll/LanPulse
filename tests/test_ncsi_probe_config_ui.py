"""Actual Qt NCSI probe configuration tests; no provider, process or network."""
from __future__ import annotations

import subprocess
from threading import Event, Lock, Thread
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import ncsi_probe_config as svc, i18n, platform_win as pw
from app.ui.pages.ncsi_probe_config import display_lines, status_key


def sample():
    return svc.NcsiProbeSnapshot("observed",("explicit_one","explicit_zero","explicit_one"))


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
            raise AssertionError(("NCSI probe HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"NCSI probe control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("NCSI probe HFW measurement after scroll", semantic,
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
    message=f"NCSI probe geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "NCSI probe button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["ncsi-probe","-platform","offscreen"])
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
    monkeypatch.setattr(svc,"_bind_getter",forbidden)
    monkeypatch.setattr(svc,"_SLOT",Lock())
    monkeypatch.setattr(svc,"_SEALED",Event())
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


def test_actual_ncsi_probe_states_locale_and_details(tmp_path,monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton,QPlainTextEdit,QLineEdit
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ncsi_probe;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_ncsi_probe_config",forbidden)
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
            # Explicit 0/1 have opposite local/policy meaning. Every row
            # remains independent even when another row is absent or denied.
            names=[i18n.t("ncsi_probe.local_active"),i18n.t("ncsi_probe.policy_active"),
                   i18n.t("ncsi_probe.policy_passive")]
            for index in range(3):
                for cell in ("explicit_zero","explicit_one","absent","other_dword",
                             "malformed","access_denied","unavailable"):
                    cells=["unavailable"]*3;cells[index]=cell
                    result=svc.NcsiProbeSnapshot("observed",tuple(cells));prime(result)
                    lines=display_lines(result)
                    assert panel.status.text()==i18n.t("ncsi_probe.result")==lines[0]
                    if cell in ("explicit_zero","explicit_one"):
                        key=("local_" if index==0 else "policy_")+("zero" if cell=="explicit_zero" else "one")
                    else:
                        key={"absent":"cell_absent","other_dword":"cell_other","malformed":"cell_malformed",
                             "access_denied":"cell_denied","unavailable":"cell_unavailable"}[cell]
                    expected=[i18n.t("ncsi_probe.row",name=name,state=i18n.t(
                        "ncsi_probe."+key if n==index else "ncsi_probe.cell_unavailable"))
                        for n,name in enumerate(names)]
                    assert lines[1:4]==expected and len(lines)==14
                    assert "PRIVATE" not in " ".join(lines)
            for result in (sample(),svc.NcsiProbeSnapshot("observed",("absent","access_denied","other_dword")),
                           svc.NcsiProbeSnapshot("observed",("malformed","unavailable","explicit_zero"))):
                prime(result);_details(panel,app,display_lines(result))
            for name in ("unavailable","busy","timeout","incompatible","session_blocked"):
                result=svc.NcsiProbeSnapshot(name);prime(result);lines=display_lines(result)
                assert panel.status.text()==i18n.t("ncsi_probe."+status_key(result))==lines[0]
                assert len(lines)==11
                assert not any(line.startswith(row+"：") or line.startswith(row+": ")
                               for row in names for line in lines)
                _details(panel,app,lines)
            owner=object();assert panel.begin(owner)
            panel.finish(owner,svc.NcsiProbeSnapshot("observed",("PRIVATE","absent","unavailable")))
            assert panel._snapshot is None and panel._state=="malformed"
            assert panel.status.text()==i18n.t("ncsi_probe.malformed") and panel.btn_details.isEnabled()
            lines=display_lines(None)
            assert len(lines)==11 and "PRIVATE" not in " ".join(lines)
            _details(panel,app,lines)
            prime(value)
        panel.btn_clear.click()
        assert panel.btn_read.isEnabled() and panel._snapshot is None and not panel.status.isVisible()
        assert requests.count()==0 and state.report is None and not window._runner.busy and not window._pending_kind
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_ncsi_probe_runner_stop_failure_drain_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ncsi_probe
    entered,release=Event(),Event();calls=[];mode=["normal"];value=sample()
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        if mode[0]=="failed":raise RuntimeError("synthetic failure")
        if mode[0]=="invalid":return svc.NcsiProbeReadResult(owner,svc.NcsiProbeSnapshot("observed",("PRIVATE","absent","unavailable")))
        return svc.NcsiProbeReadResult(object() if mode[0]=="stale" else owner,value)
    monkeypatch.setattr(mw,"read_owned_ncsi_probe_config",fake_read)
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
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="ncsi_probe"
        assert panel._owner is window._ncsi_probe_owner is calls[-1]
        assert not panel.btn_read.isEnabled() and panel.btn_stop.isEnabled()
        assert not panel.btn_clear.isEnabled() and not panel.btn_details.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._ncsi_probe_owner is panel._owner is None and not window._pending_kind
    try:
        start();panel.btn_stop.click()
        assert window._runner.busy and panel._state=="stopping"
        panel.finish(object(),value)
        window._on_ncsi_probe_requested();assert len(calls)==1 and not panel.btn_read.isEnabled()
        drain();assert panel._snapshot is None and cancelled.count()==1
        start();panel.clear()
        assert panel._owner is window._ncsi_probe_owner is calls[-1] and panel._state=="stopping"
        window._on_ncsi_probe_requested();assert len(calls)==2 and window._runner.busy
        drain();assert panel._snapshot is None and done.count()==1
        start();drain();assert panel._snapshot==value and done.count()==2
        mode[0]="stale";start();drain()
        assert panel._snapshot is None and panel._state=="malformed" and done.count()==3
        mode[0]="invalid";start();drain()
        assert panel._snapshot is None and panel._state=="malformed" and done.count()==4
        mode[0]="failed";start();drain()
        assert panel._snapshot==svc.NcsiProbeSnapshot() and failed.count()==1
        assert panel.btn_read.isEnabled() and not window._closing
        mode[0]="normal";start();assert not window.close();drain()
        assert window._closing and not window.isVisible() and panel._snapshot is None and cancelled.count()==2
        assert len(calls)==len({id(owner) for owner in calls})==7
        assert state.report is None and audit.call_count==before_audit and not prefs.get_bool("allow_network_probe")
        assert not any("ncsi_probe" in key for key in prefs.as_dict())
        assert all(b"EnableActiveProbing" not in path.read_bytes() and b"PRIVATE" not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_ncsi_probe_modal_cross_lane_report_and_settings_isolation(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as listener_core, prefix_precedence as prefix_core, network_profile_hint as profile_core
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ncsi_probe;listener=page.local_listener;prefix=page.prefix_precedence
    before_prefs=prefs.as_dict();before_audit=audit.call_count
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    lvalue=listener_core.ListenerSnapshot("observed",1,v4_loopback=1)
    listener.port_input.setPlainText("443");owner=object();assert listener.begin(owner,"443");listener.finish(owner,lvalue)
    pvalue=prefix_core.PrefixPrecedenceSnapshot("observed",40,60)
    owner=object();assert prefix.begin(owner);prefix.finish(owner,pvalue)
    profile=profile_core.ProfileSnapshot(profile_core.ProfileStatus.OK,
        (profile_core.ProfileRow(7,profile_core.ProfileCategory.PRIVATE),))
    page.begin_network_profiles();page.finish_network_profiles(profile)
    profile_text=page.network_profiles_result.text()
    value=sample()
    def prime():
        owner=object();assert panel.begin(owner);panel.finish(owner,value)
    def unchanged():
        assert listener._snapshot==lvalue and listener.port_input.toPlainText()=="443"
        assert prefix._snapshot==pvalue and prefix._owner is None
        assert page._network_profiles==profile and page.network_profiles_result.text()==profile_text
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert prefs.as_dict()==before_prefs and audit.call_count==before_audit
        assert all("EnableActiveProbing" not in item and "NoActiveProbe" not in item and "DisablePassivePolling" not in item for item in baseline)
    entered,release=Event(),Event()
    def read_listener(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return listener_core.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_listener)
    read=Mock(side_effect=lambda **kw:svc.NcsiProbeReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_ncsi_probe_config",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new NCSI admission forbidden")
        def modal_lane(dialog,*_):
            unchanged();window._on_ncsi_probe_requested()
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.clear();assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._ncsi_probe_owner is panel._owner is None and panel._snapshot is None
            window._on_ncsi_probe_requested();window._on_ncsi_probe_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.clear()
            assert window._closing and window._ncsi_probe_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        assert all(b"EnableActiveProbing" not in path.read_bytes() and b"DisablePassivePolling" not in path.read_bytes()
                   for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_ncsi_probe_reentrant_render_and_provisional_stop(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ncsi_probe
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[];value=sample()
    def fake_read(*,owner):
        calls.append(owner);entered.set();assert release.wait(5)
        return svc.NcsiProbeReadResult(owner,value)
    monkeypatch.setattr(mw,"read_owned_ncsi_probe_config",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._ncsi_probe_owner is calls[-1] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._ncsi_probe_owner is None and not window._runner.busy and not window._pending_kind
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
                    assert panel._owner is owner is window._ncsi_probe_owner and window._runner.busy
                    window._on_ncsi_probe_requested();assert len(calls)==before
                    drain();assert panel._snapshot is None
                else:
                    assert panel._owner is None and panel.btn_read.isEnabled()
        before=len(calls);original=panel.status.setText
        for action in (panel.clear,panel.btn_stop.click):
            events=[]
            def on_begin(text):
                original(text)
                if events or text!=i18n.t("ncsi_probe.reading"):return
                events.append(True)
                assert panel.btn_stop.isEnabled() and panel._owner is not None
                assert window._ncsi_probe_owner is None and not window._pending_kind
                action()
            with monkeypatch.context() as m:
                m.setattr(panel.status,"setText",on_begin);panel.btn_read.click()
            assert events==[True] and len(calls)==before and panel._owner is window._ncsi_probe_owner is None
            assert not window._runner.busy and not window._pending_kind and panel._snapshot is None
            assert panel.btn_read.isEnabled() and panel.status.text()==i18n.t("ncsi_probe.cancelled")
        # The core may latch synchronously during provisional admission.
        # It prevents the runner even when the enabled Read signal arrived.
        events=[];before=len(calls)
        def on_latch(text):
            original(text)
            if events or text!=i18n.t("ncsi_probe.reading"):return
            events.append(True);svc._SEALED.set()
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_latch);panel.btn_read.click()
        assert events==[True] and len(calls)==before and panel._owner is window._ncsi_probe_owner is None
        assert not window._runner.busy and not window._pending_kind
        assert svc.session_blocked() and not panel.btn_read.isEnabled()
        assert panel.status.text()==i18n.t("ncsi_probe.session_blocked")
        panel.clear();window._on_ncsi_probe_requested()
        assert len(calls)==before and svc.session_blocked() and not panel.btn_read.isEnabled()
        assert state.report is None and audit.call_count==before_audit
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_ncsi_probe_narrow_scaled_reach_no_horizontal_regression(monkeypatch):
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
    monkeypatch.setattr(svc,"_bind_getter",forbidden)
    monkeypatch.setattr(svc,"_SEALED",Event())
    app=QApplication.instance() or QApplication(["ncsi-probe-scaled","-platform","offscreen"])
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
                    scroll=page._scenario_scroll;panel=page.ncsi_probe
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


def test_actual_ncsi_probe_core_timeout_drain_and_discarded_start_latch(tmp_path,monkeypatch):
    """Actual UI and worker gate, only injected fake native transport."""
    import ctypes
    import time
    from app.ui import main_window as mw
    from PySide6.QtTest import QSignalSpy
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.ncsi_probe
    before_audit=audit.call_count;before_prefs=prefs.as_dict()
    entered,release=Event(),Event();calls=[]
    start_entered,start_release=Event(),Event();started=[]
    def write(ptr,value):
        ctypes.cast(ptr,ctypes.POINTER(ctypes.c_uint32)).contents.value=value
    def get(handle,key,name,flags,kind,data,size):
        assert handle.value==0xffffffff80000002 and flags==0x30010010
        assert ctypes.cast(size,ctypes.POINTER(ctypes.c_uint32)).contents.value==4
        calls.append((key,name));entered.set();assert release.wait(8)
        write(kind,4);write(size,4);write(data,1)
        return 0
    binder=Mock(return_value=(object(),get))
    monkeypatch.setattr(svc,"_supported_process",lambda:True)
    monkeypatch.setattr(svc,"_bind_getter",binder)
    monkeypatch.setattr(svc,"_WAIT_SECONDS",2.0)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    def drain():
        assert window._runner.wait(4000);app.processEvents()
        assert not window._runner.busy and not window._pending_kind
        assert panel._owner is window._ncsi_probe_owner is None
    def await_slot():
        end=time.monotonic()+4
        while time.monotonic()<end:
            if svc._SLOT.acquire(blocking=False):
                svc._SLOT.release();return
            time.sleep(.005)
        raise AssertionError("fake worker did not drain")
    class StartedThenFailed:
        def __init__(self,**kwargs):
            self.thread=Thread(**kwargs);started.append(self.thread)
        def start(self):
            self.thread.start()
            start_entered.set()
            assert start_release.wait(8)
            raise RuntimeError("synthetic uncertain start")
    try:
        # MainWindow invokes the actual public core reader. The exact
        # first fake registry call blocks beyond the caller wait.
        panel.btn_read.click();assert entered.wait(4)
        assert window._runner.busy and panel._owner is window._ncsi_probe_owner
        drain();assert panel._snapshot==svc.NcsiProbeSnapshot("timeout")
        assert panel.status.text()==i18n.t("ncsi_probe.timeout") and panel.btn_read.isEnabled()
        assert svc._SLOT.locked() and not svc.session_blocked() and len(calls)==1
        assert binder.call_count==1 and done.count()==1
        panel.btn_read.click();drain()
        assert panel._snapshot==svc.NcsiProbeSnapshot("busy") and done.count()==2
        assert panel.status.text()==i18n.t("ncsi_probe.busy") and binder.call_count==1 and len(calls)==1
        panel.btn_clear.click();assert panel._snapshot is None
        release.set();await_slot()
        assert len(calls)==1 and calls[0][1]=="EnableActiveProbing" and not svc.session_blocked()
        calls.clear();panel.btn_read.click();drain()
        assert panel._snapshot==svc.NcsiProbeSnapshot("observed",("explicit_one",)*3)
        assert [name for _,name in calls]==["EnableActiveProbing","NoActiveProbe","DisablePassivePolling"]
        assert binder.call_count==2 and done.count()==3
        # Unknown thread-start receipt after UI Stop. Actual core must
        # deny the possibly started worker before any new native binding;
        # UI may discard the result but must still reflect the latch.
        with monkeypatch.context() as m:
            m.setattr(svc,"Thread",StartedThenFailed)
            panel.btn_read.click();assert start_entered.wait(4)
            assert window._runner.busy and panel._owner is window._ncsi_probe_owner
            panel.btn_stop.click();assert panel._state=="stopping"
            start_release.set();drain()
        assert len(started)==1
        started[0].join(4);assert not started[0].is_alive()
        assert svc.session_blocked() and not svc._SLOT.locked()
        assert panel._snapshot is None and cancelled.count()==1
        assert panel.status.text()==i18n.t("ncsi_probe.session_blocked") and not panel.btn_read.isEnabled()
        panel.clear();window._on_ncsi_probe_requested();app.processEvents()
        assert svc.session_blocked() and not panel.btn_read.isEnabled()
        assert panel.status.text()==i18n.t("ncsi_probe.session_blocked") and not window._runner.busy
        assert binder.call_count==2 and len(calls)==3
        assert state.report is None and audit.call_count==before_audit and prefs.as_dict()==before_prefs
        forbidden.assert_not_called()
    finally:
        release.set();start_release.set();window._runner.wait();app.processEvents()
        for thread in started:thread.join(4)
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()
