"""Synthetic rollback confirmation and exact loaded session validation."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from pathlib import Path

import pytest

from core.backup import BackupSession,BackupItem,BackupStore,rollback_confirmation_fingerprint as fp
from core import platform_win as pw
from core.models import ActionResult,ActionState
from core.repair import engine as eng


def sample(n=14):
    return BackupSession("20261223-040000_012345",1797979200.0,"repair","<synthetic>",
                         host="EXAMPLE",items=[BackupItem(str(i),"tcp",f"Item {i}",{"level":"normal","value":i},
                         file_name=f"state/{i}.json",action_id="tcp.autotuning") for i in range(n)])


def test_structured_fingerprint_changes_all_indicated_fields_and_order():
    a=sample();ref=fp(a)
    assert len(ref)==64 and fp(deepcopy(a))==ref
    b=deepcopy(a);b.items[11].payload=dict(reversed(list(b.items[11].payload.items())))
    assert fp(b)==ref
    for mutate in (lambda s: s.items.reverse(),lambda s:setattr(s.items[11],"label","changed"),
                   lambda s:s.items[11].payload.update(value=11.0),lambda s:s.items[1].payload.update(value=True),
                   lambda s:setattr(s.items[0],"file_name","state/alternate.json"),
                   lambda s:setattr(s.items[0],"action_id","tcp.heuristics"),
                   lambda s:setattr(s,"path","<other>"),lambda s:setattr(s,"restored_at",12.0),
                   lambda s:setattr(s,"created_at",1.0),lambda s:setattr(s,"session_id","different")):
        b=deepcopy(a);mutate(b);assert fp(b)!=ref
    a.items[0].payload["value"]=float("nan")
    with pytest.raises(ValueError): fp(a)


def test_worker_rejects_changed_session_before_dispatch_and_keeps_cli(monkeypatch):
    a=sample();b=deepcopy(a);b.items[11].payload["value"]=999
    store=SimpleNamespace(load=Mock(return_value=b),mark_restored=Mock())
    elevation=Mock(return_value=True)
    dispatch=Mock(side_effect=lambda store,session,ctx,item,**kw:ActionResult(
        action_id=item.key,state=ActionState.ROLLED_BACK,verified=True))
    monkeypatch.setattr(pw,"is_elevated",elevation);monkeypatch.setattr(eng,"rollback_item",dispatch)
    engine=eng.RepairEngine(store=store)
    for expected in (fp(a),"invalid",True):
        result=engine.rollback(a.session_id,None,expected_fingerprint=expected)
        assert result.error and not result.results and not result.marked_restored
    assert store.load.call_count==3
    elevation.assert_not_called();dispatch.assert_not_called();store.mark_restored.assert_not_called()
    result=engine.rollback(b.session_id,None,expected_fingerprint=fp(b))
    assert result.marked_restored and len(result.results)==len(b.items) and store.load.call_count==4
    assert all(call.args[1] is b for call in dispatch.call_args_list)
    dispatch.reset_mock();store.mark_restored.reset_mock()
    # Existing CLI/direct callers that don't originate from a GUI remain compatible.
    result=engine.rollback(b.session_id,None)
    assert result.marked_restored and dispatch.call_count==len(b.items) and store.load.call_count==5


def test_gui_full_scrollable_modal_and_no_default_accept(monkeypatch):
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import QApplication,QDialog,QPlainTextEdit,QPushButton,QLabel
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QTest
    from app.ui.pages import backup as page
    from app.ui.theme import QSS
    from app import i18n_en,i18n_zh
    from core import i18n
    app=QApplication.instance() or QApplication(["rollback confirm","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language();a=sample(100)
    for lang in ("en","zh"):
        i18n.set_language(lang)
        for key in (Qt.Key.Key_Return,Qt.Key.Key_Escape,None):
            a.items[0].kind="tcp" if key==Qt.Key.Key_Return else "dns"
            a.items[0].payload.pop("registration_mode",None)
            a.items[1].payload.pop("created_file", None)
            if key is None:
                a.items[0].payload["registration_mode"]="both"
                a.items[1].payload["created_file"]=True
            errors=[]
            def inspect():
                dialog=app.activeModalWidget()
                try:
                    assert isinstance(dialog,QDialog)
                    dialog.setStyleSheet(QSS);dialog.resize(620,420);app.processEvents()
                    panes={w.accessibleName():w for w in dialog.findChildren(QPlainTextEdit)}
                    assert len(dialog.findChildren(QPlainTextEdit))==2
                    assert set(panes)=={i18n.t("backup.confirm_items_accessible"),i18n.t("backup.confirm_warning_accessible")}
                    detail=panes[i18n.t("backup.confirm_items_accessible")]
                    assert detail.isReadOnly() and detail.verticalScrollBar().maximum()>0
                    assert detail.tabChangesFocus()
                    assert detail.toPlainText().splitlines()[-1]=="100. Item 99"
                    assert detail.accessibleName()==i18n.t("backup.confirm_items_accessible")
                    assert len(detail.toPlainText().splitlines())==100
                    heading=i18n.t("backup.confirm_warning_accessible")
                    assert any(label.isVisible() and label.text()==heading for label in dialog.findChildren(QLabel))
                    warnings=panes[heading]
                    expected=[i18n.t("backup.confirm_tail")]
                    if a.items[0].kind=="dns":expected.insert(0,i18n.t("backup.confirm_dns_registration"))
                    if key is None:expected.insert(0,i18n.t("backup.confirm_hosts_created"))
                    assert warnings.isReadOnly() and warnings.isVisible() and warnings.tabChangesFocus()
                    assert warnings.toPlainText()=="\n".join(expected)
                    assert warnings.horizontalScrollBar().maximum()==0
                    warnings.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                    warnings.verticalScrollBar().setValue(warnings.verticalScrollBar().maximum());app.processEvents()
                    assert warnings.viewport().rect().intersects(warnings.cursorRect())
                    detail.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                    detail.verticalScrollBar().setValue(detail.verticalScrollBar().maximum());app.processEvents()
                    assert detail.verticalScrollBar().value()==detail.verticalScrollBar().maximum()
                    assert detail.viewport().rect().intersects(detail.cursorRect())
                    no=[button for button in dialog.findChildren(QPushButton) if button.isDefault()]
                    assert len(no)==1 and no[0].text()==i18n.t("backup.confirm_cancel")
                    if key is None:
                        yes=[button for button in dialog.findChildren(QPushButton) if button.text()==i18n.t("backup.confirm_title")]
                        assert len(yes)==1 and not yes[0].autoDefault()
                        QTest.mouseClick(yes[0],Qt.MouseButton.LeftButton)
                    else:
                        QTest.keyClick(no[0],key)
                    assert not dialog.isVisible()
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    if isinstance(dialog,QDialog) and dialog.isVisible():dialog.reject()
            QTimer.singleShot(0,inspect)
            assert page._confirm_session_rollback(None,a) is (key is None)
            if errors:raise errors[0]
    i18n.set_language(previous)


def test_gui_modal_change_and_reentrancy_do_not_emit(monkeypatch):
    from app.ui.pages import backup
    session=sample();current=deepcopy(session);sent=[];warnings=[]
    window=SimpleNamespace(_current_session=lambda:current,_rollback_confirming=False,
                           request_rollback=SimpleNamespace(emit=lambda *x:sent.append(x)))
    monkeypatch.setattr(backup.QMessageBox,"warning",lambda *a:warnings.append(a))
    def changed(parent,selected):
        backup.BackupPage._do_rollback(window)  # recursive callback must not open second dialog
        current.items[11].payload["level"]="different"
        return True
    monkeypatch.setattr(backup,"_confirm_session_rollback",changed)
    backup.BackupPage._do_rollback(window)
    assert not sent and warnings and not window._rollback_confirming
    current=deepcopy(session)
    def equal_refresh(parent,selected):
        nonlocal current
        current=deepcopy(selected)
        return True
    monkeypatch.setattr(backup,"_confirm_session_rollback",equal_refresh)
    backup.BackupPage._do_rollback(window)
    assert sent==[(session.session_id,fp(session))]
    # An historical completion marker is not proof that the system remains
    # restored. The user may explicitly confirm the same session again.
    current.restored_at=1.0
    digest=fp(current)
    backup.BackupPage._do_rollback(window)
    assert sent[-1]==(session.session_id,digest) and len(sent)==2
