"""Synthetic address-state tests. Never query real IP configuration."""
from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import Mock
import base64,json,subprocess
import pytest
from core import ip_address_states as ip,platform_win as pw
from app import i18n_en,i18n_zh
from core import i18n


def _family(counts,ids=None,n=0,skip=None):
    return {'counts':dict(zip(ip._KEYS,counts)), 'duplicate_interface_count':n,'duplicate_indices':[] if ids is None else ids,
            'skip_as_source':dict(zip(ip._SKIP_KEYS,skip if skip is not None else (0,0,counts[0])))}

def _raw(v4=None,v6=None):
    return {'state':'ok','ipv4':v4 if v4 is not None else _family((0,)*7),'ipv6':v6 if v6 is not None else _family((0,)*7)}

def _mixed():
    return ip.AddressStates('ok',ip.FamilyStates((10,1,1,3,1,1,3),2,(10,0xffffffff),(3,4,3)),
                            ip.FamilyStates((18,0,0,17,0,1,0),17,tuple(range(1,17)),(17,1,0)))

def test_strict_counts_and_indices():
    zero=ip.FamilyStates((0,)*7,0,(),(0,0,0))
    assert ip.validate_result(_raw())==ip.AddressStates('ok',zero,zero)
    assert ip.validate_result({'state':'capped'})==ip.AddressStates('capped')
    assert ip.validate_result({'state':'unavailable'})==ip.AddressStates()
    v4=_family((10,1,1,3,1,1,3),[10,0xffffffff],2,(3,4,3))
    v6=_family((18,0,0,17,0,1,0),list(range(1,17)),17,(17,1,0))
    assert ip.validate_result(_raw(v4,v6))==_mixed()
    for raw in (None,{},[],{'state':'capped','private':'secret'},dict(_raw(),ip='secret'),
                _raw(_family((257,0,0,0,0,257,0))),_raw(_family((200,0,0,0,0,200,0)),_family((100,0,0,0,0,100,0))),
                _raw(_family((1,0,0,0,0,0,0))),_raw(_family((1,0,0,1,0,0,0))),
                _raw(_family((2,0,0,2,0,0,0),[1,1],2)),_raw(_family((2,0,0,2,0,0,0),[2,1],2)),
                _raw(_family((1,0,0,1,0,0,0),[True],1)),_raw(_family((1,0,0,1,0,0,0),[0],1)),
                _raw(_family((1,0,0,1,0,0,0),[0x100000000],1)),
                _raw(_family((1,0,0,1,0,0,0),[1],True)),_raw(_family((1,0,0,0,0,True,0))),
                _raw(_family((18,0,0,18,0,0,0),list(range(1,18)),18))):
        assert ip.validate_result(raw)==ip.AddressStates()


def test_fixed_query_mock_no_probe(monkeypatch):
    calls=[]
    def fake(script,*,timeout,merge_stderr):
        calls.append(script);assert timeout==5.0 and merge_stderr is False
        assert script==ip._READ_PS and ip._QUERY_PS.rstrip() in script
        assert script.count('Get-NetIPAddress ')==1 and 'Get-NetIPAddress -PolicyStore ActiveStore -Type Unicast -ErrorAction Stop' in script
        assert 'Select-Object -First 257' in script and 'Select-Object -First 16' in script
        for forbidden in ('-CimSession','-ComputerName','-IncludeAllCompartments','-SkipAsSource','-AddressFamily','-InterfaceIndex',
                          'Set-NetIPAddress','New-NetIPAddress','Remove-NetIPAddress','Set-NetIPInterface','DadTransmits',
                          'Invoke-CimMethod','Test-NetConnection',"CimInstanceProperties['IPAddress']",
                          'InterfaceAlias','MACAddress','Get-DnsClient','Register-DnsClient','Resolve-DnsName','Get-NetRoute'):
            assert forbidden not in script
        return 0,json.dumps(_raw())
    monkeypatch.setattr(pw,'run_ps',fake);monkeypatch.setattr(pw,'IS_WINDOWS',False)
    assert ip.read_address_states()==ip.AddressStates() and not calls
    monkeypatch.setattr(pw,'IS_WINDOWS',True);assert ip.read_address_states()==ip.validate_result(_raw()) and len(calls)==1
    for exc in (pw.PowerShellJSONError('private sentinel'),RuntimeError('private sentinel')):
        monkeypatch.setattr(pw,'run_ps',Mock(side_effect=exc));assert ip.read_address_states()==ip.AddressStates()


