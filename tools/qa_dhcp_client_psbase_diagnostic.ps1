# DIAGNOSTIC ONLY: existing detached MMI fixture, never a provider operation.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$WarningPreference='SilentlyContinue'
$VerbosePreference='SilentlyContinue'
$DebugPreference='SilentlyContinue'
$InformationPreference='SilentlyContinue'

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

function Probe([string]$name,[scriptblock]$read) {
    if ($name -cnotmatch '\A[A-Z0-9_]+\z') { exit 2 }
    $script:probeCount++
    $status='ERROR'
    try {
        $result=@(& $read 2>$null 3>$null 4>$null 5>$null 6>$null)
        if ($result.Count -eq 1 -and $result[0] -is [bool]) {
            if ($result[0]) { $status='TRUE' } else { $status='FALSE' }
        }
    } catch {}
    Write-Output ('QA_DHCP_PSBASE_'+$name+'='+$status)
}
try {
    # Same values and constructor as the failing existing detached fixture.
    $rows=@(New-Row -Name 'DHCP' -State 'Stopped' -StartMode 'Auto' 2>$null 3>$null 4>$null 5>$null 6>$null)
    if ($rows.Count -ne 1 -or $null -eq $rows[0]) { throw 'Setup mismatch' }
    $row=$rows[0]
} catch {
    Write-Output 'QA_DHCP_PSBASE_SETUP=ERROR'
    exit 1
}
Write-Output 'QA_DHCP_PSBASE_SETUP=DETACHED'
$script:probeCount=0

# Each branch is independent; an exception reports ERROR only, never raw text.
Probe 'CIM_TYPE_SEALED' { [Microsoft.Management.Infrastructure.CimInstance].IsSealed }
Probe 'ROW_IS_CIM' { $row -is [Microsoft.Management.Infrastructure.CimInstance] }
Probe 'ROW_DIRECT_GETTYPE' { $row.GetType() -eq [Microsoft.Management.Infrastructure.CimInstance] }
Probe 'ROW_PSBASE_GETTYPE' { $row.PSBase.GetType() -eq [Microsoft.Management.Infrastructure.CimInstance] }
Probe 'ROW_BASEOBJECT_IS_CIM' { $row.PSObject.BaseObject -is [Microsoft.Management.Infrastructure.CimInstance] }
Probe 'ROW_BASEOBJECT_DIRECT_GETTYPE' { $row.PSObject.BaseObject.GetType() -eq [Microsoft.Management.Infrastructure.CimInstance] }
Probe 'ROW_BASEOBJECT_CLR_GETTYPE' {
    $type=[object].GetMethod('GetType').Invoke($row.PSObject.BaseObject,@())
    $type -eq [Microsoft.Management.Infrastructure.CimInstance]
}

