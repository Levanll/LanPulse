"""Fixed local prefix-policy precedence boundary; no provider or traffic."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw, prefix_precedence as pp


def snap(state="observed", ipv4_mapped=None, ipv6_default=None):
    return pp.PrefixPrecedenceSnapshot(state, ipv4_mapped, ipv6_default)


def test_pair_and_relation_contract():
    for a,b,want in ((35,40,"ipv6_default_higher"),(46,40,"ipv4_mapped_higher"),
                     (40,40,"equal"),(0,0,"equal"),(4294967295,0,"ipv4_mapped_higher"),
                     (0,4294967295,"ipv6_default_higher"),(4294967295,4294967295,"equal")):
        raw={"state":"observed","ipv4_mapped":a,"ipv6_default":b}
        assert pp.validate_result(raw)==snap("observed",a,b)
        assert pp.valid_result(snap("observed",a,b))
        assert pp.validate_result(raw).relation==want
    assert pp._PROVIDER_STATES==("none","missing","duplicate","capped","unavailable",
                                 "incompatible","malformed","unknown")
    for state in pp._PROVIDER_STATES:
        assert pp.validate_result({"state":state})==snap(state)
        assert pp.valid_result(snap(state))
        assert snap(state).relation is None
        assert pp.validate_result({"state":state,"ipv4_mapped":0})==snap("malformed")
        assert not pp.valid_result(snap(state,0,0))
        assert snap(state,0,0).relation is None
    good={"state":"observed","ipv4_mapped":35,"ipv6_default":40}
    for field in ("ipv4_mapped","ipv6_default"):
        for value in (None,True,False,-1,4294967296,1.0,"1",[],{},float("inf")):
            assert pp.validate_result({**good,field:value})==snap("malformed")
    for bad in (None,[],True,{},{"state":"observed"},
                {"state":"observed","ipv4_mapped":0},
                {"state":"observed","ipv6_default":0},
                {**good,"state":"OBSERVED"},{**good,"state":"ipv4_preferred"},
                {**good,"relation":"equal"},{**good,"Prefix":"PRIVATE"},
                {**good,"Label":4},{**good,"Store":1},{**good,"InstanceID":"PRIVATE"}):
        assert pp.validate_result(bad)==snap("malformed")
    for bad in (None,SimpleNamespace(**good),snap("observed",True,0),
                snap("observed",0,False),snap("observed",-1,0),snap("observed",35,None),
                snap("observed",1.0,40),snap("observed",4294967296,40),snap("other",1,2)):
        assert not pp.valid_result(bad)
        if type(bad) is pp.PrefixPrecedenceSnapshot:
            assert bad.relation is None


def test_fixed_local_read_owner_and_strict_json(monkeypatch,caplog):
    owner=object()
    good={"state":"observed","ipv4_mapped":35,"ipv6_default":40}
    run=Mock(return_value=(0,json.dumps(good)))
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"run_ps",run)
    result=pp.read_owned_prefix_precedence(owner=owner)
    assert result.owner is owner and result.snapshot==snap("observed",35,40)
    run.assert_called_once_with(pp._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    expected=(r"CimCmdlets\Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName 'MSFT_NetPrefixPolicy' "
              r'''-Filter "Store = 1 AND (Prefix = '::/0' OR Prefix = '::ffff:0:0/96')" '''
              r"-Property Prefix,Precedence,Store -Shallow -ErrorAction Stop")
    assert script.count(expected)==1 and script.count("Select-Object -First 3")==1
    for forbidden in ("-ComputerName","-CimSession","-ResourceUri","-Query ","-AsJob","Label",
                      "InstanceID","Caption","Description","ElementName","Get-NetPrefixPolicy",
                      "Set-NetPrefixPolicy","New-NetPrefixPolicy","Remove-NetPrefixPolicy","Invoke-CimMethod",
                      "Get-NetRoute","Find-NetRoute","Test-NetConnection","Test-Connection","Get-NetIPInterface",
                      "Resolve-DnsName","GetHostEntry","netsh.exe","ipconfig.exe","Invoke-Expression",
                      "Get-ItemProperty","DisabledComponents","Set-ItemProperty","Invoke-WebRequest"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False,"0"):
        run.return_value=(rc,"PRIVATE-RAW")
        result=pp.read_owned_prefix_precedence(owner=owner)
        assert result.owner is owner and result.snapshot==snap("unavailable")
        assert "PRIVATE-RAW" not in repr(result)
    for data in (None,"","PRIVATE-RAW","x"*257,'{"state":"none","state":"missing"}',
                 r'{"state":"none","\u0073tate":"missing"}',
                 '{"state":"observed","ipv4_mapped":1,"ipv4_mapped":2,"ipv6_default":3}',
                 '{"state":"observed","ipv4_mapped":-0,"ipv6_default":0}',
                 '{"state":"observed","ipv4_mapped":NaN,"ipv6_default":1}',
                 '{"state":"observed","ipv4_mapped":Infinity,"ipv6_default":1}',
                 '{"state":"observed","ipv4_mapped":1e1,"ipv6_default":1}',
                 '{"state":"observed","ipv4_mapped":4294967296,"ipv6_default":1}',
                 '{"state":"observed","ipv4_mapped":10000000000,"ipv6_default":1}',
                 '{"state":"observed","ipv4_mapped":01,"ipv6_default":1}',
                 '{"state":"none"} trailing','{"state":"none","Prefix":"PRIVATE-RAW"}',
                 '{"state":"none","extra":{"x":1,"x":2}}'):
        run.return_value=(0,data)
        result=pp.read_owned_prefix_precedence(owner=owner)
        assert result.owner is owner and result.snapshot==snap("malformed")
        assert "PRIVATE-RAW" not in repr(result)
    for state in pp._PROVIDER_STATES:
        run.return_value=(0,json.dumps({"state":state}))
        assert pp.read_owned_prefix_precedence(owner=owner).snapshot==snap(state)
    run.side_effect=RuntimeError("PRIVATE-RAW")
    assert pp.read_owned_prefix_precedence(owner=owner).snapshot==snap("unavailable")
    assert "PRIVATE-RAW" not in caplog.text
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    run.reset_mock()
    assert pp.read_owned_prefix_precedence(owner=owner).snapshot==snap("unavailable")
    run.assert_not_called()


def test_actual_helper_mock_timeout(monkeypatch,caplog):
    owner=object()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe","PRIVATE-RAW"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=pp.read_owned_prefix_precedence(owner=owner)
    assert result.owner is owner and result.snapshot==snap("unavailable")
    process.assert_called_once()
    args,kwargs=process.call_args
    assert args[0][-1]==pw._PS_PREFIX+pp._READ_PS and kwargs["timeout"]==5.0
    assert "PRIVATE-RAW" not in repr(result) and "PRIVATE-RAW" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows detached CIM projection and syntax AST only")
def test_windows_synthetic_prefix_precedence_and_fixed_command_ast():
    exe=pw._powershell_exe()
    assert exe
    payload64=base64.b64encode((pw._PS_PREFIX+pp._READ_PS).encode()).decode()
    expected=[r"CimCmdlets\Get-CimInstance","-Namespace","'root/StandardCimv2'",
              "-ClassName","'MSFT_NetPrefixPolicy'","-Filter",
              '''"Store = 1 AND (Prefix = '::/0' OR Prefix = '::ffff:0:0/96')"''',
              "-Property","Prefix,Precedence,Store","-Shallow","-ErrorAction","Stop"]
    wanted64=base64.b64encode("|".join(expected).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$wanted=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+wanted64+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-CimInstance'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'CimCmdlets\\Get-CimInstance'){exit 2};"
            "if((@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne $wanted){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|3'){exit 4};"
            "exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],
                          capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout==result.stderr==""
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Class='MSFT_NetPrefixPolicy',[string]$Namespace='root/StandardCimv2',
       [string]$Prefix='::ffff:0:0/96',[uint32]$Precedence=35,[byte]$Store=1,
       [string]$BadField='',[string]$MissingField='',[string]$NullField='',[string]$BadKind='')
 $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @(@('Prefix',$Prefix,'String'),@('Precedence',$Precedence,'UInt32'),@('Store',$Store,'UInt8'))){
  if($field[0] -ceq $MissingField){continue}
  if($field[0] -ceq $BadField){
   switch -CaseSensitive ($BadKind){
    'UInt16' {$v=[uint16]1;$kind='UInt16'}
    'UInt32' {$v=[uint32]1;$kind='UInt32'}
    'SInt32' {$v=[int32]1;$kind='SInt32'}
    'String' {$v='1';$kind='String'}
    default {throw 'Unexpected bad type'}
   }
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$v,$kind,$f))
  }elseif($field[0] -ceq $NullField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$null,$field[2],$f))
  }else{
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],$field[2],$f))
  }
 }
 foreach($name in @('Label','InstanceID','Caption','Description','ElementName')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE-UNACCESSED','String',$f))
 }
 $row
}
function Assert-Pair($z,[uint32]$v4,[uint32]$v6){
 if($z.state -cne 'observed' -or $z.Count -ne 3 -or
    $z.ipv4_mapped -isnot [uint32] -or $z.ipv6_default -isnot [uint32] -or
    $z.ipv4_mapped -ne $v4 -or $z.ipv6_default -ne $v6){throw 'Pair mismatch'}
}
function Assert-Other($z,[string]$state){
 if($z.state -cne $state -or $z.Count -ne 1){throw 'State or envelope mismatch'}
}
if(-not [Microsoft.Management.Infrastructure.CimInstance].IsSealed -or -not [string].IsSealed){throw 'Expected sealed types'}
$a=New-Row
$b=New-Row -Prefix '::/0' -Precedence 40
foreach($row in @($a,$b)){
 if($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
    $row.PSBase.CimSystemProperties.PSBase.ClassName -cne 'MSFT_NetPrefixPolicy' -or
    $row.PSBase.CimSystemProperties.PSBase.Namespace.PSBase.Replace('\','/') -ine 'root/StandardCimv2'){throw 'Base identity witness'}
 foreach($field in @(@('Prefix','String',[string]),@('Precedence','UInt32',[uint32]),@('Store','UInt8',[byte]))){
  $p=$row.PSBase.CimInstanceProperties[$field[0]]
  $kind=$field[1];$type=$field[2]
  if($p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
     $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or
     $p.PSBase.CimType.ToString() -cne $kind -or $null -eq $p.PSBase.Value -or
     $p.PSBase.Value -isnot $type){throw 'Synthetic typed witness'}
 }
}
Assert-Pair (Project-PrefixPrecedence @($a,$b)) 35 40
Assert-Pair (Project-PrefixPrecedence @($b,$a)) 35 40
$jsonPair=Project-PrefixPrecedence @((New-Row -Precedence ([uint32]4294967295)),(New-Row -Prefix '::/0' -Precedence 0))
Write-Output ('QA_PREFIX_PRECEDENCE_JSON='+($jsonPair | ConvertTo-Json -Compress))
foreach($pair in @(@([uint32]0,[uint32]0),@([uint32]4294967295,[uint32]0),
                   @([uint32]0,[uint32]4294967295),@([uint32]4294967295,[uint32]4294967295))){
 $r4=New-Row -Precedence $pair[0]
 $r6=New-Row -Prefix '::/0' -Precedence $pair[1]
 Assert-Pair (Project-PrefixPrecedence @($r4,$r6)) $pair[0] $pair[1]
}
Assert-Other (Project-PrefixPrecedence $null) 'malformed'
Assert-Other (Project-PrefixPrecedence @($null)) 'malformed'
Assert-Other (Project-PrefixPrecedence @()) 'none'
Assert-Other (Project-PrefixPrecedence @($a)) 'missing'
Assert-Other (Project-PrefixPrecedence @($b)) 'missing'
Assert-Other (Project-PrefixPrecedence @($a,$a)) 'duplicate'
Assert-Other (Project-PrefixPrecedence @($b,$b)) 'duplicate'
Assert-Other (Project-PrefixPrecedence @($a,$b,$a)) 'capped'
foreach($field in @('Prefix','Precedence','Store')){
 foreach($mode in @('missing','null','wrong')){
  switch -CaseSensitive ($mode){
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
    $badKind=if($field -ceq 'Prefix'){'UInt32'}else{'String'}
    $row=New-Row -BadField $field -BadKind $badKind
    $p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $null -eq $p.PSBase.Value -or $p.PSBase.CimType.ToString() -cne $badKind){throw 'Wrong field witness'}
    if($field -ceq 'Prefix'){
     if($p.PSBase.Value -isnot [uint32]){throw 'Wrong prefix witness'}
    }elseif($p.PSBase.Value -isnot [string]){throw 'Wrong numeric witness'}
   }
  }
  $state=if($field -ceq 'Precedence'){'unknown'}else{'malformed'}
  Assert-Other (Project-PrefixPrecedence @($row,$b)) $state
 }
}
foreach($field in @('Precedence','Store')){
 foreach($badKind in @('UInt16','UInt32','SInt32')){
  if($field -ceq 'Precedence' -and $badKind -ceq 'UInt32'){continue}
  $row=New-Row -BadField $field -BadKind $badKind
  $p=$row.PSBase.CimInstanceProperties[$field]
  if($p.PSBase.CimType.ToString() -cne $badKind){throw 'Wrong numeric kind witness'}
  $state=if($field -ceq 'Precedence'){'unknown'}else{'malformed'}
  Assert-Other (Project-PrefixPrecedence @($row,$b)) $state
 }
}
foreach($prefix in @('::FFFF:0:0/96','::ffff:0:0/96 ','0:0:0:0:0:ffff:0:0/96',
                     '::ffff:0.0.0.0/96','::/00','::1/128','',('::/0'+[char]10))){
 Assert-Other (Project-PrefixPrecedence @((New-Row -Prefix $prefix),$b)) 'malformed'
}
foreach($store in @(0,2,255)){
 Assert-Other (Project-PrefixPrecedence @((New-Row -Store $store),$b)) 'malformed'
}
foreach($row in @((New-Row -Class 'MSFT_Other'),(New-Row -Namespace 'root/Other'),
                 [pscustomobject]@{Prefix='::ffff:0:0/96';Precedence=35;Store=1})){
 Assert-Other (Project-PrefixPrecedence @($row,$b)) 'incompatible'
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
Add-Collision $a
Assert-Pair (Project-PrefixPrecedence @($a,$b)) 35 40
$wrong=New-Row -Store 0;Add-Collision $wrong
Assert-Other (Project-PrefixPrecedence @($wrong,$b)) 'malformed'
$fake=[pscustomobject]@{CimInstanceProperties=$a.PSBase.CimInstanceProperties;CimSystemProperties=$a.PSBase.CimSystemProperties}
$fake.PSObject.TypeNames.Insert(0,'Microsoft.Management.Infrastructure.CimInstance')
if($fake.PSObject.TypeNames[0] -cne 'Microsoft.Management.Infrastructure.CimInstance' -or
   $fake -is [Microsoft.Management.Infrastructure.CimInstance]){throw 'Spoof witness'}
Assert-Other (Project-PrefixPrecedence @($fake,$b)) 'incompatible'
$exposed=($a.CimInstanceProperties -is [string] -and $a.CimInstanceProperties -ceq 'PRIVATE-SHADOW') -or
         ($a.CimSystemProperties -is [string] -and $a.CimSystemProperties -ceq 'PRIVATE-SHADOW')
Write-Output ('QA_PREFIX_PRECEDENCE_COLLISION='+$(if($exposed){'EXPOSED'}else{'BASE_PRECEDENCE'}))
$script:calls=0
$read={
 $script:calls++
 switch -CaseSensitive ($script:mode){
  'pair' {Write-Warning 'PRIVATE-UNACCESSED';$b;$a}
  'empty' {return}
  'missing' {$b}
  'duplicate' {$a;$a}
  'capped' {$a;$b;$a}
  'identity' {New-Row -Store 0}
  'class' {New-Row -Class 'MSFT_Other'}
  'unknown' {New-Row -MissingField 'Precedence';$b}
  'throw' {$a;throw 'PRIVATE-UNACCESSED'}
  default {throw 'Unexpected mode'}
 }
}
$expected=@{pair='observed';empty='none';missing='missing';duplicate='duplicate';capped='capped';
            identity='malformed';class='incompatible';unknown='unknown';throw='unavailable'}
foreach($mode in @('pair','empty','missing','duplicate','capped','identity','class','unknown','throw')){
 $script:mode=$mode
 $z=Observe-PrefixPrecedence $read
 if($mode -ceq 'pair'){Assert-Pair $z 35 40}else{Assert-Other $z $expected[$mode]}
}
if($script:calls -ne 9){throw 'Extra reader calls'}
Write-Output 'QA_PREFIX_PRECEDENCE_SYNTHETIC=PASS'
"""
    body=pp._PROJECT_PS+fixture
    assert "Get-CimInstance" not in body and "Get-NetPrefixPolicy" not in body
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and result.stderr==""
    lines=result.stdout.splitlines()
    assert len(lines)==3 and lines[0].startswith("QA_PREFIX_PRECEDENCE_JSON=")
    raw=lines[0].split("=",1)[1]
    value=pp.validate_result(json.loads(raw, object_pairs_hook=pp._strict_object,
                                       parse_int=pp._parse_uint, parse_float=pp._reject_number,
                                       parse_constant=pp._reject_number))
    assert value==snap("observed",4294967295,0)
    assert lines[1:] in (
        ["QA_PREFIX_PRECEDENCE_COLLISION=EXPOSED","QA_PREFIX_PRECEDENCE_SYNTHETIC=PASS"],
        ["QA_PREFIX_PRECEDENCE_COLLISION=BASE_PRECEDENCE","QA_PREFIX_PRECEDENCE_SYNTHETIC=PASS"],
    )
