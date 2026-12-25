"""Synthetic IP interface preference tests; never invoke the actual provider."""
import base64
import json
import subprocess
from threading import Event
from unittest.mock import Mock
from dataclasses import replace

import pytest
from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, ip_interface_route_preferences as rp


def payload(**kw):
    return {"state":"observed","ignore":"enabled","automatic":"disabled","metric":0,**kw}


def test_index_family_and_closed_wire(monkeypatch):
    read=Mock(side_effect=AssertionError("unexpected provider"))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",read)
    owner=object()
    class OtherString(str): pass
    for value in (1,2,123,4294967294):
        assert rp.normalize_index(str(value))==value
    for bad in (None,1,True,b"1","","0","01","+1","-1","1 "," 1","1\n","8\r0",
                "٨","８","1e2","1.0","1;exit","4294967295","4294967296","12345678901",
                "1\x00",OtherString("1"), "1\u2028", "1\u200b"):
        assert rp.normalize_index(bad) is None
        assert rp.read_owned_route_preferences(owner=owner,index=bad,family="ipv4").snapshot==rp.RoutePreferenceSnapshot()
    for bad in (None,"","IPv4","IPv6","ipv4 "," ipv6","ipv4\n","ipv4;exit",1,True,[],{},b"ipv4",OtherString("ipv4")):
        assert rp.normalize_family(bad) is None
        assert rp.read_owned_route_preferences(owner=owner,index="1",family=bad).snapshot==rp.RoutePreferenceSnapshot()
    read.assert_not_called()
    assert rp.normalize_family("ipv4")=="ipv4" and rp.normalize_family("ipv6")=="ipv6"
    for name in ("none","multiple","unavailable"):
        assert rp.validate_result({"state":name})==rp.RoutePreferenceSnapshot(name)
        assert rp.validate_result({"state":name,"metric":None})==rp.RoutePreferenceSnapshot("malformed")
    for metric in (0,1,4294967295,None):
        for a in rp._FLAGS:
            for b in rp._FLAGS:
                value=rp.validate_result(payload(ignore=a,automatic=b,metric=metric))
                assert value==rp.RoutePreferenceSnapshot("observed",a,b,metric)
                assert rp.valid_result(value)
                unknown=(a=="unknown",b=="unknown",metric is None)
                assert rp.status_key(value)==("unknown_all" if all(unknown) else "partial" if any(unknown) else "result")
    for bad in (None,{},[],True,payload(private="PRIVATE"),payload(state="bad"),
                payload(ignore=True),payload(ignore="Enabled"),payload(ignore=0),payload(ignore=[]),
                payload(automatic=None),payload(automatic="0"),payload(automatic={}),
                payload(metric=True),payload(metric="1"),payload(metric=1.0),payload(metric=-1),
                payload(metric=4294967296),payload(metric=[]),payload(metric={})):
        assert rp.validate_result(bad)==rp.RoutePreferenceSnapshot("malformed")
    assert not rp.valid_result(replace(rp.RoutePreferenceSnapshot("none"),metric=0))
    assert not rp.valid_result(replace(rp.RoutePreferenceSnapshot("multiple"),ignore="disabled"))
    assert not rp.valid_result(replace(rp.RoutePreferenceSnapshot("observed"),automatic=OtherString("enabled")))


