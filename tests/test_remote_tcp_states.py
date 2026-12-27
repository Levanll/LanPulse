"""Detached exact remote TCP state counts; no provider or network call."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw, remote_tcp_states as tcp

_TARGET = "192.0.2.44"
_PORT = "443"


def _cell(index, total=1):
    return tuple(total if i == index else 0 for i in range(13))


def snap(state="observed", total=None, counts=None):
    return tcp.RemoteTcpSnapshot(state, total, counts)


def test_exact_ipv4_port_and_closed_counts_contract():
    for value in ("1.0.0.0","223.255.255.255","127.0.0.1","10.0.0.1","172.16.0.1",
                  "192.168.77.9","169.254.1.1","100.64.0.1","192.0.2.44","203.0.113.7"):
        assert tcp.normalize_remote_ipv4(value)==value
    for bad in (None,True,1,"","localhost","192.0.002.44","192.0.2.44 "," 192.0.2.44",
                "192.0.2.44\n","192.0.2.*","192.0.2.44;exit","192.0.2.44/24",
                "192.0.2.256","0.0.0.0","0.1.2.3","224.0.0.1","239.1.2.3",
                "240.0.0.1","255.255.255.255","::1","::ffff:192.0.2.44","１９２.０.２.４４",
                "192.0.2.44%1","0xc000022c","192.0.2","192.0.2.44,198.51.100.1"):
        assert tcp.normalize_remote_ipv4(bad) is None
    for raw,want in (("1",1),("443",443),("65535",65535)):
        assert tcp.normalize_port(raw)==want
    for bad in (None,True,1,"","0","01","-1","+1","443 ","443\n","４４３","65536","443,80"):
        assert tcp.normalize_port(bad) is None
    assert tcp._STATES==("closed","listen","syn_sent","syn_received","established","fin_wait_1",
                         "fin_wait_2","close_wait","closing","last_ack","time_wait","delete_tcb","unknown")
    for i in range(13):
        raw={"state":"observed","total":1,"counts":list(_cell(i))}
        assert tcp.validate_result(raw)==snap("observed",1,_cell(i))
        assert tcp.valid_result(snap("observed",1,_cell(i)))
    assert tcp.validate_result({"state":"observed","total":128,"counts":list(_cell(12,128))})==snap("observed",128,_cell(12,128))
    assert tcp.validate_result({"state":"observed","total":13,"counts":[1]*13})==snap("observed",13,(1,)*13)
    assert tcp._PROVIDER_STATES==("none","capped","unavailable","incompatible","malformed")
    for state in tcp._PROVIDER_STATES:
        assert tcp.validate_result({"state":state})==snap(state)
        assert tcp.valid_result(snap(state))
    assert tcp.valid_result(snap("invalid_input"))
    assert tcp.validate_result({"state":"invalid_input"})==snap("malformed")
    base={"state":"observed","total":1,"counts":list(_cell(2))}
    for bad in (None,[],True,{},{"state":"observed"},{"state":"none","total":0},
                {**base,"state":"OBSERVED"},{**base,"total":0},{**base,"total":129},
                {**base,"total":True},{**base,"total":1.0},{**base,"total":"1"},
                {**base,"counts":_cell(2)},{**base,"counts":None},{**base,"counts":[1]+[0]*11},
                {**base,"counts":[1]+[0]*13},{**base,"counts":[True]+[0]*12},
                {**base,"counts":[1.0]+[0]*12},{**base,"counts":[-1,2]+[0]*11},
                {**base,"counts":[2]+[0]*12},{**base,"counts":[0]*13},{**base,"counts":["1"]+[0]*12},
                {**base,"RemoteAddress":_TARGET},{**base,"RemotePort":443},{**base,"identity":"PRIVATE"}):
        assert tcp.validate_result(bad)==snap("malformed")
    for bad in (None,SimpleNamespace(**base),snap("none",0),snap("observed",True,_cell(0)),
                snap("observed",1,list(_cell(0))),snap("observed",1,(True,)+(0,)*12),
                snap("observed",1,None),snap("observed",1,(0,)*13)):
        assert not tcp.valid_result(bad)


def test_fixed_local_helper_owner_and_raw_failure_boundary(monkeypatch,caplog):
    owner=object();run=Mock(return_value=(0,json.dumps({"state":"observed","total":1,"counts":list(_cell(2))})))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    result=tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT)
    assert result.owner is owner and result.snapshot==snap("observed",1,_cell(2))
    run.assert_called_once_with(tcp._READ_PS.replace("__TARGET__",_TARGET).replace("__PORT__",_PORT),
                                timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("CimCmdlets\\Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetTCPConnection' -Filter $filter -Property RemoteAddress,RemotePort,State -Shallow -ErrorAction Stop")==1
    assert script.count("Select-Object -First 129")==1
    assert f"RemoteAddress = '{_TARGET}'" not in script  # Filter composed only after PS validation.
    assert "Get-RemoteTcpFilter $target $port" in script
    for forbidden in ("-ComputerName","-CimSession","-ResourceUri","-Query ","-AsJob","-OwningProcess",
                      "OwningProcess","LocalAddress","LocalPort","CreationTime","InstanceID",
                      "Get-NetTCPConnection","Get-Process","Get-NetRoute","Find-NetRoute","Test-NetConnection",
                      "Test-Connection","Resolve-DnsName","GetHostEntry","Invoke-CimMethod","Remove-NetTCPConnection",
                      "Set-NetTCPConnection","netstat.exe","netsh.exe","ipconfig.exe","Invoke-Expression"):
        assert forbidden not in script
    run.reset_mock()
    for target,port in (("localhost",_PORT),(_TARGET,"0"),(_TARGET+";exit",_PORT),(_TARGET,"443;exit"),
                        ("192.0.02.44",_PORT),("224.0.0.1",_PORT),(_TARGET,"+443")):
        assert tcp.read_owned_remote_tcp(owner=owner,target=target,port=port).snapshot==snap("invalid_input")
    run.assert_not_called()
    for rc in (-1,-2,-3,1,False,"0"):
        run.return_value=(rc,"PRIVATE "+_TARGET)
        result=tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT)
        assert result.owner is owner and result.snapshot==snap("unavailable")
        assert "PRIVATE" not in repr(result) and _TARGET not in repr(result)
    for data in (None,"","PRIVATE "+_TARGET,"x"*513,'{"state":"none","state":"capped"}',
                 '{"state":"observed","total":NaN,"counts":[]}',
                 '{"state":"observed","total":Infinity,"counts":[]}',
                 '{"state":"none"} trailing','{"state":"none","RemoteAddress":"PRIVATE"}',
                 json.dumps({"state":"observed","total":1,"counts":[1]*13})):
        run.return_value=(0,data)
        result=tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT)
        assert result.owner is owner and result.snapshot==snap("malformed")
        assert "PRIVATE" not in repr(result) and _TARGET not in repr(result)
    for state in tcp._PROVIDER_STATES:
        run.return_value=(0,json.dumps({"state":state}))
        assert tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT).snapshot==snap(state)
    run.side_effect=RuntimeError("PRIVATE "+_TARGET)
    assert tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT).snapshot==snap("unavailable")
    assert "PRIVATE" not in caplog.text and _TARGET not in caplog.text
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT).snapshot==snap("unavailable")
    run.assert_not_called()


def test_actual_helper_mock_timeout_and_no_raw_command_in_result(monkeypatch,caplog):
    owner=object()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe","PRIVATE"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=tcp.read_owned_remote_tcp(owner=owner,target=_TARGET,port=_PORT)
    assert result.owner is owner and result.snapshot==snap("unavailable")
    process.assert_called_once()
    args,kwargs=process.call_args
    assert "'192.0.2.44' '443'" in args[0][-1] and kwargs["timeout"]==5.0
    assert "PRIVATE" not in repr(result) and _TARGET not in repr(result)
    assert "PRIVATE" not in caplog.text and _TARGET not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows detached CIM projection and syntax AST only")
def test_windows_synthetic_remote_projection_and_fixed_command_ast():
    exe=pw._powershell_exe();assert exe
    script=tcp._READ_PS.replace("__TARGET__",_TARGET).replace("__PORT__",_PORT)
    payload64=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    expected=["CimCmdlets\\Get-CimInstance","-Namespace","'root/StandardCimv2'","-ClassName","'MSFT_NetTCPConnection'",
              "-Filter","$filter","-Property","RemoteAddress,RemotePort,State","-Shallow","-ErrorAction","Stop"]
    wanted64=base64.b64encode("|".join(expected).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$wanted=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+wanted64+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-CimInstance'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'CimCmdlets\\Get-CimInstance'){exit 2};"
            "if((@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne $wanted){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|129'){exit 4};"
            "exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout==result.stderr==""
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Class='MSFT_NetTCPConnection',[string]$Namespace='root/StandardCimv2',
       [string]$IP='192.0.2.44',[uint16]$Port=443,[byte]$State=3,
       [string]$BadField='',[string]$MissingField='',[string]$NullField='',[string]$WrongStateKind='String')
 $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @(@('RemoteAddress',$IP,'String'),@('RemotePort',$Port,'UInt16'),@('State',$State,'UInt8'))){
  if($field[0] -ceq $MissingField){continue}
  if($field[0] -ceq $BadField){
   if($field[0] -ceq 'RemoteAddress'){
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint32]4,'UInt32',$f))
   }elseif($field[0] -ceq 'State' -and $WrongStateKind -ceq 'UInt16'){
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint16]3,'UInt16',$f))
   }else{
    $bad=if($field[0] -ceq 'RemotePort'){'443'}else{'3'}
    [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$bad,'String',$f))
   }
  }elseif($field[0] -ceq $NullField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$null,$field[2],$f))
  }else{
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],$field[2],$f))
  }
 }
 foreach($name in @('LocalAddress','LocalPort','OwningProcess','CreationTime','InstanceID')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE-UNACCESSED','String',$f))
 }
 $row
}
function Assert-Cell($z,[int]$index,[int]$total){
 if($z.state -cne 'observed' -or $z.Count -ne 3 -or $z.total -ne $total -or $z.counts.Count -ne 13){throw 'Envelope mismatch'}
 for($i=0;$i -lt 13;$i++){
  $want=if($i -eq $index){$total}else{0}
  if($z.counts[$i] -ne $want){throw 'Cell mismatch'}
 }
}
function Assert-Other($z,[string]$state){
 if($z.state -cne $state -or $z.Count -ne 1){throw 'State or envelope mismatch'}
}
foreach($ip in @('1.0.0.0','223.255.255.255','127.0.0.1','10.0.0.1','172.16.0.1','192.168.77.9',
                '169.254.1.1','100.64.0.1','192.0.2.44','203.0.113.7')){
 if((Get-RemoteTcpAddress $ip) -cne $ip){throw 'Canonical address mismatch'}
}
foreach($ip in @('localhost','192.0.02.44','192.0.2.44 ','192.0.2.44;exit','192.0.2.*','192.0.2.44/24',
                 '192.0.2.256','0.0.0.0','0.1.2.3','224.0.0.1','240.0.0.1','255.255.255.255','::1',
                 '::ffff:192.0.2.44',('192.0.2.44'+[char]10),42,$null)){
 $bad=$false;try{$null=Get-RemoteTcpAddress $ip}catch{$bad=$true}
 if(-not $bad){throw 'Invalid target accepted'}
}
foreach($text in @('1','443','65535')){
 $actual=Get-RemoteTcpPort $text
 if($actual -isnot [uint16] -or $actual.ToString([Globalization.CultureInfo]::InvariantCulture) -cne $text){throw 'Canonical port mismatch'}
}
foreach($text in @('0','01','-1','+443','443 ','443;exit',('443'+[char]10),'65536',443,$null)){
 $bad=$false;try{$null=Get-RemoteTcpPort $text}catch{$bad=$true}
 if(-not $bad){throw 'Invalid port accepted'}
}
if((Get-RemoteTcpFilter '192.0.2.44' ([uint16]443)) -cne "RemoteAddress = '192.0.2.44' AND RemotePort = 443"){throw 'Filter mismatch'}
foreach($argsPair in @(@('192.0.2.44',443),@('192.0.2.44','443'),@('192.0.2.44',[uint16]0),
                       @('192.0.2.44;exit',[uint16]443),@('224.0.0.1',[uint16]443))){
 $bad=$false;try{$null=Get-RemoteTcpFilter $argsPair[0] $argsPair[1]}catch{$bad=$true}
 if(-not $bad){throw 'Invalid filter accepted'}
}
if(-not [Microsoft.Management.Infrastructure.CimInstance].IsSealed -or -not [string].IsSealed){throw 'Expected sealed types'}
$all=@()
foreach($n in @(1,2,3,4,5,6,7,8,9,10,11,12,0,13,100,255)){
 $row=New-Row -State ([byte]$n)
 if($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
    $row.PSBase.CimSystemProperties.PSBase.ClassName -cne 'MSFT_NetTCPConnection' -or
    $row.PSBase.CimSystemProperties.PSBase.Namespace.PSBase.Replace('\','/') -ine 'root/StandardCimv2'){throw 'Base identity witness'}
 foreach($field in @(@('RemoteAddress','String',[string]),@('RemotePort','UInt16',[uint16]),@('State','UInt8',[byte]))){
  $p=$row.PSBase.CimInstanceProperties[$field[0]]
  $kind=$field[1];$type=$field[2]
  if($p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
     $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or
     $p.PSBase.CimType.ToString() -cne $kind -or $null -eq $p.PSBase.Value -or
     $p.PSBase.Value -isnot $type){throw 'Synthetic typed witness'}
 }
 $want=if($n -ge 1 -and $n -le 12){$n-1}else{12}
 Assert-Cell (Project-RemoteTcp @($row) '192.0.2.44' '443') $want 1
 if($n -le 12){$all+=@($row)}
}
$z=Project-RemoteTcp $all '192.0.2.44' '443'
if($z.state -cne 'observed' -or $z.total -ne 13 -or $z.Count -ne 3 -or
   ($z.counts -join ',') -cne '1,1,1,1,1,1,1,1,1,1,1,1,1'){throw 'Mixed count witness'}
foreach($field in @('RemoteAddress','RemotePort','State')){
 foreach($mode in @('missing','null','wrong')){
  switch -CaseSensitive ($mode){
   'missing' {
    $row=New-Row -MissingField $field
    if($null -ne $row.PSBase.CimInstanceProperties[$field]){throw 'Missing witness'}
   }
   'null' {
    $row=New-Row -NullField $field;$p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $null -ne $p.PSBase.Value){throw 'Null witness'}
   }
   'wrong' {
    $row=New-Row -BadField $field;$p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $null -eq $p.PSBase.Value){throw 'Wrong type witness'}
    if($field -ceq 'RemoteAddress'){
     if($p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or $p.PSBase.Value -isnot [uint32]){throw 'Wrong address witness'}
    }elseif($p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
            $p.PSBase.Value -isnot [string]){throw 'Wrong numeric witness'}
   }
  }
  $z=Project-RemoteTcp @($row) '192.0.2.44' '443'
  if($field -ceq 'State'){Assert-Cell $z 12 1}else{Assert-Other $z 'malformed'}
 }
}
$row=New-Row -BadField State -WrongStateKind UInt16
$p=$row.PSBase.CimInstanceProperties['State']
if($p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt16 -or $p.PSBase.Value -isnot [uint16] -or
   $p.PSBase.Value -ne [uint16]3){throw 'Wrong numeric state witness'}
Assert-Cell (Project-RemoteTcp @($row) '192.0.2.44' '443') 12 1
$good=New-Row -State 3
foreach($row in @((New-Row -Class 'MSFT_Other'),(New-Row -Namespace 'root/Other'),
                 [pscustomobject]@{RemoteAddress='192.0.2.44';RemotePort=443;State=3})){
 Assert-Other (Project-RemoteTcp @($good,$row) '192.0.2.44' '443') 'incompatible'
}
foreach($row in @((New-Row -IP '192.0.02.44'),(New-Row -IP '192.0.2.45'),(New-Row -IP '192.0.2.44 '),
                 (New-Row -IP '::ffff:192.0.2.44'),(New-Row -Port 0),(New-Row -Port 444))){
 Assert-Other (Project-RemoteTcp @($good,$row) '192.0.2.44' '443') 'malformed'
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
Add-Collision $good
Assert-Cell (Project-RemoteTcp @($good) '192.0.2.44' '443') 2 1
$wrong=New-Row -Port 444;Add-Collision $wrong
Assert-Other (Project-RemoteTcp @($good,$wrong) '192.0.2.44' '443') 'malformed'
$fake=[pscustomobject]@{CimInstanceProperties=$good.PSBase.CimInstanceProperties;CimSystemProperties=$good.PSBase.CimSystemProperties}
$fake.PSObject.TypeNames.Insert(0,'Microsoft.Management.Infrastructure.CimInstance')
if($fake.PSObject.TypeNames[0] -cne 'Microsoft.Management.Infrastructure.CimInstance' -or
   $fake -is [Microsoft.Management.Infrastructure.CimInstance]){throw 'Spoof witness'}
Assert-Other (Project-RemoteTcp @($good,$fake) '192.0.2.44' '443') 'incompatible'
$exposed=($good.CimInstanceProperties -is [string] -and $good.CimInstanceProperties -ceq 'PRIVATE-SHADOW') -or
         ($good.CimSystemProperties -is [string] -and $good.CimSystemProperties -ceq 'PRIVATE-SHADOW')
Write-Output ('QA_REMOTE_TCP_COLLISION='+$(if($exposed){'EXPOSED'}else{'BASE_PRECEDENCE'}))
Assert-Other (Project-RemoteTcp $null '192.0.2.44' '443') 'malformed'
Assert-Other (Project-RemoteTcp @($null) '192.0.2.44' '443') 'malformed'
Assert-Other (Project-RemoteTcp @() '192.0.2.44' '443') 'none'
Assert-Cell (Project-RemoteTcp (@($good)*128) '192.0.2.44' '443') 2 128
Assert-Other (Project-RemoteTcp (@($good)*129) '192.0.2.44' '443') 'capped'
$script:calls=0
$read={
 param([string]$target,[uint16]$port)
 $script:calls++
 if($target -cne '192.0.2.44' -or $port -ne 443 -or $port -isnot [uint16] -or
    (Get-RemoteTcpFilter $target $port) -cne "RemoteAddress = '192.0.2.44' AND RemotePort = 443"){throw 'Unexpected args'}
 switch -CaseSensitive ($script:mode){
  'one' {Write-Warning 'PRIVATE-UNACCESSED';New-Row -State 5}
  'empty' {return}
  'capped' {for($i=0;$i -lt 129;$i++){ $good }}
  'identity' {New-Row -Port 444}
  'class' {New-Row -Class 'MSFT_Other'}
  'throw' {throw 'PRIVATE-UNACCESSED'}
  default {throw 'Unexpected mode'}
 }
}
$expected=@{one='observed';empty='none';capped='capped';identity='malformed';class='incompatible';throw='unavailable'}
foreach($mode in @('one','empty','capped','identity','class','throw')){
 $script:mode=$mode
 $z=Observe-RemoteTcp $read '192.0.2.44' '443'
 if($mode -ceq 'one'){Assert-Cell $z 4 1}else{Assert-Other $z $expected[$mode]}
}
$bad=$false;try{$null=Observe-RemoteTcp $read '192.0.2.*' '443'}catch{$bad=$true}
if(-not $bad){throw 'Invalid input accepted'}
if($script:calls -ne 6){throw 'Extra reader calls'}
Write-Output 'QA_REMOTE_TCP_SYNTHETIC=PASS'
"""
    body=tcp._PROJECT_PS+fixture
    assert "Get-CimInstance" not in body and "Get-NetTCPConnection" not in body
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and result.stderr==""
    assert result.stdout.splitlines() in (
        ["QA_REMOTE_TCP_COLLISION=EXPOSED","QA_REMOTE_TCP_SYNTHETIC=PASS"],
        ["QA_REMOTE_TCP_COLLISION=BASE_PRECEDENCE","QA_REMOTE_TCP_SYNTHETIC=PASS"],
    )