Probe 'SYSTEM_DIRECT_PRESENT' { $null -ne $row.CimSystemProperties }
Probe 'SYSTEM_PSBASE_PRESENT' { $null -ne $row.PSBase.CimSystemProperties }
Probe 'SYSTEM_DIRECT_CLASS_EXACT' { $row.CimSystemProperties.ClassName -ceq 'Win32_Service' }
Probe 'SYSTEM_DIRECT_CLASS_MATCH' { $row.CimSystemProperties.ClassName -ieq 'Win32_Service' }
Probe 'SYSTEM_DIRECT_NS_MATCH' { $row.CimSystemProperties.Namespace.Replace('\','/') -ieq 'root/cimv2' }
Probe 'SYSTEM_PSBASE_CLASS_DIRECT' { $row.PSBase.CimSystemProperties.ClassName -ceq 'Win32_Service' }
Probe 'SYSTEM_PSBASE_NS_DIRECT' { $row.PSBase.CimSystemProperties.Namespace.Replace('\','/') -ieq 'root/cimv2' }
Probe 'SYSTEM_PSBASE_CLASS_PSBASE' { $row.PSBase.CimSystemProperties.PSBase.ClassName -ceq 'Win32_Service' }
Probe 'SYSTEM_PSBASE_CLASS_PSBASE_MATCH' { $row.PSBase.CimSystemProperties.PSBase.ClassName -ieq 'Win32_Service' }
Probe 'SYSTEM_PSBASE_NS_PSBASE' { $row.PSBase.CimSystemProperties.PSBase.Namespace.Replace('\','/') -ieq 'root/cimv2' }
Probe 'SYSTEM_PSBASE_CLASS_STRING' {
    $v=$row.PSBase.CimSystemProperties.PSBase.ClassName
    $null -ne $v -and $v.PSBase.GetType() -eq [string]
}
Probe 'SYSTEM_PSBASE_NS_STRING' {
    $v=$row.PSBase.CimSystemProperties.PSBase.Namespace
    $null -ne $v -and $v.PSBase.GetType() -eq [string]
}
Probe 'SYSTEM_PSBASE_NS_REPLACE_PSBASE' {
    $v=$row.PSBase.CimSystemProperties.PSBase.Namespace
    $v.PSBase.Replace('\','/') -ieq 'root/cimv2'
}
Probe 'STRING_LITERAL_DIRECT_GETTYPE' { 'DHCP'.GetType() -eq [string] }
Probe 'STRING_LITERAL_PSBASE_GETTYPE' { 'DHCP'.PSBase.GetType() -eq [string] }
Probe 'STRING_LITERAL_PSBASE_REPLACE' { 'root\cimv2'.PSBase.Replace('\','/') -ceq 'root/cimv2' }

Probe 'COLLECTION_DIRECT_PRESENT' { $null -ne $row.CimInstanceProperties }
Probe 'COLLECTION_PSBASE_PRESENT' { $null -ne $row.PSBase.CimInstanceProperties }
Probe 'NAME_DIRECT_PROPERTY' { $row.CimInstanceProperties['Name'] -is [Microsoft.Management.Infrastructure.CimProperty] }
Probe 'NAME_PSBASE_PROPERTY' { $row.PSBase.CimInstanceProperties['Name'] -is [Microsoft.Management.Infrastructure.CimProperty] }
Probe 'NAME_PSBASE_PROPERTY_CLR_TYPE' {
    $p=$row.PSBase.CimInstanceProperties['Name']
    [Microsoft.Management.Infrastructure.CimProperty].IsAssignableFrom($p.PSBase.GetType())
}
Probe 'NAME_PSBASE_CIMTYPE_DIRECT' {
    $p=$row.PSBase.CimInstanceProperties['Name']
    $p.CimType -eq [Microsoft.Management.Infrastructure.CimType]::String
}
Probe 'NAME_PSBASE_CIMTYPE_PSBASE' {
    $p=$row.PSBase.CimInstanceProperties['Name']
    $p.PSBase.CimType -eq [Microsoft.Management.Infrastructure.CimType]::String
}
Probe 'NAME_PSBASE_VALUE_DIRECT' { $row.PSBase.CimInstanceProperties['Name'].Value -ceq 'DHCP' }
Probe 'NAME_PSBASE_VALUE_PSBASE' { $row.PSBase.CimInstanceProperties['Name'].PSBase.Value -ceq 'DHCP' }
Probe 'NAME_PSBASE_VALUE_CLR_STRING' {
    $v=$row.PSBase.CimInstanceProperties['Name'].PSBase.Value
    $null -ne $v -and $v.PSBase.GetType() -eq [string]
}
Probe 'STATE_PSBASE_VALUE_PSBASE' { $row.PSBase.CimInstanceProperties['State'].PSBase.Value -ceq 'Stopped' }
Probe 'MODE_PSBASE_VALUE_PSBASE' { $row.PSBase.CimInstanceProperties['StartMode'].PSBase.Value -ceq 'Auto' }

# Compare exact CLR reflection getters on the same detached object only.
# These are not a production fallback and no service/provider object is read.
Probe 'REFLECT_SYSTEM_PRESENT' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimSystemProperties').GetValue($row.PSObject.BaseObject)
    $null -ne $v
}
Probe 'REFLECT_SYSTEM_CLASS' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimSystemProperties').GetValue($row.PSObject.BaseObject)
    $class=[Microsoft.Management.Infrastructure.CimSystemProperties].GetProperty('ClassName').GetValue($v)
    $class -is [string] -and $class -ceq 'Win32_Service'
}
Probe 'REFLECT_SYSTEM_NS' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimSystemProperties').GetValue($row.PSObject.BaseObject)
    $ns=[Microsoft.Management.Infrastructure.CimSystemProperties].GetProperty('Namespace').GetValue($v)
    $ns -is [string] -and $ns.Replace('\','/') -ieq 'root/cimv2'
}
Probe 'REFLECT_COLLECTION_PRESENT' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $null -ne $v
}
Probe 'REFLECT_NAME_PROPERTY' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $v['Name'] -is [Microsoft.Management.Infrastructure.CimProperty]
}
Probe 'REFLECT_NAME_CIMTYPE' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $p=$v['Name']
    [Microsoft.Management.Infrastructure.CimProperty].GetProperty('CimType').GetValue($p) -eq [Microsoft.Management.Infrastructure.CimType]::String
}
Probe 'REFLECT_NAME_VALUE' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $p=$v['Name']
    $value=[Microsoft.Management.Infrastructure.CimProperty].GetProperty('Value').GetValue($p)
    $value -is [string] -and $value -ceq 'DHCP'
}
Probe 'REFLECT_STATE_VALUE' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $value=[Microsoft.Management.Infrastructure.CimProperty].GetProperty('Value').GetValue($v['State'])
    $value -is [string] -and $value -ceq 'Stopped'
}
Probe 'REFLECT_MODE_VALUE' {
    $v=[Microsoft.Management.Infrastructure.CimInstance].GetProperty('CimInstanceProperties').GetValue($row.PSObject.BaseObject)
    $value=[Microsoft.Management.Infrastructure.CimProperty].GetProperty('Value').GetValue($v['StartMode'])
    $value -is [string] -and $value -ceq 'Auto'
}
if ($script:probeCount -ne 44) { exit 3 }
Write-Output 'QA_DHCP_PSBASE_END=DIAGNOSTIC_ONLY'
