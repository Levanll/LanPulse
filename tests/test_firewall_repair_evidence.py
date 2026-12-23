"""Synthetic firewall observations and receipts; no system queries or setters."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw
from core.backup import BackupItem, BackupSession, rollback_confirmation_fingerprint
from core.firewall_repair_evidence import parse_firewall_profiles_strict, snapshot_profiles
from core.models import ActionResult, ActionState
from core.repair import base, engine, firewall_actions as actions, rollback

SAVED = {"domain": "OFF", "private": "ON", "public": "OFF"}
ALL_ON = dict.fromkeys(SAVED, "ON")
SHOW = ["netsh", "advfirewall", "show", "allprofiles"]


def _english(values=SAVED):
    return "\n".join(f"{name.title()} Profile Settings:\n-----\nState                 {value}\nFirewall Policy BlockInbound,AllowOutbound"
                     for name, value in values.items()) + "\nOk.\n"


def _item(payload=None, kind="firewall", key="firewall:profiles"):
    return BackupItem(key=key, kind=kind, label="Synthetic", payload={"profiles": deepcopy(SAVED)} if payload is None else payload)


def _session(*items):
    return BackupSession("20261223-040000_012345", 1797979200.0, "repair", "<synthetic>", items=list(items))


def test_firewall_repair_parser_full_en_zh():
    assert parse_firewall_profiles_strict(_english()) == SAVED
    zh = "域配置文件 设置：\n状态  关闭\n专用配置文件设置:\n状态：启用\n公用配置文件 设置:\n状态\t关闭\n确定。"
    assert parse_firewall_profiles_strict(zh) == SAVED
    assert parse_firewall_profiles_strict(_english(dict(reversed(list(SAVED.items()))))) == SAVED
    assert parse_firewall_profiles_strict(_english().replace("State                 ", "State : ")) == SAVED


def test_firewall_repair_parser_rejects_ambiguous_and_bad_framing():
    good = _english()
    for bad in (None, True, "", "x"*32769, good+"State ON\n", "State : ON\n"+good,
                good.replace("State                 OFF", "State : OFF\nState : OFF", 1),
                good.replace("State                 OFF", "State : OFF\nState : ON", 1),
                good.replace("State                 OFF", "State : OFF extra", 1),
                good.replace("State                 OFF", "State : unknown\nState : OFF", 1),
                good.replace("State                 OFF", "State??\nState : OFF", 1),
                good.replace("Domain Profile Settings:", "not Domain Profile Settings:"),
                good.replace("Domain Profile Settings:", "Domain ProfileX Settings:\nDomain Profile Settings:"),
                good.replace("Domain Profile Settings:", "Domain Profile Settings:\nDomain Profile Settings:"),
                good.replace("Domain Profile Settings:\n-----\nState                 OFF\n",""),
                good.replace("State                 OFF\n", "", 1),
                good+"Error: access denied\n", good+"拒绝访问\n",
                good+"An error occurred while processing.\n", good+"The following error occurred: PRIVATE\n",
                good.replace("Public Profile Settings:", "Publıc Profile Settings:"),
                good.replace("State                 OFF", "ſtate                 OFF", 1),
                good.replace("State                 OFF", "State : oﬀ", 1)):
        with pytest.raises(ValueError):
            parse_firewall_profiles_strict(bad)


def test_existing_read_command_and_failed_preview_backup_apply_verify_no_setter(monkeypatch):
    call = Mock()
    monkeypatch.setattr(pw,"run_cmd",call)
    setter = Mock()
    monkeypatch.setattr(actions,"netsh_firewall_set",setter)
    a = actions.FirewallEnsureEnabledAction()
    store = Mock()
    for bad in [(0,_english()+"State : ON"),(0,None),(0,42),(1,"PRIVATE "+_english()),(-1,"PRIVATE timeout"),
                (0,"Error: PRIVATE\n"+_english()),(0,_english()+"An error occurred. PRIVATE\n")]:
        call.return_value = bad
        with pytest.raises(RuntimeError) as preview_error:
            a.preview(None)
        with pytest.raises(RuntimeError) as backup_error:
            a.backup(store,None,None)
        assert "PRIVATE" not in str(preview_error.value) and "PRIVATE" not in str(backup_error.value)
        result = a.apply(None)
        assert result.state is ActionState.FAILED and result.verified is False
        assert a.verify(None)[0] is False
    store.capture_state.assert_not_called()
    setter.assert_not_called()
    assert all(c.args == (SHOW,) and c.kwargs == {"timeout":25} for c in call.call_args_list)


def test_valid_enable_unchanged_commands_and_partial_failure(monkeypatch):
    command = Mock(return_value=(0,_english()))
    monkeypatch.setattr(pw,"run_cmd",command)
    setter = Mock(side_effect=["PRIVATE synthetic raw output", RuntimeError("PRIVATE synthetic failure")])
    monkeypatch.setattr(actions,"netsh_firewall_set",setter)
    a = actions.FirewallEnsureEnabledAction()
    store = Mock()
    assert a.backup(store,None,None) == ["firewall:profiles"]
    assert store.capture_state.call_args.kwargs["payload"] == {"profiles": SAVED}
    result = a.apply(None)
    assert result.state is ActionState.FAILED and result.verified is False
    assert [c.args for c in setter.call_args_list] == [("domain",True),("public",True)]
    from core.i18n import t
    assert result.detail == [t("repair.firewall.command_returned",profile=t("profile.domain"))]
    assert "PRIVATE" not in result.message and all("PRIVATE" not in x for x in result.detail)
    setter.reset_mock(side_effect=True);setter.return_value=""
    result = a.apply(None)
    assert result.state is ActionState.APPLIED and result.verified is None
    assert [c.args for c in setter.call_args_list] == [("domain",True),("public",True)]
    assert a.verify(None)[0] is False
    command.return_value=(0,_english(ALL_ON))
    assert a.verify(None)[0] is True
    setter.reset_mock()
    assert a.apply(None).state is ActionState.SKIPPED
    setter.assert_not_called()


def test_snapshot_shape_and_invalid_restore_no_effect(monkeypatch):
    read, write = Mock(), Mock()
    monkeypatch.setattr(rollback,"read_firewall_profiles",read)
    monkeypatch.setattr(rollback,"netsh_firewall_set",write)
    assert snapshot_profiles("firewall","firewall:profiles",{"profiles":SAVED}) == SAVED
    for item in (_item({"profiles":{"domain":"ON"}}), _item({"profiles":{**SAVED,"extra":"ON"}}),
                 _item({"profiles":{**SAVED,"domain":False}}), _item({"profiles":{**SAVED,"domain":"off"}}),
                 _item({"profiles":SAVED,"other":"value"}), _item(key="wrong"),_item(kind="tcp")):
        result = rollback.rollback_item(None,None,None,item,elevated=True)
        assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    read.assert_not_called();write.assert_not_called()


def test_restore_preflight_and_exact_readback(monkeypatch):
    cmd = Mock(return_value=(0,_english(ALL_ON)))
    monkeypatch.setattr(pw,"run_cmd",cmd)
    write = Mock()
    monkeypatch.setattr(rollback,"netsh_firewall_set",write)
    item = _item()
    for readback in [SAVED,{**SAVED,"domain":"ON"},{**SAVED,"public":"ON"},{**SAVED,"private":"OFF"}]:
        cmd.reset_mock();write.reset_mock()
        cmd.side_effect=[(0,_english(ALL_ON)),(0,_english(readback))]
        result=rollback.rollback_item(None,None,None,item,elevated=True)
        ok=readback==SAVED
        assert result.state is (ActionState.ROLLED_BACK if ok else ActionState.ROLLBACK_FAILED)
        assert result.verified is ok
        assert [c.args for c in write.call_args_list]==[("domain",False),("private",True),("public",False)]
        assert cmd.call_count==2 and all(c.args==(SHOW,) for c in cmd.call_args_list)
    for sequence, expected_writes in [([(0,"bad")],0), ([(0,_english(ALL_ON)),(0,_english()+"State : ON")],3),
                                         ([(0,_english(ALL_ON)),(-1,"timeout")],3)]:
        cmd.reset_mock();write.reset_mock();cmd.side_effect=sequence
        result=rollback.rollback_item(None,None,None,item,elevated=True)
        assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
        assert write.call_count==expected_writes


def test_restore_partial_setter_failure_no_retry_and_non_elevated_skip(monkeypatch):
    read=Mock(return_value=ALL_ON);write=Mock(side_effect=["",RuntimeError("synthetic")])
    monkeypatch.setattr(rollback,"read_firewall_profiles",read)
    monkeypatch.setattr(rollback,"netsh_firewall_set",write)
    result=rollback.rollback_item(None,None,None,_item(),elevated=False)
    assert result.state is ActionState.SKIPPED
    read.assert_not_called();write.assert_not_called()
    result=rollback.rollback_item(None,None,None,_item(),elevated=True)
    assert result.state is ActionState.ROLLBACK_FAILED and result.verified is False
    assert [c.args for c in write.call_args_list]==[("domain",False),("private",True)]
    assert read.call_count==1


def test_engine_rollback_failed_readback_not_marked_restored(monkeypatch):
    read=Mock(side_effect=[ALL_ON,ALL_ON]);write=Mock()
    monkeypatch.setattr(rollback,"read_firewall_profiles",read)
    monkeypatch.setattr(rollback,"netsh_firewall_set",write)
    monkeypatch.setattr(pw,"is_elevated",lambda:True)
    session=_session(_item());store=Mock();store.load.return_value=session
    report=engine.RepairEngine(store=store).rollback(session.session_id,None,expected_fingerprint=rollback_confirmation_fingerprint(session))
    assert report.fail_count==1 and report.ok_count==0 and not report.marked_restored
    assert report.results[0].verified is False
    store.mark_restored.assert_not_called()
    from core.i18n import t
    lines=engine.rollback_summary_lines(report)
    assert t("repair.firewall.rollback_hint") in lines
    assert not any("可直接重试" in line for line in lines)


def test_repair_summary_mixed_firewall_cautions(monkeypatch):
    from core.i18n import t
    for extras in ([],[ActionResult(action_id="proxy.reset",state=ActionState.FAILED)],
                   [ActionResult(action_id="dns.flush_cache",state=ActionState.APPLIED)],
                   [ActionResult(action_id="adapter.renew_dhcp",state=ActionState.APPLIED)]):
        report=engine.RepairReport(session_id="synthetic",partial=True,
             results=[ActionResult(action_id="firewall.ensure_enabled",state=ActionState.FAILED)]+extras)
        lines=engine.repair_summary_lines(report)
        assert t("repair.firewall.partial_hint",session="synthetic") in lines
        assert not any("建议到「备份与回滚」回滚本次会话" in line for line in lines)
        if any(x.action_id=="proxy.reset" for x in extras):
            assert t("repair.proxy_scope.partial_backup_hint",session="synthetic") in lines


def test_gui_firewall_confirmation_off_warning_and_fingerprint(monkeypatch):
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import QApplication,QDialog,QPlainTextEdit,QPushButton
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QTextCursor
    from app.ui.pages import backup
    from app import i18n_en,i18n_zh
    from core import i18n
    app=QApplication.instance() or QApplication(["firewall confirm","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    previous=i18n.get_language()
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang)
            session=_session(_item())
            labels=i18n.t("sep.list").join(i18n.t("profile."+key) for key in ("domain","public"))
            expected=i18n.t("backup.confirm_firewall_off",profiles=labels)
            assert backup._firewall_restore_warning(session)==expected
            assert backup._firewall_restore_warning(_session(_item({"profiles":ALL_ON})))==""
            for key in (Qt.Key.Key_Return,Qt.Key.Key_Escape,None):
                failures=[]
                def inspect():
                    dialog=app.activeModalWidget()
                    try:
                        assert isinstance(dialog,QDialog)
                        panes={x.accessibleName():x for x in dialog.findChildren(QPlainTextEdit)}
                        warning=panes[i18n.t("backup.confirm_warning_accessible")]
                        assert warning.isReadOnly() and warning.isVisible()
                        assert warning.toPlainText()==expected+"\n"+i18n.t("backup.confirm_tail")
                        warning.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                        assert warning.viewport().rect().intersects(warning.cursorRect())
                        no=[x for x in dialog.findChildren(QPushButton) if x.isDefault()]
                        assert len(no)==1 and no[0].text()==i18n.t("backup.confirm_cancel")
                        if key is None:
                            yes=[x for x in dialog.findChildren(QPushButton) if x.text()==i18n.t("backup.confirm_title")]
                            assert len(yes)==1 and not yes[0].autoDefault()
                            QTest.mouseClick(yes[0],Qt.MouseButton.LeftButton)
                        else:
                            QTest.keyClick(no[0],key)
                    except BaseException as exc:
                        failures.append(exc)
                    finally:
                        if isinstance(dialog,QDialog) and dialog.isVisible():dialog.reject()
                QTimer.singleShot(0,inspect)
                assert backup._confirm_session_rollback(None,session) is (key is None)
                if failures:raise failures[0]
            sent=[];warnings=[];current=deepcopy(session)
            window=SimpleNamespace(_current_session=lambda:current,_rollback_confirming=False,
                request_rollback=SimpleNamespace(emit=lambda *x:sent.append(x)))
            monkeypatch.setattr(backup.QMessageBox,"warning",lambda *x:warnings.append(x))
            original=backup._confirm_session_rollback
            def change(*args):
                current.items[0].payload["profiles"]["domain"]="ON"
                return True
            monkeypatch.setattr(backup,"_confirm_session_rollback",change)
            backup.BackupPage._do_rollback(window)
            assert warnings and not sent
            current.items[0].payload={"profiles":{"domain":"OFF"}}
            warnings.clear()
            backup.BackupPage._do_rollback(window)
            assert warnings and not sent
            monkeypatch.setattr(backup,"_confirm_session_rollback",original)
    finally:
        i18n.set_language(previous)
