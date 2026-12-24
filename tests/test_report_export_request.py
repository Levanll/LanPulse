"""Strict one-time evidence omission and export-confirmation ownership."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import socket

import pytest
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget
from PySide6.QtTest import QTest

from app import i18n_en, i18n_zh, report as export_module
from app.ui import main_window as mw
from app.ui.pages import report as rp
from core import i18n, platform_win as pw
from core.models import DiagnosticReport
from core.settings import Settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["report-export-request","-platform","offscreen"])


def test_raw_export_policy_and_single_use_closed_owner(tmp_path):
    path=tmp_path/"prefs.json"
    assert rp.read_export_policy(Settings(str(path),{})) is True
    for value in (True,False):
        prefs=Settings(str(path),{"report_include_evidence":value})
        assert rp.read_export_policy(prefs) is value
    for raw in ("true","false","yes","0",0,1,1.0,None,[],{}):
        prefs=Settings(str(path),{"report_include_evidence":raw})
        assert rp.read_export_policy(prefs) is None
        assert prefs.get("report_include_evidence")==raw and type(prefs.get("report_include_evidence")) is type(raw)
    broken=Settings(str(path),{})
    broken.get=Mock(side_effect=OSError("synthetic"))
    assert rp.read_export_policy(broken) is None and rp.read_export_policy(None) is None
    broken.get.assert_called_once_with("report_include_evidence")
    class ForeignSettings(Settings):
        pass
    duck=SimpleNamespace(get=Mock(return_value=True))
    subclass=ForeignSettings(str(path),{})
    subclass.get=Mock(return_value=True)
    for invalid in (duck,subclass):
        assert rp.read_export_policy(invalid) is None
        invalid.get.assert_not_called()
    assert not path.exists()
    settings=Settings(str(path),{})
    owner=object();report=DiagnosticReport()
    request=rp.ReportExportRequest(owner,report,False,settings,True,"json","include")
    assert rp.valid_export_request(request)
    for bad in ("json",None,replace(request,owner=None),replace(request,report=object()),
                replace(request,historical=0),replace(request,settings=None),
                replace(request,settings=duck),replace(request,settings=subclass),replace(request,policy=1),
                replace(request,decision=True),replace(request,decision="full"),
                replace(request,fmt="HTML"),replace(request,fmt=None),replace(request,policy=False)):
        assert not rp.valid_export_request(bad)
    duck.get.assert_not_called();subclass.get.assert_not_called()
    assert rp.valid_export_request(replace(request,decision="omit",policy=False))
    page=SimpleNamespace(_export_owner=owner,_pending_export=request)
    for token in (None,"json",replace(request),replace(request,owner=object())):
        assert not rp.ReportPage.consume_export_request(page,token)
        assert page._pending_export is request and page._export_owner is owner
    page._export_owner=object()
    assert not rp.ReportPage.consume_export_request(page,request)
    assert page._pending_export is request
    page._export_owner=owner
    assert rp.ReportPage.consume_export_request(page,request)
    assert page._pending_export is None and page._export_owner is owner
    assert not rp.ReportPage.consume_export_request(page,request)


def test_invalid_raw_capture_and_main_drift_fail_closed(monkeypatch,tmp_path):
    path=tmp_path/"prefs.json"
    original=DiagnosticReport()
    box=Mock()
    monkeypatch.setattr(rp,"QMessageBox",box)
    monkeypatch.setattr(mw,"QMessageBox",box)
    forbidden=Mock(side_effect=AssertionError("unauthorized export"))
    monkeypatch.setattr(export_module.ReportExporter,"export",forbidden)
    monkeypatch.setattr(mw,"write_audit",forbidden)
    monkeypatch.setattr(rp,"QApplication",SimpleNamespace(clipboard=forbidden))
    for raw in ("true","false","yes","0",0,1,1.0,None,[],{}):
        settings=Settings(str(path),{"report_include_evidence":raw})
        state=SimpleNamespace(report=original,report_historical=False)
        surface=SimpleNamespace(state=state,_export_settings=settings,_export_owner=None,_pending_export=None,
                                request_export=Mock())
        box.reset_mock()
        rp.ReportPage._confirm_full_export(surface,"html")
        box.assert_not_called()
        box.information.assert_called_once()
        surface.request_export.emit.assert_not_called()
        assert surface._export_owner is None and surface._pending_export is None
        assert settings.get("report_include_evidence")==raw
    class ForeignSettings(Settings):
        pass
    duck=SimpleNamespace(get=Mock(return_value=True))
    subclass=ForeignSettings(str(path),{})
    subclass.get=Mock(return_value=True)
    for settings in (duck,subclass):
        state=SimpleNamespace(report=original,report_historical=False)
        surface=SimpleNamespace(state=state,_export_settings=settings,_export_owner=None,_pending_export=None,
                                request_export=Mock())
        box.reset_mock()
        rp.ReportPage._confirm_full_export(surface,"html")
        box.assert_not_called();box.information.assert_called_once()
        settings.get.assert_not_called();surface.request_export.emit.assert_not_called()
        assert surface._export_owner is None and surface._pending_export is None
        owner=object()
        request=rp.ReportExportRequest(owner,original,False,settings,True,"html","include")
        surface._export_owner=owner;surface._pending_export=request
        surface.consume_export_request=lambda token:rp.ReportPage.consume_export_request(surface,token)
        window=SimpleNamespace(state=state,settings=settings,report_page=surface)
        mw.MainWindow._export_report(window,request)
        assert surface._pending_export is request and surface._export_owner is owner
        settings.get.assert_not_called()
    settings=Settings(str(path),{})
    for historical in (None,"false",0,1,"missing"):
        state=SimpleNamespace(report=original)
        if historical!="missing":
            state.report_historical=historical
        surface=SimpleNamespace(state=state,_export_settings=settings,_export_owner=None,_pending_export=None,
                                request_export=Mock())
        box.reset_mock()
        rp.ReportPage._confirm_full_export(surface,"html")
        box.assert_not_called()
        box.information.assert_called_once()
        surface.request_export.emit.assert_not_called()
        assert surface._export_owner is None and surface._pending_export is None
    # Simulate the genuine pending decision arriving after its capture became
    # stale or malformed. Even a restrictive decision must be re-confirmed.
    for drift in ("false","string","int","null","settings","page-settings","report","history","unknown-history","missing-history"):
        for decision in ("include","omit"):
            original_settings=Settings(str(path),{})
            state=SimpleNamespace(report=original,report_historical=False)
            owner=object()
            request=rp.ReportExportRequest(owner,original,False,original_settings,True,"json",decision)
            page=SimpleNamespace(_export_owner=owner,_pending_export=request,_export_settings=original_settings)
            page.consume_export_request=lambda token:rp.ReportPage.consume_export_request(page,token)
            window=SimpleNamespace(state=state,settings=original_settings,report_page=page)
            if drift in ("false","string","int","null"):
                original_settings.set("report_include_evidence",{
                    "false":False,"string":"false","int":1,"null":None}[drift],save=False)
            elif drift=="settings":
                window.settings=Settings(str(path),{})
            elif drift=="page-settings":
                page._export_settings=Settings(str(path),{})
            elif drift=="report":
                state.report=DiagnosticReport()
            elif drift=="history":
                state.report_historical=True
            elif drift=="unknown-history":
                state.report_historical=None
            elif drift=="missing-history":
                del state.report_historical
            box.reset_mock()
            # Wrong token cannot consume the real pending decision.
            mw.MainWindow._export_report(window,replace(request))
            assert page._pending_export is request and page._export_owner is owner
            box.information.assert_not_called()
            mw.MainWindow._export_report(window,request)
            assert page._pending_export is None and page._export_owner is owner
            box.information.assert_called_once()
            mw.MainWindow._export_report(window,request)
            box.information.assert_called_once()
    forbidden.assert_not_called()
    assert not path.exists()


class _State(QObject):
    report_changed=Signal(object)
    report_invalidated=Signal()

    def __init__(self,settings):
        super().__init__()
        self.settings=settings
        self.report=DiagnosticReport(host="SYNTHETIC")
        self.report_historical=False


def test_actual_qt_export_choices_cancel_and_nested_ownership(app,monkeypatch,tmp_path):
    from app.ui.theme import QSS
    old=i18n.get_language()
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    path=tmp_path/"prefs.json"
    forbidden=Mock(side_effect=AssertionError("unexpected clipboard/network"))
    monkeypatch.setattr(rp,"QApplication",SimpleNamespace(clipboard=forbidden))
    monkeypatch.setattr(rp,"read_audit",lambda _limit:[])
    for obj,attr in ((pw,"run_ps"),(mw.pw,"run_cmd"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    writer=Mock(return_value="synthetic-report")
    audit=Mock()
    monkeypatch.setattr(export_module.ReportExporter,"export",writer)
    monkeypatch.setattr(mw,"write_audit",audit)
    monkeypatch.setattr(mw.log,"exception",Mock())
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for policy in (True,False):
                settings=Settings(str(path),{"report_include_evidence":policy})
                monkeypatch.setattr(settings,"set",forbidden)
                monkeypatch.setattr(settings,"save",forbidden)
                monkeypatch.setattr(settings,"get_bool",forbidden)
                state=_State(settings)
                report=state.report
                window=QWidget();window.resize(1080,700);window.setStyleSheet(QSS)
                page=rp.ReportPage(state,parent=window,export_settings=settings)
                page.resize(window.size())
                font=QFont(window.font())
                if font.pointSizeF()>0:
                    font.setPointSizeF(font.pointSizeF()+2)
                else:
                    font.setPixelSize(max(12,font.pixelSize()+2))
                window.setFont(font);page.setFont(font)
                window.state=state;window.settings=settings;window.report_page=page
                page.request_export.connect(lambda request,w=window:mw.MainWindow._export_report(w,request))
                window.show();page.show();window.resize(1440,900);app.processEvents()
                window.resize(1080,700);page.resize(window.size());app.processEvents()
                try:
                    for fmt in ("html","json","text"):
                        actions=("enter","escape","close","include","omit") if policy else ("enter","escape","close","omit")
                        if fmt=="json":
                            actions+=("writer-error","historical-enter")
                        for action in actions:
                            state.report_historical=action=="historical-enter"
                            writer.reset_mock();audit.reset_mock();seen=[];errors=[]
                            writer.side_effect=OSError("synthetic writer failure") if action=="writer-error" else None
                            def success():
                                box=app.activeModalWidget()
                                try:
                                    assert isinstance(box,QMessageBox)
                                    assert page._export_owner is not None and page._pending_export is None
                                    page._confirm_full_export(fmt)
                                    assert app.activeModalWidget() is box
                                    assert page._export_owner is not None and page._pending_export is None
                                    if action=="writer-error":
                                        assert "synthetic writer failure" in box.text()
                                    QTest.keyClick(box,Qt.Key.Key_Return)
                                    assert not box.isVisible()
                                    seen.append("error" if action=="writer-error" else "success")
                                except BaseException as exc:
                                    errors.append(exc)
                                finally:
                                    if box is not None and box.isVisible():
                                        box.done(0)
                            def confirm():
                                box=app.activeModalWidget()
                                try:
                                    assert isinstance(box,QMessageBox)
                                    assert box.windowTitle()==i18n.t("report.export_confirm.title")
                                    assert box.textFormat()==Qt.TextFormat.PlainText
                                    expected=i18n.t("report.export_confirm.message")+"\n\n"+i18n.t(
                                        "report.export_confirm.evidence_on" if policy else "report.export_confirm.evidence_off")
                                    if state.report_historical:
                                        expected+="\n\n"+i18n.t("report.export_confirm.historical")
                                        assert fmt=="json"
                                        expected+="\n\n"+i18n.t("report.export_confirm.historical_json")
                                    assert box.text()==expected
                                    labels=[label for label in box.findChildren(QLabel) if label.text()==expected]
                                    assert len(labels)==1
                                    warning=labels[0]
                                    assert warning.isVisible() and warning.textFormat()==Qt.TextFormat.PlainText
                                    assert warning.wordWrap() and warning.width()>0 and warning.height()>0
                                    required=warning.heightForWidth(warning.width())
                                    assert required>0 and warning.height()>=required
                                    assert box.rect().contains(warning.mapTo(box,QPoint(0,0)))
                                    assert box.rect().contains(warning.mapTo(box,QPoint(warning.width()-1,warning.height()-1)))
                                    buttons={b.text():b for b in box.buttons()}
                                    cancel=buttons[i18n.t("report.export_confirm.cancel")]
                                    omit=buttons[i18n.t("report.export_confirm.save_omit")]
                                    include=buttons.get(i18n.t("report.export_confirm.save"))
                                    assert (include is not None) is policy
                                    assert len(buttons)==(3 if policy else 2)
                                    assert box.defaultButton() is cancel and box.escapeButton() is cancel
                                    assert not omit.autoDefault()
                                    if include is not None:
                                        assert not include.autoDefault()
                                    assert box.width()<=window.width() and box.height()<=window.height()
                                    roles=(("cancel",cancel),("omit",omit),("include",include))
                                    for role,button in roles:
                                        if button is None:
                                            assert role=="include" and not policy
                                            continue
                                        assert button.isVisible() and button.isEnabled()
                                        assert button.width()>=button.sizeHint().width(), (
                                            lang,policy,fmt,action,role,button.width(),button.sizeHint().width(),
                                            box.width(),box.height())
                                        assert box.rect().contains(button.mapTo(box,QPoint(0,0)))
                                        assert box.rect().contains(button.mapTo(box,QPoint(button.width()-1,button.height()-1)))
                                    seen.append("confirm")
                                    if action in ("enter","historical-enter"):
                                        QTest.keyClick(box,Qt.Key.Key_Return)
                                    elif action=="escape":
                                        QTest.keyClick(box,Qt.Key.Key_Escape)
                                    elif action=="close":
                                        box.close()
                                    else:
                                        QTimer.singleShot(0,success)
                                        QTest.mouseClick(include if action=="include" else omit,Qt.MouseButton.LeftButton)
                                    assert not box.isVisible()
                                except BaseException as exc:
                                    errors.append(exc)
                                finally:
                                    if box is not None and box.isVisible():
                                        box.done(0)
                            QTimer.singleShot(0,confirm)
                            page.export_buttons[fmt].click()
                            assert not errors,errors
                            assert page._export_owner is None and page._pending_export is None
                            assert state.report is report and settings.get("report_include_evidence") is policy
                            if action=="writer-error":
                                assert seen==["confirm","error"],seen
                                writer.assert_called_once();audit.assert_not_called()
                            elif action in ("include","omit"):
                                assert seen==["confirm","success"],seen
                                writer.assert_called_once()
                                saved,actual_fmt=writer.call_args.args
                                assert actual_fmt==fmt and (saved is report) is (action=="include")
                                audit.assert_called_once()
                            else:
                                assert seen==["confirm"],seen
                                writer.assert_not_called();audit.assert_not_called()
                finally:
                    window.close();window.deleteLater();app.processEvents()
        forbidden.assert_not_called()
        assert not path.exists()
    finally:
        i18n.set_language(old);app.processEvents()


def test_export_owner_released_on_modal_signal_and_receiver_exceptions(monkeypatch,tmp_path):
    # Fake modal and signal failures run through the actual page finally.
    settings=Settings(str(tmp_path/"prefs.json"),{})
    state=SimpleNamespace(report=DiagnosticReport(),report_historical=False)
    page=SimpleNamespace(state=state,_export_settings=settings,_export_owner=None,_pending_export=None,
                         request_export=Mock())
    box=Mock();dialog=Mock()
    include,omit,cancel=Mock(),Mock(),Mock()
    box.return_value=dialog;box.Icon=SimpleNamespace(Warning=1)
    box.ButtonRole=SimpleNamespace(AcceptRole=2,RejectRole=3)
    monkeypatch.setattr(rp,"QMessageBox",box)
    for failure in ("modal","emit","writer"):
        dialog.addButton.side_effect=[include,omit,cancel]
        dialog.exec.side_effect=RuntimeError("synthetic modal failure") if failure=="modal" else None
        dialog.clickedButton.return_value=omit
        def receiver(request):
            assert page._export_owner is request.owner and page._pending_export is request
            if failure=="emit":
                raise RuntimeError("synthetic signal failure")
            assert rp.ReportPage.consume_export_request(page,request)
            assert page._export_owner is request.owner and page._pending_export is None
            rp.ReportPage._confirm_full_export(page,"text")
            raise RuntimeError("synthetic receiver failure after consumption")
        page.request_export.emit.side_effect=receiver
        with pytest.raises(RuntimeError):
            rp.ReportPage._confirm_full_export(page,"json")
        assert page._export_owner is None and page._pending_export is None
    dialog.addButton.side_effect=[include,omit,cancel]
    dialog.exec.side_effect=None;dialog.clickedButton.return_value=cancel
    page.request_export.emit.reset_mock(side_effect=True)
    rp.ReportPage._confirm_full_export(page,"json")
    assert page._export_owner is None and page._pending_export is None
    page.request_export.emit.assert_not_called()