def test_skip_counts_closed_wire_and_raw_failure(monkeypatch,caplog):
    from copy import deepcopy
    real_run_ps=pw.run_ps
    raw=_raw(_family((6,1,1,1,1,1,1),[1],1,(2,3,1)),_family((2,0,0,0,0,1,1),skip=(0,0,2)))
    expected=ip.validate_result(raw)
    assert expected.ipv4.skip_counts==(2,3,1) and expected.ipv6.skip_counts==(0,0,2)
    assert expected.ipv4.counts==(6,1,1,1,1,1,1) and expected.ipv4.duplicate_indices==(1,)
    for family in ('ipv4','ipv6'):
        old=deepcopy(raw);del old[family]['skip_as_source']
        assert ip.validate_result(old)==ip.AddressStates()
        for bad in (None,[],{},True,{'enabled':1,'disabled':1},{'enabled':1,'disabled':1,'unknown':1,'ip':'private sentinel'},
                    {'enabled':True,'disabled':4,'unknown':1},{'enabled':-1,'disabled':5,'unknown':2},
                    {'enabled':1.0,'disabled':4,'unknown':1},{'enabled':'1','disabled':4,'unknown':1},
                    {'enabled':257,'disabled':0,'unknown':0},{'enabled':0,'disabled':0,'unknown':0}):
            malformed=deepcopy(raw);malformed[family]['skip_as_source']=bad
            assert ip.validate_result(malformed)==ip.AddressStates()
    assert not ip.valid_result(replace(expected,ipv4=replace(expected.ipv4,skip_counts=(True,4,1))))
    assert not ip.valid_result(replace(expected,ipv4=replace(expected.ipv4,skip_counts=(2,3,0))))
    assert not ip.valid_result(replace(expected,ipv4=replace(expected.ipv4,skip_counts=[2,3,1])))
    assert ip.validate_result(_raw(_family((256,0,0,0,0,256,0),skip=(256,0,0)))).ipv4.skip_counts==(256,0,0)
    assert ip.validate_result(_raw(_family((200,0,0,0,0,200,0),skip=(200,0,0)),_family((57,0,0,0,0,57,0))))==ip.AddressStates()
    assert ip.validate_result({'state':'capped','skip_as_source':{'enabled':0,'disabled':0,'unknown':0}})==ip.AddressStates()

    run=Mock(return_value=(0,json.dumps(raw)))
    monkeypatch.setattr(pw,'IS_WINDOWS',True);monkeypatch.setattr(pw,'run_ps',run)
    assert ip.read_address_states()==expected
    run.assert_called_once_with(ip._READ_PS,timeout=5.0,merge_stderr=False)
    duplicate=json.dumps(raw).replace('"enabled": 2','"enabled": 0, "enabled": 2',1)
    nonfinite=json.dumps(raw).replace('"enabled": 2','"enabled": NaN',1)
    for rc,output in ((False,json.dumps(raw)),(-1,'private sentinel'),(1,ip._READ_PS),(0,None),(0,b'{}'),(0,''),
                      (0,'x'*4097),(0,duplicate),(0,nonfinite),(0,json.dumps(raw)+'\nprivate sentinel'),
                      (0,json.dumps([raw])),(0,'{"state":"capped","state":"capped"}')):
        run.return_value=(rc,output)
        assert ip.read_address_states()==ip.AddressStates()
    run.side_effect=RuntimeError('private sentinel '+ip._READ_PS)
    assert ip.read_address_states()==ip.AddressStates() and 'private sentinel' not in caplog.text
    monkeypatch.setattr(pw,'run_ps',real_run_ps)
    monkeypatch.setattr(pw,'_powershell_exe',lambda:'synthetic-powershell.exe')
    def timeout(argv,**kwargs):
        assert 'Get-NetIPAddress' in argv[-1] and kwargs['timeout']==5.0
        raise subprocess.TimeoutExpired(argv,5.0)
    monkeypatch.setattr(subprocess,'run',timeout)
    assert ip.read_address_states()==ip.AddressStates() and 'Get-NetIPAddress' not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason='Windows PS parser and synthetic CIM only')
