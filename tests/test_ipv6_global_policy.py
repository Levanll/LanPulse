"""Synthetic global IPv6 configuration only; do not read the real registry."""
from dataclasses import asdict
from threading import Event, Lock, Thread
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock
import sys

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, ipv6_global_policy as policy

Snapshot = policy.IPv6PolicySnapshot
STATES = ("explicit_default", "prefer_ipv4", "tunnels_disabled", "native_disabled",
          "native_tunnels_disabled", "broad_disabled", "absent", "other_mask",
          "outside_range", "malformed", "unavailable")


def test_all_masks_strict_type_and_closed_category():
    expected = {0: "explicit_default", 32: "prefer_ipv4", 1: "tunnels_disabled",
                16: "native_disabled", 17: "native_tunnels_disabled", 255: "broad_disabled"}
    for value in range(256):
        result = policy._classify((value, 4), 4)
        assert result == Snapshot(expected.get(value, "other_mask"))
        assert policy.valid_result(result) and asdict(result) == {"state": result.state}
    for value in (256, 0xffffffff):
        assert policy._classify((value, 4), 4) == Snapshot("outside_range")

    class SubInt(int): pass
    class SubTuple(tuple): pass
    for record in (None, [], [0, 4], (0,), (0, 4, 0), SubTuple((0, 4)),
                   (True, 4), (0, True), (SubInt(0), 4), (0, SubInt(4)),
                   (0, "4"), (0, 11), (0, 1), (0, 3), (0, 4.0),
                   ("0", 4), (b"PRIVATE", 4), (0.0, 4), (-1, 4), (0x100000000, 4)):
        assert policy._classify(record, 4) == Snapshot("malformed")
    assert not policy.valid_result(SimpleNamespace(state="explicit_default"))
    assert not policy.valid_result(Snapshot("PRIVATE"))
    assert not policy.valid_result(Snapshot(True))


def _fake_reg(record=(32, 4)):
    reg = Mock()
    reg.HKEY_LOCAL_MACHINE = object()
    reg.KEY_QUERY_VALUE = 1
    reg.REG_DWORD = 4
    handle = MagicMock()
    key = object()
    handle.__enter__.return_value = key
    handle.__exit__.return_value = False
    reg.OpenKey.return_value = handle
    reg.QueryValueEx.return_value = record
    return reg, handle, key


def test_fake_registry_fixed_one_query_and_close_only():
    reg, handle, key = _fake_reg()
    assert policy._read_registry(reg) == Snapshot("prefer_ipv4")
    reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters", 0, reg.KEY_QUERY_VALUE)
    reg.QueryValueEx.assert_called_once_with(key, "DisabledComponents")
    handle.__enter__.assert_called_once_with()
    handle.__exit__.assert_called_once_with(None, None, None)
    assert [call[0] for call in reg.method_calls] == ["OpenKey", "QueryValueEx"]


def test_missing_only_query_after_successful_close_and_other_errors():
    for error, expected in ((FileNotFoundError("PRIVATE"), "absent"),
                            (PermissionError("PRIVATE"), "unavailable"),
                            (OSError("PRIVATE"), "unavailable"),
                            (RuntimeError("PRIVATE"), "unavailable")):
        reg, handle, _ = _fake_reg()
        reg.QueryValueEx.side_effect = error
        assert policy._read_registry(reg) == Snapshot(expected)
        handle.__exit__.assert_called_once()
    for code, exception_type, expected in ((2, OSError, "absent"),
                                            (5, FileNotFoundError, "unavailable")):
        reg, handle, _ = _fake_reg()
        exc = exception_type("PRIVATE")
        exc.winerror = code
        reg.QueryValueEx.side_effect = exc
        assert policy._read_registry(reg) == Snapshot(expected)
        handle.__exit__.assert_called_once()
    reg, handle, _ = _fake_reg()
    reg.OpenKey.side_effect = FileNotFoundError("PRIVATE")
    assert policy._read_registry(reg) == Snapshot()
    reg.QueryValueEx.assert_not_called()
    for missing in (False, True):
        reg, handle, _ = _fake_reg()
        if missing:
            reg.QueryValueEx.side_effect = FileNotFoundError("PRIVATE")
        handle.__exit__.side_effect = OSError("PRIVATE")
        assert policy._read_registry(reg) == Snapshot()
        handle.__exit__.assert_called_once()
    reg, handle, _ = _fake_reg()
    handle.__enter__.side_effect = PermissionError("PRIVATE")
    assert policy._read_registry(reg) == Snapshot()
    reg.QueryValueEx.assert_not_called()


