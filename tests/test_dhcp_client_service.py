"""Synthetic DHCP Client service observations; never read a real service."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import dhcp_client_service as svc, platform_win as pw


def snap(state="observed", service_state=None, start_mode=None):
    return svc.DhcpClientServiceSnapshot(state, service_state, start_mode)


def payload(service_state="running", start_mode="auto"):
    return {"state":"observed", "service_state":service_state, "start_mode":start_mode}


def test_closed_service_fields_are_independent():
    for status in svc._SERVICE_STATES:
        for mode in svc._START_MODES:
            value=svc.validate_result(payload(status,mode))
            assert value==snap("observed",status,mode) and svc.valid_result(value)
    for key in svc._OTHER:
        assert svc.validate_result({"state":key})==snap(key)
    assert svc._OTHER==("none","multiple","unavailable","malformed")
    for raw in (None,[],True,{},{"state":"observed"},{"state":"none","service_state":"running"},
                {"state":"multiple","start_mode":"auto"},{"state":"unavailable","service_state":"running"},
                {"state":"malformed","start_mode":"auto"},{**payload(),"Name":"PRIVATE"},
                {**payload(),"ProcessId":22},{**payload(),"PathName":"PRIVATE"}):
        assert svc.validate_result(raw)==snap("malformed")
    for field in ("service_state","start_mode"):
        for bad in (False,1,1.0,None,[],{},"Running","Auto","Boot","PRIVATE"):
            assert svc.validate_result({**payload(),field:bad})==snap("malformed")
    for value in (None,snap("none","running",None),snap("multiple",None,"auto"),
                  snap("unavailable","running",None),snap("malformed",None,"auto"),
                  snap("observed",True,"auto"),snap("observed","running",False),
                  SimpleNamespace(state="observed",service_state="running",start_mode="auto")):
        assert not svc.valid_result(value)


def test_fixed_bounded_service_process_and_closed_output(monkeypatch,caplog):
    run=Mock(return_value=(0,json.dumps(payload())))
    monkeypatch.setattr(pw,"IS_WINDOWS",True);monkeypatch.setattr(pw,"run_ps",run)
    owner=object()
    result=svc.read_owned_dhcp_client_service(owner=owner)
    assert result.owner is owner and result.snapshot==snap("observed","running","auto")
    run.assert_called_once_with(svc._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count('CimCmdlets\\Get-CimInstance -Namespace \'root/cimv2\' -ClassName \'Win32_Service\' -Filter "Name=\'Dhcp\'" -Property Name,State,StartMode -ErrorAction Stop')==1
    assert script.count("Select-Object -First 2")==1
    for forbidden in ("Get-Service","Start-Service","Stop-Service","Restart-Service","Set-Service",
                      "Invoke-CimMethod","Set-CimInstance","Get-CimAssociatedInstance","Get-DnsClientCache",
                      "Clear-DnsClientCache","Resolve-DnsName","nslookup","ipconfig","ProcessId","PathName",
                      "StartName","DisplayName","CimSession","ComputerName","Credential","RunAs",
                      "Start-Process","Test-NetConnection","DependOnService","Get-NetIPConfiguration"):
        assert forbidden not in script
    for rc in (-1,-2,-3,1,False):
        run.return_value=(rc,"PRIVATE")
        result=svc.read_owned_dhcp_client_service(owner=owner)
        assert result.owner is owner and result.snapshot==snap("unavailable")
    for data in (None,"","PRIVATE","x"*257,
                 '{"state":"observed","service_state":"running","service_state":"paused","start_mode":"auto"}',
                 '{"state":"unavailable","state":"malformed"}',
                 '{"state":"observed","service_state":NaN,"start_mode":"auto"}',
                 '{"state":"observed","service_state":"running","start_mode":Infinity}',
                 json.dumps({**payload(),"Name":"PRIVATE"}),'{"state":"observed"} trailing'):
        run.return_value=(0,data);result=svc.read_owned_dhcp_client_service(owner=owner)
        assert result.owner is owner and result.snapshot==snap("malformed")
        assert "PRIVATE" not in repr(result)
    for state in svc._OTHER:
        run.return_value=(0,json.dumps({"state":state}))
        assert svc.read_owned_dhcp_client_service(owner=owner).snapshot==snap(state)
    run.side_effect=RuntimeError("PRIVATE")
    assert svc.read_owned_dhcp_client_service(owner=owner).snapshot==snap("unavailable")
    assert "PRIVATE" not in caplog.text
    monkeypatch.setattr(pw,"IS_WINDOWS",False);run.reset_mock()
    assert svc.read_owned_dhcp_client_service(owner=owner).snapshot==snap("unavailable")
    run.assert_not_called()


def test_actual_helper_timeout_mock_keeps_raw_command_inside_boundary(monkeypatch,caplog):
    owner=object()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe","PRIVATE"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=svc.read_owned_dhcp_client_service(owner=owner)
    assert result.owner is owner and result.snapshot==snap("unavailable")
    process.assert_called_once()
    args,kwargs=process.call_args
    assert "Name='Dhcp'" in args[0][-1] and kwargs["timeout"]==5.0
    assert "PRIVATE" not in repr(result) and "PRIVATE" not in caplog.text
    assert "synthetic-powershell.exe" not in repr(result)


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows native synthetic CIM projection and parser only")
def test_windows_synthetic_projection_and_exact_command_ast():
    exe=pw._powershell_exe();assert exe
    payload64=base64.b64encode((pw._PS_PREFIX+svc._READ_PS).encode()).decode()
    elements=["CimCmdlets\\Get-CimInstance","-Namespace","'root/cimv2'","-ClassName","'Win32_Service'",
              "-Filter",'"Name=\'Dhcp\'"',"-Property","Name,State,StartMode","-ErrorAction","Stop"]
    wanted64=base64.b64encode("|".join(elements).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$wanted=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+wanted64+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-CimInstance'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'CimCmdlets\\Get-CimInstance'){exit 2};"
            "if((@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne $wanted){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|2'){exit 4};"
            "exit 0")
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and result.stdout==result.stderr==""
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Class='Win32_Service',[string]$Namespace='root/cimv2',[string]$Name='Dhcp',
       [string]$State='Running',[string]$StartMode='Auto',[string]$BadField='',
       [string]$MissingField='',[string]$NullField='')
 $row=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @(@('Name',$Name),@('State',$State),@('StartMode',$StartMode))){
  if($field[0] -ceq $MissingField){continue}
  if($field[0] -ceq $BadField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],[uint32]4,'UInt32',$f))
  }elseif($field[0] -ceq $NullField){
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$null,'String',$f))
  }else{
   [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field[0],$field[1],'String',$f))
  }
 }
 foreach($name in @('StartName','PathName','DisplayName','SystemName')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($name,'PRIVATE-UNACCESSED','String',$f))
 }
 $row
}
if(-not [Microsoft.Management.Infrastructure.CimInstance].IsSealed -or -not [string].IsSealed){
 throw 'Expected sealed CLR types'
}
$known=@{'Stopped'='stopped';'Start Pending'='start_pending';'Stop Pending'='stop_pending';
         'Running'='running';'Continue Pending'='continue_pending';'Pause Pending'='pause_pending';
         'Paused'='paused';'Unknown'='unknown'}
$modes=@{'Auto'='auto';'Manual'='manual';'Disabled'='disabled'}
foreach($state in $known.Keys){
 foreach($mode in $modes.Keys){
  $row=New-Row -Name 'DHCP' -State $state -StartMode $mode
  if($row -isnot [Microsoft.Management.Infrastructure.CimInstance] -or
     $row.PSBase.CimSystemProperties.PSBase.ClassName -isnot [string] -or
     $row.PSBase.CimSystemProperties.PSBase.Namespace -isnot [string] -or
     $row.PSBase.CimSystemProperties.PSBase.ClassName -cne 'Win32_Service' -or
     $row.PSBase.CimSystemProperties.PSBase.Namespace.PSBase.Replace('\','/') -ine 'root/cimv2'){throw 'Base identity witness'}
  foreach($field in @('Name','State','StartMode')){
   $p=$row.PSBase.CimInstanceProperties[$field]
   if($null -eq $p -or $p -isnot [Microsoft.Management.Infrastructure.CimProperty] -or
      $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or $null -eq $p.PSBase.Value -or
      $p.PSBase.Value -isnot [string]){throw 'Synthetic String witness'}
  }
  $z=Project-DhcpClientService @($row)
  if($z.state -cne 'observed' -or $z.Count -ne 3 -or
     $z.service_state -cne $known[$state] -or $z.start_mode -cne $modes[$mode]){throw 'Enum mismatch'}
 }
}
foreach($field in @('State','StartMode','Name')){
 foreach($kind in @('missing','null','wrong')){
  switch -CaseSensitive ($kind){
   'missing' {
    $row=New-Row -MissingField $field
    if($null -ne $row.PSBase.CimInstanceProperties[$field]){throw 'Absent witness'}
   }
   'null' {
    $row=New-Row -NullField $field
    $p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or $null -ne $p.PSBase.Value){throw 'Null witness'}
   }
   'wrong' {
    $row=New-Row -BadField $field
    $p=$row.PSBase.CimInstanceProperties[$field]
    if($null -eq $p -or $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::UInt32 -or $p.PSBase.Value -isnot [uint32]){throw 'Wrong type witness'}
   }
  }
  $z=Project-DhcpClientService @($row)
  if($field -ceq 'Name'){
   if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Identity field accepted'}
  }else{
   if($z.state -cne 'observed' -or $z.Count -ne 3){throw 'Independent field lost'}
   if($z.service_state -cne $(if($field -ceq 'State'){'unknown'}else{'running'}) -or
      $z.start_mode -cne $(if($field -ceq 'StartMode'){'unknown'}else{'auto'})){throw 'Fields contaminated'}
  }
 }
}
foreach($row in @((New-Row -State 'PRIVATE-UNACCESSED'),(New-Row -State 'running'),
                 (New-Row -State ('Running'+[char]10)))){
 $z=Project-DhcpClientService @($row)
 if($z.service_state -cne 'unknown' -or $z.start_mode -cne 'auto'){throw 'State contaminated mode'}
}
foreach($row in @((New-Row -StartMode 'Boot'),(New-Row -StartMode 'System'),
                 (New-Row -StartMode 'auto'),(New-Row -StartMode 'PRIVATE-UNACCESSED'))){
 $z=Project-DhcpClientService @($row)
 if($z.service_state -cne 'running' -or $z.start_mode -cne 'unknown'){throw 'Mode contaminated state'}
}
$z=Project-DhcpClientService @((New-Row -State 'Unknown' -StartMode 'PRIVATE-UNACCESSED'))
if($z.state -cne 'observed' -or $z.service_state -cne 'unknown' -or $z.start_mode -cne 'unknown'){throw 'Both unknown mismatch'}
foreach($row in @((New-Row -Class 'Win32_Other'),(New-Row -Namespace 'root/Other'),
                 (New-Row -Name 'Dhcp '),(New-Row -Name 'Dnscache'),(New-Row -Name 'Other'),
                 [pscustomobject]@{Name='Dhcp';State='Running';StartMode='Auto'})){
 $z=Project-DhcpClientService @($row)
 if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Malformed identity accepted'}
}
# Detached collision fields are actual CIM data, not provider access.
# Depending on the PowerShell MMI adapter, an ordinary accessor may expose
# the collision or prioritize its standard CLR member. The base projection
# must give the exact underlying identity/fields in either case.
function Add-CollisionFields($row) {
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 foreach($field in @('CimInstanceProperties','CimSystemProperties','GetType')){
  [void]$row.PSBase.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field,'PRIVATE-SHADOW','String',$f))
  $p=$row.PSBase.CimInstanceProperties[$field]
  if($null -eq $p -or $p.PSBase.CimType -isnot [Microsoft.Management.Infrastructure.CimType] -or $p.PSBase.CimType -ne [Microsoft.Management.Infrastructure.CimType]::String -or
     $p.PSBase.Value -cne 'PRIVATE-SHADOW'){throw 'Detached collision witness missing'}
 }
}
$actual=New-Row -State 'Stopped' -StartMode 'Manual'
Add-CollisionFields $actual
$z=Project-DhcpClientService @($actual)
if($z.state -cne 'observed' -or $z.Count -ne 3 -or $z.service_state -cne 'stopped' -or
   $z.start_mode -cne 'manual'){throw 'Collision changed base fields'}
$wrong=New-Row -Name 'Other'
Add-CollisionFields $wrong
$z=Project-DhcpClientService @($wrong)
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Collision accepted wrong name'}
$wrong=New-Row -Class 'Win32_Other' -Namespace 'root/Other'
Add-CollisionFields $wrong
$z=Project-DhcpClientService @($wrong)
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Collision accepted wrong metadata'}
# A forged ETS type name plus exact good-looking members is not CLR CimInstance.
$good=New-Row
$fake=[pscustomobject]@{
 CimInstanceProperties=$good.PSBase.CimInstanceProperties
 CimSystemProperties=$good.PSBase.CimSystemProperties
}
$fake.PSObject.TypeNames.Insert(0,'Microsoft.Management.Infrastructure.CimInstance')
if($fake.PSObject.TypeNames[0] -cne 'Microsoft.Management.Infrastructure.CimInstance' -or
   $fake -is [Microsoft.Management.Infrastructure.CimInstance]){throw 'Spoof witness missing'}
$z=Project-DhcpClientService @($fake)
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'ETS type spoof accepted'}
$exposed=($actual.CimInstanceProperties -is [string] -and $actual.CimInstanceProperties -ceq 'PRIVATE-SHADOW') -or
         ($actual.CimSystemProperties -is [string] -and $actual.CimSystemProperties -ceq 'PRIVATE-SHADOW')
Write-Output ('QA_DHCP_CLIENT_ADAPTED_COLLISION='+$(if($exposed){'EXPOSED'}else{'BASE_PRECEDENCE'}))
$z=Project-DhcpClientService $null
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null collection accepted'}
$z=Project-DhcpClientService @($null)
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null row accepted'}
$z=Project-DhcpClientService @()
if($z.state -cne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
foreach($rows in @(@((New-Row),(New-Row)),@((New-Row),(New-Row -Name 'Other')))){
 $z=Project-DhcpClientService $rows
 if($z.state -cne 'multiple' -or $z.Count -ne 1){throw 'Ambiguous service accepted'}
}
$script:calls=0
$read={
 $script:calls++
 if($args.Count -ne 0){throw 'Unexpected arguments'}
 switch -CaseSensitive ($script:mode){
  'one' {Write-Warning 'PRIVATE-UNACCESSED';New-Row -State 'Stopped' -StartMode 'Manual'}
  'empty' {return}
  'multiple' {New-Row;New-Row}
  'identity' {New-Row -Name 'Other'}
  'throw' {throw 'PRIVATE-UNACCESSED'}
  default {throw 'Unexpected mode'}
 }
}
$expected=@{one='observed';empty='none';multiple='multiple';identity='malformed';throw='unavailable'}
foreach($mode in @('one','empty','multiple','identity','throw')){
 $script:mode=$mode
 $z=Observe-DhcpClientService $read
 if($z.state -cne $expected[$mode]){throw 'Reader projection mismatch'}
 if($mode -ceq 'one' -and ($z.service_state -cne 'stopped' -or $z.start_mode -cne 'manual')){throw 'Reader fields mismatch'}
 if($mode -cne 'one' -and $z.Count -ne 1){throw 'Extra result fields'}
}
if($script:calls -ne 5){throw 'Unexpected extra reads'}
Write-Output 'QA_DHCP_CLIENT_SERVICE_SYNTHETIC=PASS'
"""
    # Executable fixture includes only detached MMI values and the injected
    # reader. The real module-qualified provider is not present or executed.
    body=svc._PROJECT_PS+fixture
    assert "Get-CimInstance" not in body
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0 and result.stderr==""
    assert result.stdout.splitlines() in (
        ["QA_DHCP_CLIENT_ADAPTED_COLLISION=EXPOSED","QA_DHCP_CLIENT_SERVICE_SYNTHETIC=PASS"],
        ["QA_DHCP_CLIENT_ADAPTED_COLLISION=BASE_PRECEDENCE","QA_DHCP_CLIENT_SERVICE_SYNTHETIC=PASS"],
    )
