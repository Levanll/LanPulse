"""Actual Qt WLAN AutoConfig flag UI tests; no provider, network or real subprocess."""
from __future__ import annotations

import subprocess
from threading import Event
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import wlan_autoconfig as svc, wlan_native_session as session, i18n, platform_win as pw
from app.ui.pages.wlan_autoconfig import display_lines, status_key

_GUID="12345678-1234-1234-1234-123456789abc"
_OTHER_GUID="98765432-1234-1234-1234-123456789abc"


def sample():
    return svc.WlanAutoConfigSnapshot("observed",True)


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
            raise AssertionError(("WLAN AutoConfig HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"WLAN AutoConfig control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("WLAN AutoConfig HFW measurement after scroll", semantic,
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
    message=f"WLAN AutoConfig geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    metrics=QFontMetrics(button.font())
    lines=button.text().split("\n")
    assert all(lines)
    natural=max(metrics.horizontalAdvance(line) for line in lines)
    natural_height=metrics.height()+(len(lines)-1)*metrics.lineSpacing()
    preferred=button.sizeHint()
    minimum=button.minimumSizeHint()
    option=QStyleOptionButton()
    button.initStyleOption(option)
    assert option.text==button.text()
    contents=button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,option,button)
    text_size=metrics.size(Qt.TextFlag.TextShowMnemonic.value,button.text())
    assert button.width()>=max(natural,preferred.width(),minimum.width())>0, (
        "WLAN AutoConfig button text width",semantic,"actual",button.width(),
        "natural line",natural,"preferred",preferred.width(),"minimum",minimum.width())
    assert button.height()>=max(natural_height,preferred.height(),minimum.height())>0, (
        "WLAN AutoConfig button text height",semantic,"actual",button.height(),
        "natural",natural_height,"preferred",preferred.height(),"minimum",minimum.height())
    assert contents.width()>=max(natural,text_size.width()) and contents.height()>=max(natural_height,text_size.height()), (
        "WLAN AutoConfig native content rectangle",semantic,contents,text_size,natural,natural_height)


def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["wlan-autoconfig","-platform","offscreen"])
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
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)
    monkeypatch.setattr(session,"_system_powershell",forbidden)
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


