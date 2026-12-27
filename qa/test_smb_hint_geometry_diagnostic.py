"""Isolated synthetic-only SMB hint geometry diagnostic; not a product acceptance test."""
from __future__ import annotations

import json
import runpy
import socket
import subprocess
from pathlib import Path
from unittest.mock import Mock


def test_smb_hint_original_scroll_and_natural_height_diagnostic(tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
    from app import i18n_en, i18n_zh
    from app.ui import main_window as mw, state as st
    from core import i18n, platform_win as pw
    from core.settings import Settings

    app=QApplication.instance() or QApplication(["smb-main","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    # Only broaden the original fixture's safety boundaries; the exact
    # first zh->en window/show/scroll sequence is below, never a provider.
    forbidden=Mock(side_effect=AssertionError("Unexpected provider/process/network"))
    for obj,attr in ((pw,"run_ps_json"),(pw,"run_ps"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(pw,"computer_name",lambda:"SYNTHETIC-PC")
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(mw,"read_owned_policy",forbidden)
    # Reuse the exact immutable product text/safety assertions, not a copy.
    base_test=Path(__file__).resolve().parents[1]/"tests/test_smb_client_policy.py"
    text_guard=runpy.run_path(str(base_test))["_assert_manual_guest_hint"]

    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    scroll=page._scenario_scroll;hint=page.smb_policy_hint

    def raw():
        # Raw geometry only, before any hint/cache introspection.
        viewport=scroll.viewport();inner=scroll.widget()
        top=hint.mapTo(viewport,QPoint(0,0))
        bottom=hint.mapTo(viewport,QPoint(hint.width()-1,hint.height()-1))
        at=hint.mapTo(inner,QPoint(0,0))
        v=scroll.verticalScrollBar();h=scroll.horizontalScrollBar()
        return dict(window_w=window.width(),window_h=window.height(),
                    viewport_w=viewport.width(),viewport_h=viewport.height(),
                    inner_w=inner.width(),inner_h=inner.height(),
                    hint_w=hint.width(),hint_h=hint.height(),
                    hint_min_h=hint.minimumHeight(),hint_min_w=hint.minimumWidth(),
                    top_x=top.x(),top_y=top.y(),bottom_x=bottom.x(),bottom_y=bottom.y(),
                    inner_x=at.x(),inner_y=at.y(),
                    v_min=v.minimum(),v_max=v.maximum(),v_value=v.value(),
                    h_min=h.minimum(),h_max=h.maximum(),h_value=h.value(),
                    hint_timer=hint._height_update.isActive(),visible=hint.isVisible())

    def emit(phase,lang,record):
        # All keys and phase labels are fixed, and values are only bounded
        # widget geometry, counters, booleans or enumerated diagnostic status.
        print("QA_SMB_GEOMETRY "+json.dumps(dict(phase=phase,locale=lang,**record),
                                           sort_keys=True,separators=(",",":")),flush=True)

    def original_checks():
        # Original short-circuit order; retain the first result independently.
        # Later checks not reached remain NOT_REACHED rather than waived.
        result=dict(minimum_ok="NOT_REACHED",top_ok="NOT_REACHED",bottom_ok="NOT_REACHED",
                    hfw_positive="NOT_REACHED",height_ok="NOT_REACHED")
        try:
            required=hint.heightForWidth(hint.width())
            result["actual_hfw_first"]=required
            result["minimum_ok"]=hint.minimumHeight()==required
            assert result["minimum_ok"]
            top=hint.mapTo(scroll.viewport(),QPoint(0,0))
            bottom=hint.mapTo(scroll.viewport(),QPoint(hint.width()-1,hint.height()-1))
            result["top_ok"]=scroll.viewport().rect().contains(top)
            assert result["top_ok"]
            result["bottom_ok"]=scroll.viewport().rect().contains(bottom)
            assert result["bottom_ok"]
            result["hfw_positive"]=hint.heightForWidth(hint.width())>0
            assert result["hfw_positive"]
            result["height_ok"]=hint.height()>=hint.heightForWidth(hint.width())
            assert result["height_ok"]
        except AssertionError:
            result["original"]="FAIL"
        else:
            result["original"]="PASS"
        return result

    def natural_height(width):
        # Same independent natural-label witness as the existing actual Qt
        # DNS/IPv4 neighbor tests; no current owned minimum copied.
        ref=QLabel(hint.parentWidget())
        try:
            ref.setObjectName(hint.objectName())
            ref.setStyleSheet(hint.styleSheet())
            ref.setFont(hint.font())
            ref.setTextFormat(hint.textFormat())
            ref.setWordWrap(hint.wordWrap())
            ref.setAlignment(hint.alignment())
            ref.setMargin(hint.margin())
            ref.setIndent(hint.indent())
            ref.setFrameStyle(hint.frameStyle())
            ref.setContentsMargins(hint.contentsMargins())
            ref.setTextInteractionFlags(hint.textInteractionFlags())
            ref.setSizePolicy(hint.sizePolicy())
            ref.setText(hint.text());ref.ensurePolished()
            assert ref.minimumHeight()==ref.minimumWidth()==0
            assert ref.font()==hint.font() and ref.fontMetrics().lineSpacing()==hint.fontMetrics().lineSpacing()
            assert ref.contentsMargins()==hint.contentsMargins()
            assert ref.frameWidth()==hint.frameWidth() and ref.margin()==hint.margin() and ref.indent()==hint.indent()
            assert ref.alignment()==hint.alignment() and ref.wordWrap()==hint.wordWrap()
            assert ref.textFormat()==hint.textFormat() and ref.text()==hint.text()
            value=ref.heightForWidth(width)
            assert value>0 and hint.wordWrap() and hint.textFormat()==Qt.TextFormat.PlainText
            return value
        finally:ref.deleteLater()

    def measured():
        before=raw();data=dict(before)
        required=hint.heightForWidth(hint.width())
        natural=natural_height(data["hint_w"])
        data.update(actual_hfw=required,natural_hfw=natural,
                    inflation=hint.minimumHeight()>natural,
                    natural_fits=(natural<=data["viewport_h"] and data["hint_w"]<=data["viewport_w"]),
                    rectangle_fits=(data["hint_h"]<=data["viewport_h"] and data["hint_w"]<=data["viewport_w"]),
                    fully_visible=(0<=data["top_x"]<=data["bottom_x"]<data["viewport_w"]
                                   and 0<=data["top_y"]<=data["bottom_y"]<data["viewport_h"]))
        data["raw_unchanged_by_measure"]=raw()==before
        return data

    def settle(phase):
        # No reposition or retry here; bounded event drain and two identical
        # raw samples with owned hint timer inactive. Unknown on nonconvergence.
        previous=None;sample=None
        for number in range(1,11):
            app.processEvents();QTest.qWait(3);app.processEvents()
            sample=raw()
            if previous==sample and not sample["hint_timer"]:
                emit(phase,"en",dict(stable=True,samples=number,**sample))
                return sample
            previous=sample
        emit(phase,"en",dict(stable=False,samples=10,**sample))
        return None

    try:
        original={};original_raw={}
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            text_guard(page,lang)
            # Exact original first sequence: 30 ms and processEvents,
            # ensureWidgetVisible(hint) with default margins, processEvents.
            QTest.qWait(30);app.processEvents()
            pre=raw()
            scroll.ensureWidgetVisible(hint);app.processEvents()
            result=original_checks()
            post=raw()
            # Emit after the original sequence so no independent label/size
            # hint traversal can perturb the original zh->en transition.
            original[lang]=result["original"];original_raw[lang]=post
            emit("PRE_ORIGINAL_ENSURE",lang,pre)
            emit("POST_ORIGINAL_ENSURE",lang,post)
            emit("ORIGINAL_ASSERTIONS",lang,result)
            assert finished.count()==cancelled.count()==0 and not window._runner.busy
            assert page._smb_policy is None and not page.btn_smb_details.isEnabled()

        # Only after BOTH original locale sequences, settle passively before
        # creating the independent label to avoid perturbing the drift witness.
        # Never re-run the original test or edit product UI.
        stable=settle("PASSIVE_STABLE")
        center="NOT_ATTEMPTED"
        if stable is not None:
            prior=original_raw["en"]
            original_natural=natural_height(prior["hint_w"])
            emit("ORIGINAL_EN_NATURAL_RECONSTRUCTION","en",dict(hint_w=prior["hint_w"],
                hint_h=prior["hint_h"],hint_min_h=prior["hint_min_h"],viewport_h=prior["viewport_h"],
                natural_hfw=original_natural,inflation=prior["hint_min_h"]>original_natural,
                natural_fits=original_natural<=prior["viewport_h"],raw_unchanged_by_measure=raw()==stable))
            passive=measured();emit("PASSIVE_MEASURE","en",passive)
            # Exact widget rectangle may be legitimately reached only if its
            # full actual geometry fits; never hide/crop/remove text or alter
            # dimensions. One bounded positioning, no repeated scroll retry.
            if (passive["raw_unchanged_by_measure"] and raw()==stable
                    and not passive["fully_visible"] and passive["rectangle_fits"]
                    and 0<passive["hint_w"] and 0<passive["hint_h"]):
                mid=hint.mapTo(scroll.widget(),QPoint(hint.width()//2,hint.height()//2))
                scroll.ensureVisible(mid.x(),mid.y(),(hint.width()+1)//2,(hint.height()+1)//2)
                emit("CENTER_REQUEST","en",raw())
                after=settle("CENTER_STABLE")
                if after is None:center="UNSTABLE"
                else:
                    centered=measured();emit("CENTER_MEASURE","en",centered)
                    checked=original_checks()
                    emit("CENTER_ASSERTIONS","en",checked)
                    center="PASS" if checked["original"]=="PASS" else "FAIL"
        assert state.report is None and not prefs.get_bool("allow_network_probe")
        assert finished.count()==cancelled.count()==0 and not window._runner.busy
        forbidden.assert_not_called()
        print("QA_SMB_GEOMETRY_RECEIPT "+json.dumps(dict(original_zh=original["zh"],original_en=original["en"],
                  passive="STABLE" if stable is not None else "UNSTABLE",center=center,
                  status="DIAGNOSTIC_ONLY"),sort_keys=True,separators=(",",":")),flush=True)
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()
