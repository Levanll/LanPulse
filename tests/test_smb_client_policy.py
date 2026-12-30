"""Synthetic SMB client configuration only; never enumerate or contact shares."""
from itertools import product
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en,i18n_zh
from core import i18n,platform_win as pw,smb_client_policy as smb


def test_independent_boolean_fields_strict_envelope():
    for signing,guest in product((True,False,None),repeat=2):
        policy=smb.SmbClientPolicy(signing,guest)
        assert smb.valid_result(policy)
        assert smb.validate_result({"signing":signing,"guest":guest})==policy
    for bad in (True,False,0,[],{},None,{"signing":True},
                {"signing":False,"guest":False,"server":"PRIVATE"}):
        assert smb.validate_result(bad)==smb.SmbClientPolicy()
    for bad in (0,1,"true","false",[],{}):
        assert smb.validate_result({"signing":bad,"guest":False})==smb.SmbClientPolicy(None,False)
        assert smb.validate_result({"signing":True,"guest":bad})==smb.SmbClientPolicy(True,None)
        assert not smb.valid_result(smb.SmbClientPolicy(bad,False))
    assert not smb.valid_result(SimpleNamespace(signing=True,guest=False))


def test_read_exact_fixed_local_query_timeout_and_no_raw_output(monkeypatch):
    run=Mock(return_value={"signing":True,"guest":False})
    monkeypatch.setattr(pw,"run_ps_json",run)
    owner=object()
    assert smb.read_owned_policy(owner=owner)==smb.SmbReadResult(owner,smb.SmbClientPolicy(True,False))
    run.assert_called_once_with(smb._READ_PS,timeout=5.0,require_output=True)
    script=run.call_args.args[0]
    assert script.count("Get-SmbClientConfiguration -ErrorAction Stop | Select-Object -First 2")==1
    assert "RequireSecuritySignature" in script and "EnableInsecureGuestLogons" in script
    for forbidden in ("Get-SmbConnection","Get-SmbMapping","Get-SmbSession","Get-SmbShare","Set-Smb",
                      "Reset-Smb","CimSession","ComputerName","Credential","New-CimSession","ServerName",
                      "Test-NetConnection","Invoke-WebRequest","Get-WinEvent","net use","EnableSecuritySignature"):
        assert forbidden not in script
    run.side_effect=RuntimeError("PRIVATE")
    assert smb.read_policy()==smb.SmbClientPolicy()
    monkeypatch.undo()
    timeout=Mock(return_value=(-1,json.dumps({"signing":True,"guest":False})))
    monkeypatch.setattr(pw,"run_ps",timeout)
    assert smb.read_policy()==smb.SmbClientPolicy()
    timeout.assert_called_once()
    assert timeout.call_args.kwargs=={"timeout":5.0,"merge_stderr":False}
    assert "Get-SmbClientConfiguration" in timeout.call_args.args[0]
    assert "ConvertTo-Json" in timeout.call_args.args[0]


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM and parser only")
def test_windows_synthetic_cim_projection_no_provider(monkeypatch):
    run=Mock(return_value=(0,'{"signing":true,"guest":false}'))
    with monkeypatch.context() as patch:
        patch.setattr(pw,"run_ps",run)
        assert smb.read_policy()==smb.SmbClientPolicy(True,False)
    run.assert_called_once()
    script,=run.call_args.args
    payload=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe()
    assert exe
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],
                          capture_output=True,text=True,timeout=15)
    assert parsed.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-SmbClientConfiguration { throw 'live provider forbidden' }