def test_actual_autoconfig_inputs_bool_locale_and_details(tmp_path,monkeypatch):
    from PySide6.QtCore import QMimeData,QSize
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.wlan_autoconfig;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_wlan_autoconfig",forbidden)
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
        token=object();assert panel.begin(token,_GUID);panel.finish(token,result)
        assert panel._snapshot==result
    try:
        assert not panel.entry_input.toPlainText() and not panel.btn_read.isEnabled()
        assert not panel.entry_input.isUndoRedoEnabled() and not panel.entry_input.acceptDrops()
        for bad in ("",_GUID.upper(),_GUID+"\n"," "+_GUID,"{"+_GUID+"}",session._ZERO,
                    _GUID+";exit",_GUID+"\n"+_OTHER_GUID,_GUID[:-1]+"g",_GUID.replace("1","１",1)):
            panel.entry_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("wlan_autoconfig.invalid_input") and panel.btn_clear.isEnabled()
        for exact in (_OTHER_GUID,_GUID):
            mime=QMimeData();mime.setText(exact);panel.entry_input.insertFromMimeData(mime)
            assert panel.entry_input.toPlainText()==exact and panel.btn_read.isEnabled()
        events=[]
        def during_paste():
            if events:return
            events.append(True);panel.entry_input.setPlainText(_GUID)
            window._on_wlan_autoconfig_requested(_GUID)
        panel.entry_input.textChanged.connect(during_paste)
        try:
            mime=QMimeData();mime.setText(_GUID+"\n");panel.entry_input.insertFromMimeData(mime)
        finally:panel.entry_input.textChanged.disconnect(during_paste)
        assert events==[True] and not window._runner.busy and not panel.btn_read.isEnabled()
        assert panel._snapshot is None and panel._owner is window._wlan_autoconfig_owner is None
        panel.entry_input.clear();panel.entry_input.setPlainText(_GUID)
        token=object();assert panel.begin(token,_GUID)
        panel.entry_input.setPlainText(_OTHER_GUID);panel.entry_input.setPlainText(_GUID)
        panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token,_GUID)
        panel.finish(object(),value);assert panel._owner is token and panel._snapshot is None
        panel.finish(token,value);assert panel._snapshot==value
        controls=(panel.hint,panel.hint_entry,panel.hint_source,panel.hint_wcm,panel.hint_wcm_boundary,panel.hint_wcm_safety,panel.entry_input,panel.btn_read,
                  panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel.entry_input.toPlainText()==_GUID and panel._snapshot==value
            assert panel.entry_input.accessibleName()==i18n.t("wlan_autoconfig.input")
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
            for result in (svc.WlanAutoConfigSnapshot("observed",True),
                           svc.WlanAutoConfigSnapshot("observed",False),
                           *(svc.WlanAutoConfigSnapshot(s) for s in svc._PROVIDER_STATES),
                           svc.WlanAutoConfigSnapshot("invalid_input"),svc.WlanAutoConfigSnapshot("busy")):
                prime(result);lines=display_lines(result)
                assert panel.status.text()==lines[0] and len(lines)==10
                if result.state=="observed":
                    assert lines[1]==i18n.t("wlan_autoconfig.enabled_caution" if result.enabled else "wlan_autoconfig.disabled_caution")
                    assert lines[0]==i18n.t("wlan_autoconfig.enabled" if result.enabled else "wlan_autoconfig.disabled")
                else:
                    assert lines[1]==i18n.t("wlan_autoconfig.unknown_caution")
                assert all(_GUID not in line and _OTHER_GUID not in line for line in lines)
                _details(panel,app,lines)
            prime(value)
        token=object();assert panel.begin(token,_GUID)
        monkeypatch.setattr(session,"_SEALED",True)
        timeout=svc.WlanAutoConfigSnapshot("timeout");panel.finish(token,timeout)
        assert panel._snapshot==timeout and panel.status.text()==i18n.t("wlan_autoconfig.timeout")
        assert not panel.btn_read.isEnabled() and not panel.entry_input.isEnabled()
        _details(panel,app,display_lines(timeout))
        panel.btn_clear.click();assert panel.entry_input.toPlainText()=="" and panel._snapshot is None
        assert not panel.btn_read.isEnabled() and panel.status.text()==i18n.t("wlan_autoconfig.session_blocked")
        assert svc.session_blocked() and requests.count()==0 and state.report is None and not window._runner.busy
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_wcm_guidance_is_static_and_keeps_existing_result(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.wlan_autoconfig;scroll=page._scenario_scroll
    labels=(panel.hint_wcm,panel.hint_wcm_boundary,panel.hint_wcm_safety)
    keys=("wlan_autoconfig.hint_wcm","wlan_autoconfig.hint_wcm_boundary","wlan_autoconfig.hint_wcm_safety")
    monkeypatch.setattr(mw,"read_owned_wlan_autoconfig",forbidden)
    requests=QSignalSpy(panel.requested);stops=QSignalSpy(panel.stop_requested)
    value=sample();before_prefs=prefs.as_dict();before_audit=audit.call_count
    targets=page._diagnostic_index_targets()
    expected={
        "zh": (("网线","扩展坞","VPN","断开或无法重连","Windows 多连接管理","设备策略","同时保持多种连接"),
               ("接口跃点数","WLAN 自动配置状态","不证明网卡故障"),
               ("厂商或 IT","不要仅凭此提示","关闭 VPN","安全防护","绕过管理策略")),
        "en": (("Ethernet","docking","VPN","drops or won't reconnect","Windows connection management","device policy","simultaneous connections"),
               ("interface metrics","WLAN AutoConfig flag","does not establish an adapter fault"),
               ("device vendor or IT","Do not disable VPN","security protections","bypass managed policy")),
    }
    def assert_ordered_geometry(language, scale):
        # _fit_reach has already settled each label's complete visibility
        # and measured natural height. Capture shared-parent coordinates
        # twice; a stable overlap is a failure, not a reason to retry.
        ordered=(panel.hint_source,*labels,panel.entry_input)
        parent=ordered[0].parentWidget()
        semantic=(language,scale,"wcm_order")
        previous=None
        for _ in range(10):
            app.processEvents();QTest.qWait(3)
            viewport=scroll.viewport()
            geometry=tuple((c.x(),c.y(),c.width(),c.height()) for c in ordered)
            sample=(viewport.width(),viewport.height(),
                    None if parent is None else (parent.width(),parent.height()),geometry)
            assert parent is not None and all(c.parentWidget() is parent for c in ordered), (
                "WLAN AutoConfig shared-parent geometry",semantic,sample)
            if sample==previous:
                assert all(w>0 and h>0 for _,_,w,h in geometry) and all(
                    a[1]+a[3]-1<b[1] for a,b in zip(geometry,geometry[1:])), (
                    "WLAN AutoConfig stable ordered geometry",semantic,sample)
                return
            previous=sample
        raise AssertionError(("WLAN AutoConfig ordered geometry unsettled",semantic,previous))

    try:
        assert len(targets)==27 and targets["wlan_autoconfig"]==(panel.hint,panel.entry_input)
        panel.entry_input.setPlainText(_GUID)
        token=object();assert panel.begin(token,_GUID);panel.finish(token,value)
        for language in ("zh","en"):
            i18n.set_language(language);page.retranslate();app.processEvents()
            for label,key,fragments in zip(labels,keys,expected[language]):
                assert label.text()==i18n.t(key)
                assert all(part in label.text() for part in fragments)
                assert label.textFormat()==Qt.TextFormat.PlainText and label.wordWrap()
                assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
            styles=tuple(label.styleSheet() for label in labels)
            heights=tuple(QFontMetrics(label.font()).height() for label in labels)
            try:
                for larger in (False,True):
                    if larger:
                        for label,style,height in zip(labels,styles,heights):
                            label.setStyleSheet(style+f"\nfont-size:{max(16,height*2)}px;")
                        app.processEvents()
                        assert all(QFontMetrics(label.font()).height()>height for label,height in zip(labels,heights))
                    for n,label in enumerate(labels):
                        _fit_reach(app,scroll,label,True,(language,larger,"wcm",n))
                        QTest.mouseClick(label,Qt.MouseButton.LeftButton)
                        app.processEvents()
                        assert requests.count()==stops.count()==0
                        assert panel._owner is window._wlan_autoconfig_owner is None
                        assert panel.entry_input.toPlainText()==_GUID and panel._snapshot is value
                        assert not window._runner.busy and not window._pending_kind
                        assert state.report is None and prefs.as_dict()==before_prefs and audit.call_count==before_audit
                        assert page._diagnostic_index_targets()==targets and panel._dialog is None
                        forbidden.assert_not_called()
                    assert_ordered_geometry(language,larger)
            finally:
                _restore_styles(labels,styles);app.processEvents()
            assert all(QFontMetrics(label.font()).height()==height for label,height in zip(labels,heights))
            for n,label in enumerate(labels):
                _fit_reach(app,scroll,label,True,(language,"restored","wcm",n))
            assert_ordered_geometry(language,"restored")
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_autoconfig_runner_aba_stop_discarded_timeout_latch(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.wlan_autoconfig
    entered,release=Event(),Event();calls=[];supplied=[sample()];mode=["normal"]
    def fake_read(*,owner,interface_guid):
        calls.append((owner,interface_guid));entered.set();assert release.wait(5)
        if mode[0]=="failed":raise RuntimeError("synthetic AutoConfig failure")
        if mode[0]=="invalid":return svc.WlanAutoConfigReadResult(owner,svc.WlanAutoConfigSnapshot("observed",1))
        if supplied[0].state=="timeout":
            session._SEALED=True
        return svc.WlanAutoConfigReadResult(object() if mode[0]=="stale" else owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_wlan_autoconfig",fake_read)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    failed=QSignalSpy(window._runner.failed)
    before_audit=audit.call_count
    def start():
        entered.clear();release.clear()
        page._scenario_scroll.ensureWidgetVisible(panel.btn_read)
        window.activateWindow();app.setActiveWindow(window);panel.btn_read.setFocus()
        for _ in range(50):
            app.processEvents();QTest.qWait(10)
            if app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus():break
        assert app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus()
        QTest.keyClick(panel.btn_read,Qt.Key.Key_Space)
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="wlan_autoconfig"
        assert panel._owner is window._wlan_autoconfig_owner is calls[-1][0]
        assert not panel.btn_read.isEnabled() and not panel.entry_input.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._wlan_autoconfig_owner is panel._owner is None
    try:
        window._on_wlan_autoconfig_requested(_GUID);assert not calls
        panel.entry_input.setPlainText(_GUID)
        start();panel.entry_input.setPlainText(_OTHER_GUID);panel.entry_input.setPlainText(_GUID)
        window._on_wlan_autoconfig_requested(_GUID);assert len(calls)==1 and window._runner.busy
        drain();assert panel._snapshot is None
        start();panel.clear();panel.entry_input.setPlainText(_GUID)
        window._on_wlan_autoconfig_requested(_GUID);assert len(calls)==2 and panel._state=="stopping"
        drain();assert panel._snapshot is None
        start();drain();assert panel._snapshot==supplied[0]
        assert [(entry) for _,entry in calls]==[_GUID]*3 and done.count()==3
        mode[0]="stale";start();drain()
        assert panel._snapshot==svc.WlanAutoConfigSnapshot("malformed") and done.count()==4
        mode[0]="invalid";start();drain()
        assert panel._snapshot==svc.WlanAutoConfigSnapshot("malformed") and done.count()==5
        mode[0]="failed";start();drain()
        assert panel._snapshot==svc.WlanAutoConfigSnapshot() and failed.count()==1
        assert panel.btn_read.isEnabled() and not session.session_blocked()
        mode[0]="normal";supplied[0]=svc.WlanAutoConfigSnapshot("timeout")
        start();panel.btn_stop.click();assert panel._state=="stopping" and window._runner.busy
        window._on_wlan_autoconfig_requested(_GUID);assert len(calls)==7
        drain()
        assert cancelled.count()==1 and panel._snapshot is None and svc.session_blocked()
        assert panel.status.text()==i18n.t("wlan_autoconfig.session_blocked") and not panel.btn_read.isEnabled()
        panel.btn_clear.click();assert panel.entry_input.toPlainText()=="" and svc.session_blocked()
        i18n.set_language("zh" if i18n.get_language()=="en" else "en");page.retranslate()
        assert panel.status.text()==i18n.t("wlan_autoconfig.session_blocked") and not panel.btn_read.isEnabled()
        panel.entry_input.setPlainText(_GUID);window._on_wlan_autoconfig_requested(_GUID)
        panel._request();assert len(calls)==7 and not window._runner.busy
        assert state.report is None and audit.call_count==before_audit and not prefs.get_bool("allow_network_probe")
        assert not any("wlan_autoconfig" in key for key in prefs.as_dict())
        assert all(_GUID.encode() not in path.read_bytes() and _OTHER_GUID.encode() not in path.read_bytes()
                   for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_autoconfig_modal_cross_lane_and_report_isolation(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as tcp, ipv4_neighbor_cache as neighbor, adapter_rsc_status as rsc, wlan_radio_status as radio
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.wlan_autoconfig;listener=page.local_listener;rp=page.wlan_radio
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    prefs_before=prefs.as_dict();audit_before=audit.call_count
    lvalue=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    listener.port_input.setPlainText("443");owner=object();assert listener.begin(owner,"443");listener.finish(owner,lvalue)
    nvalue=neighbor.IPv4NeighborSnapshot("observed","stale")
    n=page.ipv4_neighbor;n.entry_input.setPlainText("192.168.77.9");n.index_input.setPlainText("42")
    owner=object();assert n.begin(owner,"192.168.77.9","42");n.finish(owner,nvalue)
    rvalue=rsc.RscSnapshot("none");r=page.rsc_status
    owner=object();assert r.begin(owner);r.finish(owner,rvalue)
    prior_radio=radio.WlanRadioSnapshot("observed",1,(1,)+(0,)*8)
    rp.entry_input.setPlainText(_OTHER_GUID);owner=object();assert rp.begin(owner,_OTHER_GUID);rp.finish(owner,prior_radio)
    assert not panel.entry_input.toPlainText() and not panel.btn_read.isEnabled()
    panel.entry_input.setPlainText(_GUID);value=sample()
    def prime():
        owner=object();assert panel.begin(owner,_GUID);panel.finish(owner,value)
    def unchanged():
        assert listener._snapshot==lvalue and listener.port_input.toPlainText()=="443"
        assert n._snapshot==nvalue and n.entry_input.toPlainText()=="192.168.77.9" and n.index_input.toPlainText()=="42"
        assert r._snapshot==rvalue and rp._snapshot==prior_radio and rp.entry_input.toPlainText()==_OTHER_GUID
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        assert prefs.as_dict()==prefs_before and audit.call_count==audit_before
        assert all(_GUID not in x and _OTHER_GUID not in x for x in baseline)
    entered,release=Event(),Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    read=Mock(side_effect=lambda **kw:svc.WlanAutoConfigReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_wlan_autoconfig",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new AutoConfig admission forbidden")
        def modal_lane(dialog,*_):
            unchanged()
            window._on_wlan_autoconfig_requested(_GUID)
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.entry_input.setPlainText(_OTHER_GUID);panel.entry_input.setPlainText(_GUID)
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._wlan_autoconfig_owner is panel._owner is None and panel._snapshot is None
            window._on_wlan_autoconfig_requested(_GUID);window._on_wlan_autoconfig_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.clear()
            assert window._closing and window._wlan_autoconfig_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        assert all(_GUID.encode() not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_autoconfig_narrow_scaled_geometry_no_horizontal_regression(monkeypatch):
    import re
    import socket
    from types import SimpleNamespace
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QLabel,QPushButton
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen"),
                     (session,"_system_powershell")):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(session,"_SEALED",False)
    app=QApplication.instance() or QApplication(["wlan-autoconfig-scaled","-platform","offscreen"])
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
                    scroll=page._scenario_scroll;panel=page.wlan_autoconfig
                    details=panel.btn_details.text()
                    assert panel.btn_details.accessibleName()==details.replace("\n"," ")
                    if language=="en":
                        assert details.count("\n")==1 and details.replace("\n"," ")=="WLAN automatic configuration details"
                    else:
                        assert details==i18n.t("wlan_autoconfig.details") and "\n" not in details
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    panel.entry_input.setPlainText(_GUID)
                    token=object();assert panel.begin(token,_GUID);panel.finish(token,sample())
                    app.processEvents()
                    if width==813:assert scroll.horizontalScrollBar().maximum()==0
                    for n,control in enumerate((panel.hint,panel.hint_entry,panel.hint_source,panel.hint_wcm,panel.hint_wcm_boundary,panel.hint_wcm_safety,panel.entry_input,
                                                 panel.btn_read,panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)):
                        _fit_reach(app,scroll,control,isinstance(control,QLabel),(language,width,scale,n))
                        if isinstance(control,QPushButton):_assert_button_natural_width(control,(language,width,scale,n))
                    if scale==1.0 and width in (813,570):
                        from PySide6.QtGui import QFontMetrics
                        labels=(panel.hint_wcm,panel.hint_wcm_boundary,panel.hint_wcm_safety)
                        styles=tuple(label.styleSheet() for label in labels)
                        heights=tuple(QFontMetrics(label.font()).height() for label in labels)
                        try:
                            for label,style,height in zip(labels,styles,heights):
                                label.setStyleSheet(style+f"\nfont-size:{max(16,height*2)}px;")
                            app.processEvents()
                            assert all(QFontMetrics(label.font()).height()>height for label,height in zip(labels,heights))
                            for n,label in enumerate(labels):
                                _fit_reach(app,scroll,label,True,(language,width,"wcm_2x",n))
                        finally:
                            _restore_styles(labels,styles);app.processEvents()
                        assert all(QFontMetrics(label.font()).height()==height for label,height in zip(labels,heights))
                        if width==813:assert scroll.horizontalScrollBar().maximum()==0
                        for n,label in enumerate(labels):
                            _fit_reach(app,scroll,label,True,(language,width,"wcm_restored",n))
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)



def test_actual_autoconfig_reentrant_render_input_and_latch_admission(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.wlan_autoconfig;peer=page.wlan_radio;third=page.wlan_phy
    entered,release=Event(),Event();calls=[];value=sample()
    def fake_read(*,owner,interface_guid):
        calls.append((owner,interface_guid));entered.set();assert release.wait(5)
        return svc.WlanAutoConfigReadResult(owner,value)
    monkeypatch.setattr(mw,"read_owned_wlan_autoconfig",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        panel.entry_input.setPlainText(_GUID);entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._wlan_autoconfig_owner is calls[-1][0] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._wlan_autoconfig_owner is None and not window._runner.busy
    try:
        owner=start();flip_locale();assert panel._owner is owner and panel._valid
        drain();assert panel._snapshot==value
        for held in (False,True):
            for render in (False,True):
                owner=start()
                if not held:drain();assert panel._snapshot==value
                control=panel.status if render else panel.hint
                original=control.setText;events=[];before=len(calls)
                def on_text(text):
                    original(text)
                    if events:return
                    events.append(True)
                    panel.entry_input.setPlainText(_OTHER_GUID);panel.entry_input.setPlainText(_GUID)
                with monkeypatch.context() as m:
                    m.setattr(control,"setText",on_text);flip_locale()
                assert events==[True] and len(calls)==before and panel._snapshot is None and not panel._valid
                if held:
                    assert panel._owner is owner is window._wlan_autoconfig_owner and window._runner.busy
                    window._on_wlan_autoconfig_requested(_GUID);assert len(calls)==before
                    drain();assert panel._snapshot is None
                else:
                    assert panel._owner is None and panel.btn_read.isEnabled()
        before=len(calls);original=panel.status.setText;events=[]
        def on_begin(text):
            original(text)
            if events or text!=i18n.t("wlan_autoconfig.reading"):return
            events.append(True);panel.entry_input.setPlainText(_OTHER_GUID);panel.entry_input.setPlainText(_GUID)
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_begin);panel.btn_read.click()
        assert events==[True] and len(calls)==before and panel._owner is window._wlan_autoconfig_owner is None
        assert not window._runner.busy and panel._snapshot is None and panel.btn_read.isEnabled()
        # Stop is already visible/enabled during begin's synchronous render.
        # The click must discard the provisional owner before runner admission.
        events=[]
        def on_provisional_stop(text):
            original(text)
            if events or text!=i18n.t("wlan_autoconfig.reading"):return
            events.append(True)
            assert panel.btn_stop.isEnabled() and panel._owner is not None
            assert window._wlan_autoconfig_owner is None and not window._pending_kind
            panel.btn_stop.click()
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_provisional_stop);panel.btn_read.click()
        assert events==[True] and len(calls)==before and panel._owner is window._wlan_autoconfig_owner is None
        assert not window._runner.busy and not window._pending_kind and panel._snapshot is None
        assert panel.btn_read.isEnabled() and panel.status.text()==i18n.t("wlan_autoconfig.cancelled")
        events=[]
        def during_clear():
            if events:return
            events.append(True);panel.entry_input.setPlainText(_GUID)
            window._on_wlan_autoconfig_requested(_GUID)
        panel.entry_input.textChanged.connect(during_clear)
        try:panel.clear()
        finally:panel.entry_input.textChanged.disconnect(during_clear)
        assert events==[True] and len(calls)==before and not window._runner.busy
        peer.entry_input.setPlainText(_OTHER_GUID);third.entry_input.setPlainText(_OTHER_GUID)
        assert peer.btn_read.isEnabled() and third.btn_read.isEnabled()
        events=[]
        def on_latch(text):
            original(text)
            if events or text!=i18n.t("wlan_autoconfig.reading"):return
            events.append(True);session._SEALED=True
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_latch);panel.btn_read.click()
        assert events==[True] and len(calls)==before and panel._owner is window._wlan_autoconfig_owner is None
        assert panel._snapshot is None and not panel.btn_read.isEnabled() and not window._runner.busy
        assert panel.status.text()==i18n.t("wlan_autoconfig.session_blocked")
        assert peer.status.text()==i18n.t("wlan_radio.session_blocked") and not peer.btn_read.isEnabled()
        assert third.status.text()==i18n.t("wlan_phy.session_blocked") and not third.btn_read.isEnabled()
        panel.clear();panel.entry_input.setPlainText(_GUID);window._on_wlan_autoconfig_requested(_GUID)
        assert svc.session_blocked() and len(calls)==before
        # Simulated fresh app session for independent active-close fixture.
        monkeypatch.setattr(session,"_SEALED",False);panel._render();peer._render();third._render()
        start();assert not window.close();drain()
        assert window._closing and not window.isVisible() and panel._snapshot is None
        assert state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_shared_wlan_terminal_latch_all_three_sources(tmp_path,monkeypatch):
    """Actual UI and shared fixed child gate; fake Popen only."""
    from app.ui.pages.wlan_radio_status import display_lines as radio_lines
    from app.ui.pages.wlan_phy_capability import display_lines as phy_lines
    from core import wlan_radio_status as radio,wlan_phy_capability as phy
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page
    lanes=((page.wlan_autoconfig,"wlan_autoconfig",svc._READ_PS,sample(),display_lines),
           (page.wlan_radio,"wlan_radio",radio._READ_PS,radio.WlanRadioSnapshot("observed",1,(1,)+(0,)*8),radio_lines),
           (page.wlan_phy,"wlan_phy",phy._READ_PS,phy.WlanPhySnapshot("observed",1,(1,)+(0,)*11),phy_lines))
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    fixed_exe=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    monkeypatch.setattr(session,"_system_powershell",lambda:fixed_exe)
    before_audit=audit.call_count;before_prefs=prefs.as_dict()
    release=Event()
    try:
        for source_index,(source,kind,script,_,_) in enumerate(lanes):
            # Separate injected app-process scenarios; no production reset.
            session._SEALED=False;session._ABANDONED=None
            for index,(panel,key,_,prior,_) in enumerate(lanes):
                panel.clear();panel._render()
                entry=_GUID if index==source_index else _OTHER_GUID
                panel.entry_input.setPlainText(entry)
                if index!=source_index:
                    token=object();assert panel.begin(token,entry);panel.finish(token,prior)
                assert panel.btn_read.isEnabled()
            entered=Event();release.clear();child=Mock()
            def communicate(data,timeout):
                assert data==(_GUID+"\n").encode("ascii") and timeout==5.0
                entered.set();assert release.wait(5)
                raise subprocess.TimeoutExpired("PRIVATE-RAW",5)
            child.communicate.side_effect=communicate
            launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
            source.btn_read.click()
            assert entered.wait(5) and window._runner.busy and window._pending_kind==kind
            assert source._owner is getattr(window,"_"+kind+"_owner")
            for index,(peer,key,_,prior,_) in enumerate(lanes):
                if index==source_index:continue
                assert peer._owner is getattr(window,"_"+key+"_owner") is None
                getattr(window,"_on_"+key+"_requested")(_OTHER_GUID)
                getattr(window,"_on_"+key+"_stop_requested")()
                assert peer._snapshot==prior and peer.entry_input.toPlainText()==_OTHER_GUID
            assert launch.call_count==1 and window._pending_kind==kind
            source.btn_stop.click();assert source._state=="stopping"
            release.set();assert window._runner.wait(2000);app.processEvents()
            assert not window._runner.busy and not window._pending_kind and session.session_blocked()
            assert session._ABANDONED is child
            assert source._snapshot is None
            for index,(panel,key,_,prior,lines) in enumerate(lanes):
                assert panel._owner is getattr(window,"_"+key+"_owner") is None
                assert not panel.btn_read.isEnabled() and not panel.entry_input.isEnabled()
                assert panel.status.text()==i18n.t(key+".session_blocked")
                if index!=source_index:
                    assert panel._snapshot==prior
                    _details(panel,app,lines(prior)) # prior observation remains independent
                    assert panel._snapshot==prior
                panel.clear();panel.entry_input.setPlainText(_GUID)
                getattr(window,"_on_"+key+"_requested")(_GUID);panel._request()
                assert launch.call_count==1 and not window._runner.busy and panel._snapshot is None
            launch.assert_called_once_with([fixed_exe,"-NoLogo","-NoProfile","-NonInteractive","-Command",script],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=pw.CREATE_NO_WINDOW)
            child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
            child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
            i18n.set_language("zh" if i18n.get_language()=="en" else "en");page.retranslate()
            for panel,key,_,_,_ in lanes:
                assert panel.status.text()==i18n.t(key+".session_blocked") and not panel.btn_read.isEnabled()
        assert state.report is None and prefs.as_dict()==before_prefs and audit.call_count==before_audit
        assert all(_GUID.encode() not in p.read_bytes() and _OTHER_GUID.encode() not in p.read_bytes()
                   and b"PRIVATE-RAW" not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
