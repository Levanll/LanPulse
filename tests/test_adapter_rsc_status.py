"""Detached RSC status matrices; no actual provider or network."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import adapter_rsc_status as rsc, platform_win as pw


def _cell(index, total=1):
    return tuple(total if i == index else 0 for i in range(9))


def test_closed_matrix_contract_all_cells_and_partial_values():
    assert rsc._OTHER==("none","capped","unavailable","incompatible","malformed")
    for v4 in range(9):
        for v6 in range(9):
            raw={"state":"observed","total":1,"ipv4":list(_cell(v4)),"ipv6":list(_cell(v6))}
            value=rsc.RscSnapshot("observed",1,_cell(v4),_cell(v6))
            assert rsc.validate_result(raw)==value and rsc.valid_result(value)
    full={"state":"observed","total":256,"ipv4":list(_cell(0,256)),"ipv6":list(_cell(8,256))}
    assert rsc.validate_result(full)==rsc.RscSnapshot("observed",256,_cell(0,256),_cell(8,256))
    for state in rsc._OTHER:
        assert rsc.validate_result({"state":state})==rsc.RscSnapshot(state)
        assert rsc.valid_result(rsc.RscSnapshot(state))
    base={"state":"observed","total":1,"ipv4":list(_cell(0)),"ipv6":list(_cell(8))}
    malformed=[
        None,True,[],{},{"state":"observed"},{"state":"Reported"},{"state":"none","total":0},
        {**base,"total":0},{**base,"total":257},{**base,"total":True},{**base,"total":1.0},
        {**base,"total":"1"},{**base,"ipv4":_cell(0)},{**base,"ipv6":None},
        {**base,"ipv4":[1]+[0]*7},{**base,"ipv6":[1]+[0]*9},
        {**base,"ipv4":[True]+[0]*8},{**base,"ipv6":[0.0]*8+[1]},
        {**base,"ipv4":[2]+[0]*8},{**base,"ipv6":[-1,2]+[0]*7},
        {**base,"ipv4":[0]*9},{**base,"ipv6":[0]*8+["1"]},
        {**base,"ipv4":[None]+[0]*8},{**base,"identity":"PRIVATE"},
    ]
    for raw in malformed:
        assert rsc.validate_result(raw)==rsc.RscSnapshot("malformed")
    for value in (None,SimpleNamespace(**base),rsc.RscSnapshot("observed",1,list(_cell(0)),_cell(8)),
                  rsc.RscSnapshot("observed",True,_cell(0),_cell(8)),
                  rsc.RscSnapshot("observed",1,(True,)+(0,)*8,_cell(8)),
                  rsc.RscSnapshot("none",0),rsc.RscSnapshot("observed",1,_cell(0),None)):
        assert not rsc.valid_result(value)


def test_fixed_local_query_owner_and_raw_failure_rejection(monkeypatch,caplog):
    owner=object()
    expected=rsc.RscSnapshot("observed",1,_cell(1),_cell(7))
    run=Mock(return_value=(0,json.dumps({"state":"observed","total":1,"ipv4":list(_cell(1)),"ipv6":list(_cell(7))})))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    result=rsc.read_owned_rsc(owner=owner)
    assert result.owner is owner and result.snapshot==expected
    run.assert_called_once_with(rsc._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("NetAdapter\\Get-NetAdapterRsc -Name '*' -ErrorAction Stop")==1
    assert script.count("Select-Object -First 257")==1
    for forbidden in ("-IncludeHidden","-CimSession","-ComputerName","-AsJob","-IPv4FailureReason","-IPv6FailureReason",
                      "IPv4FailureReason","IPv6FailureReason","RscHardwareCapabilities","InterfaceDescription",
                      "InterfaceAlias","InstanceID","SystemName","MACAddress","Get-NetAdapterStatistics",
                      "Set-NetAdapterRsc","Enable-NetAdapterRsc","Disable-NetAdapterRsc","Set-NetOffloadGlobalSetting",
                      "Invoke-CimMethod","Get-NetRoute","Test-NetConnection","Test-Connection","netsh.exe","pktmon"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False,"0"):
        run.return_value=(rc,"PRIVATE-output")
        result=rsc.read_owned_rsc(owner=owner)
        assert result.owner is owner and result.snapshot==rsc.RscSnapshot()
        assert "PRIVATE" not in repr(result)
    for data in (None,"","PRIVATE-output","x"*513,
                 '{"state":"none","state":"capped"}','{"state":"observed","total":NaN,"ipv4":[],"ipv6":[]}',
                 '{"state":"observed","total":Infinity,"ipv4":[],"ipv6":[]}',
                 '{"state":"none"} trailing','{"state":"none","adapter":"PRIVATE"}',
                 json.dumps({"state":"observed","total":1,"ipv4":[1]*9,"ipv6":list(_cell(0))})):
        run.return_value=(0,data);result=rsc.read_owned_rsc(owner=owner)
        assert result.owner is owner and result.snapshot==rsc.RscSnapshot("malformed")
        assert "PRIVATE" not in repr(result)
    for state in rsc._OTHER:
        run.return_value=(0,json.dumps({"state":state}))
        assert rsc.read_owned_rsc(owner=owner).snapshot==rsc.RscSnapshot(state)
    run.side_effect=RuntimeError("PRIVATE-output")
    assert rsc.read_owned_rsc(owner=owner).snapshot==rsc.RscSnapshot()
    assert "PRIVATE" not in caplog.text
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert rsc.read_owned_rsc(owner=owner).snapshot==rsc.RscSnapshot()
    run.assert_not_called()


def test_actual_helper_mock_timeout_preserves_fixed_owner_and_privacy(monkeypatch,caplog):
    owner=object()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe","PRIVATE"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=rsc.read_owned_rsc(owner=owner)
    assert result.owner is owner and result.snapshot==rsc.RscSnapshot()
    process.assert_called_once()
    args,kwargs=process.call_args
    assert rsc._READ_PS in args[0][-1] and kwargs["timeout"]==5.0
    assert "PRIVATE" not in repr(result) and "PRIVATE" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows native detached CIM projection and parser only")
def test_windows_synthetic_matrix_and_exact_command_ast():
    exe=pw._powershell_exe();assert exe
    payload64=base64.b64encode((pw._PS_PREFIX+rsc._READ_PS).encode()).decode()
    expected=["NetAdapter\\Get-NetAdapterRsc","-Name","'*'","-ErrorAction","Stop"]
    wanted64=base64.b64encode("|".join(expected).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$wanted=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+wanted64+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-NetAdapterRsc'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'NetAdapter\\Get-NetAdapterRsc'){exit 2};"
            "if((@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne $wanted){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|257'){exit 4};"
            "exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout==result.stderr==""
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Class='MSFT_NetAdapterRscSettingData',[string]$Namespace='root/StandardCimv2',
       [int]$C4=0,[int]$O4=0,[int]$C6=0,[int]$O6=0,
       [string]$WrongField='',[string]$NullField='',[string]$WrongKind='String')
 $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @(@('IPv4Enabled',$C4),@('IPv4OperationalState',$O4),
                    @('IPv6Enabled',$C6),@('IPv6OperationalState',$O6))){
  if($field[0] -ceq $WrongField){
   if($WrongKind -ceq 'UInt32'){
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint32]1,'UInt32',$f))
   }else{
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],'False','String',$f))
   }
  }elseif($field[0] -ceq $NullField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$null,'Boolean',$f))
  }elseif($field[1] -ne 2){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],($field[1] -eq 0),'Boolean',$f))
  }
 }
 foreach($name in @('Name','InterfaceDescription','InstanceID','SystemName','MACAddress','RscHardwareCapabilities')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE-UNACCESSED','String',$f))
 }
 $row
}
function Assert-Cell($z,[int]$i4,[int]$i6,[int]$total) {
 if($z.state -cne 'observed' -or $z.Count -ne 4 -or $z.total -ne $total -or
    $z.ipv4.Count -ne 9 -or $z.ipv6.Count -ne 9){throw 'Matrix envelope'}
 for($n=0;$n -lt 9;$n++){
  $want4=if($n -eq $i4){$total}else{0}
  $want6=if($n -eq $i6){$total}else{0}
  if($z.ipv4[$n] -ne $want4 -or $z.ipv6[$n] -ne $want6){throw 'Matrix cell'}
 }
}
if(-not [Microsoft.Management.Infrastructure.CimInstance].IsSealed -or -not [string].IsSealed -or -not [bool].IsSealed){throw 'Expected sealed types'}
$all=@()
foreach($a in @(0,1,2)){
 foreach($b in @(0,1,2)){
  $c=2-$a;$d=2-$b
  $row=New-Row -C4 $a -O4 $b -C6 $c -O6 $d
  if($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
     $row.PSBase.CimSystemProperties.PSBase.ClassName -cne 'MSFT_NetAdapterRscSettingData' -or
     $row.PSBase.CimSystemProperties.PSBase.Namespace.PSBase.Replace('\','/') -ine 'root/StandardCimv2'){throw 'Base identity witness'}
  foreach($field in @(@('IPv4Enabled',$a),@('IPv4OperationalState',$b),
                      @('IPv6Enabled',$c),@('IPv6OperationalState',$d))){
   $p=$row.PSBase.CimInstanceProperties[$field[0]]
   if($field[1] -eq 2){
    if($null -ne $p){throw 'Missing witness'}
   }elseif($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
           $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
           $p.PSBase.Value -isnot [bool] -or $p.PSBase.Value -ne ($field[1] -eq 0)){throw 'Boolean witness'}
  }
  Assert-Cell (Project-Rsc @($row)) (3*$a+$b) (3*$c+$d) 1
  $all+=@($row)
 }
}
$z=Project-Rsc $all
if($z.state -cne 'observed' -or $z.total -ne 9 -or $z.Count -ne 4 -or
   ($z.ipv4 -join ',') -cne '1,1,1,1,1,1,1,1,1' -or
   ($z.ipv6 -join ',') -cne '1,1,1,1,1,1,1,1,1'){throw 'Mixed matrix counts'}
foreach($field in @('IPv4Enabled','IPv4OperationalState','IPv6Enabled','IPv6OperationalState')){
 foreach($mode in @('null','string','integer')){
  switch -CaseSensitive($mode){
   'null' {$row=New-Row -NullField $field;$p=$row.PSBase.CimInstanceProperties[$field]
           if($null -eq $p -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::Boolean -or
              $null -ne $p.PSBase.Value){throw 'Null witness'}}
   'string' {$row=New-Row -WrongField $field;$p=$row.PSBase.CimInstanceProperties[$field]
             if($null -eq $p -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
                $p.PSBase.Value -isnot [string]){throw 'Wrong string witness'}}
   'integer' {$row=New-Row -WrongField $field -WrongKind UInt32;$p=$row.PSBase.CimInstanceProperties[$field]
              if($null -eq $p -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or
                 $p.PSBase.Value -isnot [uint32]){throw 'Wrong integer witness'}}
  }
  $i4=0;$i6=0
  switch -CaseSensitive($field){
   'IPv4Enabled' {$i4=6}
   'IPv4OperationalState' {$i4=2}
   'IPv6Enabled' {$i6=6}
   'IPv6OperationalState' {$i6=2}
  }
  Assert-Cell (Project-Rsc @($row)) $i4 $i6 1
 }
}
function Add-Collision($row) {
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @('CimInstanceProperties','CimSystemProperties','GetType')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field,'PRIVATE-SHADOW','String',$f))
  $p=$row.PSBase.CimInstanceProperties[$field]
  if($null -eq $p -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
     $p.PSBase.Value -cne 'PRIVATE-SHADOW'){throw 'Collision witness'}
 }
}
$good=New-Row -C4 0 -O4 1 -C6 2 -O6 1;Add-Collision $good
Assert-Cell (Project-Rsc @($good)) 1 7 1
$wrong=New-Row -Class 'MSFT_Other';Add-Collision $wrong
if((Project-Rsc @($good,$wrong)).state -cne 'incompatible'){throw 'Collision bypass'}
$fake=[pscustomobject]@{CimInstanceProperties=$good.PSBase.CimInstanceProperties;CimSystemProperties=$good.PSBase.CimSystemProperties}
$fake.PSObject.TypeNames.Insert(0,'Microsoft.Management.Infrastructure.CimInstance')
if($fake.PSObject.TypeNames[0] -cne 'Microsoft.Management.Infrastructure.CimInstance' -or
   $fake -is [Microsoft.Management.Infrastructure.CimInstance]){throw 'Spoof witness'}
foreach($row in @((New-Row -Class 'MSFT_Other'),(New-Row -Namespace 'root/Other'),$fake,
                 [pscustomobject]@{IPv4Enabled=$true;IPv6OperationalState=$true})){
 $z=Project-Rsc @($good,$row)
 if($z.state -cne 'incompatible' -or $z.Count -ne 1){throw 'Identity accepted or partial retained'}
}
$exposed=($good.CimInstanceProperties -is [string] -and $good.CimInstanceProperties -ceq 'PRIVATE-SHADOW') -or
         ($good.CimSystemProperties -is [string] -and $good.CimSystemProperties -ceq 'PRIVATE-SHADOW')
Write-Output ('QA_RSC_COLLISION='+$(if($exposed){'EXPOSED'}else{'BASE_PRECEDENCE'}))
$z=Project-Rsc $null
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null collection accepted'}
$z=Project-Rsc @($good,$null)
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null row accepted'}
$z=Project-Rsc @()
if($z.state -cne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
Assert-Cell (Project-Rsc (@($good)*256)) 1 7 256
$z=Project-Rsc (@($good)*257)
if($z.state -cne 'capped' -or $z.Count -ne 1){throw 'Cap accepted'}
$script:calls=0
$read={
 if($args.Count -ne 0){throw 'Unexpected args'}
 $script:calls++
 switch -CaseSensitive($script:mode){
  'one' {Write-Warning 'PRIVATE-UNACCESSED';New-Row -C4 1 -O4 2 -C6 0 -O6 1}
  'empty' {return}
  'cap' {for($i=0;$i -lt 257;$i++){$good}}
  'identity' {New-Row -Class 'MSFT_Other'}
  'throw' {throw 'PRIVATE-UNACCESSED'}
  default {throw 'Unexpected mode'}
 }
}
$expected=@{one='observed';empty='none';cap='capped';identity='incompatible';throw='unavailable'}
foreach($mode in @('one','empty','cap','identity','throw')){
 $script:mode=$mode
 $z=Observe-Rsc $read
 if($z.state -cne $expected[$mode]){throw 'Reader mismatch'}
 if($mode -ceq 'one'){Assert-Cell $z 5 1 1}
 elseif($z.Count -ne 1){throw 'Extra fields'}
}
if($script:calls -ne 5){throw 'Extra reads'}
Write-Output 'QA_RSC_SYNTHETIC=PASS'
"""
    body=rsc._PROJECT_PS+fixture
    assert "Get-NetAdapterRsc" not in body
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and result.stderr==""
    assert result.stdout.splitlines() in (
        ["QA_RSC_COLLISION=EXPOSED","QA_RSC_SYNTHETIC=PASS"],
        ["QA_RSC_COLLISION=BASE_PRECEDENCE","QA_RSC_SYNTHETIC=PASS"],
    )
