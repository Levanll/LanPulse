"""All proxy environment values and registry operations are synthetic."""
from contextlib import nullcontext
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock,call
import sys

from app import i18n_en,i18n_zh
from core import i18n,platform_win as pw,proxy_environment as pe

S=pe.VariableState
NAMES=("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY")
POISON="http://user:SECRET@internal.invalid:8321"
EXPANSION="%PROXY_SECRET%"


def test_fixed_scope_queries_types_missing_and_no_raw_values(monkeypatch,caplog):
    lookup=SimpleNamespace(get=Mock(side_effect=[None,"",POISON,PermissionError("PRIVATE_SENTINEL")]))
    winreg=SimpleNamespace(KEY_QUERY_VALUE=1,REG_SZ=1,REG_EXPAND_SZ=2,REG_DWORD=4,REG_MULTI_SZ=7,
                          HKEY_CURRENT_USER=11,HKEY_LOCAL_MACHINE=12)
    winreg.OpenKey=Mock(side_effect=lambda root,path,n,access:nullcontext(root))
    winreg.QueryValueEx=Mock(side_effect=[("",1),(EXPANSION,2),FileNotFoundError(),PermissionError("PRIVATE_SENTINEL"),
                                          (9,4),([POISON],7),(" ",1),(POISON,1)])
    monkeypatch.setattr(pe,"os",SimpleNamespace(environ=lookup))
    monkeypatch.setattr(pe,"sys",SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules,"winreg",winreg)
    result=pe._read_local()
    assert result==pe.ProxyEnvironment((S.UNSET,S.EMPTY,S.CONFIGURED,S.UNAVAILABLE),
                                      (S.EMPTY,S.CONFIGURED,S.UNSET,S.UNAVAILABLE),
                                      (S.UNAVAILABLE,S.UNAVAILABLE,S.CONFIGURED,S.CONFIGURED))
    assert pe.valid_result(result)
    assert lookup.get.call_args_list==[call(n) for n in NAMES]
    assert winreg.OpenKey.call_args_list==[
        call(11,"Environment",0,1),call(12,r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",0,1)]
    assert winreg.QueryValueEx.call_args_list==[call(root,n) for root in (11,12) for n in NAMES]
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    before=i18n.get_language()
    try:
        for lang in ("en","zh"):
            i18n.set_language(lang);rows=pe.display_lines(result)
            assert len(rows)==5 and all(n in rows[i] for i,n in enumerate(NAMES))
            combined=repr(result)+" ".join(rows)+caplog.text
            for secret in (POISON,EXPANSION,"SECRET","internal.invalid","PRIVATE_SENTINEL","⟦"):
                assert secret not in combined
    finally:i18n.set_language(before)


def test_root_missing_access_denied_and_untyped_values(monkeypatch):
    root=SimpleNamespace(KEY_QUERY_VALUE=1,REG_SZ=1,REG_EXPAND_SZ=2,QueryValueEx=Mock())
    for error,expected in ((FileNotFoundError(),S.UNSET),(PermissionError("private"),S.UNAVAILABLE),
                           (OSError("private"),S.UNAVAILABLE)):
        root.OpenKey=Mock(side_effect=error)
        assert pe._registry_states(root,123,"Environment")== (expected,)*4
    root.QueryValueEx.assert_not_called()
    root.OpenKey=Mock(return_value=nullcontext(123))
    root.QueryValueEx=Mock(side_effect=[(True,1),(POISON,True),("",2),(POISON,1)])
    assert pe._registry_states(root,123,"Environment")== (S.UNAVAILABLE,S.UNAVAILABLE,S.EMPTY,S.CONFIGURED)


def test_unsupported_bad_shapes_and_safe_provider_error(monkeypatch):
    default=pe.ProxyEnvironment()
    for invalid in (None,[],pe.ProxyEnvironment(process=(S.EMPTY,)),pe.ProxyEnvironment(process=["configured"]*4),
                    pe.ProxyEnvironment(user=("configured",)*4),pe.ProxyEnvironment(system=(True,)*4)):
        assert not pe.valid_result(invalid)
        assert pe.display_lines(invalid)==pe.display_lines(default)
    monkeypatch.setattr(pe,"sys",SimpleNamespace(platform="linux"))
    monkeypatch.setattr(pe,"os",SimpleNamespace(environ=Mock(side_effect=AssertionError("no process read"))))
    assert pe._read_local()==default and pe.read_proxy_environment()==default
    monkeypatch.setattr(pe,"sys",SimpleNamespace(platform="win32"))
    bad=Mock(side_effect=RuntimeError("PRIVATE_SENTINEL"))
    monkeypatch.setattr(pe,"_read_local",bad)
    assert pe.read_proxy_environment()==default;bad.assert_called_once()


def test_single_slot_deadline_and_reentry(monkeypatch):
    entered,release=Event(),Event()
    monkeypatch.setattr(pe,"sys",SimpleNamespace(platform="win32"))
    monkeypatch.setattr(pe,"_WAIT_SECONDS",0.2)
    result=pe.ProxyEnvironment(process=(S.CONFIGURED,)*4)
    def blocked():
        entered.set()
        assert release.wait(3)
        return result
    reader=Mock(side_effect=blocked);monkeypatch.setattr(pe,"_read_local",reader)
    try:
        assert pe.read_proxy_environment()==pe.ProxyEnvironment() and entered.is_set()
        assert pe.read_proxy_environment()==pe.ProxyEnvironment() and reader.call_count==1
    finally:
        release.set()
        assert pe._SLOT.acquire(timeout=2)
        pe._SLOT.release()
    reader.side_effect=None;reader.return_value=result
    assert pe.read_proxy_environment()==result and reader.call_count==2


def test_qt_explicit_keyboard_button_and_result_lifecycle(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected read"));monkeypatch.setattr(pe,"_read_local",forbidden)
    app=QApplication.instance() or QApplication(["proxy-env","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    original=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS);page.resize(810,640)
        page.show();app.processEvents();spy=QSignalSpy(page.proxy_env_requested)
        assert spy.count()==0 and page.proxy_env_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_proxy_env)
        page.btn_proxy_env.setFocus();app.processEvents()
        QTest.keyClick(page.btn_proxy_env,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_proxy_env();assert not page.btn_proxy_env.isEnabled()
        page.btn_proxy_env.click();assert spy.count()==1
        value=pe.ProxyEnvironment(process=(S.CONFIGURED,)*4)
        page.finish_proxy_env(value)
        for lang in ("en","zh"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.proxy_env_result.text()=="\n".join(pe.display_lines(value))
            scroll.ensureWidgetVisible(page.proxy_env_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.proxy_env_result.isVisible()
        page.begin_proxy_env();page.finish_proxy_env(None)
        assert page.proxy_env_result.isHidden() and page.btn_proxy_env.isEnabled()
        assert page.state.report is sentinel;forbidden.assert_not_called()
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(original);app.processEvents()


def test_shared_runner_ownership_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['proxy-env-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=pe.ProxyEnvironment(process=(S.CONFIGURED,)*4)
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_proxy_environment',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_proxy_env.isEnabled();page.btn_proxy_env.click()
        assert entered.wait(5) and window._runner.busy
        window._on_proxy_env_requested();assert window._pending_kind=='proxy_env' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.proxy_env_result.text()=='\n'.join(pe.display_lines(value))
        entered.clear();release.clear();page.btn_proxy_env.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.proxy_env_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()


def test_wsl2_host_guest_guidance_is_inert_bilingual_and_reachable(monkeypatch):
    """Only static guidance; a host result is not a guest-network diagnosis."""
    import os
    import socket
    import subprocess
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QDesktopServices, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QLabel
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS

    forbidden = Mock(side_effect=AssertionError("unexpected local read or probe"))
    for owner, name in ((pe, "_read_local"), (pw, "run_ps"), (pw, "run_ps_json"),
                        (pw, "run_cmd"), (pw, "collect_adapters"), (socket, "socket"),
                        (socket, "getaddrinfo"), (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(owner, name, forbidden)
    monkeypatch.setattr(os, "startfile", forbidden, raising=False)
    monkeypatch.setattr(QDesktopServices, "openUrl", forbidden)
    app = QApplication.instance() or QApplication(["wsl-guest-guide", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    original = i18n.get_language()
    page = None

    def settle():
        for _ in range(6):
            app.processEvents()
            QTest.qWait(12)

    def independent_height(label):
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
            ref.setSizePolicy(label.sizePolicy())
            ref.setText(label.text())
            ref.ensurePolished()
            assert ref.minimumHeight() == 0 and ref.font() == label.font()
            return ref.heightForWidth(label.width())
        finally:
            ref.deleteLater()

    try:
        sentinel = object()
        page = ScenarioPage(SimpleNamespace(report=sentinel))
        page.setStyleSheet(QSS)
        page.resize(1080, 700)
        page.show()
        settle()
        label = page.wsl_guest_hint
        assert page.findChildren(QLabel, "wsl_guest_hint") == [label]
        body = page.proxy_env_hint.parentWidget().layout()
        assert body.itemAt(body.count() - 1).widget() is label
        assert label.textFormat() == Qt.TextFormat.PlainText and label.wordWrap()
        assert label.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert label.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
        assert not label.openExternalLinks()
        spies = [QSignalSpy(signal) for signal in (
            page.proxy_env_requested, page.wpad_config_requested,
            page.ipv6_global_policy_requested, page.diagnostics_requested,
            page.scenario_chosen, label.linkActivated,
            page.port_exclusion.requested, page.port_exclusion.stop_requested,
            page.port_exclusion.entry_input.textChanged,
            page.port_bind_guide.btn_guide.clicked)]
        panel = page.port_exclusion
        assert panel.entry_input.toPlainText() == "" and panel._snapshot is None
        assert page._diagnostic_index_dialog is None
        scroll = page._scenario_scroll
        viewport = scroll.viewport()
        style = label.styleSheet()
        normal = QFontMetrics(label.font()).height()
        initial_index = tuple(page._diagnostic_index_targets())
        assert "wsl_guest_hint" not in initial_index
        for lang, required in (
            ("en", ("WSL2", "Host-side results do not establish", "NAT", "mirrored",
                    "DNS tunneling", "proxy integration", "does not run WSL",
                    "Do not switch", "VPN/firewall", "Windows-host bind error",
                    "10013", "Find a diagnostic → Port bind guide",
                    "ignoredPorts concerns Linux-side binding, not freeing Windows ports.",
                    "Absence from active IPv4 TCP exclusions does not establish availability or permission to bind.")),
            ("zh", ("WSL2", "主机端结果不能证实", "NAT", "镜像模式",
                    "DNS 隧道", "代理集成", "不运行 WSL", "不要仅凭", "VPN／防火墙",
                    "Windows 主机上的应用无法绑定本地端口", "10013",
                    "「查找诊断」打开「端口绑定指引」",
                    "ignoredPorts 涉及 Linux 端绑定，并不用于释放 Windows 端口。",
                    "端口未列入 IPv4 TCP 活动排除范围也不能证明端口可用或拥有绑定权限。")),
        ):
            i18n.set_language(lang)
            page.retranslate()
            expected = i18n.t("proxy_env.wsl_guest_hint")
            assert all(term in expected for term in required)
            assert label.text() == expected
            for width, height, large in ((1080, 700, False), (810, 540, True),
                                         (1080, 700, False)):
                label.setStyleSheet(style + (f"\nfont-size:{max(16, (normal * 8 + 4) // 5)}px;"
                                            if large else ""))
                page.resize(width, height)
                settle()
                assert page.width() == width and page.height() == height
                assert (QFontMetrics(label.font()).height() > normal if large
                        else QFontMetrics(label.font()).height() == normal)
                assert label.isVisible() and label.width() > 0
                expected_height = independent_height(label)
                assert label.height() >= expected_height == label.minimumHeight() > 0
                # Each edge is separately reachable, even if a tall or wide
                # label does not fit entirely in the current viewport.
                for corner in (label.rect().topLeft(), label.rect().bottomRight()):
                    point = label.mapTo(scroll.widget(), corner)
                    scroll.ensureVisible(point.x(), point.y(), 1, 1)
                    settle()
                    assert viewport.rect().contains(label.mapTo(viewport, corner))
                QTest.mouseClick(label, Qt.MouseButton.LeftButton)
                settle()
                assert not label.hasFocus()
                assert all(spy.count() == 0 for spy in spies)
                assert page.state.report is sentinel
                assert tuple(page._diagnostic_index_targets()) == initial_index
                assert page._diagnostic_index_dialog is None and app.activeModalWidget() is None
                assert panel.entry_input.toPlainText() == "" and panel._snapshot is None
                assert panel._owner is None and panel._state == "idle"
                forbidden.assert_not_called()
        page.hide()
        page.show()
        settle()
        assert all(spy.count() == 0 for spy in spies)
        forbidden.assert_not_called()
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(original)
        app.processEvents()
