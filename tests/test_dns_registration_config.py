"""Synthetic DNS registration settings tests; never invoke the actual provider."""
import base64
import json
import subprocess
from threading import Event
from unittest.mock import Mock
from dataclasses import replace

import pytest
from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, dns_registration_config as dr


def payload(**kw):
    return {"state":"observed","register":"enabled","suffix":"disabled",**kw}


def test_index_and_closed_wire(monkeypatch):
    run=Mock(side_effect=AssertionError("unexpected provider"))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    class OtherString(str): pass
    for value in (1,2,123,4294967294):
        assert dr.normalize_index(str(value))==value
    for bad in (None,1,True,b"1",[] ,{},"","0","01","+1","-1","1 "," 1","1\n","8\r0",
                "٨","８","1e2","1.0","1;exit","4294967295","4294967296","12345678901",
                "1\x00",OtherString("1"),"1\u2028","1\u200b"):
        assert dr.normalize_index(bad) is None
        assert dr.read_owned_dns_registration(owner=owner,index=bad).snapshot==dr.DnsRegistrationSnapshot()
    run.assert_not_called()
    for name in ("none","multiple","unavailable"):
        assert dr.validate_result({"state":name})==dr.DnsRegistrationSnapshot(name)
        assert dr.validate_result({"state":name,"register":"unknown"})==dr.DnsRegistrationSnapshot("malformed")
    for a in dr._FLAGS:
        for b in dr._FLAGS:
            value=dr.validate_result(payload(register=a,suffix=b))
            assert value==dr.DnsRegistrationSnapshot("observed",a,b) and dr.valid_result(value)
            unknown=(a=="unknown",b=="unknown")
            assert dr.status_key(value)==("unknown_all" if all(unknown) else "partial" if any(unknown) else "result")
    for bad in (None,{},[],True,payload(private="PRIVATE"),payload(state="bad"),
                payload(register=True),payload(register="Enabled"),payload(register=0),payload(register=[]),
                payload(suffix=None),payload(suffix="0"),payload(suffix={}),{"state":"observed","register":"enabled"}):
        assert dr.validate_result(bad)==dr.DnsRegistrationSnapshot("malformed")
    assert not dr.valid_result(replace(dr.DnsRegistrationSnapshot("none"),register="disabled"))
    assert not dr.valid_result(replace(dr.DnsRegistrationSnapshot("observed"),suffix=OtherString("enabled")))


