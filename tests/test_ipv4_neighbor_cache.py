"""Detached IPv4 neighbor cache status tests; no actual provider or network."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import ipv4_neighbor_cache as nc, platform_win as pw


def snap(state="observed", neighbor_state=None):
    return nc.IPv4NeighborSnapshot(state, neighbor_state)


def test_exact_inputs_and_closed_status_wire():
    for value in ("10.0.0.0","172.16.0.1","172.31.255.255","192.168.255.255","192.168.77.9"):
        assert nc.normalize_private_ipv4(value)==value
    for bad in (None,True,1,"","localhost","192.168.077.9","192.168.77.9 "," 192.168.77.9",
                "192.168.77.9\n","192.168.77.*","192.168.77.9;exit","192.168.77.9/24",
                "192.168.77.256","172.15.0.1","172.32.0.1","192.169.1.1","100.64.0.1",
                "169.254.1.1","127.0.0.1","8.8.8.8","::1","::ffff:192.168.77.9","１９２.１６８.７７.９"):
        assert nc.normalize_private_ipv4(bad) is None
    for raw,want in (("1",1),("42",42),("4294967294",4294967294)):
        assert nc.normalize_index(raw)==want
    for bad in (None,True,1,"","0","01","-1","+1","42 ","42\n","４２","4294967295","4294967296","10000000000"):
        assert nc.normalize_index(bad) is None
    assert nc._STATES==frozenset(("unreachable","incomplete","probe","delay","stale","reachable","permanent","unknown"))
    for state in nc._STATES:
        value=nc.validate_result({"state":"observed","neighbor_state":state})
        assert value==snap("observed",state) and nc.valid_result(value)
    for state in nc._OTHER:
        assert nc.validate_result({"state":state})==snap(state)
    assert nc._OTHER==("none","multiple","unavailable","malformed")
    for bad in (None,[],True,{},{"state":"observed"},{"state":"none","neighbor_state":"reachable"},
                {"state":"observed","neighbor_state":True},{"state":"observed","neighbor_state":5},
                {"state":"observed","neighbor_state":None},{"state":"observed","neighbor_state":"Reachable"},
                {"state":"observed","neighbor_state":"PRIVATE"},{"state":"observed","neighbor_state":[]},
                {"state":"observed","neighbor_state":"stale","IPAddress":"192.168.77.9"},
                {"state":"observed","neighbor_state":"stale","InterfaceIndex":42},
                {"state":"observed","neighbor_state":"stale","LinkLayerAddress":"PRIVATE"}):
        assert nc.validate_result(bad)==snap("malformed")
    for bad in (None,snap("none","reachable"),snap("observed",5),snap("observed",None),
                SimpleNamespace(state="observed",neighbor_state="reachable")):
        assert not nc.valid_result(bad)


def test_fixed_local_helper_owner_and_raw_failures(monkeypatch,caplog):
    run=Mock(return_value=(0,'{"state":"observed","neighbor_state":"stale"}'))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    result=nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42")
    assert result.owner is owner and result.snapshot==snap("observed","stale")
    run.assert_called_once_with(nc._READ_PS.replace("__TARGET__","192.168.77.9").replace("__INDEX__","42"),
                                timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("NetTCPIP\\Get-NetNeighbor -AddressFamily IPv4 -PolicyStore ActiveStore -InterfaceIndex $index -IPAddress $target -ErrorAction Stop")==1
    assert script.count("Select-Object -First 2")==1
    for forbidden in ("-IncludeAllCompartments","-CimSession","-ComputerName","Find-NetRoute","Get-NetRoute",
                      "Test-NetConnection","Test-Connection","Resolve-DnsName","Clear-DnsClientCache",
                      "Set-NetNeighbor","Remove-NetNeighbor","New-NetNeighbor","LinkLayerAddress",
                      "InterfaceAlias","Invoke-CimMethod","arp.exe","netsh.exe","ipconfig.exe"):
        assert forbidden not in script
    run.reset_mock()
    for target,index in (("localhost","42"),("192.168.77.9","0"),("192.168.77.9;exit","42"),
                         ("192.168.77.9","42;exit"),("192.168.77.09","42"),("8.8.8.8","42")):
        assert nc.read_owned_ipv4_neighbor(owner=owner,target=target,index=index).snapshot==snap("unavailable")
    run.assert_not_called()
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE 192.168.77.9")
        result=nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42")
        assert result.owner is owner and result.snapshot==snap("unavailable")
    for data in (None,"","PRIVATE 192.168.77.9","x"*257,
                 '{"state":"observed","neighbor_state":"stale","neighbor_state":"reachable"}',
                 '{"state":"none","state":"multiple"}','{"state":"observed","neighbor_state":NaN}',
                 '{"state":"observed","neighbor_state":Infinity}','{"state":"none"} trailing',
                 '{"state":"observed","neighbor_state":"stale","IPAddress":"192.168.77.9"}'):
        run.return_value=(0,data);result=nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42")
        assert result.owner is owner and result.snapshot==snap("malformed")
        assert "PRIVATE" not in repr(result) and "192.168.77.9" not in repr(result)
    for state in nc._OTHER:
        run.return_value=(0,json.dumps({"state":state}))
        assert nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42").snapshot==snap(state)
    run.side_effect=RuntimeError("PRIVATE 192.168.77.9")
    assert nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42").snapshot==snap("unavailable")
    assert "PRIVATE" not in caplog.text and "192.168.77.9" not in caplog.text
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42").snapshot==snap("unavailable")
    run.assert_not_called()


def test_actual_helper_timeout_mock_keeps_raw_command_inside_boundary(monkeypatch,caplog):
    owner=object()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe","PRIVATE"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=nc.read_owned_ipv4_neighbor(owner=owner,target="192.168.77.9",index="42")
    assert result.owner is owner and result.snapshot==snap("unavailable")
    process.assert_called_once()
    args,kwargs=process.call_args
    assert "'192.168.77.9' '42'" in args[0][-1] and kwargs["timeout"]==5.0
    assert "PRIVATE" not in repr(result) and "192.168.77.9" not in repr(result)
    assert "PRIVATE" not in caplog.text and "192.168.77.9" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows native detached CIM projection and parser only")
def test_windows_synthetic_projection_and_exact_command_ast():
    exe=pw._powershell_exe();assert exe
    script=nc._READ_PS.replace("__TARGET__","192.168.77.9").replace("__INDEX__","42")
    payload64=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    expected=["NetTCPIP\\Get-NetNeighbor","-AddressFamily","IPv4","-PolicyStore","ActiveStore",
              "-InterfaceIndex","$index","-IPAddress","$target","-ErrorAction","Stop"]
    wanted64=base64.b64encode("|".join(expected).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$wanted=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+wanted64+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-NetNeighbor'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'NetTCPIP\\Get-NetNeighbor'){exit 2};"
            "if((@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne $wanted){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|2'){exit 4};"
            "exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout==result.stderr==""
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Class='MSFT_NetNeighbor',[string]$Namespace='root/StandardCimv2',
       [uint16]$Family=2,[byte]$Store=1,[uint32]$Index=42,[string]$IP='192.168.77.9',
       [byte]$State=5,[string]$BadField='',[string]$MissingField='',[string]$NullField='')
 $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @(@('AddressFamily',$Family,'UInt16'),@('Store',$Store,'UInt8'),
                    @('InterfaceIndex',$Index,'UInt32'),@('IPAddress',$IP,'String'),@('State',$State,'UInt8'))){
  if($field[0] -ceq $MissingField){continue}
  if($field[0] -ceq $BadField){
   if($field[2] -ceq 'String'){
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint32]4,'UInt32',$f))
   }else{
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],'PRIVATE-UNACCESSED','String',$f))
   }
  }elseif($field[0] -ceq $NullField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$null,$field[2],$f))
  }else{
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],$field[2],$f))
  }
 }
 foreach($name in @('LinkLayerAddress','InterfaceAlias','SystemName')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE-UNACCESSED','String',$f))
 }
 $row
}
foreach($ip in @('10.0.0.0','172.16.0.1','172.31.255.255','192.168.255.255','192.168.77.9')){
 if((Get-NeighborTarget $ip) -cne $ip){throw 'Canonical target mismatch'}
}
foreach($ip in @('localhost','192.168.77.09','192.168.77.9 ','192.168.77.9;exit','192.168.77.*',
                 '192.168.77.9/24','192.168.77.256','172.15.0.1','172.32.0.1','192.169.1.1',
                 '100.64.0.1','169.254.1.1','127.0.0.1','8.8.8.8','::1',('192.168.77.9'+[char]10),42,$null)){
 $bad=$false;try{$null=Get-NeighborTarget $ip}catch{$bad=$true}
 if(-not $bad){throw 'Invalid target accepted'}
}
foreach($text in @('1','42','4294967294')){
 $actual=Get-NeighborIndex $text
 if($actual -isnot [uint32] -or $actual.ToString([Globalization.CultureInfo]::InvariantCulture) -cne $text){throw 'Canonical index mismatch'}
}
foreach($text in @('0','01','-1','42 ','42;exit',('42'+[char]10),'4294967295','4294967296',42,$null)){
 $bad=$false;try{$null=Get-NeighborIndex $text}catch{$bad=$true}
 if(-not $bad){throw 'Invalid index accepted'}
}
if(-not [Microsoft.Management.Infrastructure.CimInstance].IsSealed -or -not [string].IsSealed){throw 'Expected sealed types'}
$known=@('unreachable','incomplete','probe','delay','stale','reachable','permanent')
foreach($n in @(0,1,2,3,4,5,6,7,255)){
 $row=New-Row -State ([byte]$n)
 if($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
    $row.PSBase.CimSystemProperties.PSBase.ClassName -cne 'MSFT_NetNeighbor' -or
    $row.PSBase.CimSystemProperties.PSBase.Namespace.PSBase.Replace('\','/') -ine 'root/StandardCimv2'){throw 'Base identity witness'}
 foreach($field in @(@('AddressFamily','UInt16',[uint16]),@('Store','UInt8',[byte]),
                     @('InterfaceIndex','UInt32',[uint32]),@('IPAddress','String',[string]),@('State','UInt8',[byte]))){
  $p=$row.PSBase.CimInstanceProperties[$field[0]]
  $kind=$field[1];$type=$field[2]
  if($p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
     $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or
     $p.PSBase.CimType.ToString() -cne $kind -or $null -eq $p.PSBase.Value -or
     $p.PSBase.Value -isnot $type){throw 'Synthetic typed witness'}
 }
 $z=Project-IPv4Neighbor @($row) '192.168.77.9' '42'
 $want=if($n -lt 7){$known[$n]}else{'unknown'}
 if($z.state -cne 'observed' -or $z.Count -ne 2 -or $z.neighbor_state -cne $want){throw 'State mismatch'}
}
foreach($field in @('AddressFamily','Store','InterfaceIndex','IPAddress','State')){
 foreach($kind in @('missing','null','wrong')){
  switch -CaseSensitive ($kind){
   'missing' {
    $row=New-Row -MissingField $field
    if($null -ne $row.PSBase.CimInstanceProperties[$field]){throw 'Missing witness'}
   }
   'null' {
    $row=New-Row -NullField $field
    $p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $null -ne $p.PSBase.Value){throw 'Null witness'}
   }
   'wrong' {
    $row=New-Row -BadField $field
    $p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $null -eq $p.PSBase.Value){throw 'Wrong type witness'}
    if($field -ceq 'IPAddress'){
     if($p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or $p.PSBase.Value -isnot [uint32]){throw 'Wrong IP witness'}
    }elseif($p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
            $p.PSBase.Value -isnot [string]){throw 'Wrong numeric witness'}
   }
  }
  $z=Project-IPv4Neighbor @($row) '192.168.77.9' '42'
  if($field -ceq 'State'){
   if($z.state -cne 'observed' -or $z.Count -ne 2 -or $z.neighbor_state -cne 'unknown'){throw 'Unknown state mismatch'}
  }elseif($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Invalid identity accepted'}
 }
}
foreach($row in @((New-Row -Class 'MSFT_Other'),(New-Row -Namespace 'root/Other'),
                 (New-Row -Family 23),(New-Row -Store 0),(New-Row -Index 43),(New-Row -IP '192.168.77.09'),
                 (New-Row -IP '192.168.77.8'),(New-Row -IP '192.168.77.9 '),
                 [pscustomobject]@{IPAddress='192.168.77.9';InterfaceIndex=42;State=5})){
 $z=Project-IPv4Neighbor @($row) '192.168.77.9' '42'
 if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Wrong identity accepted'}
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
$good=New-Row -State 4;Add-Collision $good
$z=Project-IPv4Neighbor @($good) '192.168.77.9' '42'
if($z.state -cne 'observed' -or $z.neighbor_state -cne 'stale'){throw 'Collision changed base status'}
$wrong=New-Row -Index 43;Add-Collision $wrong
$z=Project-IPv4Neighbor @($wrong) '192.168.77.9' '42'
if($z.state -cne 'malformed'){throw 'Collision accepted wrong index'}
$fake=[pscustomobject]@{CimInstanceProperties=$good.PSBase.CimInstanceProperties;CimSystemProperties=$good.PSBase.CimSystemProperties}
$fake.PSObject.TypeNames.Insert(0,'Microsoft.Management.Infrastructure.CimInstance')
if($fake.PSObject.TypeNames[0] -cne 'Microsoft.Management.Infrastructure.CimInstance' -or
   $fake -is [Microsoft.Management.Infrastructure.CimInstance]){throw 'Spoof witness'}
$z=Project-IPv4Neighbor @($fake) '192.168.77.9' '42'
if($z.state -cne 'malformed'){throw 'ETS spoof accepted'}
$exposed=($good.CimInstanceProperties -is [string] -and $good.CimInstanceProperties -ceq 'PRIVATE-SHADOW') -or
         ($good.CimSystemProperties -is [string] -and $good.CimSystemProperties -ceq 'PRIVATE-SHADOW')
Write-Output ('QA_IPV4_NEIGHBOR_COLLISION='+$(if($exposed){'EXPOSED'}else{'BASE_PRECEDENCE'}))
$z=Project-IPv4Neighbor $null '192.168.77.9' '42'
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null collection accepted'}
$z=Project-IPv4Neighbor @($null) '192.168.77.9' '42'
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null row accepted'}
$z=Project-IPv4Neighbor @() '192.168.77.9' '42'
if($z.state -cne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
foreach($rows in @(@((New-Row),(New-Row)),@((New-Row),(New-Row -Index 43)))){
 $z=Project-IPv4Neighbor $rows '192.168.77.9' '42'
 if($z.state -cne 'multiple' -or $z.Count -ne 1){throw 'Multiple accepted'}
}
$script:calls=0
$read={
 param([string]$target,[uint32]$index)
 $script:calls++
 if($target -cne '192.168.77.9' -or $index -ne 42 -or $index -isnot [uint32]){throw 'Unexpected args'}
 switch -CaseSensitive ($script:mode){
  'one' {Write-Warning 'PRIVATE-UNACCESSED';New-Row -State 1}
  'empty' {return}
  'multiple' {New-Row;New-Row}
  'identity' {New-Row -Index 43}
  'throw' {throw 'PRIVATE-UNACCESSED'}
  default {throw 'Unexpected mode'}
 }
}
$expected=@{one='observed';empty='none';multiple='multiple';identity='malformed';throw='unavailable'}
foreach($mode in @('one','empty','multiple','identity','throw')){
 $script:mode=$mode
 $z=Observe-IPv4Neighbor $read '192.168.77.9' '42'
 if($z.state -cne $expected[$mode]){throw 'Reader mismatch'}
 if($mode -ceq 'one' -and ($z.Count -ne 2 -or $z.neighbor_state -cne 'incomplete')){throw 'Reader state mismatch'}
 if($mode -cne 'one' -and $z.Count -ne 1){throw 'Extra fields'}
}
if($script:calls -ne 5){throw 'Extra reads'}
Write-Output 'QA_IPV4_NEIGHBOR_SYNTHETIC=PASS'
"""
    body=nc._PROJECT_PS+fixture
    assert "Get-NetNeighbor" not in body
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and result.stderr==""
    assert result.stdout.splitlines() in (
        ["QA_IPV4_NEIGHBOR_COLLISION=EXPOSED","QA_IPV4_NEIGHBOR_SYNTHETIC=PASS"],
        ["QA_IPV4_NEIGHBOR_COLLISION=BASE_PRECEDENCE","QA_IPV4_NEIGHBOR_SYNTHETIC=PASS"],
    )
