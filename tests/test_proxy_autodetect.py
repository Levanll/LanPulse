"""Explicit local proxy-field configuration tests; no actual native getter."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, proxy_autodetect as wp


# Expected order is the closed native-state projection, enumerated rather
# than calculated from production bit logic.
OBSERVED = [
    ("disabled", "not_returned", "not_returned"),
    ("enabled", "not_returned", "not_returned"),
    ("disabled", "returned", "not_returned"),
    ("enabled", "returned", "not_returned"),
    ("disabled", "not_returned", "returned"),
    ("enabled", "not_returned", "returned"),
    ("disabled", "returned", "returned"),
    ("enabled", "returned", "returned"),
]
UNKNOWN = ("unavailable", "unavailable", "unavailable")


def envelope(fields):
    return dict(zip(("state", "pac", "proxy"), fields))


def sample():
    return wp.WpadSnapshot(*OBSERVED[-1])


def test_closed_state_and_exact_envelope():
    for fields in (*OBSERVED, UNKNOWN):
        value=wp.validate_result(envelope(fields))
        assert value==wp.WpadSnapshot(*fields) and wp.valid_result(value)
        assert wp.status_key(value)==fields[0]
    assert wp.valid_result(wp.WpadSnapshot("malformed"))
    for bad in (None, [], {}, {"state":True}, {"state":1}, {"state":[]},
                {"state":"malformed"}, {"state":"UNKNOWN"}, {"state":"enabled","proxy":"PRIVATE"},
                {"state":"enabled"}, {"state":"unavailable"},
                envelope(("enabled", "unavailable", "returned")),
                envelope(("unavailable", "returned", "not_returned")),
                envelope(("malformed", "unavailable", "unavailable")),
                envelope(("enabled", True, "returned")), envelope(("enabled", "returned", 0)),
                envelope(("enabled", "returned", [])), envelope(("enabled", "", "returned")),
                envelope(("disabled", "PRIVATE", "returned")),
                {**envelope(OBSERVED[-1]), "bypass":"PRIVATE"},
                {**envelope(OBSERVED[-1]), "pointer":"PRIVATE"}):
        assert wp.validate_result(bad)==wp.WpadSnapshot("malformed")
    class Text(str):
        pass
    assert wp.validate_result({Text("state"):"enabled","pac":"returned","proxy":"returned"})==wp.WpadSnapshot("malformed")
    assert wp.validate_result(envelope(("enabled",Text("returned"),"returned")))==wp.WpadSnapshot("malformed")
    for bad in (None, wp.WpadSnapshot(True), wp.WpadSnapshot("PRIVATE"),
                wp.WpadSnapshot("enabled"), wp.WpadSnapshot("unavailable","returned","returned"),
                wp.WpadSnapshot("enabled",True,"returned"),
                wp.WpadSnapshot("malformed","not_returned","unavailable")):
        assert not wp.valid_result(bad) and wp.status_key(bad)=="malformed"
        assert wp.display_lines(bad)==[i18n.t("wpad_config.malformed"),i18n.t("wpad_config.caution")]


def test_fixed_local_wrapper_fail_closed_and_no_discovery(monkeypatch):
    run=Mock(return_value=(0,json.dumps(envelope(OBSERVED[-1]))))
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
    assert script.count("[DllImport(")==2
    assert "AutoConfigUrl != IntPtr.Zero" in script and "Proxy != IntPtr.Zero" in script
    assert "ConvertTo-LanPulseProxyFields $code" in script
    for forbidden in ("WinHttpGetProxyForUrl","WinHttpDetectAutoProxyConfigUrl",
                      "WinHttpOpen","PtrToString","Marshal.Read","GetLastError",
                      "Resolve-DnsName","Invoke-WebRequest","Get-ItemProperty","Set-ItemProperty","GlobalAlloc",
                      "InternetQueryOption","InternetSetOption","AutoConfigUrl.ToInt",
                      "Proxy.ToInt","ProxyBypass.ToInt","Marshal.Copy","ProxyBypass != IntPtr.Zero"):
        assert forbidden not in script
    for fields in (*OBSERVED, UNKNOWN):
        run.return_value=(0,json.dumps(envelope(fields)))
        assert wp.read_wpad_config()==wp.WpadSnapshot(*fields)
    for rc in (-1,-2,-3,1,False,0.0):
        run.return_value=(rc,"PRIVATE");assert wp.read_wpad_config()==wp.WpadSnapshot()
    for output in (None,"","PRIVATE","x"*257,'{"state":"enabled","state":"disabled"}',
                   '{"state":"enabled","pac":"returned","pac":"not_returned","proxy":"returned"}',
                   '{"state":"enabled","pac":"returned","proxy":"returned","proxy":"not_returned"}',
                   '{"state":"enabled","pointer":"PRIVATE"}','{"state":1}',
                   json.dumps(envelope(("enabled","unavailable","returned"))),
                   json.dumps({**envelope(OBSERVED[-1]),"pointer":"PRIVATE"}),
                   json.dumps({"state":"enabled"})):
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
            Verify(1,1,new int[]{0,0,0},false,0,0,2,new int[]{});
            Verify(1,0,new int[]{11,0,0},false,0,0,3,new int[]{11});
            Verify(1,1,new int[]{11,0,0},false,0,0,4,new int[]{11});
            Verify(1,0,new int[]{0,22,0},false,0,0,5,new int[]{22});
            Verify(1,1,new int[]{0,22,0},false,0,0,6,new int[]{22});
            Verify(1,0,new int[]{11,22,0},false,0,0,7,new int[]{11,22});
            Verify(1,1,new int[]{11,22,33},false,0,0,8,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,0},false,0,0,8,new int[]{11,22});
            Verify(1,0,new int[]{0,0,33},false,0,0,1,new int[]{33});
            Verify(1,1,new int[]{0,0,33},false,0,0,2,new int[]{33});
            Verify(0,1,new int[]{11,0,33},false,0,0,0,new int[]{11,33});
            Verify(2,1,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,-1,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,2,new int[]{11,22,33},false,0,0,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,0},true,0,0,0,new int[]{11,22});
            Verify(1,1,new int[]{11,11,33},false,0,0,0,new int[]{11,33});
            Verify(1,1,new int[]{11,22,11},false,0,0,0,new int[]{11,22});
            Verify(1,1,new int[]{11,22,22},false,0,0,0,new int[]{11,22});
            Verify(1,1,new int[]{11,11,11},false,0,0,0,new int[]{11});
            Verify(1,1,new int[]{11,22,33},false,11,0,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,33},false,0,22,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,33},false,33,0,0,new int[]{11,22,33});
            Verify(1,1,new int[]{11,22,33},false,0,33,0,new int[]{11,22,33});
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


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Pure Windows PowerShell projection only")
def test_windows_exact_typed_projection_without_native_getter():
    # Same pure function as production; compile nothing and call no getter.
    script=wp._PROJECT_PS+r'''
$codes=@([int32]0, [int32]1, [int32]2, [int32]3, [int32]4, [int32]5, [int32]6, [int32]7, [int32]8,
         [int32]-1, [int32]9, [int64]1, [double]1, $true, '1', $null)
foreach ($code in $codes) { ConvertTo-LanPulseProxyFields $code }
'''
    assert "NativeConfig" not in script and "WinHttpGetIEProxyConfigForCurrentUser" not in script
    actual=pw.run_ps_json(script,timeout=15,require_output=True)
    assert actual==[envelope(UNKNOWN), *map(envelope,OBSERVED), *([envelope(UNKNOWN)]*7)]


def test_qt_explicit_owner_bilingual_details_and_clear(monkeypatch):
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtGui import QTextCursor, QFontMetrics
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    from app import report as report_module
    from core.models import DiagnosticReport, CheckResult, Severity
    import time
    # Stable render timestamp; the same report must serialize and render byte
    # for byte identically before and after this ephemeral observation.
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    app=QApplication.instance() or QApplication(["wpad-config","-platform","offscreen"])
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language()
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    encoded=sentinel.to_json(indent=2)
    original_renders={}
    for language in ("zh","en"):
        i18n.set_language(language)
        original_renders[language]=(report_module._build_html(sentinel),report_module._build_text(sentinel),encoded)
    i18n.set_language(old)
    page=ScenarioPage(SimpleNamespace(report=sentinel))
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
        assert page._wpad_config==sample()
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            baseline=original_renders[lang]
            assert baseline==(report_module._build_html(sentinel),report_module._build_text(sentinel),sentinel.to_json(indent=2))
            assert baseline[2]==encoded and page.state.report is sentinel
            for value in [sample(), *(wp.WpadSnapshot(*fields) for fields in OBSERVED[:-1]), wp.WpadSnapshot(), wp.WpadSnapshot("malformed")]:
                owner=object();assert page.begin_wpad_config(owner);page.finish_wpad_config(owner,value)
                assert page._wpad_config==value and page.wpad_config_status.text()==i18n.t("wpad_config."+wp.status_key(value))
                lines=wp.display_lines(value)
                expected_lines=[i18n.t("wpad_config."+wp.status_key(value))]
                if value.state in ("enabled","disabled"):
                    expected_lines.extend((i18n.t("wpad_config.pac."+value.pac),i18n.t("wpad_config.proxy."+value.proxy)))
                expected_lines.append(i18n.t("wpad_config.caution"))
                assert lines==expected_lines
                expected="\n".join(lines);errors=[];seen=[]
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
                        assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
                        assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
                        close,=dialog.findChildren(QPushButton)
                        assert close.isVisible() and close.text()==i18n.t("btn.close")
                        assert dialog.rect().contains(close.mapTo(dialog,QPoint(0,0)))
                        assert dialog.rect().contains(close.mapTo(dialog,QPoint(close.width()-1,close.height()-1)))
                        view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
                        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents()
                        assert view.viewport().rect().intersects(view.cursorRect())
                    except BaseException as exc:errors.append(exc)
                    finally:
                        if dialog is not None:dialog.reject()
                QTimer.singleShot(0,inspect);page.btn_wpad_details.click()
                assert seen==[True] and not errors and page._wpad_dialog is None,errors
            assert page.state.report is sentinel
            assert baseline==(report_module._build_html(sentinel),report_module._build_text(sentinel),sentinel.to_json(indent=2))
        # A new owned request invalidates an already open modal, with no
        # stale payload or second dialog even on synchronous re-entry.
        prior=object();assert page.begin_wpad_config(prior);page.finish_wpad_config(prior,sample())
        next_owner=object();errors=[];seen=[]
        def invalidate_open():
            dialog=app.activeModalWidget()
            try:
                assert dialog is page._wpad_dialog and dialog.isVisible()
                page._view_wpad_config()
                assert dialog is page._wpad_dialog and dialog.isVisible()
                assert page.begin_wpad_config(next_owner)
                assert not dialog.isVisible() and page._wpad_config is None
                assert not page.btn_wpad_details.isEnabled()
                page.finish_wpad_config(prior,sample())
                assert page._wpad_config is None and page._wpad_owner is next_owner
                seen.append(True)
            except BaseException as exc:errors.append(exc)
            finally:
                if dialog is not None:dialog.reject()
        QTimer.singleShot(0,invalidate_open);page.btn_wpad_details.click()
        assert seen==[True] and not errors and page._wpad_dialog is None,errors
        page.finish_wpad_config(next_owner,sample())
        owner=object();assert page.begin_wpad_config(owner)
        page.btn_wpad_stop.click();assert stops.count()==1
        page.stop_wpad_config(owner);page.finish_wpad_config(owner,sample())
        assert page._wpad_config is None and page.wpad_config_status.text()==i18n.t("wpad_config.cancelled")
        for state in (wp.WpadSnapshot(),wp.WpadSnapshot(*OBSERVED[0]),
                      wp.WpadSnapshot("malformed"),sample()):
            owner=object();assert page.begin_wpad_config(owner);page.finish_wpad_config(owner,state)
            assert page.wpad_config_status.text()==i18n.t("wpad_config."+wp.status_key(state))
            page.clear_wpad_config();assert page._wpad_config is None
            page.finish_wpad_config(owner,sample());assert page._wpad_config is None
        assert reads.count()==1 and other.count()==0 and page.state.report is sentinel
        assert sentinel.to_json(indent=2)==encoded
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_main_window_owner_wrapper_busy_stop_and_failure():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_wpad_config.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_wpad_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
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
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QFontMetrics, QFont
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication,QMessageBox,QLabel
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
        controls=(page.wpad_config_hint,page.btn_wpad_config,page.btn_wpad_stop,
                  page.btn_wpad_details,page.btn_wpad_clear,page.wpad_config_status)
        labels=(page.wpad_config_hint,page.wpad_config_status)
        app.processEvents()
        assert window.size()==QSize(1080,700)
        original_styles=[control.styleSheet() for control in controls]
        normal_heights=[QFontMetrics(control.font()).height() for control in controls]
        shrink_langs=set()

        def natural_height(label):
            # Separate ordinary QLabel, outside the live layout and without
            # its minimum constraints. Match its current effective renderer.
            ref=QLabel(label.parentWidget())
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
                ref.setText(label.text())
                ref.ensurePolished()
                assert ref.minimumHeight()==ref.minimumWidth()==0
                assert ref.font()==label.font()
                assert ref.fontMetrics().lineSpacing()==label.fontMetrics().lineSpacing()
                assert ref.contentsMargins()==label.contentsMargins()
                assert ref.frameWidth()==label.frameWidth()
                assert ref.margin()==label.margin() and ref.indent()==label.indent()
                assert ref.alignment()==label.alignment() and ref.objectName()==label.objectName()
                assert ref.wordWrap()==label.wordWrap() and ref.textFormat()==label.textFormat()
                assert ref.textInteractionFlags()==label.textInteractionFlags() and ref.text()==label.text()
                return ref.heightForWidth(label.width())
            finally:
                ref.deleteLater()

        def fit_and_reach(control,lang,large,mode,index):
            # Stop after at most ten ordinary event turns; do not force a live
            # label's geometry. Require consecutive stable *valid* samples,
            # then scroll the full control into the actual viewport.
            previous=None
            for _ in range(10):
                app.processEvents();QTest.qWait(2)
                viewport=scroll.viewport()
                assert control.width()>0 and control.height()>0
                assert control.width()<=viewport.width() and control.height()<=viewport.height()
                center=control.mapTo(scroll.widget(),QPoint(control.width()//2,control.height()//2))
                scroll.ensureVisible(center.x(),center.y(),(control.width()+1)//2,(control.height()+1)//2)
                app.processEvents();QTest.qWait(2)
                natural=natural_height(control) if control in labels else 0
                measured=control.heightForWidth(control.width()) if control in labels else 0
                top=control.mapTo(viewport,QPoint(0,0))
                bottom=control.mapTo(viewport,QPoint(control.width()-1,control.height()-1))
                sample=(control.width(),control.height(),natural,measured,
                        viewport.width(),viewport.height(),top.x(),top.y(),bottom.x(),bottom.y(),control.minimumHeight())
                valid=(control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                       and (control not in labels or control.height()>=measured==natural==control.minimumHeight()>0))
                if valid and sample==previous:
                    break
                previous=sample if valid else None
            else:
                raise AssertionError(("wpad panel geometry",lang,large,mode,index,sample))
            assert control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
            if control in labels:
                assert control.wordWrap() and control.textFormat()==Qt.TextFormat.PlainText
                assert control.height()>=measured==natural==control.minimumHeight()>0
            # Original x-only reach or clipping oracle remains enforced, now
            # together with strict vertical corners and the natural HFW.
            assert top.x()>=0 and bottom.x()<viewport.width()
            return sample

        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            for large in (False,True):
                try:
                    if large:
                        for control,style,height in zip(controls,original_styles,normal_heights):
                            size=max(16,(height*5+3)//4)
                            control.setStyleSheet(style+f"\nfont-size:{size}px;")
                        app.processEvents()
                        assert all(QFontMetrics(control.font()).height()>height
                                   for control,height in zip(controls,normal_heights))
                    prior=scroll.widget().minimumWidth()

                    def check_geometry(mode):
                        assert window.size()==QSize(1080,700)
                        assert page.wpad_config_hint.text()==i18n.t("wpad_config.hint")
                        assert page.wpad_config_status.text()==i18n.t("wpad_config.enabled")
                        for index,control in enumerate(controls):
                            fit_and_reach(control,lang,large,mode,index)
                        # Measure a shorter text and the restored exact text
                        # without resizing the label or retaining its old min.
                        for label in labels:
                            original_text=label.text();original_font=QFont(label.font())
                            label.setText("Short")
                            short=fit_and_reach(label,lang,large,mode,"short")
                            assert label.font()==original_font
                            label.setText(original_text)
                            restored=fit_and_reach(label,lang,large,mode,"restored text")
                            assert label.text()==original_text and label.font()==original_font
                            if short[2]<restored[2]:
                                assert short[-1]<restored[-1] and short[1]<restored[1]
                                shrink_langs.add(lang)
                        # Check both changed non-success status labels at the
                        # authentic host width and again under overflow stress.
                        for value in (wp.WpadSnapshot(),wp.WpadSnapshot("malformed")):
                            token=object();assert page.begin_wpad_config(token)
                            page.finish_wpad_config(token,value)
                            assert page.wpad_config_status.text()==i18n.t("wpad_config."+value.state)
                            fit_and_reach(page.wpad_config_status,lang,large,mode,"status:"+value.state)
                        token=object();assert page.begin_wpad_config(token)
                        page.finish_wpad_config(token,expected)
                        assert page._wpad_config==expected
                        fit_and_reach(page.wpad_config_status,lang,large,mode,"status:restored")
                        page.clear_wpad_config();app.processEvents()
                        assert page._wpad_config is None and not page.wpad_config_status.isVisible()
                        token=object();assert page.begin_wpad_config(token)
                        page.finish_wpad_config(token,expected)
                        assert page._wpad_config==expected and page.wpad_config_status.isVisible()
                        fit_and_reach(page.wpad_config_status,lang,large,mode,"status:reshown")
                        assert len(calls)==1

                    # The natural minimum host must pass without the former
                    # artificial minimum content width masking wrapping.
                    scroll.horizontalScrollBar().setValue(0);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior
                    check_geometry("natural")
                    assert scroll.widget().minimumWidth()==prior
                    # Separately retain the previous forced overflow stress.
                    try:
                        scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                        assert scroll.widget().width()>scroll.viewport().width()
                        scroll.horizontalScrollBar().setValue(0)
                        check_geometry("overflow")
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior
                    assert window.size()==QSize(1080,700)
                finally:
                    for control,style in zip(controls,original_styles):
                        control.setStyleSheet(style)
                    app.processEvents()
                assert all(QFontMetrics(control.font()).height()==height
                           for control,height in zip(controls,normal_heights))
                if large:
                    for label in labels:
                        fit_and_reach(label,lang,False,"font restored","label")
        assert shrink_langs=={"zh","en"}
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