def test_fixed_provider_source_raw_failure_and_json_boundary(monkeypatch,caplog):
    real_run_ps=pw.run_ps
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    expected=payload()
    run=Mock(return_value=(0,json.dumps(expected)));monkeypatch.setattr(pw,"run_ps",run)
    owner=object();index="4294967294"
    value=dr.read_owned_dns_registration(owner=owner,index=index)
    assert value==dr.DnsRegistrationReadResult(owner,dr.validate_result(expected))
    script=dr._READ_PS.replace("__INDEX__",index)
    run.assert_called_once_with(script,timeout=5.0,merge_stderr=False)
    assert script.count(r"DnsClient\Get-DnsClient")==1
    assert r"DnsClient\Get-DnsClient -InterfaceIndex $index -ErrorAction Stop" in script
    assert "Select-Object -First 2" in script and "Get-DnsClient" not in dr._PROJECT_PS
    assert script.count(index)==1
    for forbidden in ("CimSession","ComputerName","InterfaceAlias","ConnectionSpecificSuffix","Hostname",
                      "ServerAddress","Get-NetAdapter","Get-CimInstance","Set-DnsClient","Register-DnsClient",
                      "ipconfig","Resolve-DnsName","Get-DnsClientGlobalSetting","Get-DnsClientNrptPolicy",
                      "Clear-DnsClientCache","Invoke-CimMethod","Set-CimInstance","Invoke-WebRequest"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE "+script)
        value=dr.read_owned_dns_registration(owner=owner,index=index)
        assert value==dr.DnsRegistrationReadResult(owner,dr.DnsRegistrationSnapshot())
        assert "PRIVATE" not in repr(value) and index not in repr(value)
    duplicate=json.dumps(expected).replace('"register": "enabled"','"register": "disabled", "register": "enabled"')
    for out in ("","PRIVATE",script,"x"*4097,duplicate,'{"state":NaN}',json.dumps(expected)+"\nPRIVATE",
                json.dumps({**expected,"private":"PRIVATE"}),b"{}"):
        run.return_value=(0,out)
        value=dr.read_owned_dns_registration(owner=owner,index=index)
        assert value.snapshot==dr.DnsRegistrationSnapshot("malformed")
        assert "PRIVATE" not in repr(value) and index not in repr(value)
    run.side_effect=RuntimeError("PRIVATE "+script)
    assert dr.read_owned_dns_registration(owner=owner,index=index).snapshot==dr.DnsRegistrationSnapshot()
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert dr.read_owned_dns_registration(owner=owner,index=index).snapshot==dr.DnsRegistrationSnapshot()
    run.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",real_run_ps)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    def timeout(argv,**kwargs):
        assert index in argv[-1] and kwargs["timeout"]==5.0
        raise subprocess.TimeoutExpired(argv,5.0)
    monkeypatch.setattr(subprocess,"run",timeout)
    value=dr.read_owned_dns_registration(owner=owner,index=index)
    assert value.snapshot==dr.DnsRegistrationSnapshot()
    assert index not in repr(value) and index not in caplog.text and "Observe-DnsRegistration" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projector and parser only")
def test_windows_synthetic_row_identity_flags_and_delegate():
    script=dr._READ_PS.replace("__INDEX__","42")
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-DnsClient'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'DnsClient\\Get-DnsClient'){exit 2};"
            "$elements=@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text});"
            "if(($elements -join '|') -cne 'DnsClient\\Get-DnsClient|-InterfaceIndex|$index|-ErrorAction|Stop'){exit 3};exit 0")
    exe=pw._powershell_exe();assert exe
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert r.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([uint32]$Index=42,[bool]$Reg=$true,[bool]$Suffix=$false,
       [string]$Class='MSFT_DNSClient',[string]$Namespace='root/StandardCimv2',
       [string]$Missing='', [string]$Bad='', [string]$NullFlag='', [string]$Numeric='')
 $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 $properties=@(
   @('InterfaceIndex',$Index,'UInt32'),
   @('RegisterThisConnectionsAddress',$Reg,'Boolean'),@('UseSuffixWhenRegistering',$Suffix,'Boolean')
 )
 foreach($p in $properties) {
    if($p[0] -ceq $Missing -or ($Missing -ceq 'both' -and $p[0] -cne 'InterfaceIndex')){continue}
    if($p[0] -ceq $Bad){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],'PRIVATE','String',$f))}
    elseif($p[0] -ceq $Numeric){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],[uint32]1,'UInt32',$f))}
    elseif($p[0] -ceq $NullFlag){
        try{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],$null,$p[2],$f))}
        catch{throw 'Synthetic null Boolean property creation failed'}
    }
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],$p[1],$p[2],$f))}
 }
 foreach($p in @('InterfaceAlias','Hostname','ConnectionSpecificSuffix')){
  [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p,'PRIVATE','String',$f))
 }
 $o
}
"""
    cases=r"""
