"""Explicit local automatic-proxy configuration tests; no actual native getter."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, proxy_autodetect as wp


def sample():
    return wp.WpadSnapshot("enabled")


def test_closed_state_and_exact_envelope():
    for state in ("enabled", "disabled", "unavailable"):
        value=wp.validate_result({"state":state})
        assert value==wp.WpadSnapshot(state) and wp.valid_result(value)
        assert wp.status_key(value)==state
    for bad in (None, [], {}, {"state":True}, {"state":1}, {"state":[]},
                {"state":"malformed"}, {"state":"UNKNOWN"}, {"state":"enabled","proxy":"PRIVATE"}):
        assert wp.validate_result(bad)==wp.WpadSnapshot("malformed")
    for bad in (None, wp.WpadSnapshot(True), wp.WpadSnapshot("PRIVATE")):
        assert not wp.valid_result(bad) and wp.status_key(bad)=="malformed"


def test_fixed_local_wrapper_fail_closed_and_no_discovery(monkeypatch):
    run=Mock(return_value=(0,'{"state":"enabled"}'))
    monkeypatch.setattr(pw,"run_ps",run);monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert wp.read_wpad_config()==wp.WpadSnapshot();run.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    owner=object()
    assert wp.read_owned_wpad_config(owner=owner)==wp.WpadReadResult(owner,sample())
    run.assert_called_once_with(wp._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    for expected in ("WinHttpGetIEProxyConfigForCurrentUser","GlobalFree",
                     "IntPtr AutoConfigUrl","IntPtr Proxy;","IntPtr ProxyBypass",
                     "DefaultDllImportSearchPaths(DllImportSearchPath.System32)",
                     "[LanPulse.WpadConfig.NativeConfig]::Read()"):
        assert expected in script
    assert script.count("[LanPulse.WpadConfig.NativeConfig]::Read()")==1
    for forbidden in ("WinHttpGetProxyForUrl","WinHttpDetectAutoProxyConfigUrl",
                      "WinHttpOpen","PtrToString","Marshal.Read","GetLastError",
                      "Resolve-DnsName","Invoke-WebRequest","Get-ItemProperty","Set-ItemProperty","GlobalAlloc"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE");assert wp.read_wpad_config()==wp.WpadSnapshot()
    for output in (None,"","PRIVATE","x"*257,'{"state":"enabled","state":"disabled"}',
                   '{"state":"enabled","pointer":"PRIVATE"}','{"state":1}'):
        run.return_value=(0,output);assert wp.read_wpad_config()==wp.WpadSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE");assert wp.read_wpad_config()==wp.WpadSnapshot()


_SYNTHETIC_CS = r'''
namespace LanPulse.WpadConfig {
    public static class SyntheticFixture {
        private static void Check(bool condition) {
            if (!condition) throw new System.InvalidOperationException("Synthetic contract failed");
        }

        private static void Verify(int success, int flag, int[] ptr, bool throwGet,
                                   int failFree, int throwFree, int expected, int[] expectedFrees) {
            bool zeroed=false;
            int calls=0;
            var freed=new System.Collections.Generic.List<int>();
            NativeConfig.Getter get = delegate(ref NativeConfig.Config c) {
                ++calls;
                zeroed = c.AutoDetect==0 && c.AutoConfigUrl==System.IntPtr.Zero
                    && c.Proxy==System.IntPtr.Zero && c.ProxyBypass==System.IntPtr.Zero;
                c.AutoDetect=flag;
                c.AutoConfigUrl=new System.IntPtr(ptr[0]);
                c.Proxy=new System.IntPtr(ptr[1]);
                c.ProxyBypass=new System.IntPtr(ptr[2]);
                if (throwGet) throw new System.InvalidOperationException("Synthetic getter exception");
                return success;
            };
            NativeConfig.Freer free = delegate(System.IntPtr p) {
                int value=p.ToInt32(); // Tokens only: never dereference or use NativeFree.
                freed.Add(value);
                if (value==throwFree) throw new System.InvalidOperationException("Synthetic free exception");
                return value==failFree ? p : System.IntPtr.Zero;
            };
            int actual=NativeConfig.Capture(get,free);
            Check(actual==expected && zeroed && calls==1 && freed.Count==expectedFrees.Length);
            for (int i=0;i<expectedFrees.Length;++i) Check(freed[i]==expectedFrees[i]);
        }

        public static bool Exercise() {
            Check(NativeConfig.LayoutOk());
            var type=typeof(NativeConfig.Config);
            if (System.IntPtr.Size==8) {
                Check(System.Runtime.InteropServices.Marshal.SizeOf(type)==32);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"AutoDetect").ToInt32()==0);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"AutoConfigUrl").ToInt32()==8);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"Proxy").ToInt32()==16);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"ProxyBypass").ToInt32()==24);
            } else {
                Check(System.IntPtr.Size==4 && System.Runtime.InteropServices.Marshal.SizeOf(type)==16);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"AutoDetect").ToInt32()==0);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"AutoConfigUrl").ToInt32()==4);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"Proxy").ToInt32()==8);
                Check(System.Runtime.InteropServices.Marshal.OffsetOf(type,"ProxyBypass").ToInt32()==12);
            }
            Verify(1,0,new int[]{0,0,0},false,0,0,1,new int[]{});
            Verify(1,1,new int[]{11,22,33},false,0,0,2,new int[]{11,22,33});
            Verify(1,0,new int[]{0,22,0},false,0,0,1,new int[]{22});
            Verify(0,1,new int[]{11,0,33},false,0,0,0,new int[]{11,33});
            Verify(2,1,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,-1,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,2,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,0},true,0,0,0,new int[]{11,22});
            Verify(1,1,new int[]{11,11,33},false,0,0,0,new int[]{11,33});
            Verify(1,1,new int[]{11,22,33},false,11,0,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,33},false,0,22,0,new int[]{11,22,33});
            Verify(0,0,new int[]{11,22,33},true,11,22,0,new int[]{11,22,33});
            return true;
        }
    }
}
'''


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows PowerShell parser and synthetic C# delegates only")
def test_windows_parser_layout_and_exact_cleanup_with_fake_delegates():
    exe=pw._powershell_exe();assert exe
    payload=base64.b64encode((pw._PS_PREFIX+wp._READ_PS).encode("utf-8")).decode("ascii")
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,"production wrapper syntax invalid"
    # Same source compiled with synthetic fixture in the same assembly.
    # No call to Read(), NativeGet or NativeFree, no native pointer dereference.
    script="$ErrorActionPreference='Stop'\n$src=@'\n"+wp._NATIVE_CS+_SYNTHETIC_CS+"\n'@\nAdd-Type -TypeDefinition $src -ErrorAction Stop | Out-Null\n"
    script+="[pscustomobject]@{ok=[LanPulse.WpadConfig.SyntheticFixture]::Exercise()}"
    assert "[LanPulse.WpadConfig.NativeConfig]::Read()" not in script
    actual=pw.run_ps_json(script,timeout=15,require_output=True)
    assert actual=={"ok":True}


def test_qt_explicit_owner_bilingual_details_and_clear():
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtGui import QTextCursor, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    app=QApplication.instance() or QApplication(["wpad-config","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    page.setStyleSheet(QSS);page.resize(813,700);page.show();app.processEvents()
    reads=QSignalSpy(page.wpad_config_requested);stops=QSignalSpy(page.wpad_config_stop_requested)
    other=QSignalSpy(page.proxy_env_requested)
    try:
        assert reads.count()==0 and not page.btn_wpad_details.isEnabled()
        page._scenario_scroll.ensureWidgetVisible(page.btn_wpad_config);page.btn_wpad_config.setFocus();app.processEvents()
        QTest.keyClick(page.btn_wpad_config,Qt.Key.Key_Space);assert reads.count()==1 and other.count()==0
        owner=object();assert page.begin_wpad_config(owner)
        assert not page.begin_wpad_config(object()) and page.btn_wpad_stop.isEnabled()
        page.finish_wpad_config(object(),sample());assert page._wpad_config is None
        page.finish_wpad_config(owner,sample())
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.wpad_config_status.text()==i18n.t("wpad_config.enabled")
            expected="\n".join(wp.display_lines(sample()));errors=[];seen=[]
            def inspect():
                seen.append(True);dialog=app.activeModalWidget()
                try:
                    assert dialog is page._wpad_dialog
                    dialog.resize(420,300);app.processEvents()
                    view=dialog.findChild(QPlainTextEdit)
                    old_height=QFontMetrics(view.font()).height()
                    view.setStyleSheet(f"font-size:{max(16, (old_height*5+3)//4)}px;")
                    app.processEvents()
                    assert QFontMetrics(view.font()).height()>old_height
                    assert view.isVisible() and view.isReadOnly() and view.tabChangesFocus()
                    assert view.toPlainText()==expected and view.accessibleName()==i18n.t("wpad_config.details")
                    assert "PRIVATE" not in expected and "WPAD" in page.wpad_config_hint.text()
                    assert view.horizontalScrollBar().maximum()==0 and view.viewport().height()>0
                    assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
                    view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents()
                    assert view.viewport().rect().intersects(view.cursorRect())
                except BaseException as exc:errors.append(exc)
                finally:
                    if dialog is not None:dialog.reject()
            QTimer.singleShot(0,inspect);page.btn_wpad_details.click()
            assert seen==[True] and not errors and page._wpad_dialog is None,errors
        owner=object();assert page.begin_wpad_config(owner)
        page.btn_wpad_stop.click();assert stops.count()==1
        page.stop_wpad_config(owner);page.finish_wpad_config(owner,sample())
        assert page._wpad_config is None and page.wpad_config_status.text()==i18n.t("wpad_config.cancelled")
        for state in (wp.WpadSnapshot(),wp.WpadSnapshot("disabled"),
                      wp.WpadSnapshot("malformed"),sample()):
            owner=object();assert page.begin_wpad_config(owner);page.finish_wpad_config(owner,state)
            assert page.wpad_config_status.text()==i18n.t("wpad_config."+wp.status_key(state))
            page.clear_wpad_config();assert page._wpad_config is None
            page.finish_wpad_config(owner,sample());assert page._wpad_config is None
        assert reads.count()==1 and other.count()==0 and page.state.report is sentinel
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_main_window_owner_wrapper_busy_stop_and_failure():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_wpad_config.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_wpad_owner=None,scenario_page=page,toast=Mock())
    w._finish_wpad_config=lambda *a,**k:mw.MainWindow._finish_wpad_config(w,*a,**k)
    mw.MainWindow._on_wpad_config_requested(w)
    page.begin_wpad_config.assert_not_called();runner.run.assert_not_called()
    runner.busy=False;mw.MainWindow._on_wpad_config_requested(w)
    owner=w._wpad_owner;runner.run.assert_called_once_with(mw.read_owned_wpad_config,owner=owner)
    mw.MainWindow._on_wpad_config_stop_requested(w);page.stop_wpad_config.assert_called_once_with(owner)
    mw.MainWindow._dispatch_task_done(w,wp.WpadReadResult(object(),sample()))
    page.finish_wpad_config.assert_called_once_with(owner,wp.WpadSnapshot("malformed"))
    runner.run.return_value=False;mw.MainWindow._on_wpad_config_requested(w)
    assert w._wpad_owner is None and w._pending_kind==""
    assert page.finish_wpad_config.call_args.args[1]==wp.WpadSnapshot()


def test_actual_main_narrow_lifecycle_no_probes(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["wpad-config-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[];expected=sample()
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set();assert release.wait(5)
        return wp.WpadReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_wpad_config",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_wpad_config.click();assert window._runner.wait(1000);app.processEvents()
        assert page._wpad_config==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.wpad_config_hint,page.btn_wpad_config,page.btn_wpad_stop,
                            page.btn_wpad_details,page.btn_wpad_clear,page.wpad_config_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_wpad_config.click();assert entered.wait(5)
        page.btn_wpad_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._wpad_config is None
        entered.clear();release.clear();page.btn_wpad_config.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._wpad_config is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
