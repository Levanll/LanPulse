"""Synthetic before/after workflow. No native provider, real sleep or network."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import base64
import json
import subprocess
import pytest

from app import i18n_en, i18n_zh
from core import connection_observation as co, net_device_codes as nd, resume_comparison as rc
from core import i18n, platform_win as pw

BASIC=((1,0,0),(2,0,0),(0,0,0),(0,0,0))
AFTER=((0,1,0),(1,0,0),(0,0,0),(0,0,0))
DEV=(3,3,0,0,0,0,0,0)
DEV2=(2,1,1,0,0,0,0,0)


def before():
    return rc.ResumeSnapshot(BASIC,"internet",DEV)


def after():
    return rc.ResumeSnapshot(AFTER,"not_reported",DEV2)


def test_capture_two_existing_reads_strict_validation_and_no_signal_retention():
    owner=object();stop=Event()
    c=Mock(return_value=co.Sample(BASIC,"internet","bars",5))
    d=Mock(return_value=nd.NetDeviceCodes(DEV))
    result=rc.capture(owner=owner,stop=stop,connection_reader=c,device_reader=d)
    assert result==rc.CaptureResult(owner,before())
    c.assert_called_once_with();d.assert_called_once_with()
    assert set(vars(result.snapshot))=={"interfaces","profile","devices"}
    assert "bars" not in repr(result.snapshot)
    for invalid in (
        co.Sample(((True,0,0),)*4,"internet"),
        co.Sample(BASIC,"private"),None,{"SSID":"private"},
    ):
        result=rc.capture(owner=owner,stop=stop,connection_reader=Mock(return_value=invalid),device_reader=d)
        assert result.snapshot==rc.ResumeSnapshot(None,"unknown",DEV)
    result=rc.capture(owner=owner,stop=stop,
                      connection_reader=Mock(side_effect=RuntimeError("PRIVATE")),
                      device_reader=Mock(side_effect=RuntimeError("SECRET")))
    assert result.snapshot==rc.ResumeSnapshot()
    assert rc.valid_snapshot(result.snapshot) and not rc.has_evidence(result.snapshot)
    assert "PRIVATE" not in repr(result) and "SECRET" not in repr(result)


def test_stop_before_or_between_or_after_reads_never_retains_result():
    owner=object();stop=Event();stop.set();c=Mock();d=Mock()
    assert rc.capture(owner=owner,stop=stop,connection_reader=c,device_reader=d).snapshot is None
    c.assert_not_called();d.assert_not_called()
    stop.clear()
    def first():
        stop.set()
        return co.Sample(BASIC,"internet")
    assert rc.capture(owner=owner,stop=stop,connection_reader=first,device_reader=d).snapshot is None
    d.assert_not_called()
    stop.clear()
    def second():
        stop.set()
        return nd.NetDeviceCodes(DEV)
    assert rc.capture(owner=owner,stop=stop,connection_reader=Mock(return_value=co.Sample()),device_reader=second).snapshot is None


def test_basic_projection_reuses_fixed_counts_without_winrt_or_probes(monkeypatch):
    raw={"interfaces":{g:dict(up=row[0],not_up=row[1],unknown=row[2]) for g,row in zip(co._GROUPS,BASIC)},"profile":"internet"}
    run=Mock(return_value=raw)
    monkeypatch.setattr(pw,"run_ps_json",run)
    assert co.read_basic_sample()==co.Sample(BASIC,"internet")
    run.assert_called_once_with(co._BASIC_SAMPLE_PS,timeout=5.0,require_output=True)
    script=run.call_args.args[0]
    assert "Get-NetConnectionProfile" in script and "GetAllNetworkInterfaces()" in script
    for forbidden in ("GetInternetConnectionProfile","GetSignalBars","WinRT","SSID","WlanScan",".Name",".Id",
                      "Test-Connection","Invoke-WebRequest","GetPhysicalAddress","GetIPProperties","Start-Sleep"):
        assert forbidden not in script


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows parser-only basic projection validation")
def test_windows_basic_projection_parses_without_provider_query(monkeypatch):
    run=Mock(return_value=(0,json.dumps({"interfaces":None,"profile":"unknown"})))
    monkeypatch.setattr(pw,"run_ps",run)
    assert co.read_basic_sample()==co.Sample()
    run.assert_called_once()
    script,=run.call_args.args
    assert run.call_args.kwargs=={"timeout":5.0,"merge_stderr":False}
    payload=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0


def test_neutral_comparison_coverage_and_invalid_payloads():
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    assert rc.valid_snapshot(before()) and rc.has_evidence(before())
    for invalid in (None,{},rc.ResumeSnapshot(((1,1,1),)*3),rc.ResumeSnapshot(profile="SECRET"),
                    rc.ResumeSnapshot(devices=(2,2,1,0,0,0,0,0)),
                    rc.ResumeSnapshot(devices=(True,1,0,0,0,0,0,0))):
        assert not rc.valid_snapshot(invalid) and not rc.has_evidence(invalid)
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            lines=rc.display_lines(before(),after())
            assert sum(i18n.t("resume.changed") in row for row in lines)==4
            assert sum(i18n.t("resume.same") in row for row in lines)==2
            assert i18n.t("resume.caution") in lines
            partial=rc.display_lines(before(),rc.ResumeSnapshot(None,"unknown",DEV))
            assert sum(i18n.t("resume.excluded") in row for row in partial)==5
            assert sum(i18n.t("resume.same") in row for row in partial)==1
            assert sum(i18n.t("resume.excluded") in row for row in rc.display_lines(before(),rc.ResumeSnapshot()))==6
            assert rc.display_lines(rc.ResumeSnapshot())==[i18n.t("resume.failed")]
            assert rc.display_lines(before())[0]==i18n.t("resume.baseline_ready")
            assert not any("SECRET" in row for row in rc.display_lines(before(),rc.ResumeSnapshot(profile="SECRET")))
    finally:
        i18n.set_language(old)



def _assert_resume_dialog(page, expected, *, clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance()
    errors=[];inspected=[]
    assert page.btn_resume_details.isEnabled()
    def inspect():
        inspected.append(True)
        try:
            dialog=app.activeModalWidget()
            assert dialog is page._resume_dialog
            details=dialog.findChild(QPlainTextEdit)
            assert details is not None and details.isReadOnly()
            assert details.toPlainText()==expected
            assert details.accessibleName()==i18n.t("resume.result_name")
            assert details.isVisible()
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(details.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(details.mapTo(dialog,QPoint(details.width()-1,details.height()-1)))
            assert details.horizontalScrollBar().maximum()==0
            details.moveCursor(QTextCursor.MoveOperation.End)
            app.processEvents()
            assert details.verticalScrollBar().value()==details.verticalScrollBar().maximum()
            if clear:
                page.clear_resume()
                assert page._resume_before is None and page._resume_after is None
        except BaseException as exc:
            errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:
                dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_resume_details.click()
    assert inspected==[True] and page._resume_dialog is None and not errors, errors

def test_qt_explicit_capture_clear_stale_and_failed_recapture(monkeypatch):
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    native=Mock(side_effect=AssertionError("no native read"))
    monkeypatch.setattr(pw,"run_ps_json",native)
    app=QApplication.instance() or QApplication(["resume","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(1000,720);page.show();app.processEvents()
        signals=QSignalSpy(page.resume_requested);stops=QSignalSpy(page.resume_stop_requested)
        assert signals.count()==0 and not page.btn_resume_after.isEnabled()
        assert not page.btn_resume_details.isEnabled()
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_resume_baseline)
        page.btn_resume_baseline.click();assert signals.count()==1 and signals.at(0)==["baseline"]
        owner=object();assert page.begin_resume("baseline",owner)
        assert not page.btn_resume_baseline.isEnabled() and page.btn_resume_stop.isEnabled()
        page.finish_resume(object(),before())
        assert page._resume_before is None
        page.finish_resume(owner,before())
        assert page.btn_resume_after.isEnabled() and page.btn_resume_details.isEnabled()
        page.btn_resume_after.click();assert signals.count()==2 and signals.at(1)==["after"]
        owner=object();assert page.begin_resume("after",owner)
        page.finish_resume(owner,after())
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            _assert_resume_dialog(page,"\n".join(rc.display_lines(before(),after())))
            assert signals.count()==2
            assert "5" in page.resume_hint.text() or "five seconds" in page.resume_hint.text()
        owner=object();assert page.begin_resume("after",owner)
        page.btn_resume_stop.click();assert stops.count()==1
        page.stop_resume(owner);page.finish_resume(owner,after())
        assert page._resume_before==before() and page._resume_after is None
        assert page.btn_resume_after.isEnabled()
        owner=object();assert page.begin_resume("after",owner)
        page.finish_resume(owner,rc.ResumeSnapshot())
        assert page.resume_status.text()==i18n.t("resume.after_unavailable")
        assert page.btn_resume_after.isEnabled()
        owner=object();assert page.begin_resume("baseline",owner)
        assert page._resume_before is None and page._resume_after is None
        page.finish_resume(owner,None,failed=True)
        assert page.resume_status.text()==i18n.t("resume.failed") and not page.btn_resume_after.isEnabled()
        page.btn_resume_clear.click();assert not page.btn_resume_details.isEnabled() and page.resume_status.isHidden()
        owner=object();assert page.begin_resume("baseline",owner)
        page.finish_resume(owner,before())
        _assert_resume_dialog(page,"\n".join(rc.display_lines(before())),clear=True)
        assert not page.btn_resume_details.isEnabled()
        assert page.state.report is sentinel
        native.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_ownership_refusal_and_stale_result():
    from app.ui import main_window as mw
    page=Mock();page.begin_resume.return_value=True
    runner=Mock(busy=True);runner.run.return_value=True
    window=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",
                           _resume_owner=None,_resume_stop=None,scenario_page=page,toast=Mock(),pt=Mock(),
                           _flush_pending_update_check=Mock())
    # Bind helper used by the dispatcher to the fake window.
    window._peer_admission_depth = 0
    window._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(window, begin, *args)
    window._finish_resume=lambda *a,**k: mw.MainWindow._finish_resume(window,*a,**k)
    mw.MainWindow._on_resume_requested(window,"baseline")
    page.begin_resume.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_resume_requested(window,"baseline")
    owner=window._resume_owner;event=window._resume_stop
    runner.run.assert_called_once_with(mw.capture_resume,owner=owner,stop=event)
    page.begin_resume.assert_called_once_with("baseline",owner)
    mw.MainWindow._on_resume_stop_requested(window)
    assert event.is_set()
    page.stop_resume.assert_called_once_with(owner)
    mw.MainWindow._dispatch_task_done(window,rc.CaptureResult(owner,before()))
    page.finish_resume.assert_called_once_with(owner,None,closing=False)
    assert window._resume_owner is None
    mw.MainWindow._on_resume_requested(window,"after")
    owner2=window._resume_owner
    assert owner2 is not owner
    mw.MainWindow._dispatch_task_done(window,rc.CaptureResult(owner,before()))
    page.finish_resume.assert_called_with(owner2,None,failed=True)
    runner.run.return_value=False
    mw.MainWindow._on_resume_requested(window,"baseline")
    assert window._resume_owner is None and window._pending_kind==""
    assert page.finish_resume.call_args.kwargs=={"failed":True}


def test_real_main_window_close_and_probe_disabled(tmp_path,monkeypatch):
    import socket
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["resume-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps_json"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    original_language=i18n.get_language()
    entered=Event();calls=[];responses=[before(),after()]
    def fake_capture(*,owner,stop):
        calls.append(owner)
        if responses:
            return rc.CaptureResult(owner,responses.pop(0))
        entered.set()
        assert stop.wait(5)
        return rc.CaptureResult(owner,before())
    monkeypatch.setattr(mw,"capture_resume",fake_capture)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    try:
        assert not calls
        window.resize(1080,700)
        page.btn_resume_baseline.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._resume_before==before()
        page.btn_resume_after.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._resume_after==after()
        assert page.btn_resume_after.isEnabled() and page.btn_resume_details.isEnabled()
        from PySide6.QtWidgets import QScrollArea
        from PySide6.QtCore import QPoint
        scroll=page.findChild(QScrollArea)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            # Stress the actual main hierarchy with a deliberately oversized
            # sibling/content width, reproducing the observed Windows failure.
            # The resume controls must still be inside the viewport, regardless
            # of wider unrelated panels elsewhere in the scenario page.
            prior_min=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80)
            app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.resume_hint,page.btn_resume_baseline,page.btn_resume_after,
                            page.btn_resume_stop,page.btn_resume_clear,page.btn_resume_details,
                            page.resume_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _assert_resume_dialog(page,"\n".join(rc.display_lines(before(),after())))
            assert len(calls)==2
            scroll.widget().setMinimumWidth(prior_min)
            app.processEvents()

        page.btn_resume_clear.click()
        assert page._resume_before is None and not page.btn_resume_after.isEnabled()
        page.btn_resume_baseline.click();assert entered.wait(5)
        page.btn_resume_stop.click();assert window._runner.wait(1000);app.processEvents()
        assert finished.count()==3 and page._resume_before is None
        entered.clear();page.btn_resume_baseline.click();assert entered.wait(5)
        assert not window.close()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._resume_before is None and not window.isVisible()
        assert len(calls)==4 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        if window._resume_stop is not None:window._resume_stop.set()
        window._runner.wait();app.processEvents();window.close();window.deleteLater();i18n.set_language(original_language);app.processEvents()


def test_scaled_narrow_scenario_grid_and_resume_panel_fit(monkeypatch):
    import re
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("no native read"))
    monkeypatch.setattr(pw,"run_ps_json",forbidden)
    app=QApplication.instance() or QApplication(["resume-scaled","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            for scale in (1.0,1.4,1.6):
                page=ScenarioPage(SimpleNamespace(report=None))
                try:
                    # Deliberately stress minimum-width behavior with larger
                    # stylesheet font metrics; not a Windows font emulation.
                    page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
                        lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
                    page.resize(813,700);page.show()
                    owner=object()
                    assert page.begin_resume("baseline",owner)
                    page.finish_resume(owner,rc.ResumeSnapshot(((64,0,0),)*4,"internet",(256,250,1,1,1,1,1,1)))
                    owner=object()
                    assert page.begin_resume("after",owner)
                    page.finish_resume(owner,rc.ResumeSnapshot(((0,0,64),)*4,"not_reported",(256,1,250,1,1,1,1,1)))
                    app.processEvents()
                    scroll=page._scenario_scroll
                    assert scroll.horizontalScrollBar().maximum()==0
                    for control in (page.resume_hint,page.resume_history_hint,page.btn_resume_history,
                                    page.btn_resume_baseline,page.btn_resume_after,page.btn_resume_stop,
                                    page.btn_resume_clear,page.btn_resume_details,page.resume_status):
                        scroll.ensureWidgetVisible(control);app.processEvents()
                        assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                        assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
                    assert page.resume_history_hint.height()>=page.resume_history_hint.heightForWidth(
                        page.resume_history_hint.width())
                    from PySide6.QtWidgets import QStyle,QStyleOptionButton
                    button=page.btn_resume_history
                    opt=QStyleOptionButton()
                    button.initStyleOption(opt)
                    assert opt.text==button.text() and button.rect().contains(
                        button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,opt,button))
                    content=button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,opt,button)
                    required=button.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value,opt.text)
                    assert content.width()>=required.width() and content.height()>=required.height()
                    assert button.width()>=button.sizeHint().width()>=button.minimumSizeHint().width()
                    assert button.height()>=button.sizeHint().height()>=button.minimumSizeHint().height()
                    _assert_resume_dialog(page,"\n".join(rc.display_lines(page._resume_before,page._resume_after)))

                    for card in page._cards:
                        assert card.title.wordWrap()
                        for label in (card.title,card.desc):
                            assert label.height()>=label.heightForWidth(label.width())
                            assert card.rect().contains(label.mapTo(card,QPoint(0,0)))
                            assert card.rect().contains(label.mapTo(card,QPoint(label.width()-1,label.height()-1)))
                    card=page._cards[0]
                    scroll.ensureWidgetVisible(card);card.setFocus();app.processEvents()
                    chosen=QSignalSpy(page.scenario_chosen)
                    QTest.keyClick(card,Qt.Key.Key_Space)
                    assert chosen.count()==1 and chosen.at(0)==[card.scenario.scenario_id]
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:
        i18n.set_language(old)


@pytest.mark.parametrize("language", ["en", "zh"])
def test_resume_no_baseline_history_navigation_is_not_a_read(language, monkeypatch):
    import socket
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui import main_window as mw
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS

    guards=[]
    for owner,name in ((mw,"read_wlan_history"),(pw,"run_ps_json"),(pw,"run_cmd"),
                       (pw,"collect_adapters"),(socket,"socket"),(socket,"getaddrinfo")):
        guard=Mock(side_effect=AssertionError("unexpected provider or query"))
        monkeypatch.setattr(owner,name,guard)
        guards.append(guard)
    app=QApplication.instance() or QApplication(["resume-history-jump","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    page=None
    try:
        i18n.set_language(language)
        sentinel=object()
        page=ScenarioPage(SimpleNamespace(report=sentinel))
        page.setStyleSheet(QSS)
        page.resize(813,700);page.show();app.processEvents()
        scroll=page._scenario_scroll
        assert page.width()==813 and page.height()==700
        source=page.btn_resume_history
        target=page.btn_wlan_history
        spies=[QSignalSpy(getattr(page,name)) for name in (
            "resume_requested","resume_stop_requested","wlan_history_requested",
            "scenario_chosen","diagnostics_requested","dhcp_history_requested","net_device_codes_requested")]
        assert page._resume_before is None and page._resume_after is None
        assert not page.btn_resume_after.isEnabled()
        assert page.resume_history_hint.isVisible() and source.isVisible()
        assert source.focusPolicy()==Qt.FocusPolicy.StrongFocus and not source.autoDefault()
        assert page.resume_history_hint.text()==i18n.t("resume.history_hint")
        assert source.text()==source.accessibleName()==i18n.t("resume.history_jump")
        assert source.accessibleDescription()==i18n.t("resume.history_jump_description")

        def state():
            return (page._resume_before,page._resume_after,page._resume_owner,page._resume_state,
                    page._wlan_history,page._wlan_history_loading,page.wlan_history_result.text(),
                    page.resume_status.text(),page.state.report)

        def jump(method, enabled=True):
            expected=state()
            scroll.ensureWidgetVisible(source);source.setFocus();app.processEvents()
            assert source.hasFocus()
            if method=="keyboard":
                QTest.keyClick(source,Qt.Key.Key_Space)
            else:
                QTest.mouseClick(source,Qt.MouseButton.LeftButton)
            app.processEvents()
            assert state()==expected and page.state.report is sentinel
            assert target.isEnabled()==enabled
            assert (target if enabled else source).hasFocus()
            for widget in (page.wlan_history_hint,target):
                start=widget.mapTo(scroll.viewport(),widget.rect().topLeft())
                end=widget.mapTo(scroll.viewport(),widget.rect().bottomRight())
                assert start.y()>=0 and end.y()<scroll.viewport().height()
            assert scroll.horizontalScrollBar().maximum()==0
            assert all(spy.count()==0 for spy in spies)

        # The very first route is usable without a baseline or a prior log read.
        jump("keyboard")
        assert page._wlan_history is None and not page._wlan_history_loading
        # Synthetic existing records and completed captures must survive navigation.
        page.finish_wlan_history({"state":"ok","limited":False,"buckets":[
            {"connected":3,"failed":1,"disconnected":2},
            {"connected":0,"failed":1,"disconnected":0},
            {"connected":1,"failed":0,"disconnected":0},
            {"connected":0,"failed":0,"disconnected":0}]})
        owner=object();assert page.begin_resume("baseline",owner)
        page.finish_resume(owner,before())
        owner=object();assert page.begin_resume("after",owner)
        page.finish_resume(owner,after())
        app.processEvents()
        assert page._wlan_history is not None and page.wlan_history_result.text()
        assert page._resume_before==before() and page._resume_after==after()
        jump("mouse")
        jump("keyboard")

        # Language changes rerender existing state without reading anything.
        original=(page._resume_before,page._resume_after,page._wlan_history)
        i18n.set_language("zh" if language=="en" else "en")
        page.retranslate();app.processEvents()
        assert (page._resume_before,page._resume_after,page._wlan_history)==original
        assert source.text()==source.accessibleName()==i18n.t("resume.history_jump")
        assert source.accessibleDescription()==i18n.t("resume.history_jump_description")
        jump("keyboard")

        # If an already-started read disables its existing target, stop at the
        # same navigation-only behavior; do not restart or clear the active read.
        page.begin_wlan_history();app.processEvents()
        assert page._wlan_history_loading and not target.isEnabled()
        jump("keyboard",enabled=False)
        assert all(spy.count()==0 for spy in spies)
        for guard in guards:
            guard.assert_not_called()
    finally:
        if page is not None:
            page.close();page.deleteLater()
        i18n.set_language(previous)
        app.processEvents()