foreach($text in @('0','4294967295','4294967296','01','42 ',' 42','+42',('42'+[char]10),'4e2','42;exit','12345678901',42,$null)){
 $bad=$false;try{$null=Get-DnsRegIndex $text}catch{$bad=$true}
 if(-not $bad){throw 'Invalid index accepted'}
}
if((Get-DnsRegIndex '1') -ne 1 -or (Get-DnsRegIndex '4294967294') -ne 4294967294){throw 'Index boundary'}
foreach($a in @($true,$false)){
 foreach($b in @($true,$false)){
  $row=New-Row -Reg $a -Suffix $b
  foreach($pair in @(@('RegisterThisConnectionsAddress',$a),@('UseSuffixWhenRegistering',$b))){
   $q=$row.CimInstanceProperties[$pair[0]]
   if($null -eq $q -or $q.CimType.ToString() -cne 'Boolean' -or
      $null -eq $q.Value -or $q.Value.GetType() -ne [bool] -or $q.Value -cne $pair[1]){
    throw 'Synthetic Boolean control not represented'
   }
  }
  $z=Project-DnsRegistration @($row) '42'
  if($z.state -ne 'observed' -or $z.Count -ne 3 -or
     $z.register -ne $(if($a){'enabled'}else{'disabled'}) -or
     $z.suffix -ne $(if($b){'enabled'}else{'disabled'})){throw 'Typed value mismatch'}
 }
}
foreach($bad in @((New-Row -Index 43),(New-Row -Class 'wrong'),(New-Row -Namespace 'root/Other'),
                  (New-Row -Missing 'InterfaceIndex'),(New-Row -Bad 'InterfaceIndex'),[pscustomobject]@{InterfaceIndex=42})){
 $z=Project-DnsRegistration @($bad) '42';if($z.state -ne 'unavailable' -or $z.Count -ne 1){throw 'Wrong identity accepted'}
}
foreach($prop in @('RegisterThisConnectionsAddress','UseSuffixWhenRegistering')){
 foreach($kind in @('missing','string','null','numeric')){
  switch -CaseSensitive ($kind){
   'missing' {
    $row=New-Row -Missing $prop
    $q=$row.CimInstanceProperties[$prop]
    if($null -ne $q){throw 'Synthetic missing property not represented'}
   }
   'string' {
    $row=New-Row -Bad $prop
    $q=$row.CimInstanceProperties[$prop]
    if($null -eq $q -or $q.CimType.ToString() -cne 'String' -or
       $null -eq $q.Value -or $q.Value.GetType() -ne [string]){
     throw 'Synthetic wrong String type not represented'
    }
   }
   'null' {
    $row=New-Row -NullFlag $prop
    $q=$row.CimInstanceProperties[$prop]
    if($null -eq $q -or $q.CimType.ToString() -cne 'Boolean' -or $null -ne $q.Value){
     throw 'Synthetic null Boolean property not represented'
    }
   }
   'numeric' {
    $row=New-Row -Numeric $prop
    $q=$row.CimInstanceProperties[$prop]
    if($null -eq $q -or $q.CimType.ToString() -cne 'UInt32' -or
       $null -eq $q.Value -or $q.Value.GetType() -ne [uint32]){
     throw 'Synthetic wrong UInt32 type not represented'
    }
   }
  }
  $z=Project-DnsRegistration @($row) '42'
  if($z.state -ne 'observed' -or $z.Count -ne 3){throw 'Independent field lost'}
  if($z.register -ne $(if($prop -eq 'RegisterThisConnectionsAddress'){'unknown'}else{'enabled'}) -or
     $z.suffix -ne $(if($prop -eq 'UseSuffixWhenRegistering'){'unknown'}else{'disabled'})){throw 'Wrong unknown field'}
 }
}
$row=New-Row -Missing 'both'
if($null -ne $row.CimInstanceProperties['RegisterThisConnectionsAddress'] -or
   $null -ne $row.CimInstanceProperties['UseSuffixWhenRegistering']){throw 'Synthetic absent controls not represented'}