def test_fixed_provider_source_raw_failure_and_json_boundary(monkeypatch,caplog):
    real_run_ps=pw.run_ps
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    expected=payload(metric=4294967295)
    run=Mock(return_value=(0,json.dumps(expected)));monkeypatch.setattr(pw,"run_ps",run)
    owner=object();index="4294967294"
    for af in ("ipv4","ipv6"):
        value=rp.read_owned_route_preferences(owner=owner,index=index,family=af)
        assert value==rp.RoutePreferenceReadResult(owner,rp.validate_result(expected))
        script=rp._READ_PS.replace("__INDEX__",index).replace("__FAMILY__",af)
        run.assert_called_with(script,timeout=5.0,merge_stderr=False)
        assert script.count(r"NetTCPIP\Get-NetIPInterface")==1
        assert r"NetTCPIP\Get-NetIPInterface -InterfaceIndex $index -AddressFamily $name -PolicyStore ActiveStore -ErrorAction Stop" in script
        assert "Select-Object -First 2" in script
        assert "Get-NetIPInterface" not in rp._PROJECT_PS
        assert script.count(index)==1
        for forbidden in ("IncludeAllCompartments","CimSession","ComputerName","Get-NetRoute","Find-NetRoute",
                          "Get-NetAdapter","Get-NetIPAddress","Get-CimInstance","Set-NetIPInterface","Get-NetConnectionProfile",
                          "Test-NetConnection","InterfaceAlias","InterfaceGuid","NextHop","RemoteAddress",
                          "Invoke-CimMethod","Set-CimInstance","RouteMetric","WeakHost","Invoke-WebRequest"):
            assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE "+script)
        value=rp.read_owned_route_preferences(owner=owner,index=index,family="ipv6")
        assert value==rp.RoutePreferenceReadResult(owner,rp.RoutePreferenceSnapshot())
        assert "PRIVATE" not in repr(value) and index not in repr(value)
    duplicate=json.dumps(expected).replace('"metric": 4294967295','"metric": 0, "metric": 4294967295')
    for out in ("","PRIVATE",script,"x"*4097,duplicate,'{"state":NaN}',json.dumps({**expected,"private":"PRIVATE"})):
        run.return_value=(0,out)
        value=rp.read_owned_route_preferences(owner=owner,index=index,family="ipv6")
        assert value.snapshot==rp.RoutePreferenceSnapshot("malformed")
        assert "PRIVATE" not in repr(value) and index not in repr(value)
    run.side_effect=RuntimeError("PRIVATE "+script)
    assert rp.read_owned_route_preferences(owner=owner,index=index,family="ipv6").snapshot==rp.RoutePreferenceSnapshot()
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert rp.read_owned_route_preferences(owner=owner,index=index,family="ipv6").snapshot==rp.RoutePreferenceSnapshot()
    run.assert_not_called()
    # Exercise the actual helper failure path with fake subprocess timeout;
    # run_cmd includes argv/script in its error string even with stderr separate.
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"run_ps",real_run_ps)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    def timeout(argv,**kwargs):
        assert index in argv[-1] and kwargs["timeout"]==5.0
        raise subprocess.TimeoutExpired(argv,5.0)
    monkeypatch.setattr(subprocess,"run",timeout)
    value=rp.read_owned_route_preferences(owner=owner,index=index,family="ipv4")
    assert value.snapshot==rp.RoutePreferenceSnapshot()
    assert index not in repr(value) and index not in caplog.text and "Observe-RoutePreferences" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projector and parser only")
def test_windows_synthetic_row_identity_flags_metric_and_delegate():
    script=rp._READ_PS.replace("__INDEX__","42").replace("__FAMILY__","ipv6")
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-NetIPInterface'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'NetTCPIP\\Get-NetIPInterface'){exit 2};"
            "$elements=@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text});"
            "if(($elements -join '|') -cne 'NetTCPIP\\Get-NetIPInterface|-InterfaceIndex|$index|-AddressFamily|$name|-PolicyStore|ActiveStore|-ErrorAction|Stop'){exit 3};exit 0")
    exe=pw._powershell_exe();assert exe
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert r.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([uint32]$Index=42,[uint16]$Family=2,[byte]$Store=1,[uint32]$Comp=1,
       [byte]$Ignore=1,[byte]$Automatic=0,[uint32]$Metric=0,
       [string]$Class='MSFT_NetIPInterface',[string]$Namespace='root/StandardCimv2',
       [string]$Missing='', [string]$Bad='')
 $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 $properties=@(
   @('InterfaceIndex',$Index,'UInt32'),@('AddressFamily',$Family,'UInt16'),
   @('Store',$Store,'UInt8'),@('CompartmentId',$Comp,'UInt32'),
   @('IgnoreDefaultRoutes',$Ignore,'UInt8'),@('AutomaticMetric',$Automatic,'UInt8'),
   @('InterfaceMetric',$Metric,'UInt32')
 )
 foreach($p in $properties) {
    if($p[0] -ceq $Missing){continue}
    if($p[0] -ceq $Bad){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],'PRIVATE','String',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($p[0],$p[1],$p[2],$f))}
 }
 [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceAlias','PRIVATE','String',$f))
 $o
}
"""
    cases=r"""