def test_ps_syntax_and_synthetic_cim(monkeypatch):
    captured=[]
    def capture(script,*,timeout,merge_stderr):
        assert timeout==5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX+script);return 0,json.dumps(_raw())
    with monkeypatch.context() as patch:
        patch.setattr(pw,'run_ps',capture);assert ip.read_address_states()==ip.validate_result(_raw())
    exe=pw._powershell_exe();assert exe and captured==[pw._PS_PREFIX+ip._READ_PS]
    payload=base64.b64encode(captured[0].encode('utf-8')).decode('ascii')
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Get-NetIPAddress'},$true));"
            "if($calls.Count -ne 1){exit 2};$elements=@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text});"
            "if(($elements -join '|') -cne 'Get-NetIPAddress|-PolicyStore|ActiveStore|-Type|Unicast|-ErrorAction|Stop'){exit 3};exit 0")
    result=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,'production wrapper syntax invalid'
    assert 'Get-NetIPAddress' not in ip._COUNT_PS
    fixture=r'''
$ErrorActionPreference='Stop'
function Get-NetIPAddress { throw 'real provider forbidden' }
function New-Fixture {
    param([string]$Class='MSFT_NetIPAddress',[string]$NS='root/StandardCimv2',
          $Fam=([uint16]2),$Index=([uint32]1),$Store=([byte]1),$Type=([byte]1),
          [Microsoft.Management.Infrastructure.CimType]$FamType='UInt16',
          [Microsoft.Management.Infrastructure.CimType]$IndexType='UInt32',
          [Microsoft.Management.Infrastructure.CimType]$StoreType='UInt8',
          [Microsoft.Management.Infrastructure.CimType]$TypeType='UInt8',
          $State=([uint16]4),[Microsoft.Management.Infrastructure.CimType]$StateType='UInt16',[switch]$MissingState,
          $Skip=$false,[Microsoft.Management.Infrastructure.CimType]$SkipType='Boolean',[switch]$MissingSkip)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$NS)
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AddressFamily',$Fam,$FamType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceIndex',$Index,$IndexType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Store',$Store,$StoreType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Type',$Type,$TypeType,[Microsoft.Management.Infrastructure.CimFlags]::None))
    if (-not $MissingState) { [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AddressState',$State,$StateType,[Microsoft.Management.Infrastructure.CimFlags]::None)) }
    if (-not $MissingSkip) {
        try {[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('SkipAsSource',$Skip,$SkipType,[Microsoft.Management.Infrastructure.CimFlags]::None))}
        catch {throw 'Synthetic source flag property creation failed'}
    }
    foreach($name in @('IPAddress','InterfaceAlias')){
        [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE','String',[Microsoft.Management.Infrastructure.CimFlags]::None))
    }
    $o
}
function Assert-SkipWitness($row,[string]$kind){
    $q=$row.CimInstanceProperties['SkipAsSource']
    switch -CaseSensitive ($kind){
        'missing' {if($null -ne $q){throw 'Synthetic missing flag not represented'}}
        'null' {
            if($null -eq $q -or $q.CimType.ToString() -cne 'Boolean' -or $null -ne $q.Value){throw 'Synthetic null Boolean flag not represented'}
        }
        'string' {
            if($null -eq $q -or $q.CimType.ToString() -cne 'String' -or
               $null -eq $q.Value -or $q.Value.GetType() -ne [string]){throw 'Synthetic String flag not represented'}
        }
        'numeric' {
            if($null -eq $q -or $q.CimType.ToString() -cne 'UInt32' -or
               $null -eq $q.Value -or $q.Value.GetType() -ne [uint32]){throw 'Synthetic UInt32 flag not represented'}
        }
        default {
            if($kind -cnotin @('true','false') -or $null -eq $q -or $q.CimType.ToString() -cne 'Boolean' -or
               $null -eq $q.Value -or $q.Value.GetType() -ne [bool] -or $q.Value -cne ($kind -ceq 'true')){
                throw 'Synthetic Boolean flag control not represented'
            }
        }
    }
}
$rows=@((New-Fixture -State ([uint16]0) -Skip $true),(New-Fixture -Index ([uint32]2) -State ([uint16]1) -Skip $false),
        (New-Fixture -Index ([uint32]10) -State ([uint16]2) -Skip $true),(New-Fixture -Index ([uint32]10) -State ([uint16]2) -Skip $false),
        (New-Fixture -Index ([uint32]4294967295) -State ([uint16]2) -Skip $true),(New-Fixture -State ([uint16]3) -Skip $false),(New-Fixture -Skip $false),
        (New-Fixture -State ([uint16]99) -MissingSkip),(New-Fixture -State ([int]2) -StateType SInt32 -Skip 'PRIVATE' -SkipType String),
        (New-Fixture -MissingState -Skip $null))
$kinds=@('true','false','true','false','true','false','false','missing','string','null')
for($i=0;$i -lt $rows.Count;$i++){Assert-SkipWitness $rows[$i] $kinds[$i]}
$rows+=@(1..17|ForEach-Object {New-Fixture -Fam ([uint16]23) -Index ([uint32]$_) -State ([uint16]2) -Skip $true})
$rows+=@(New-Fixture -Fam ([uint16]23) -Skip $false)
for($i=10;$i -lt 27;$i++){Assert-SkipWitness $rows[$i] 'true'}
Assert-SkipWitness $rows[27] 'false'
$good=Project-AddressStates -rows $rows
$empty=Project-AddressStates -rows @()
if($empty.state -ne 'ok' -or $empty.ipv4.counts.total -ne 0 -or $empty.ipv6.counts.total -ne 0 -or
   $empty.ipv4.skip_as_source.enabled -ne 0 -or $empty.ipv4.skip_as_source.disabled -ne 0 -or $empty.ipv4.skip_as_source.unknown -ne 0 -or
   $empty.ipv6.skip_as_source.enabled -ne 0 -or $empty.ipv6.skip_as_source.disabled -ne 0 -or $empty.ipv6.skip_as_source.unknown -ne 0){throw 'empty failed'}
$numeric=New-Fixture -Fam ([uint16]23) -Skip ([uint32]1) -SkipType UInt32
Assert-SkipWitness $numeric 'numeric'
$allUnknown=Project-AddressStates -rows @($rows[7],$rows[8],$rows[9],$numeric)
if($allUnknown.ipv4.skip_as_source.unknown -ne 3 -or $allUnknown.ipv6.skip_as_source.unknown -ne 1 -or
   $allUnknown.ipv4.skip_as_source.enabled -ne 0 -or $allUnknown.ipv4.skip_as_source.disabled -ne 0 -or
   $allUnknown.ipv6.skip_as_source.enabled -ne 0 -or $allUnknown.ipv6.skip_as_source.disabled -ne 0){throw 'all unknown failed'}
$unknownStateKnownFlag=New-Fixture -MissingState -Skip $true
$knownStateUnknownFlag=New-Fixture -State ([uint16]4) -MissingSkip
Assert-SkipWitness $unknownStateKnownFlag 'true'
Assert-SkipWitness $knownStateUnknownFlag 'missing'
$independent=Project-AddressStates -rows @($unknownStateKnownFlag,$knownStateUnknownFlag)
if($independent.ipv4.counts.total -ne 2 -or $independent.ipv4.counts.unknown -ne 1 -or
   $independent.ipv4.counts.preferred -ne 1 -or $independent.ipv4.skip_as_source.enabled -ne 1 -or
   $independent.ipv4.skip_as_source.disabled -ne 0 -or $independent.ipv4.skip_as_source.unknown -ne 1){throw 'independent counting failed'}
$limit=Project-AddressStates -rows @(1..256|ForEach-Object{$rows[0]})
if($limit.state -ne 'ok' -or $limit.ipv4.counts.total -ne 256 -or $limit.ipv4.skip_as_source.enabled -ne 256){throw 'limit failed'}
$capped=Project-AddressStates -rows @(1..257|ForEach-Object{$rows[0]})
if($capped.state -ne 'capped' -or @($capped.PSObject.Properties).Count -ne 1){throw 'cap failed'}
$bad=@((New-Fixture -Class 'WrongClass'),(New-Fixture -NS 'root/Other'),(New-Fixture -Fam ([uint16]99)),
       (New-Fixture -Index ([uint32]0)),(New-Fixture -Store ([byte]0)),(New-Fixture -Type ([byte]2)),
       (New-Fixture -Fam ([uint32]2) -FamType UInt32),
       (New-Fixture -Index ([uint16]1) -IndexType UInt16),
       (New-Fixture -Store ([uint16]1) -StoreType UInt16),
       (New-Fixture -Type ([uint16]1) -TypeType UInt16))
$rejected=0
foreach($row in $bad){try{Project-AddressStates -rows @($row)|Out-Null}catch{$rejected++}}
if($rejected -ne $bad.Count){throw 'scope accepted'}
$mixedRejected=$false;try{Project-AddressStates -rows @($rows[0],$bad[0])|Out-Null}catch{$mixedRejected=$true}
if(-not $mixedRejected){throw 'partial scope accepted'}
$good
'''
    rc,output=pw.run_ps(ip._COUNT_PS+fixture.rstrip()+' | ConvertTo-Json -Depth 6 -Compress',timeout=20,merge_stderr=False)
    assert rc==0, ('synthetic CIM fixture failed to represent or project the data',output)
    assert 'PRIVATE' not in output
    assert ip.validate_result(json.loads(output))==_mixed()