$z=Project-DnsRegistration @($row) '42';if($z.state -ne 'observed' -or $z.register -ne 'unknown' -or $z.suffix -ne 'unknown'){throw 'Both unknown'}
$z=Project-DnsRegistration @() '42';if($z.state -ne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
foreach($rows in @(@((New-Row),(New-Row)),@((New-Row),(New-Row -Index 43)),@((New-Row),(New-Row),(New-Row)))){
 $z=Project-DnsRegistration $rows '42';if($z.state -ne 'multiple' -or $z.Count -ne 1){throw 'Multiple mismatch'}
}
$read={
 param([uint32]$index)
 $script:calls++
 if($index -ne 42 -or $index.GetType() -ne [uint32]){throw 'Invalid args'}
 switch -CaseSensitive ($script:mode) {
  'success' {Write-Warning 'PRIVATE';New-Row -Reg $false -Suffix $true}
  'empty' {return}
  'throws' {throw 'PRIVATE'}
  'multiple' {New-Row;New-Row -Index 43}
  'wrong' {New-Row -Index 43}
  default {throw 'Bad fixture mode'}
 }
}
$script:calls=0
foreach($mode in @('success','empty','throws','multiple','wrong')){
 $script:mode=$mode
 $z=Observe-DnsRegistration $read '42'
 $expected=@{success='observed';empty='none';throws='unavailable';multiple='multiple';wrong='unavailable'}
 if($z.state -ne $expected[$mode]){throw 'Delegate issue'}
}
if($script:calls -ne 5){throw 'Extra reads'}
$script:mode='success'
Observe-DnsRegistration $read '42' | ConvertTo-Json -Depth 3 -Compress
"""
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",dr._PROJECT_PS+fixture+cases],capture_output=True,text=True,timeout=20)
    assert r.returncode==0, ("Synthetic CIM fixture failed",r.stderr)
    assert "PRIVATE" not in r.stdout and "PRIVATE" not in r.stderr
    assert dr.validate_result(json.loads(r.stdout))==dr.DnsRegistrationSnapshot("observed","disabled","enabled")


def _natural_height(label):
    from PySide6.QtWidgets import QLabel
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
        ref.setTextInteractionFlags(label.textInteractionFlags())
        ref.setSizePolicy(label.sizePolicy())
        ref.setText(label.text()); ref.ensurePolished()
        assert ref.minimumHeight() == ref.minimumWidth() == 0
        assert ref.font() == label.font()
        assert ref.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
        assert ref.contentsMargins() == label.contentsMargins()
        assert ref.frameWidth() == label.frameWidth()
        assert ref.margin() == label.margin() and ref.indent() == label.indent()
        assert ref.alignment() == label.alignment() and ref.wordWrap() == label.wordWrap()
        assert ref.textFormat() == label.textFormat() and ref.text() == label.text()
        return ref.heightForWidth(label.width())
    finally:
        ref.deleteLater()


def _fit_reach(app, scroll, control, label=False, semantic=()):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    previous = None
    for _ in range(10):
        app.processEvents(); QTest.qWait(3)
        viewport = scroll.viewport()
        w, h = control.width(), control.height()
        try:
            natural = _natural_height(control) if label and w > 0 else 0
            measured = control.heightForWidth(w) if label and w > 0 else 0
        except AssertionError as exc:
            raise AssertionError(("DNS registration HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"DNS registration control size semantic={semantic} actual={w}x{h} "
                     f"viewport={viewport.width()}x{viewport.height()} naturalHFW={natural} "
                     f"ownHFW={measured} minimum={control.minimumHeight()}")
            print(message,flush=True)
            raise AssertionError(message)
        center = control.mapTo(scroll.widget(), QPoint(w//2, h//2))
        scroll.ensureVisible(center.x(), center.y(), (w+1)//2, (h+1)//2)
        app.processEvents(); QTest.qWait(3)
        top = control.mapTo(viewport, QPoint(0, 0))
        bottom = control.mapTo(viewport, QPoint(control.width()-1, control.height()-1))
        try:
            natural = _natural_height(control) if label else 0
            measured = control.heightForWidth(control.width()) if label else 0
        except AssertionError as exc:
            raise AssertionError(("DNS registration HFW measurement after scroll", semantic,
                                  "actual", (control.width(),control.height()), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        sample = (w, h, natural, measured, control.minimumHeight(),
                  top.x(), top.y(), bottom.x(), bottom.y(), viewport.width(), viewport.height())
        valid = (control.isVisible() and viewport.rect().contains(top) and viewport.rect().contains(bottom)
                 and (not label or control.height() >= measured == natural == control.minimumHeight() > 0))
        if valid and sample == previous:
            if label:
                assert control.wordWrap() and control.textFormat() == Qt.TextFormat.PlainText
            return sample
        previous = sample if valid else None
    message=f"DNS registration geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
    print(message,flush=True)
    raise AssertionError(message)


def _apply_large(controls):
    from PySide6.QtGui import QFontMetrics
    styles = tuple(control.styleSheet() for control in controls)
    heights = tuple(QFontMetrics(control.font()).height() for control in controls)
    for control, style, height in zip(controls, styles, heights):
        control.setStyleSheet(style + f"\nfont-size:{max(16, (height*5+3)//4)}px;")
    return styles, heights


def _restore_styles(controls, styles):
    for control, style in zip(controls, styles):
        control.setStyleSheet(style)


def _assert_button_natural_width(button,semantic):
    from PySide6.QtGui import QFontMetrics
    natural=QFontMetrics(button.font()).horizontalAdvance(button.text())
    preferred=button.sizeHint().width()
    minimum=button.minimumSizeHint().width()
    assert button.width()>=max(natural,preferred,minimum)>0, (
        "DNS registration button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["dns-reg","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language()
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE-PC")
    monkeypatch.setattr(pw,"is_elevated",lambda:False)
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,"write_audit",audit)
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network"))
    for obj,attr in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                     (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"run"),(subprocess,"Popen")):
        monkeypatch.setattr(obj,attr,forbidden)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs)
    window=mw.MainWindow(state,settings=prefs,elevated=False)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700);app.processEvents()
    assert window.size()==QSize(1080,700),(window.size())
    return app,old,window,state,prefs,forbidden,audit


def _set_input(panel,index="42"):
    panel.index_input.setPlainText(index)


def _details(panel,app,expected,inspect=None):
    from PySide6.QtCore import QTimer,Qt
    from PySide6.QtWidgets import QScrollArea,QLabel,QPushButton,QPlainTextEdit,QLineEdit
    errors=[];seen=[]
    def check():
        dialog=panel._dialog
        try:
            assert dialog is app.activeModalWidget() and dialog.isVisible()
            scroll,=dialog.findChildren(QScrollArea)
            labels=scroll.widget().findChildren(QLabel)
            close,=dialog.findChildren(QPushButton)
            assert [label.text() for label in labels]==expected
            assert not dialog.findChildren(QPlainTextEdit) and not dialog.findChildren(QLineEdit)
            for label in labels:
                assert label.wordWrap() and label.textFormat()==Qt.TextFormat.PlainText
                assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
                assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
            if inspect is not None:inspect(dialog,scroll,labels,close)
            seen.append(True)
        except BaseException as exc:errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():dialog.reject()
    QTimer.singleShot(0,check);panel.btn_details.click()
    if errors:raise errors[0]
    assert seen==[True] and panel._dialog is None


def test_actual_panel_inputs_locale_invalidations_and_detail_geometry(tmp_path,monkeypatch):
    from PySide6.QtCore import QMimeData,QSize,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QLabel,QPushButton
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.dns_registration;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_dns_registration",forbidden)
    requests=QSignalSpy(panel.requested)
    value=dr.DnsRegistrationSnapshot("observed","enabled","disabled")
    def geometry(lang,large):
        def inspect(dialog,area,labels,close):
            controls=(*labels,close);styles,heights=None,None
            try:
                if large:
                    styles,heights=_apply_large(controls);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()>h for c,h in zip(controls,heights))
                for w,h in ((570,460),(420,300)):
                    dialog.resize(w,h);app.processEvents()
                    assert dialog.size()==QSize(w,h) and area.horizontalScrollBar().maximum()==0
                    if (w,h)==(420,300):assert area.verticalScrollBar().maximum()>0
                    prior=None
                    for number,label in enumerate(labels):
                        _fit_reach(app,area,label,True,(lang,large,w,h,number,QFontMetrics(label.font()).height()))
                        if prior is not None:assert prior.geometry().bottom()<label.geometry().top()
                        prior=label
                    assert close.isVisible() and dialog.rect().contains(close.geometry())
                    assert close.geometry().top()>area.geometry().bottom()
                    _assert_button_natural_width(close,(lang,large,w,h,"close"))
            finally:
                if styles is not None:
                    _restore_styles(controls,styles);app.processEvents()
                    assert all(QFontMetrics(c.font()).height()==h for c,h in zip(controls,heights))
        return inspect
    try:
        assert not panel.index_input.toPlainText() and not panel.btn_read.isEnabled()
        for bad in ("0","01","42\n43","42\n","4294967295","４２","42;exit"):
            panel.index_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.index_input.insertFromMimeData(mime)
            assert panel.index_input.toPlainText()=="" and not panel.btn_read.isEnabled()
            assert panel.status.text()==i18n.t("dns_reg.invalid") and panel.btn_clear.isEnabled()
        _set_input(panel);assert panel.btn_read.isEnabled()
        token=object();assert panel.begin(token,"42")
        panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token,"42")
        panel.finish(object(),value);assert panel._owner is token and panel._snapshot is None
        panel.finish(token,value);assert panel._snapshot==value
        main_controls=(panel.hint,panel.hint_index,panel.index_input,panel.btn_read,
                       panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel.index_input.toPlainText()=="42"
            assert panel._snapshot==value
            assert panel.index_input.accessibleName()==i18n.t("dns_reg.input")
            for large in (False,True):
                styles,heights=None,None
                try:
                    if large:
                        styles,heights=_apply_large(main_controls);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()>h for c,h in zip(main_controls,heights))
                    assert window.size()==QSize(1080,700)
                    prior=scroll.widget().minimumWidth()
                    try:
                        for overflow in (False,True):
                            if overflow:
                                scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
                                assert scroll.widget().width()>scroll.viewport().width()
                            for n,c in enumerate(main_controls):
                                _fit_reach(app,scroll,c,isinstance(c,QLabel),(lang,large,overflow,n))
                                if isinstance(c,QPushButton):_assert_button_natural_width(c,(lang,large,overflow,n))
                        _details(panel,app,dr.display_lines(value),geometry(lang,large))
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior and window.size()==QSize(1080,700)
                finally:
                    if styles is not None:
                        _restore_styles(main_controls,styles);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()==h for c,h in zip(main_controls,heights))
            for result in (dr.DnsRegistrationSnapshot("none"),dr.DnsRegistrationSnapshot("multiple"),
                           dr.DnsRegistrationSnapshot(),dr.DnsRegistrationSnapshot("malformed"),
                           dr.DnsRegistrationSnapshot("observed"),dr.DnsRegistrationSnapshot("observed","disabled","unknown")):
                owner=object();assert panel.begin(owner,"42");panel.finish(owner,result)
                assert panel.status.text()==i18n.t("dns_reg."+dr.status_key(result))
                lines=dr.display_lines(result)
                assert "42" not in lines[0]
                _details(panel,app,lines)
            token=object();assert panel.begin(token,"42");panel.finish(token,value)
        panel.btn_clear.click();assert panel.index_input.toPlainText()==""
        assert not panel.btn_read.isEnabled() and panel._snapshot is None
        assert requests.count()==0 and state.report is None and not window._runner.busy
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_runner_aba_stop_drain_admission_and_close(tmp_path,monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    panel=window.scenario_page.dns_registration
    entered,release=Event(),Event();calls=[]
    supplied=[dr.DnsRegistrationSnapshot("observed","enabled","disabled")]
    def fake_read(*,owner,index):
        calls.append((owner,index));entered.set();assert release.wait(5)
        return dr.DnsRegistrationReadResult(owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_dns_registration",fake_read)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    before_audit=audit.call_count
    def start():
        entered.clear();release.clear()
        window.scenario_page._scenario_scroll.ensureWidgetVisible(panel.btn_read)
        window.activateWindow();app.setActiveWindow(window);panel.btn_read.setFocus()
        for _ in range(50):
            app.processEvents();QTest.qWait(10)
            if app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus():break
        assert app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus()
        QTest.keyClick(panel.btn_read,Qt.Key.Key_Space)
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="dns_registration"
        assert panel._owner is window._dns_reg_owner and panel._owner is not None
        assert not panel.btn_read.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._dns_reg_owner is panel._owner is None
    try:
        window._on_dns_reg_requested("42");assert not calls
        _set_input(panel)
        start();panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        window._on_dns_reg_requested("42");assert len(calls)==1 and window._runner.busy
        drain();assert panel._snapshot is None
        start();panel.clear();_set_input(panel)
        window._on_dns_reg_requested("42");assert len(calls)==2 and panel._state=="stopping"
        drain();assert panel._snapshot is None
        start();panel.btn_stop.click();assert window._runner.busy and panel._state=="stopping"
        assert not panel.btn_read.isEnabled();window._on_dns_reg_requested("42");assert len(calls)==3
        drain();assert panel._snapshot is None and cancelled.count()==1
        start();drain();assert panel._snapshot==supplied[0] and done.count()==3
        assert [index for _,index in calls]==["42"]*4
        for result in (dr.DnsRegistrationSnapshot("none"),dr.DnsRegistrationSnapshot("multiple"),
                       dr.DnsRegistrationSnapshot(),dr.DnsRegistrationSnapshot("malformed")):
            supplied[0]=result;start();drain();assert panel._snapshot==result
        start();assert not window.close();drain()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==9 and state.report is None and audit.call_count==before_audit
        assert not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_modal_reentry_preserves_other_lanes_and_reports(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as tcp,local_udp_endpoint as udp,lan_route_hint as lr
    from core import ip_interface_route_preferences as rp
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.dns_registration;listener=page.local_listener;endpoint=page.local_udp
    other=page.route_preferences
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    route=lr.RouteHint(42,24,"on_link")
    page.lan_route_input.setText("192.168.1.9");page.begin_lan_route("192.168.1.9");page.finish_lan_route(route)
    lvalue=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    uvalue=udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    rvalue=rp.RoutePreferenceSnapshot("observed","enabled","disabled",25)
    for p,port,value in ((listener,"443",lvalue),(endpoint,"8080",uvalue)):
        p.port_input.setPlainText(port);owner=object();assert p.begin(owner,port);p.finish(owner,value)
    other.index_input.setPlainText("42");other.family.setCurrentIndex(1)
    owner=object();assert other.begin(owner,"42","ipv4");other.finish(owner,rvalue)
    _set_input(panel)
    value=dr.DnsRegistrationSnapshot("observed","disabled","enabled")
    def prime():
        owner=object();assert panel.begin(owner,"42");panel.finish(owner,value)
    def unchanged():
        assert page._lan_route_result==route and page.lan_route_input.text()=="192.168.1.9"
        assert listener._snapshot==lvalue and endpoint._snapshot==uvalue
        assert listener.port_input.toPlainText()=="443" and endpoint.port_input.toPlainText()=="8080"
        assert other._snapshot==rvalue and other.selected_family()=="ipv4" and other.index_input.toPlainText()=="42"
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    entered,release=Event(),Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    read=Mock(side_effect=lambda **kw:dr.DnsRegistrationReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_dns_registration",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new registration admission forbidden")
        def modal_lane(dialog,*_):
            unchanged()
            window._on_dns_reg_requested("42")
            assert not window._pending_kind and not window._runner.busy and panel._snapshot==value
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._dns_reg_owner is panel._owner is None and panel._snapshot is None
            window._on_dns_reg_requested("42");window._on_dns_reg_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,dr.display_lines(value),modal_lane)
        release.set();assert window._runner.wait(2000);app.processEvents();unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
            assert window._closing and window._dns_reg_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,dr.display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_retranslate_and_render_callbacks_do_not_mask_input_or_owner(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.dns_registration
    before_audit=audit.call_count
    entered,release=Event(),Event();calls=[]
    result=dr.DnsRegistrationSnapshot("observed","enabled","disabled")
    def fake_read(*,owner,index):
        calls.append((owner,index));entered.set();assert release.wait(5)
        return dr.DnsRegistrationReadResult(owner,result)
    monkeypatch.setattr(mw,"read_owned_dns_registration",fake_read)
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
    def start():
        _set_input(panel);entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._dns_reg_owner is calls[-1][0] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._dns_reg_owner is None and not window._runner.busy
    def callback_edit(aba,render=False):
        calls_before=len(calls);events=[]
        control=panel.status if render else panel.hint
        original=control.setText
        def on_text(text):
            original(text)
            if events:return
            events.append(text)
            panel.index_input.setPlainText("43")
            if aba:panel.index_input.setPlainText("42")
        with monkeypatch.context() as m:
            m.setattr(control,"setText",on_text)
            flip_locale()
        assert len(events)==1 and len(calls)==calls_before
        assert panel._snapshot is None and not panel._valid
        assert panel.index_input.toPlainText()==("42" if aba else "43")
        if panel._owner is None:
            assert not panel.status.isVisible() and panel.btn_read.isEnabled() and not panel.btn_details.isEnabled()
        else:
            assert panel.status.text()==i18n.t("dns_reg.stopping") and not panel.btn_read.isEnabled()
    try:
        i18n.set_language("en");page.retranslate();app.processEvents()
        owner=start();flip_locale()
        assert panel._owner is owner and panel._valid and panel._state=="reading"
        assert panel.index_input.toPlainText()=="42"
        drain();assert panel._snapshot==result
        flip_locale();assert panel._snapshot==result
        for held in (False,True):
            for render in (False,True):
                for aba in (False,True):
                    owner=start()
                    if not held:
                        drain();assert panel._snapshot==result
                    callback_edit(aba,render)
                    if held:
                        assert panel._owner is window._dns_reg_owner is owner and window._runner.busy
                        assert panel._state=="stopping" and not panel.btn_read.isEnabled()
                        before=len(calls)
                        window._on_dns_reg_requested("42")
                        assert len(calls)==before
                        drain();assert panel._snapshot is None and panel._state=="cancelled"
                    else:
                        assert panel._owner is None and panel._state=="idle"
        # A real input ABA is triggered synchronously by begin's status render,
        # before runner admission. No query may be started for the stale input.
        _set_input(panel);original=panel.status.setText;events=[]
        def on_begin(text):
            original(text)
            if events or text!=i18n.t("dns_reg.reading"):return
            events.append(text)
            panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        before=len(calls)
        with monkeypatch.context() as m:
            m.setattr(panel.status,"setText",on_begin)
            panel.btn_read.click()
        assert len(events)==1 and len(calls)==before and panel._owner is window._dns_reg_owner is None
        assert not window._runner.busy and panel._snapshot is None and panel.btn_read.isEnabled()
        assert len(calls)==9 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called();assert audit.call_count==before_audit
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