function New-Row {
    param($Signing=$true,$Guest=$false,$Class='MSFT_SmbClientConfiguration',
          $Namespace='root/Microsoft/Windows/Smb',$MissingSigning=$false,$MissingGuest=$false,
          $WrongSigning=$false,$WrongGuest=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if(-not $MissingSigning){
        if($WrongSigning){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('RequireSecuritySignature','PRIVATE','String',$f))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('RequireSecuritySignature',$Signing,'Boolean',$f))}
    }
    if(-not $MissingGuest){
        if($WrongGuest){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('EnableInsecureGuestLogons',([uint32]1),'UInt32',$f))}
        else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('EnableInsecureGuestLogons',$Guest,'Boolean',$f))}
    }
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('OtherField','PRIVATE','String',$f))
    $o
}
function Check($row,$a,$b){
    $r=Project-SmbClientPolicy @($row)
    if(@($r.PSObject.Properties).Count -ne 2 -or
        ($null -eq $a -and $null -ne $r.signing) -or
        ($null -eq $b -and $null -ne $r.guest) -or
        ($null -ne $a -and ($r.signing -isnot [bool] -or $r.signing -ne $a)) -or
        ($null -ne $b -and ($r.guest -isnot [bool] -or $r.guest -ne $b))){
        throw 'Unexpected projection'
    }
}
foreach($a in @($true,$false)) {foreach($b in @($true,$false)) {
    Check (New-Row -Signing $a -Guest $b) $a $b
}}
Check (New-Row -MissingSigning $true) $null $false
Check (New-Row -MissingGuest $true) $true $null
Check (New-Row -WrongSigning $true) $null $false
Check (New-Row -WrongGuest $true) $true $null
Check (New-Row -MissingSigning $true -MissingGuest $true) $null $null
$cases=@(
    @{rows=@()},
    @{rows=@((New-Row),(New-Row))},
    @{rows=@((New-Row -Class 'MSFT_Other'))},
    @{rows=@((New-Row -Namespace 'root/Other'))},
    @{rows=@([pscustomobject]@{RequireSecuritySignature=$true;EnableInsecureGuestLogons=$false})}
)
foreach($case in $cases){
    $rejected=$false
    try{$null=Project-SmbClientPolicy $case.rows}catch{$rejected=$true}
    if(-not $rejected){throw 'Invalid row accepted'}
}
'OK'
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",smb._PROJECT_PS+fixture],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout.strip()=="OK"


def test_all_bilingual_policy_combinations_no_fault_or_downgrade_claim():
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            for signing,guest in product((True,False,None),repeat=2):
                lines=smb.display_lines(smb.SmbClientPolicy(signing,guest))
                assert lines[0]==i18n.t("smb_policy.signing_row",state=i18n.t("smb_policy."+("unknown" if signing is None else "required" if signing else "not_required")))
                assert lines[1]==i18n.t("smb_policy.guest_row",state=i18n.t("smb_policy."+("unknown" if guest is None else "allowed" if guest else "not_allowed")))
                assert (i18n.t("smb_policy.signing_help") in lines)==(signing is True)
                assert (i18n.t("smb_policy.not_required_help") in lines)==(signing is False)
                assert (i18n.t("smb_policy.guest_blocked_help") in lines)==(guest is False)
                assert (i18n.t("smb_policy.guest_allowed_help") in lines)==(guest is True)
                assert lines[-1]==i18n.t("smb_policy.caution")
                assert not any("Set-Smb" in x for x in lines)
                assert ("不要为排障关闭签名、启用不安全访客" if lang=="zh" else
                        "Do not disable signing, enable insecure guest logons") in lines[-1]
            assert smb.display_lines(smb.SmbClientPolicy("PRIVATE",False))==smb.display_lines(smb.SmbClientPolicy())
    finally:
        i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_smb_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._smb_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("smb_policy.details")
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_smb_policy()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_smb_details.click()
    assert seen==[True] and page._smb_dialog is None and not errors,errors