def test_display_zero_unknown_capped_and_duplicate_guidance():
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language()
    try:
        for lang in ('en','zh'):
            i18n.set_language(lang)
            lines=ip.display_lines(_mixed())
            assert i18n.t('ip_states.duplicate_help') in lines
            assert i18n.t('ip_states.omitted',n=1) in lines
            assert i18n.t('ip_states.indices',family='IPv4',indices='10, 4294967295',n=2) in lines
            assert i18n.t('ip_states.meanings') in lines
            assert i18n.t('ip_states.caution') in lines
            assert i18n.t('ip_states.skip_counts',family='IPv4',enabled=3,disabled=4,unknown=3) in lines
            assert i18n.t('ip_states.skip_counts',family='IPv6',enabled=17,disabled=1,unknown=0) in lines
            for key in ('skip_scope','skip_meaning','skip_limit','skip_dns','skip_consult'):
                assert i18n.t('ip_states.'+key) in lines
            zero=ip.display_lines(ip.validate_result(_raw()))
            assert i18n.t('ip_states.skip_counts',family='IPv4',enabled=0,disabled=0,unknown=0) in zero
            assert i18n.t('ip_states.empty') in zero and i18n.t('ip_states.duplicate_help') not in zero
            assert ip.display_lines(ip.AddressStates('capped'))[0]==i18n.t('ip_states.capped')
            assert ip.display_lines(ip.AddressStates())[0]==i18n.t('ip_states.unavailable')
            assert ip.display_lines(ip.AddressStates('private sentinel'))==ip.display_lines(ip.AddressStates())
            assert all('⟦' not in x and 'private sentinel' not in x for x in lines)
    finally:i18n.set_language(previous)


