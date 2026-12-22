"""Synthetic report comparisons. No live network or repair operations."""
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import Mock
import gc
import weakref

from app import i18n_en,i18n_zh
from core import i18n
from core.checkup_comparison import (
    KNOWN_CHECK_IDS, ComparisonChange as C, ComparisonState as S, ScopeMismatch,
    compare_checkups,
)
from core.models import CheckResult, DiagnosticReport, Severity

_SCOPE=("full", False, "auto", 1.0, "tw")
_SENTINEL="PRIVATE-DO-NOT-PRESENT"


def _check(cid, sev=Severity.OK, error=""):
    return CheckResult(check_id=cid,title=_SENTINEL,category=_SENTINEL,
                       summary=_SENTINEL,detail=_SENTINEL,evidence={"synthetic":_SENTINEL},
                       severity=sev,error=error)


def _report(*rows, scope=_SCOPE):
    return DiagnosticReport(host=_SENTINEL,checkup_scope=scope,results=list(rows))


def test_rows_are_fixed_identifiers_and_states_only():
    before=_report(_check("adapter",Severity.WARN),_check("ip"),_check("gateway",Severity.INFO),
                   _check("dns_server",Severity.SKIP),_check("dns_resolve",Severity.WARN,_SENTINEL),
                   _check("hosts"),_check("hosts",Severity.OK),_check("proxy"),
                   _check("mtu","warn"),_check(_SENTINEL),_check(["invalid"]))
    after=_report(_check("adapter"),_check("ip",Severity.CRITICAL),_check("gateway",Severity.INFO),
                  _check("dns_server"),_check("dns_resolve"),_check("hosts"),
                  _check("tcp"),_check("mtu"),_check(_SENTINEL))
    c=compare_checkups(before,after)
    assert (c.lower,c.higher,c.same,c.excluded,c.unknown_records)==(1,1,1,6,3)
    assert [(r.check_id,r.before,r.after,r.change) for r in c.rows]==[
        ("ip",S.OK,S.CRITICAL,C.HIGHER),("adapter",S.WARN,S.OK,C.LOWER),
        ("gateway",S.INFO,S.INFO,C.SAME),("dns_server",S.SKIP,S.OK,C.EXCLUDED),
        ("dns_resolve",S.FAILED,S.OK,C.EXCLUDED),("hosts",S.DUPLICATE,S.OK,C.EXCLUDED),
        ("proxy",S.OK,S.MISSING,C.EXCLUDED),("tcp",S.MISSING,S.OK,C.EXCLUDED),
        ("mtu",S.INVALID,S.OK,C.EXCLUDED),
    ]
    assert _SENTINEL not in repr(asdict(c))
    ref=weakref.ref(before);del before;gc.collect()
    assert ref() is None
    assert _SENTINEL not in repr(c)


def test_whitelist_matches_detection_registry_and_translation_catalogs():
    from core.registry import CHECK_COST, load_checks
    from core.scenarios import checks_for
    assert set(KNOWN_CHECK_IDS)==set(CHECK_COST)==set(checks_for("full"))=={c.check_id for c in load_checks()}
    assert len(KNOWN_CHECK_IDS)==len(set(KNOWN_CHECK_IDS))
    for catalog in (i18n_en.CATALOG,i18n_zh.CATALOG):
        assert all("check."+cid+".title" in catalog for cid in KNOWN_CHECK_IDS)
    a=_report(*[_check(cid) for cid in KNOWN_CHECK_IDS])
    b=_report(*[_check(cid,Severity.WARN) for cid in reversed(KNOWN_CHECK_IDS)])
    c=compare_checkups(a,b)
    assert c.higher==len(KNOWN_CHECK_IDS) and tuple(r.check_id for r in c.rows)==KNOWN_CHECK_IDS
    assert len(c.rows)==len(KNOWN_CHECK_IDS)


def test_scope_is_fail_closed_unknown_records_and_no_export_mutation():
    for scope in (None, (), (1,False,"auto",1.0,"tw"),("full",0,"auto",1.0,"tw"),
                  ("full",False,"auto",float("nan"),"tw"),("full",False,"auto",True,"tw"),
                  ("full",False,"auto",float("inf"),"tw"),("full",False,"auto",1.0,"")):
        a=_report(_check("adapter"),scope=scope);b=_report(_check("adapter"),scope=scope)
        result=compare_checkups(a,b)
        assert not result.comparable_scope and result.mismatches==(ScopeMismatch.MISSING_SCOPE,)
        assert not result.rows and result.unknown_records==0
    a=_report(_check(_SENTINEL));b=_report(_check(_SENTINEL,Severity.WARN))
    aa,bb=a.to_json(),b.to_json()
    result=compare_checkups(a,b)
    assert result.comparable_scope and not result.rows and result.unknown_records==2
    assert (a.to_json(),b.to_json())==(aa,bb)
    assert _SENTINEL not in repr(result)


def test_state_uses_only_immediately_preceding_historical_snapshot(monkeypatch):
    from app.ui import state as st
    from core import rootcause
    monkeypatch.setattr(st,"BackupStore",lambda:Mock())
    monkeypatch.setattr(rootcause,"analyze",lambda _:None)
    state=st.AppState()
    a=_report(_check("adapter",Severity.WARN));b=_report(_check("adapter"));c=_report(_check("adapter",Severity.INFO))
    state.set_report(a);assert state.checkup_comparison is None
    state.mark_report_historical();state.set_report(b)
    assert state.checkup_comparison.rows[0].change is C.LOWER
    ref=weakref.ref(a);del a;gc.collect();assert ref() is None
    state.set_report(c);assert state.checkup_comparison is None
    state.mark_report_historical();state.mark_report_historical()
    assert state.checkup_comparison is None
    state.set_report(c);assert state.checkup_comparison is None
    state.mark_report_historical();state.set_report(b)
    assert state.checkup_comparison.rows[0].before is S.INFO
    state.mark_report_historical();assert state.checkup_comparison is None