foreach($text in @('0','4294967295','4294967296','01','42 ',' 42','+42',('42'+[char]10),'4e2','42;exit','12345678901')){
 $bad=$false;try{$null=Get-RoutePrefIndex $text}catch{$bad=$true}
 if(-not $bad){throw 'Invalid index accepted'}
}
if((Get-RoutePrefIndex '1') -ne 1 -or (Get-RoutePrefIndex '4294967294') -ne 4294967294){throw 'Index boundary'}
foreach($bad in @('IPv4','IPv6','ipv4 ','ipv4;exit','',1,$null)){
 $failed=$false;try{$null=Get-RoutePrefFamily $bad}catch{$failed=$true}
 if(-not $failed){throw 'Invalid family accepted'}
}
foreach($family in @('ipv4','ipv6')){
 $af=Get-RoutePrefFamily $family
 foreach($i in @(0,1,2,255)){
  foreach($a in @(0,1,2,255)){
   foreach($m in @(0,1,4294967295)){
    $z=Project-RoutePreferences @(New-Row -Family $af -Ignore $i -Automatic $a -Metric $m) '42' $family
    $flags=@{0='disabled';1='enabled';2='unknown';255='unknown'}
    if($z.state -ne 'observed' -or $z.Count -ne 4 -or $z.ignore -ne $flags[$i] -or
       $z.automatic -ne $flags[$a] -or $z.metric -ne $m){throw 'Typed value mismatch'}
   }
  }
 }
}
foreach($bad in @((New-Row -Index 43),(New-Row -Family 23),(New-Row -Store 0),(New-Row -Store 2),(New-Row -Comp 0),
                  (New-Row -Class 'wrong'),(New-Row -Namespace 'root/Other'),[pscustomobject]@{InterfaceIndex=42})){
 $z=Project-RoutePreferences @($bad) '42' 'ipv4';if($z.state -ne 'unavailable' -or $z.Count -ne 1){throw 'Wrong identity accepted'}
}
foreach($prop in @('InterfaceIndex','AddressFamily','Store','CompartmentId')){
 foreach($row in @((New-Row -Missing $prop),(New-Row -Bad $prop))){
  $z=Project-RoutePreferences @($row) '42' 'ipv4';if($z.state -ne 'unavailable' -or $z.Count -ne 1){throw 'Bad identity accepted'}
 }
}
foreach($prop in @('IgnoreDefaultRoutes','AutomaticMetric','InterfaceMetric')){
 foreach($row in @((New-Row -Missing $prop),(New-Row -Bad $prop))){
  $z=Project-RoutePreferences @($row) '42' 'ipv4'
  if($z.state -ne 'observed' -or $z.Count -ne 4){throw 'Independent field lost'}
  if($z.ignore -ne $(if($prop -eq 'IgnoreDefaultRoutes'){'unknown'}else{'enabled'}) -or
     $z.automatic -ne $(if($prop -eq 'AutomaticMetric'){'unknown'}else{'disabled'}) -or
     $z.metric -ne $(if($prop -eq 'InterfaceMetric'){$null}else{[uint32]0})){throw 'Wrong unknown field'}
 }
}
$z=Project-RoutePreferences @() '42' 'ipv4';if($z.state -ne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
foreach($rows in @(@((New-Row),(New-Row)),@((New-Row),(New-Row),(New-Row)))){
 $z=Project-RoutePreferences $rows '42' 'ipv4';if($z.state -ne 'multiple' -or $z.Count -ne 1){throw 'Multiple mismatch'}
}
$read={
 param([uint32]$index,[uint16]$af)
 $script:calls++
 if($index -ne 42 -or $af -ne 23){throw 'Invalid args'}
 switch -CaseSensitive ($script:mode) {
  'success' {Write-Warning 'PRIVATE';New-Row -Family 23 -Metric 4294967295}
  'empty' {return}
  'throws' {throw 'PRIVATE'}
  'multiple' {New-Row -Family 23;New-Row -Family 23}
  'wrong' {New-Row -Family 2}
  default {throw 'Bad fixture mode'}
 }
}
$script:calls=0
foreach($mode in @('success','empty','throws','multiple','wrong')){
 $script:mode=$mode
 $z=Observe-RoutePreferences $read '42' 'ipv6'
 $expected=@{success='observed';empty='none';throws='unavailable';multiple='multiple';wrong='unavailable'}
 if($z.state -ne $expected[$mode]){throw 'Delegate issue'}
}
if($script:calls -ne 5){throw 'Extra reads'}
$script:mode='success'
Observe-RoutePreferences $read '42' 'ipv6' | ConvertTo-Json -Depth 3 -Compress
"""
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",rp._PROJECT_PS+fixture+cases],capture_output=True,text=True,timeout=20)
    assert r.returncode==0 and "PRIVATE" not in r.stdout
    assert rp.validate_result(json.loads(r.stdout))==rp.RoutePreferenceSnapshot("observed","enabled","disabled",4294967295)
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
            raise AssertionError(("Interface preference HFW measurement", semantic,
                                  "actual", (w,h), "viewport",
                                  (viewport.width(),viewport.height()), "minimum", control.minimumHeight())) from exc
        if not (0 < w <= viewport.width() and 0 < h <= viewport.height()):
            message=(f"Interface preference control size semantic={semantic} actual={w}x{h} "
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
            raise AssertionError(("Interface preference HFW measurement after scroll", semantic,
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
    message=f"Interface preference geometry semantic={semantic} w/h,naturalHFW,ownHFW,min,corners,viewport={sample}"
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
        "Interface preference button text width",semantic,"actual",button.width(),
        "natural text",natural,"preferred",preferred,"minimum",minimum,
        "font height",QFontMetrics(button.font()).height())





def _setup(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["route-pref","-platform","offscreen"])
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


def _set_input(panel,index="42",family="ipv4"):
    panel.index_input.setPlainText(index)
    panel.family.setCurrentIndex({"ipv4":1,"ipv6":2}[family])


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
    page=window.scenario_page;panel=page.route_preferences;scroll=page._scenario_scroll
    monkeypatch.setattr(mw,"read_owned_route_preferences",forbidden)
    requests=QSignalSpy(panel.requested)
    value=rp.RoutePreferenceSnapshot("observed","enabled","disabled",4294967295)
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
        assert panel.family.currentIndex()==0 and panel.selected_family() is None and not panel.index_input.toPlainText()
        assert not panel.btn_read.isEnabled()
        panel.index_input.setPlainText("42");assert not panel.btn_read.isEnabled()
        panel.family.setCurrentIndex(1);assert panel.btn_read.isEnabled()
        for bad in ("0","01","42\n43","42\n","4294967295","４２","42;exit"):
            panel.index_input.setPlainText(bad);assert not panel.btn_read.isEnabled()
            mime=QMimeData();mime.setText(bad);panel.index_input.insertFromMimeData(mime)
            assert panel.index_input.toPlainText()=="" and not panel.btn_read.isEnabled()
        _set_input(panel)
        panel.family.setItemData(1,"ipv6");assert panel.selected_family() is None and not panel.btn_read.isEnabled()
        panel.family.setItemData(1,"ipv4");assert panel.btn_read.isEnabled()
        token=object();assert panel.begin(token,"42","ipv4")
        panel.family.setCurrentIndex(2);panel.family.setCurrentIndex(1)
        panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token,"42","ipv4")
        panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        panel.finish(token,value);assert panel._snapshot is None
        token=object();assert panel.begin(token,"42","ipv4")
        panel.finish(object(),value);assert panel._owner is token and panel._snapshot is None
        panel.finish(token,value);assert panel._snapshot==value
        main_controls=(panel.hint,panel.hint_index,panel.family,panel.index_input,panel.btn_read,
                       panel.btn_stop,panel.btn_details,panel.btn_clear,panel.status)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert panel.selected_family()=="ipv4" and panel.index_input.toPlainText()=="42"
            assert panel._snapshot==value
            assert panel.family.accessibleName()==i18n.t("route_pref.select_family")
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
                        _details(panel,app,rp.display_lines(value),geometry(lang,large))
                    finally:
                        scroll.widget().setMinimumWidth(prior);app.processEvents()
                    assert scroll.widget().minimumWidth()==prior and window.size()==QSize(1080,700)
                finally:
                    if styles is not None:
                        _restore_styles(main_controls,styles);app.processEvents()
                        assert all(QFontMetrics(c.font()).height()==h for c,h in zip(main_controls,heights))
            for result in (rp.RoutePreferenceSnapshot("none"),rp.RoutePreferenceSnapshot("multiple"),
                           rp.RoutePreferenceSnapshot(),rp.RoutePreferenceSnapshot("malformed"),
                           rp.RoutePreferenceSnapshot("observed"),rp.RoutePreferenceSnapshot("observed","disabled","unknown",0)):
                owner=object();assert panel.begin(owner,"42","ipv4");panel.finish(owner,result)
                assert panel.status.text()==i18n.t("route_pref."+rp.status_key(result))
                lines=rp.display_lines(result)
                assert "42" not in lines[0]
                _details(panel,app,lines)
            token=object();assert panel.begin(token,"42","ipv4");panel.finish(token,value)
        panel.btn_clear.click();assert panel.selected_family() is None and panel.index_input.toPlainText()==""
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
    panel=window.scenario_page.route_preferences
    entered,release=Event(),Event();calls=[]
    supplied=[rp.RoutePreferenceSnapshot("observed","enabled","disabled",42)]
    def fake_read(*,owner,index,family):
        calls.append((owner,index,family));entered.set();assert release.wait(5)
        return rp.RoutePreferenceReadResult(owner,supplied[0])
    monkeypatch.setattr(mw,"read_owned_route_preferences",fake_read)
    done=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    before_audit=audit.call_count
    def start():
        entered.clear();release.clear()
        # Explicit focused keyboard Space, not a provider call triggered by page load.
        window.scenario_page._scenario_scroll.ensureWidgetVisible(panel.btn_read)
        window.activateWindow();app.setActiveWindow(window);panel.btn_read.setFocus()
        for _ in range(50):
            app.processEvents();QTest.qWait(10)
            if app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus():break
        assert app.activeWindow() is window and app.focusWidget() is panel.btn_read and panel.btn_read.hasFocus()
        QTest.keyClick(panel.btn_read,Qt.Key.Key_Space)
        assert entered.wait(5) and window._runner.busy and window._pending_kind=="route_preferences"
        assert panel._owner is window._route_pref_owner and panel._owner is not None
        assert not panel.btn_read.isEnabled()
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert not window._runner.busy and window._route_pref_owner is panel._owner is None
    try:
        window._on_route_pref_requested("42","ipv4");assert not calls
        _set_input(panel)
        start();panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        window._on_route_pref_requested("42","ipv4");assert len(calls)==1 and window._runner.busy
        drain();assert panel._snapshot is None
        start();panel.family.setCurrentIndex(2);panel.family.setCurrentIndex(1)
        window._on_route_pref_requested("42","ipv4");assert len(calls)==2
        drain();assert panel._snapshot is None
        start();panel.btn_stop.click();assert window._runner.busy and panel._state=="stopping"
        assert not panel.btn_read.isEnabled();window._on_route_pref_requested("42","ipv4");assert len(calls)==3
        drain();assert panel._snapshot is None and cancelled.count()==1
        _set_input(panel,"42","ipv6");start();drain()
        assert panel._snapshot==supplied[0] and done.count()==3
        assert [(index,family) for _,index,family in calls]==[("42","ipv4")]*3+[("42","ipv6")]
        for result in (rp.RoutePreferenceSnapshot("none"),rp.RoutePreferenceSnapshot("multiple"),
                       rp.RoutePreferenceSnapshot(),rp.RoutePreferenceSnapshot("malformed")):
            supplied[0]=result;start();drain();assert panel._snapshot==result
        start();assert not window.close();drain()
        assert cancelled.count()==2 and not window.isVisible() and panel._snapshot is None
        assert len(calls)==9 and state.report is None and audit.call_count==before_audit
        assert not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_modal_reentry_preserves_other_lanes_report_and_close(tmp_path,monkeypatch):
    import time
    from types import SimpleNamespace
    from app import report as report_module
    from app.ui import main_window as mw
    from core.models import DiagnosticReport,CheckResult,Severity
    from core import local_tcp_listener as tcp,local_udp_endpoint as udp,lan_route_hint as lr
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.route_preferences;listener=page.local_listener;endpoint=page.local_udp
    sentinel=DiagnosticReport(results=[CheckResult("synthetic","Synthetic","network",severity=Severity.WARN,summary="Synthetic only")])
    state.report=sentinel
    monkeypatch.setattr(report_module,"time",SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
    i18n.set_language("en");page.retranslate();app.processEvents()
    baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    route=lr.RouteHint(42,24,"on_link")
    page.lan_route_input.setText("192.168.1.9");page.begin_lan_route("192.168.1.9");page.finish_lan_route(route)
    lvalue=tcp.ListenerSnapshot("observed",1,v4_loopback=1)
    uvalue=udp.UdpEndpointSnapshot("observed",1,v6_any=1)
    def prime_other():
        for p,port,value in ((listener,"443",lvalue),(endpoint,"8080",uvalue)):
            p.port_input.setPlainText(port);owner=object();assert p.begin(owner,port);p.finish(owner,value)
    prime_other();_set_input(panel)
    value=rp.RoutePreferenceSnapshot("observed","disabled","enabled",25)
    def prime():
        owner=object();assert panel.begin(owner,"42","ipv4");panel.finish(owner,value)
    def unchanged():
        assert page._lan_route_result==route and page.lan_route_input.text()=="192.168.1.9"
        assert listener._snapshot==lvalue and endpoint._snapshot==uvalue
        assert listener.port_input.toPlainText()=="443" and endpoint.port_input.toPlainText()=="8080"
        assert state.report is sentinel
        assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
    entered,release=Event(),Event()
    def read_tcp(*,owner,port):
        assert port=="443";entered.set();assert release.wait(5)
        return tcp.ListenerReadResult(owner,lvalue)
    monkeypatch.setattr(mw,"read_owned_listener",read_tcp)
    read=Mock(side_effect=lambda **kw:rp.RoutePreferenceReadResult(kw["owner"],value))
    monkeypatch.setattr(mw,"read_owned_route_preferences",read)
    try:
        panel.btn_read.click();assert window._runner.wait(2000);app.processEvents()
        assert panel._snapshot==value and read.call_count==1;unchanged()
        read.side_effect=AssertionError("new route preference admission forbidden")
        def other_lane(dialog,*_):
            unchanged()
            dialog.rejected.connect(lambda:window._on_listener_requested("443"))
            window._on_route_pref_requested("42","ipv4")
            assert entered.wait(5)
            assert window._pending_kind=="local_listener" and window._listener_owner is listener._owner
            assert window._route_pref_owner is panel._owner is None and panel._snapshot is None
            window._on_route_pref_stop_requested()
            assert window._pending_kind=="local_listener" and window._runner.busy
        _details(panel,app,rp.display_lines(value),other_lane)
        release.set();assert window._runner.wait(2000);app.processEvents()
        unchanged()
        def change_family():
            panel.family.setCurrentIndex(2);panel.family.setCurrentIndex(1)
        def inspect_family(dialog,*_):
            dialog.rejected.connect(change_family)
            window._on_route_pref_requested("42","ipv4")
            assert window._route_pref_owner is panel._owner is None and panel._snapshot is None
            assert not window._pending_kind and not window._runner.busy
        prime();_details(panel,app,rp.display_lines(value),inspect_family);unchanged()
        def change_index():
            panel.index_input.setPlainText("43");panel.index_input.setPlainText("42")
        def inspect_index(dialog,*_):
            dialog.rejected.connect(change_index)
            window._on_route_pref_requested("42","ipv4")
            assert window._route_pref_owner is panel._owner is None and panel._snapshot is None
            assert not window._pending_kind and not window._runner.busy
        prime();_details(panel,app,rp.display_lines(value),inspect_index);unchanged()
        def inspect_close(dialog,*_):
            dialog.rejected.connect(window.close)
            window._on_route_pref_requested("42","ipv4")
            assert window._closing and window._route_pref_owner is panel._owner is None
            assert not window._runner.busy and panel._snapshot is None
        prime();_details(panel,app,rp.display_lines(value),inspect_close)
        assert read.call_count==1 and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()


def test_actual_retranslate_model_callback_does_not_mask_input_or_owner(tmp_path,monkeypatch):
    from app.ui import main_window as mw
    app,old,window,state,prefs,forbidden,audit=_setup(tmp_path,monkeypatch)
    page=window.scenario_page;panel=page.route_preferences
    entered,release=Event(),Event();calls=[]
    result=rp.RoutePreferenceSnapshot("observed","enabled","disabled",25)
    def fake_read(*,owner,index,family):
        calls.append((owner,index,family));entered.set();assert release.wait(5)
        return rp.RoutePreferenceReadResult(owner,result)
    monkeypatch.setattr(mw,"read_owned_route_preferences",fake_read)
    model=panel.family.model()
    def flip_locale():
        i18n.set_language("zh" if i18n.get_language()=="en" else "en")
        page.retranslate();app.processEvents()
        assert panel.family.model() is model and panel.family.count()==3
    def start():
        _set_input(panel,"42","ipv4");entered.clear();release.clear()
        panel.btn_read.click();assert entered.wait(5) and window._runner.busy
        assert panel._owner is window._route_pref_owner is calls[-1][0] and panel._valid
        return panel._owner
    def drain():
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert panel._owner is window._route_pref_owner is None and not window._runner.busy
    def callback_edit(field,aba):
        calls_before=len(calls);events=[]
        def on_data(first,last,roles):
            if first.row()!=0 or last.row()!=0 or events:
                return
            events.append((first.row(),last.row(),tuple(roles)))
            if field=="index":
                panel.index_input.setPlainText("43")
                if aba:panel.index_input.setPlainText("42")
            else:
                panel.family.setCurrentIndex(2)
                if aba:panel.family.setCurrentIndex(1)
        model.dataChanged.connect(on_data)
        try:
            flip_locale()
        finally:
            model.dataChanged.disconnect(on_data)
        assert len(events)==1 and events[0][0:2]==(0,0)
        assert len(calls)==calls_before
        assert panel._snapshot is None and not panel._valid
        assert panel.index_input.toPlainText()==("43" if field=="index" and not aba else "42")
        assert panel.selected_family()==("ipv6" if field=="family" and not aba else "ipv4")
    try:
        i18n.set_language("en");page.retranslate();app.processEvents()
        owner=start();flip_locale()
        assert panel._owner is owner and panel._valid and panel._state=="reading"
        assert panel.index_input.toPlainText()=="42" and panel.selected_family()=="ipv4"
        drain();assert panel._snapshot==result
        flip_locale();assert panel._snapshot==result
        for held in (False,True):
            for field in ("index","family"):
                for aba in (False,True):
                    owner=start()
                    if not held:
                        drain();assert panel._snapshot==result
                    callback_edit(field,aba)
                    if held:
                        assert panel._owner is window._route_pref_owner is owner and window._runner.busy
                        assert panel._state=="stopping" and not panel.btn_read.isEnabled()
                        before=len(calls)
                        window._on_route_pref_requested("42","ipv4")
                        assert len(calls)==before
                        drain();assert panel._snapshot is None and panel._state=="cancelled"
                    else:
                        assert panel._owner is None and panel._state=="idle"
        start();drain();assert panel._snapshot==result
        # Corrupt a nonselected fixed choice: fail closed, no locale repair,
        # and restoration never resurrects the completed snapshot.
        panel.family.setItemData(2,"ipv4")
        assert panel.selected_family() is None and panel._snapshot is None and not panel.btn_read.isEnabled()
        flip_locale()
        assert panel.family.itemData(2)=="ipv4" and not panel.btn_read.isEnabled()
        panel.family.setItemData(2,"ipv6")
        # During malformed-state locale update the old placeholder remains;
        # after explicit repair a passive refresh can localize it.
        page.retranslate();app.processEvents()
        assert panel.selected_family()=="ipv4" and panel._snapshot is None
        assert len(calls)==10 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