def test_qt_explicit_button_and_status_lifecycle(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QScrollArea
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    forbidden=Mock(side_effect=AssertionError('unexpected actual read'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden)
    monkeypatch.setattr(pw,'run_ps',forbidden)
    app=QApplication.instance() or QApplication(['ip-states','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language();page=None
    try:
        sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS);page.resize(810,640);page.show();app.processEvents()
        spy=QSignalSpy(page.ip_states_requested)
        assert spy.count()==0 and page.ip_states_result.isHidden()
        scroll=page.findChild(QScrollArea);scroll.ensureWidgetVisible(page.btn_ip_states);page.btn_ip_states.setFocus();app.processEvents()
        QTest.keyClick(page.btn_ip_states,Qt.Key.Key_Space);assert spy.count()==1
        page.begin_ip_states();assert not page.btn_ip_states.isEnabled()
        page.btn_ip_states.click();assert spy.count()==1
        page.finish_ip_states(_mixed())
        for lang in ('en','zh'):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.ip_states_result.text()=='\n'.join(ip.display_lines(_mixed()))
            scroll.ensureWidgetVisible(page.ip_states_result)
            assert scroll.horizontalScrollBar().maximum()==0 and page.ip_states_result.isVisible()
        page.begin_ip_states();page.finish_ip_states(None)
        assert page.ip_states_result.isHidden() and page.btn_ip_states.isEnabled()
        assert page.state.report is sentinel;forbidden.assert_not_called()
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(previous);app.processEvents()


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


def test_qt_skip_counts_natural_height_and_full_scroll_reach(tmp_path,monkeypatch):
    from PySide6.QtCore import QPoint,QSize,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    import socket,time
    from app import report as report_module
    from core.models import DiagnosticReport,CheckResult,Severity
    from app.ui.pages.scenario import ScenarioPage
    from app.ui import main_window as mw,state as state_mod
    from app.ui.theme import QSS
    from core.settings import Settings
    forbidden=Mock(side_effect=AssertionError('unexpected actual read'))
    monkeypatch.setattr(pw,'run_ps_json',forbidden);monkeypatch.setattr(pw,'run_ps',forbidden)
    app=QApplication.instance() or QApplication(['ip-states-skip','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG});previous=i18n.get_language();page=None
    def fit_and_scroll(label,scroll,semantic,*,owned=True):
        sample=None;prev=None
        for _ in range(25):
            app.processEvents();QTest.qWait(8)
            width,height=label.width(),label.height()
            natural=_natural_height(label) if width>0 else 0
            own=label.heightForWidth(width) if width>0 else 0
            sample=(width,height,natural,own,label.minimumHeight(),scroll.viewport().width(),scroll.viewport().height())
            if (0<width<=scroll.viewport().width() and height>=natural==own>0 and
                    (not owned or own==label.minimumHeight())):
                if sample==prev:break
                prev=sample
            else:prev=None
        else:
            raise AssertionError(('IP state natural height/width',semantic,sample))
        assert label.wordWrap() and label.textFormat()==Qt.TextFormat.PlainText
        if owned:
            assert label.textInteractionFlags()==Qt.TextInteractionFlag.NoTextInteraction
            assert label.contextMenuPolicy()==Qt.ContextMenuPolicy.NoContextMenu
        # Label can be taller than the viewport. Test both full-width end
        # edges using real scroll positions separately, not simultaneous fit.
        viewport=scroll.viewport()
        for y in (0,height-1):
            center=label.mapTo(scroll.widget(),QPoint(width//2,y))
            scroll.ensureVisible(center.x(),center.y(),(width+1)//2,4)
            app.processEvents();QTest.qWait(8)
            left=label.mapTo(viewport,QPoint(0,y));right=label.mapTo(viewport,QPoint(width-1,y))
            assert viewport.rect().contains(left) and viewport.rect().contains(right),('IP state scroll edge',semantic,sample,y,left,right)
    def fit_button(button,scroll,semantic):
        app.processEvents();QTest.qWait(8)
        width,height=button.width(),button.height()
        natural=QFontMetrics(button.font()).horizontalAdvance(button.text())
        preferred,minimum=button.sizeHint(),button.minimumSizeHint()
        assert max(natural,preferred.width(),minimum.width())<=width<=scroll.viewport().width(),(
            'IP states button width',semantic,width,natural,preferred.width(),minimum.width())
        assert max(QFontMetrics(button.font()).height(),preferred.height(),minimum.height())<=height<=scroll.viewport().height()
        center=button.mapTo(scroll.widget(),QPoint(width//2,height//2))
        scroll.ensureVisible(center.x(),center.y(),(width+1)//2,(height+1)//2)
        app.processEvents();QTest.qWait(8)
        view=scroll.viewport()
        for x,y in ((0,0),(width-1,0),(0,height-1),(width-1,height-1)):
            point=button.mapTo(view,QPoint(x,y))
            assert view.rect().contains(point),('IP states button scroll edge',semantic,point,width,height)

    try:
        sentinel=DiagnosticReport(results=[CheckResult('synthetic','Synthetic','network',severity=Severity.WARN,summary='Synthetic only')])
        monkeypatch.setattr(report_module,'time',SimpleNamespace(time=lambda:1798156800.0,localtime=time.localtime,strftime=time.strftime))
        baseline_json=sentinel.to_json(indent=2)
        page=ScenarioPage(SimpleNamespace(report=sentinel));page.setStyleSheet(QSS)
        page.resize(810,640);page.show();app.processEvents()
        spy=QSignalSpy(page.ip_states_requested);label=page.ip_states_result;scroll=page._scenario_scroll
        value=_mixed();page.finish_ip_states(value);app.processEvents()
        style=label.styleSheet()
        for lang in ('en','zh'):
            i18n.set_language(lang)
            baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
            page.retranslate();app.processEvents()
            assert sentinel.to_json(indent=2)==baseline_json
            assert label.text()=='\n'.join(ip.display_lines(value))
            normal=QFontMetrics(label.font()).height()
            for w,h in ((810,640),(570,460)):
                page.resize(w,h);app.processEvents()
                assert page.size()==QSize(w,h)
                for large in (False,True,False):
                    label.setStyleSheet(style+(';font-size:24pt;' if large else ''));app.processEvents()
                    assert (QFontMetrics(label.font()).height()>normal) if large else (QFontMetrics(label.font()).height()==normal)
                    assert label.text()=='\n'.join(ip.display_lines(value))
                    fit_and_scroll(label,scroll,(lang,w,h,large))
                    if w==810:assert scroll.horizontalScrollBar().maximum()==0
                assert page._ip_states==value and page.state.report is sentinel and spy.count()==0
                assert baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
        label.setStyleSheet(style);page.begin_ip_states();page.finish_ip_states(None);app.processEvents()
        assert label.isHidden() and page.btn_ip_states.isEnabled() and spy.count()==0
        forbidden.assert_not_called()
    finally:
        if page is not None:page.close();page.deleteLater()
        i18n.set_language(previous);app.processEvents()

    # Exercise the actual production MainWindow layout as well as the
    # standalone page; no worker or provider is used for this fixture.
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path))
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC')
    monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for obj,attr in ((pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo'),
                     (subprocess,'run'),(subprocess,'Popen')):
        monkeypatch.setattr(obj,attr,forbidden)
    monkeypatch.setattr(mw,'read_address_states',forbidden)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs)
    window=mw.MainWindow(state,settings=prefs,elevated=False)
    try:
        window.setStyleSheet(QSS);window.show();window.switch_page(window.PAGE_SCENARIO)
        window.resize(1080,700);app.processEvents()
        assert window.size()==QSize(1080,700)
        page=window.scenario_page;scroll=page._scenario_scroll
        hint,button,label=page.ip_states_hint,page.btn_ip_states,page.ip_states_result
        controls=(hint,button,label)
        styles=tuple(control.styleSheet() for control in controls)
        spy=QSignalSpy(page.ip_states_requested);before_audit=audit.call_count
        state.report=sentinel;page.finish_ip_states(value);app.processEvents()
        for lang in ('en','zh'):
            i18n.set_language(lang)
            baseline=(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
            page.retranslate();app.processEvents()
            normals=tuple(QFontMetrics(control.font()).height() for control in controls)
            for large in (False,True,False):
                try:
                    for control,style in zip(controls,styles):
                        control.setStyleSheet(style+(';font-size:24pt;' if large else ''))
                    app.processEvents()
                    heights=tuple(QFontMetrics(control.font()).height() for control in controls)
                    assert all(h>n for h,n in zip(heights,normals)) if large else heights==normals
                    assert window.size()==QSize(1080,700)
                    assert label.text()=='\n'.join(ip.display_lines(value)) and page._ip_states==value
                    assert hint.text()==i18n.t('ip_states.hint') and button.text()==i18n.t('ip_states.button')
                    fit_and_scroll(hint,scroll,('main',lang,large,'hint'),owned=False)
                    fit_button(button,scroll,('main',lang,large,'button'))
                    fit_and_scroll(label,scroll,('main',lang,large,'result'))
                    assert scroll.horizontalScrollBar().maximum()==0
                    assert state.report is sentinel and baseline==(sentinel.to_json(indent=2),report_module._build_html(sentinel),report_module._build_text(sentinel))
                    assert spy.count()==0 and not window._runner.busy and audit.call_count==before_audit
                finally:
                    for control,style in zip(controls,styles):control.setStyleSheet(style)
                    app.processEvents()
                    assert tuple(QFontMetrics(control.font()).height() for control in controls)==normals
        page.begin_ip_states();page.finish_ip_states(None);app.processEvents()
        assert label.isHidden() and button.isEnabled() and spy.count()==0
        assert not prefs.get_bool('allow_network_probe')
        forbidden.assert_not_called()
    finally:
        window.close();window.deleteLater();i18n.set_language(previous);app.processEvents()


def test_shared_runner_ownership_and_close_with_probes_off(tmp_path,monkeypatch):
    import socket
    from threading import Event
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['ip-states-main','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path));monkeypatch.setattr(mw.HostsPage,'reload',lambda self:None)
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC');monkeypatch.setattr(pw,'is_elevated',lambda:False)
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    monkeypatch.setattr(QMessageBox,'exec',lambda self:QMessageBox.StandardButton.Yes)
    audit=Mock();monkeypatch.setattr(mw,'write_audit',audit)
    for owner,attr in ((pw,'run_ps_json'),(pw,'run_ps'),(pw,'run_cmd'),(pw,'collect_adapters'),(socket,'socket'),(socket,'getaddrinfo')):
        monkeypatch.setattr(owner,attr,Mock(side_effect=AssertionError('unexpected live query or probe')))
    entered,release=Event(),Event();value=_mixed()
    def read():
        entered.set();assert release.wait(5);return value
    fake=Mock(side_effect=read);monkeypatch.setattr(mw,'read_address_states',fake)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False);page=window.scenario_page
    window.show();window.switch_page(window.PAGE_SCENARIO);app.processEvents()
    finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled);baseline=audit.call_count
    try:
        assert page.btn_ip_states.isEnabled();page.btn_ip_states.click()
        assert entered.wait(5) and window._runner.busy
        window._on_ip_states_requested();assert window._pending_kind=='ip_states' and fake.call_count==1
        release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and page.ip_states_result.text()=='\n'.join(ip.display_lines(value))
        entered.clear();release.clear();page.btn_ip_states.click()
        assert entered.wait(5) and window._runner.busy
        assert not window.close();release.set();assert window._runner.wait(2000);app.processEvents()
        assert finished.count()==1 and cancelled.count()==1
        assert page.ip_states_result.isHidden() and not window.isVisible()
        assert fake.call_count==2 and state.report is None and not prefs.get_bool('allow_network_probe')
        assert audit.call_count==baseline
        pw.run_ps_json.assert_not_called();pw.run_ps.assert_not_called();pw.run_cmd.assert_not_called();pw.collect_adapters.assert_not_called()
        socket.socket.assert_not_called();socket.getaddrinfo.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater();app.processEvents()