def test_real_report_page_scrollable_rows_and_lifecycle(monkeypatch):
    from PySide6.QtCore import QObject, Signal, QTimer, QPoint, QRect, Qt
    from PySide6.QtWidgets import QApplication,QDialog,QPlainTextEdit
    from PySide6.QtTest import QTest
    from app.ui.pages import report as rp
    from app.ui.theme import QSS
    monkeypatch.setattr(rp,"read_audit",lambda *a,**kw:[])
    app=QApplication.instance() or QApplication(["comparison-rows","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    class State(QObject):
        report_changed=Signal(object)
        report_invalidated=Signal()
    state=State()
    a=_report(*[_check(cid,Severity.WARN) for cid in KNOWN_CHECK_IDS])
    b=_report(*[_check(cid,Severity.OK) for cid in KNOWN_CHECK_IDS])
    state.report=b;state.report_historical=False;state.checkup_comparison=compare_checkups(a,b)
    page=rp.ReportPage(state);page.setStyleSheet(QSS)

    def open_and_inspect(expected, invalidate=None):
        errors=[];seen=[]
        def inspect():
            dialog=app.activeModalWidget()
            try:
                assert isinstance(dialog,QDialog) and dialog is page._comparison_dialog
                details=dialog.findChild(QPlainTextEdit)
                assert details.isReadOnly() and details.toPlainText().splitlines()==expected
                assert details.accessibleName()==dialog.windowTitle()==i18n.t("report.comparison_details")
                assert _SENTINEL not in details.toPlainText() and "⟦" not in details.toPlainText()
                if len(expected)>10:
                    # Deliberately reduce the dialog to prove the detail area can scroll.
                    details.setMaximumHeight(100);app.processEvents()
                    assert details.verticalScrollBar().maximum()>0
                if invalidate:
                    invalidate()
                    assert not dialog.isVisible()
                else:
                    QTest.keyClick(dialog,Qt.Key.Key_Escape)
                seen.append(True)
            except BaseException as exc:
                errors.append(exc)
            finally:
                if isinstance(dialog,QDialog) and dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(0,inspect)
        page.comparison_button.click()
        if errors:
            raise errors[0]
        assert seen==[True] and page._comparison_dialog is None

    def rect(widget):
        return QRect(widget.mapTo(page,QPoint(0,0)),widget.size())

    try:
        page.resize(822,600);page.show();app.processEvents()
        for lang in ("en","zh"):
            i18n.set_language(lang);page.retranslate()
            for height in (600,540):
                page.resize(822,height);app.processEvents()
                buttons=[*page.export_buttons.values(),page.comparison_button]
                assert all(w.isVisible() and page.rect().contains(rect(w)) for w in buttons)
                assert all(not rect(a).intersects(rect(b)) for i,a in enumerate(buttons) for b in buttons[i+1:])
                assert rect(page.comparison_summary).bottom()<min(rect(w).top() for w in buttons)
                assert page.feedback_button.isVisible() and page.table.isVisible()
            expected=[i18n.t("report.comparison_row",name=i18n.t("check."+cid+".title"),
                             before=i18n.t("sev.warn"),after=i18n.t("sev.ok"),
                             change=i18n.t("report.comparison_change.lower")) for cid in KNOWN_CHECK_IDS]
            open_and_inspect(expected)
        def historical():
            state.report_historical=True;state.checkup_comparison=None
            state.report_invalidated.emit();page.on_report(b)
        open_and_inspect(expected,historical)
        assert page.comparison_button.isHidden() and page.comparison_summary.isHidden()
        state.report_historical=False;state.checkup_comparison=compare_checkups(a,b);page.on_report(b)
        def replacement():
            state.report=a;state.checkup_comparison=None;state.report_changed.emit(a)
        open_and_inspect(expected,replacement)
        assert page.comparison_button.isHidden() and page.comparison_summary.isHidden()
        state.report=b;state.checkup_comparison=compare_checkups(_report(_check("adapter"),scope=None),b);page.on_report(b)
        assert page.comparison_button.isHidden()
        state.checkup_comparison=compare_checkups(_report(_check(_SENTINEL)),_report(_check(_SENTINEL)));page.on_report(b)
        assert page.comparison_button.isHidden() and i18n.t("report.comparison_unknown_records",n=2) in page.comparison_summary.text()
        state.checkup_comparison=compare_checkups(_report(_check("adapter",Severity.SKIP)),_report(_check("adapter")))
        page.on_report(b)
        assert not page.comparison_button.isHidden()
        assert i18n.t("report.comparison_counts",lower=0,higher=0,same=0,excluded=1) in page.comparison_summary.text()
        open_and_inspect([i18n.t("report.comparison_row",name=i18n.t("check.adapter.title"),
                                  before=i18n.t("sev.skip"),after=i18n.t("sev.ok"),
                                  change=i18n.t("report.comparison_change.excluded"))])
        state.report=None;page.retranslate()
        assert page.comparison_button.isHidden()
    finally:
        page.close();page.deleteLater();i18n.set_language(previous);app.processEvents()