def _assert_manual_guest_hint(page,lang):
    from PySide6.QtCore import Qt
    hint=page.smb_policy_hint
    assert hint.isVisible() and hint.wordWrap() and hint.textFormat()==Qt.TextFormat.PlainText
    assert hint.text()==i18n.t("smb_policy.hint")
    assert "Microsoft > Windows > SMBClient > Security" in hint.text()
    phrases=(
        ("0x80070035 alone is inconclusive","Manually check Event Viewer > Applications and Services Logs",
         "event 31017 records guest-logon rejection","Match failure time and target",
         "LanPulse does not read this log","Missing, unreadable or unrelated events do not rule it out",
         "no connection or changes","authenticated SMB2/3","server signing support","ask IT/admin",
         "Never enable insecure guest logons or SMB1, or disable signing, encryption or firewall.")
        if lang=="en" else
        ("仅凭 0x80070035 不能确定原因","手动查看事件查看器 > 应用程序和服务日志",
         "事件 31017 记录访客登录被拒","核对故障时间和目标",
         "LanPulse 不读此日志","无事件、无法读取或事件无关均不能排除",
         "不连接、不修改","SMB2/3 身份验证","支持签名的服务器","咨询 IT/管理员",
         "不要启用不安全访客登录或 SMB1，也不要关闭签名、加密或防火墙。"))
    assert all(phrase in hint.text() for phrase in phrases)


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"))
    for attr in ("run_ps_json","run_ps"):
        monkeypatch.setattr(pw,attr,forbidden)
    app=QApplication.instance() or QApplication(["smb","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.smb_policy_requested);stops=QSignalSpy(page.smb_policy_stop_requested)
        assert reads.count()==0 and not page.btn_smb_details.isEnabled()
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            _assert_manual_guest_hint(page,lang)
            assert reads.count()==stops.count()==0 and page._smb_policy is None
            assert not page.btn_smb_details.isEnabled()
        page.btn_smb_policy.click();assert reads.count()==1
        owner=object();assert page.begin_smb_policy(owner)
        assert not page.btn_smb_policy.isEnabled() and page.btn_smb_stop.isEnabled()
        page.finish_smb_policy(object(),smb.SmbClientPolicy(True,True))
        assert page._smb_policy is None
        page.finish_smb_policy(owner,smb.SmbClientPolicy(True,None))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            _assert_manual_guest_hint(page,lang)
            assert page.smb_policy_status.text()==i18n.t("smb_policy.partial")
            _inspect_dialog(page,"\n".join(smb.display_lines(smb.SmbClientPolicy(True,None))))
            assert reads.count()==1
        owner=object();assert page.begin_smb_policy(owner)
        assert page._smb_policy is None and not page.btn_smb_details.isEnabled()
        page.btn_smb_stop.click();assert stops.count()==1
        page.stop_smb_policy(owner);page.finish_smb_policy(owner,smb.SmbClientPolicy(True,False))
        assert page._smb_policy is None and page.smb_policy_status.text()==i18n.t("smb_policy.cancelled")
        owner=object();assert page.begin_smb_policy(owner)
        page.finish_smb_policy(owner,smb.SmbClientPolicy())
        assert page.smb_policy_status.text()==i18n.t("smb_policy.unavailable")
        _inspect_dialog(page,"\n".join(smb.display_lines(smb.SmbClientPolicy())),clear=True)
        assert not page.btn_smb_details.isEnabled() and page._smb_policy is None
        page.finish_smb_policy(owner,smb.SmbClientPolicy(True,False))
        assert page._smb_policy is None and page.state.report is sentinel
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            _assert_manual_guest_hint(page,lang)
            assert reads.count()==1 and stops.count()==1
            assert page._smb_policy is None and not page.btn_smb_details.isEnabled()
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_smb_policy.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_smb_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_smb_policy=lambda *a,**k:mw.MainWindow._finish_smb_policy(w,*a,**k)
    mw.MainWindow._on_smb_policy_requested(w)
    page.begin_smb_policy.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_smb_policy_requested(w)
    owner=w._smb_owner
    runner.run.assert_called_once_with(mw.read_owned_policy,owner=owner)
    mw.MainWindow._on_smb_policy_stop_requested(w)
    page.stop_smb_policy.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,smb.SmbReadResult(object(),smb.SmbClientPolicy(True,False)))
    page.finish_smb_policy.assert_called_once_with(owner,smb.SmbClientPolicy())
    runner.run.return_value=False
    mw.MainWindow._on_smb_policy_requested(w)
    assert w._smb_owner is None and w._pending_kind==""
    assert page.finish_smb_policy.call_args.args[1]==smb.SmbClientPolicy()


def _natural_smb_hint_height(hint):
    """Independent natural witness: no prior owned minimum or layout mutation."""
    from PySide6.QtWidgets import QLabel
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
        return ref.heightForWidth(hint.width())
    finally:ref.deleteLater()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["smb-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps_json"),(pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=smb.SmbClientPolicy(True,False)
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return smb.SmbReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_policy",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        scroll=page._scenario_scroll
        def assert_hint_reachable(lang):
            _assert_manual_guest_hint(page,lang)
            hint=page.smb_policy_hint
            def geometry():
                # Read-only, bounded diagnostics: no text, provider values or
                # extra event-loop turns. Capture focus and scroll movement
                # separately from the existing visibility oracle.
                try:
                    inner=scroll.widget()
                    viewport=scroll.viewport()
                    vbar=scroll.verticalScrollBar()
                    hbar=scroll.horizontalScrollBar()
                    focus=app.focusWidget()
                    roles=(("hint",hint),("ntlm_hint",page.smb_policy_ntlm_hint),
                           ("ntlm_boundary",page.smb_policy_ntlm_boundary),
                           ("ntlm_safety",page.smb_policy_ntlm_safety),("read",page.btn_smb_policy),
                           ("stop",page.btn_smb_stop),("details",page.btn_smb_details),
                           ("clear",page.btn_smb_clear),("status",page.smb_policy_status))
                    position=hint.mapTo(viewport,QPoint(0,0))
                    anchor=hint.mapTo(inner,QPoint(0,0))
                    panel=page._smb_panel
                    panel_anchor=panel.mapTo(inner,QPoint(0,0))
                    bottom=hint.mapTo(viewport,QPoint(hint.width()-1,hint.height()-1))
                    return {
                        "viewport":(viewport.width(),viewport.height()),
                        "inner":(inner.width(),inner.height(),inner.minimumWidth(),inner.minimumHeight()),
                        "hint":(hint.width(),hint.height(),hint.minimumWidth(),hint.minimumHeight()),
                        "position":(position.x(),position.y()),
                        "bottom":(bottom.x(),bottom.y()),
                        "anchor":(anchor.x(),anchor.y()),
                        "panel":(panel_anchor.x(),panel_anchor.y(),panel.width(),panel.height(),
                                 panel.minimumWidth(),panel.minimumHeight(),panel.maximumWidth()),
                        "vertical":(vbar.minimum(),vbar.maximum(),vbar.value(),vbar.pageStep()),
                        "horizontal":(hbar.minimum(),hbar.maximum(),hbar.value(),hbar.pageStep()),
                        "focus":next((name for name,widget in roles if focus is widget),
                                     "none" if focus is None else "other"),
                        "pending_zero_timers":sum(
                            timer.isActive() and timer.isSingleShot() and timer.interval()==0
                            for timer in inner.findChildren(QTimer)),
                    }
                except Exception:
                    return "unavailable"

            # The scenario page's wrapped labels schedule 0-ms height
            # fits on retranslation/resize. A fixed wait does not guarantee
            # that the scroll target or viewport has completed layout.
            # Observe bounded, timer-free geometry stability before exactly
            # one explicit scroll; never use visibility as the wait criterion.
            before_wait=geometry()
            before_ensure=after_ensure=after_events="not_reached"
            previous=last_change="not_reached"
            stable=rounds=0

            def failure_geometry(check):
                try:
                    actual_hfw=hint.heightForWidth(hint.width())
                except Exception:
                    actual_hfw="unavailable"
                # Keep the existing independent natural-HFW witness, and
                # never allow a diagnostic exception to replace the failure.
                try:
                    natural_hfw=_natural_smb_hint_height(hint)
                except Exception:
                    natural_hfw="unavailable"
                payload={
                    "check":check,"lang":lang,"rounds":rounds,"stable_transitions":stable,
                    "before_wait":before_wait,"last_change":last_change,
                    "before_ensure":before_ensure,"after_ensure":after_ensure,
                    "after_events":after_events,"actual_hfw":actual_hfw,"natural_hfw":natural_hfw,
                }
                try:
                    # Captured stdout keeps a complete compact receipt even
                    # when pytest truncates the assertion's object repr.
                    print("SMB_LAYOUT_V3 "+json.dumps(payload,separators=(",",":")),flush=True)
                except Exception:
                    return "SMB_LAYOUT_V3 unavailable"
                return "SMB_LAYOUT_V3 "+check

            QTest.qWait(30);app.processEvents()
            for rounds in range(1,41):
                QTest.qWait(5);app.processEvents()
                current=geometry()
                before_ensure=current
                if current!=previous:
                    last_change=previous
                if (isinstance(current,dict) and current["pending_zero_timers"]==0
                        and current==previous):
                    stable+=1
                else:
                    stable=0
                previous=current
                if stable>=3:
                    break
            # A never-settling layout is itself a test failure, not a skip.
            assert stable>=3, failure_geometry("pre_scroll_stability")
            scroll.ensureWidgetVisible(hint)
            after_ensure=geometry()
            app.processEvents()
            after_events=geometry()

            assert hint.minimumHeight()==hint.heightForWidth(hint.width()), failure_geometry("owned_height")
            top=hint.mapTo(scroll.viewport(),QPoint(0,0))
            bottom=hint.mapTo(scroll.viewport(),QPoint(hint.width()-1,hint.height()-1))
            assert scroll.viewport().rect().contains(top), failure_geometry("top_visible")
            assert scroll.viewport().rect().contains(bottom), failure_geometry("bottom_visible")
            assert hint.heightForWidth(hint.width())>0, failure_geometry("positive_height")
            assert hint.height()>=hint.heightForWidth(hint.width()), failure_geometry("height_fit")
            # Own HFW can reflect a stale minimum; independently require natural fit.
            assert hint.minimumHeight()==_natural_smb_hint_height(hint)>0, failure_geometry("natural_fit")
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert_hint_reachable(lang)
            assert not calls and finished.count()==cancelled.count()==0
            assert page._smb_policy is None and not page.btn_smb_details.isEnabled()
        # The displayed hint must reflow after actual window/font changes,
        # and restore the normal geometry without leaving a stale minimum.
        hint=page.smb_policy_hint
        original_font=QFont(hint.font())
        window.resize(1440,700);app.processEvents()
        assert_hint_reachable("en")
        window.resize(1080,700);app.processEvents()
        assert_hint_reachable("en")
        larger_font=QFont(original_font)
        if larger_font.pointSizeF()>0:
            larger_font.setPointSizeF(larger_font.pointSizeF()+1)
        else:
            larger_font.setPixelSize(larger_font.pixelSize()+2)
        hint.setFont(larger_font);app.processEvents()
        assert_hint_reachable("en")
        hint.setFont(original_font);app.processEvents()
        assert_hint_reachable("en")
        assert not calls and finished.count()==cancelled.count()==0
        page.btn_smb_policy.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._smb_policy==expected and finished.count()==1
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert_hint_reachable(lang)
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            assert_hint_reachable(lang)
            for control in (page.smb_policy_hint,page.smb_policy_ntlm_hint,
                            page.smb_policy_ntlm_boundary,page.smb_policy_ntlm_safety,
                            page.btn_smb_policy,page.btn_smb_stop,
                            page.btn_smb_details,page.btn_smb_clear,page.smb_policy_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(smb.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_smb_policy.click();assert entered.wait(5)
        page.btn_smb_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._smb_policy is None
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert_hint_reachable(lang)
            assert len(calls)==2 and cancelled.count()==1
        entered.clear();release.clear();page.btn_smb_policy.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._smb_policy is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_smb_hint_owned_minimum_shrinks_and_preserves_external_minimum(monkeypatch):
    """Actual scenario/label: same text, narrow-to-wide natural height must shrink."""
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    app=QApplication.instance() or QApplication(["smb-owned-min","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=None
    try:
        i18n.set_language("en")
        page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS)
        page.resize(570,700);page.show();app.processEvents()
        hint=page.smb_policy_hint
        reads=QSignalSpy(page.smb_policy_requested);stops=QSignalSpy(page.smb_policy_stop_requested)
        def natural_fit(lang):
            previous=None;sample=None
            for _ in range(10):
                app.processEvents();QTest.qWait(3);app.processEvents()
                _assert_manual_guest_hint(page,lang)
                natural=_natural_smb_hint_height(hint)
                sample=(hint.width(),hint.height(),hint.minimumHeight(),hint.heightForWidth(hint.width()),natural)
                valid=(sample[0]>0 and sample[1]>=sample[2]==sample[3]==sample[4]>0
                       and not hint._height_update.isActive())
                if valid and sample==previous:return sample
                previous=sample if valid else None
            raise AssertionError(("SMB natural-height convergence",lang,sample))
        assert page.size()==QSize(570,700)
        narrow=natural_fit("en")
        original_text=hint.text()
        page.resize(813,700);app.processEvents();assert page.size()==QSize(813,700)
        wide=natural_fit("en")
        assert hint.text()==original_text and wide[0]>narrow[0]
        # Fails with the old owned-minimum bug: old min is larger than the
        # independent wide natural HFW, even though own HFW equals that min.
        assert narrow[4]>wide[4] and narrow[2]>wide[2]
        assert page._scenario_scroll.horizontalScrollBar().maximum()==0

        i18n.set_language("zh");page.retranslate();app.processEvents()
        natural_fit("zh")
        i18n.set_language("en");page.retranslate();app.processEvents()
        restored=natural_fit("en")
        assert restored[0]==wide[0] and restored[4]==wide[4]
        font=QFont(hint.font())
        large=QFont(font)
        if large.pointSizeF()>0:large.setPointSizeF(large.pointSizeF()+1)
        else:large.setPixelSize(large.pixelSize()+2)
        hint.setFont(large);app.processEvents()
        natural_fit("en")
        hint.setFont(font);app.processEvents()
        normal=natural_fit("en")
        assert normal[0]==restored[0] and normal[4]==restored[4]

        # A minimum imposed by another owner is not ours to clear.
        external=hint.minimumHeight()+37
        hint.setMinimumHeight(external)
        i18n.set_language("zh");page.retranslate();app.processEvents()
        previous=None;sample=None
        for _ in range(10):
            app.processEvents();QTest.qWait(3);app.processEvents()
            sample=(hint.width(),hint.height(),hint.minimumHeight(),hint._height_update.isActive())
            if sample==previous and not sample[3]:break
            previous=sample
        else:raise AssertionError(("SMB external minimum convergence",sample))
        _assert_manual_guest_hint(page,"zh")
        assert hint.minimumHeight()==external and hint.height()>=external
        assert reads.count()==stops.count()==0 and page._smb_policy is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_smb_ntlm_manual_hints_are_static_and_fit_shared_panel(monkeypatch):
    import socket
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    app=QApplication.instance() or QApplication(["smb-ntlm-guide","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=None
    try:
        page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS)
        page.resize(570,700);page.show();app.processEvents()
        hints=(page.smb_policy_ntlm_hint,page.smb_policy_ntlm_boundary,page.smb_policy_ntlm_safety)
        keys=("smb_policy.ntlm_hint","smb_policy.ntlm_boundary","smb_policy.ntlm_safety")
        labels=(page.smb_policy_hint,)+hints
        controls=labels+(page.btn_smb_policy,page.btn_smb_stop,page.btn_smb_details,page.btn_smb_clear)
        reads=QSignalSpy(page.smb_policy_requested);stops=QSignalSpy(page.smb_policy_stop_requested)
        scroll=page._scenario_scroll
        targets=page._diagnostic_index_targets()
        observed=smb.SmbClientPolicy(True,False)
        token=object();assert page.begin_smb_policy(token);page.finish_smb_policy(token,observed)
        expected={
            "en": (("24H2","configured SMB NTLM blocking","Kerberos","IP","workgroup","NAS"),
                   ("does not check NTLM policy","determine the cause","IT/admin","server name","authentication","policy"),
                   ("Do not disable NTLM blocking","add exceptions")),
            "zh": (("24H2","若配置 SMB 阻止 NTLM","Kerberos","IP","工作组","NAS"),
                   ("不核对 NTLM 策略","不确定故障原因","服务器管理员或 IT","服务器名称","身份验证","策略"),
                   ("不要仅为恢复共享访问","关闭 NTLM 阻止","添加例外")),
        }

        def assert_guidance(lang):
            for hint,key,fragments in zip(hints,keys,expected[lang]):
                assert hint.isVisible() and hint.wordWrap() and hint.textFormat()==Qt.TextFormat.PlainText
                assert hint.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                assert hint.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
                assert hint.text()==i18n.t(key)
                assert all(x in hint.text() for x in fragments)

        def assert_no_effect(current):
            assert reads.count()==stops.count()==0
            assert page._smb_policy is current and page._smb_owner is None and page._smb_dialog is None
            assert page.state.report is sentinel and page._diagnostic_index_targets()==targets
            forbidden.assert_not_called()

        def settle_and_reach(lang,scale,current):
            assert_guidance(lang)
            parent=controls[0].parentWidget()
            assert parent is not None and all(w.parentWidget() is parent for w in controls)
            previous=None;sample=None
            for _ in range(40):
                app.processEvents();QTest.qWait(5);app.processEvents()
                rects=tuple((w.x(),w.y(),w.width(),w.height()) for w in controls)
                fits=tuple((h.minimumHeight(),h.heightForWidth(h.width()),
                            _natural_smb_hint_height(h),h.height(),h._height_update.isActive())
                           for h in labels)
                sample=(parent.width(),parent.height(),scroll.viewport().width(),
                        scroll.viewport().height(),rects,fits)
                valid=(all(w>0 and h>0 for _,_,w,h in rects)
                       and all(m==owned==natural>0 and actual>=natural and not active
                               for m,owned,natural,actual,active in fits))
                if valid and sample==previous:
                    break
                previous=sample if valid else None
            else:raise AssertionError(("SMB_NTLM_SHARED_LAYOUT_UNSETTLED",lang,scale,sample))
            # Same parent and two identical valid snapshots; a stable overlap is a failure.
            assert all(a[1]+a[3]<=b[1] for a,b in zip(rects,rects[1:])), ("SMB_NTLM_ORDER",lang,scale,rects)
            for n,hint in enumerate(hints):
                previous=None;sample=None
                for _ in range(10):
                    app.processEvents();QTest.qWait(3)
                    w,h=hint.width(),hint.height()
                    viewport=scroll.viewport()
                    assert 0<w<=viewport.width() and 0<h<=viewport.height(), (
                        "SMB_NTLM_LABEL_SIZE",lang,scale,n,w,h,viewport.width(),viewport.height())
                    centre=hint.mapTo(scroll.widget(),QPoint(w//2,h//2))
                    scroll.ensureVisible(centre.x(),centre.y(),(w+1)//2,(h+1)//2)
                    app.processEvents();QTest.qWait(3)
                    top=hint.mapTo(viewport,QPoint(0,0))
                    bottom=hint.mapTo(viewport,QPoint(hint.width()-1,hint.height()-1))
                    natural=_natural_smb_hint_height(hint)
                    measured=hint.heightForWidth(hint.width())
                    sample=(hint.width(),hint.height(),hint.minimumHeight(),measured,natural,
                            top.x(),top.y(),bottom.x(),bottom.y(),viewport.width(),viewport.height())
                    valid=(hint.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                           and hint.height()>=hint.minimumHeight()==measured==natural>0
                           and not hint._height_update.isActive())
                    if valid and sample==previous:break
                    previous=sample if valid else None
                else:raise AssertionError(("SMB_NTLM_REACH",lang,scale,n,sample))
                QTest.mouseClick(hint,Qt.MouseButton.LeftButton);app.processEvents()
                assert_no_effect(current)
            assert_no_effect(current)

        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            page.resize(570,700);app.processEvents()
            settle_and_reach(lang,"normal",observed)
            styles=tuple(h.styleSheet() for h in hints)
            heights=tuple(QFontMetrics(h.font()).height() for h in hints)
            try:
                # Explicit local stylesheet overrides the inherited QSS font.
                for hint,style,height in zip(hints,styles,heights):
                    hint.setStyleSheet(style+f"\nfont-size:{max(16,height*2)}px;")
                app.processEvents()
                actual=tuple(QFontMetrics(h.font()).height() for h in hints)
                assert all(a>b and a>=2*b-1 for a,b in zip(actual,heights)), ("SMB_NTLM_EFFECTIVE_FONT",lang,heights,actual)
                settle_and_reach(lang,"large",observed)
            finally:
                for hint,style in zip(hints,styles):hint.setStyleSheet(style)
                app.processEvents()
            assert tuple(QFontMetrics(h.font()).height() for h in hints)==heights
            settle_and_reach(lang,"restored",observed)
            page.resize(813,700);app.processEvents()
            settle_and_reach(lang,"wide",observed)
            page.resize(570,700);app.processEvents()
            settle_and_reach(lang,"narrow",observed)
        page.clear_smb_policy();app.processEvents()
        settle_and_reach("en","cleared",None)
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(old);app.processEvents()