def test_local_platform_and_registry_import_boundary(monkeypatch):
    reg, _, _ = _fake_reg((0xff, 4))
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(policy, "sys", SimpleNamespace(platform="linux"))
    assert policy._read_local() == policy.read_ipv6_global_policy() == Snapshot()
    reg.OpenKey.assert_not_called()
    monkeypatch.setattr(policy, "sys", SimpleNamespace(platform="win32"))
    assert policy._read_local() == Snapshot("broad_disabled")
    reg.OpenKey.assert_called_once()
    reg.QueryValueEx.assert_called_once()


def test_wait_bounded_single_slot_late_worker_and_start_failure(monkeypatch):
    monkeypatch.setattr(policy, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(policy, "_SLOT", Lock())
    monkeypatch.setattr(policy, "_WAIT_SECONDS", 0.02)
    entered, release = Event(), Event()
    workers = []

    def create_thread(**kw):
        worker = Thread(**kw)
        workers.append(worker)
        return worker

    calls = []
    def fake_read():
        calls.append(True)
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
            return Snapshot("broad_disabled")
        return Snapshot("explicit_default")

    monkeypatch.setattr(policy, "Thread", create_thread)
    monkeypatch.setattr(policy, "_read_local", fake_read)
    owner = object()
    try:
        read = policy.read_owned_ipv6_policy(owner=owner)
        assert read == policy.IPv6PolicyReadResult(owner, Snapshot())
        assert entered.wait(2) and policy._SLOT.locked()
        assert policy.read_ipv6_global_policy() == Snapshot()
        assert calls == [True] and len(workers) == 1
    finally:
        release.set()
        for worker in workers:
            worker.join(5)
    assert not policy._SLOT.locked() and not workers[0].is_alive()
    monkeypatch.setattr(policy, "_WAIT_SECONDS", 1.0)
    new_owner = object()
    assert policy.read_owned_ipv6_policy(owner=new_owner) == policy.IPv6PolicyReadResult(new_owner, Snapshot("explicit_default"))
    workers[-1].join(5)
    assert calls == [True, True] and not policy._SLOT.locked()
    monkeypatch.setattr(policy, "Thread", Mock(side_effect=RuntimeError("PRIVATE")))
    assert policy.read_ipv6_global_policy() == Snapshot() and not policy._SLOT.locked()
    assert calls == [True, True]


def test_bilingual_all_categories_neutral_no_values():
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    old = i18n.get_language()
    try:
        for language in ("zh", "en"):
            i18n.set_language(language)
            for state in STATES:
                lines = policy.display_lines(Snapshot(state))
                assert lines == [i18n.t("ipv6_global_policy.row",
                    state=i18n.t("ipv6_global_policy.state." + state)),
                    i18n.t("ipv6_global_policy.caution")]
                assert not any("⟦" in line for line in lines)
                assert policy.status_key(Snapshot(state)) == (state if state in ("unavailable","malformed") else "result")
            both = policy.display_lines(Snapshot("native_tunnels_disabled"))[0]
            assert ("环回接口除外" if language == "zh" else "except loopback") in both
            assert ("不证明" if language == "zh" else "does not establish") in lines[-1]
            assert ("不据此修改注册表" if language == "zh" else "Do not edit the registry") in lines[-1]
            assert "PRIVATE" not in "\n".join(policy.display_lines(Snapshot("PRIVATE")))
        assert policy.display_lines(Snapshot("PRIVATE")) == policy.display_lines(Snapshot("malformed"))
    finally:
        i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_ipv6_policy_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._ipv6_policy_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("ipv6_global_policy.details")
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_ipv6_global_policy()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_ipv6_policy_details.click()
    assert seen==[True] and page._ipv6_policy_dialog is None and not errors,errors


def test_qt_explicit_read_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(policy,"_read_local",forbidden)
    app=QApplication.instance() or QApplication(["ipv6-policy","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.ipv6_global_policy_requested);stops=QSignalSpy(page.ipv6_global_policy_stop_requested)
        assert reads.count()==0 and not page.btn_ipv6_policy_details.isEnabled()
        page.btn_ipv6_global_policy.click();assert reads.count()==1
        owner=object();assert page.begin_ipv6_global_policy(owner)
        assert not page.btn_ipv6_global_policy.isEnabled() and page.btn_ipv6_policy_stop.isEnabled()
        page.finish_ipv6_global_policy(object(),Snapshot("broad_disabled"))
        assert page._ipv6_policy is None
        page.finish_ipv6_global_policy(owner,Snapshot("prefer_ipv4"))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.ipv6_global_policy_status.text()==i18n.t("ipv6_global_policy.result")
            _inspect_dialog(page,"\n".join(policy.display_lines(Snapshot("prefer_ipv4"))))
            assert reads.count()==1
        owner=object();assert page.begin_ipv6_global_policy(owner)
        assert page._ipv6_policy is None and not page.btn_ipv6_policy_details.isEnabled()
        page.btn_ipv6_policy_stop.click();assert stops.count()==1
        page.stop_ipv6_global_policy(owner);page.finish_ipv6_global_policy(owner,Snapshot("prefer_ipv4"))
        assert page._ipv6_policy is None and page.ipv6_global_policy_status.text()==i18n.t("ipv6_global_policy.cancelled")
        owner=object();assert page.begin_ipv6_global_policy(owner)
        page.finish_ipv6_global_policy(owner,Snapshot())
        assert page.ipv6_global_policy_status.text()==i18n.t("ipv6_global_policy.unavailable")
        _inspect_dialog(page,"\n".join(policy.display_lines(Snapshot())),clear=True)
        assert not page.btn_ipv6_policy_details.isEnabled() and page._ipv6_policy is None
        page.finish_ipv6_global_policy(owner,Snapshot("prefer_ipv4"))
        assert page._ipv6_policy is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_ipv6_global_policy.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_ipv6_policy_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_ipv6_global_policy=lambda *a,**k:mw.MainWindow._finish_ipv6_global_policy(w,*a,**k)
    mw.MainWindow._on_ipv6_global_policy_requested(w)
    page.begin_ipv6_global_policy.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_ipv6_global_policy_requested(w)
    owner=w._ipv6_policy_owner
    runner.run.assert_called_once_with(mw.read_owned_ipv6_policy,owner=owner)
    mw.MainWindow._on_ipv6_global_policy_stop_requested(w)
    page.stop_ipv6_global_policy.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,policy.IPv6PolicyReadResult(object(),Snapshot("prefer_ipv4")))
    page.finish_ipv6_global_policy.assert_called_once_with(owner,Snapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_ipv6_global_policy_requested(w)
    assert w._ipv6_policy_owner is None and w._pending_kind==""
    assert page.finish_ipv6_global_policy.call_args.args[1]==Snapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["ipv6-policy-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo"),(policy,"_read_local")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=Snapshot("prefer_ipv4")
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return policy.IPv6PolicyReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_ipv6_policy",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_ipv6_global_policy.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._ipv6_policy==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.ipv6_global_policy_hint,page.btn_ipv6_global_policy,page.btn_ipv6_policy_stop,
                            page.btn_ipv6_policy_details,page.btn_ipv6_policy_clear,page.ipv6_global_policy_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(policy.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_ipv6_global_policy.click();assert entered.wait(5)
        page.btn_ipv6_policy_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._ipv6_policy is None
        entered.clear();release.clear();page.btn_ipv6_global_policy.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._ipv6_policy is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
